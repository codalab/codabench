import uuid
import os
import io

import botocore.exceptions
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils.timezone import now
from decimal import Decimal

from celery_config import app, app_for_vhost
from leaderboards.models import SubmissionScore, Column
from profiles.models import CustomGroup, User, Organization, Membership
from utils.data import PathWrapper
from utils.storage import BundleStorage
from PIL import Image

from tasks.models import Task

import logging
logger = logging.getLogger(__name__)


hex_color_validator = RegexValidator(
    regex=r'^#[0-9A-Fa-f]{6}$',
    message="Color must be a valid hex code (e.g. #2185d0).",
)


class TagCategory(models.Model):
    name = models.CharField(max_length=256, unique=True, default="Other")
    color = models.CharField(
        max_length=7,
        default="#f1f4f7",
        validators=[hex_color_validator]
    )

    class Meta:
        verbose_name_plural = "Tag categories"

    def __str__(self):
        return self.name


class Tag(models.Model):
    name = models.CharField(max_length=256, default="Other")
    category = models.ForeignKey(TagCategory, on_delete=models.CASCADE, related_name='tags')

    class Meta:
        unique_together = ('name', 'category')

    def __str__(self):
        return f"{self.name} ({self.category.name})"


class Competition(models.Model):
    COMPETITION = "competition"
    BENCHMARK = "benchmark"

    COMPETITION_TYPE = (
        (COMPETITION, "competition"),
        (BENCHMARK, "benchmark"),
    )

    title = models.CharField(max_length=256)
    logo = models.ImageField(upload_to=PathWrapper('logos'), null=True, blank=True)
    logo_icon = models.ImageField(upload_to=PathWrapper('logos', manual_override=True), null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="competitions")

    tags = models.ManyToManyField(Tag, blank=True, related_name='competitions')
    created_when = models.DateTimeField(default=now)
    collaborators = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="collaborations", blank=True)
    published = models.BooleanField(default=False)
    secret_key = models.UUIDField(default=uuid.uuid4, unique=True, null=True, blank=True)
    registration_auto_approve = models.BooleanField(default=False)
    terms = models.TextField(null=True, blank=True)
    is_migrating = models.BooleanField(default=False)
    description = models.TextField(null=True, blank=True)
    docker_image = models.CharField(max_length=128, default="codalab/codalab-legacy:py37")
    enable_detailed_results = models.BooleanField(default=False)
    # If true, show detailed results in submission panel
    show_detailed_results_in_submission_panel = models.BooleanField(default=True)
    # If true, show detailed results in leaderboard
    show_detailed_results_in_leaderboard = models.BooleanField(default=True)
    make_programs_available = models.BooleanField(default=False)
    make_input_data_available = models.BooleanField(default=False)

    participant_groups = models.ManyToManyField(CustomGroup, blank=True, related_name='competitions', verbose_name="group of participants",
                                                help_text="Competition owner being able to create groups of users.")

    queue = models.ForeignKey('queues.Queue', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='competitions')

    # we use filed type to distinguish 'competition' and 'benchmark'
    competition_type = models.CharField(max_length=128, choices=COMPETITION_TYPE, default=COMPETITION)

    fact_sheet = models.JSONField(blank=True, null=True, max_length=4096, default=None)

    contact_email = models.EmailField(max_length=256, null=True, blank=True)
    reward = models.CharField(max_length=256, null=True, blank=True)
    report = models.CharField(max_length=256, null=True, blank=True)

    # if true, submissions are auto-run when submitted
    # if false, submissions run will be intiiated by organizer
    auto_run_submissions = models.BooleanField(default=True)

    # If true, participants see the make their submissions public
    can_participants_make_submissions_public = models.BooleanField(default=True)

    # If true, competition is featured and may show up on the home page
    is_featured = models.BooleanField(default=False)

    # Count of submissions for this competition
    submissions_count = models.PositiveIntegerField(default=0)

    # Count of participants in this competition (default = 1 because competition creator is also a participant)
    participants_count = models.PositiveIntegerField(default=1)

    # If true, forum is enabled (default=True)
    forum_enabled = models.BooleanField(default=True)
    enable_human_in_the_loop = models.BooleanField(default=False)

    def __str__(self):
        return f"competition-{self.title}-{self.pk}-{self.competition_type}"

    @property
    def bundle_dataset(self):
        try:
            bundle = CompetitionCreationTaskStatus.objects.get(resulting_competition=self).dataset
        except CompetitionCreationTaskStatus.DoesNotExist:
            bundle = None
        return bundle

    @property
    def all_organizers(self):
        return [self.created_by] + list(self.collaborators.all())

    @property
    def first_phase_start(self):
        first_phase = self.phases.filter(index=0).first()
        if first_phase and first_phase.start:
            return first_phase.start
        return self.created_when

    def user_has_admin_permission(self, user):
        if isinstance(user, int):
            try:
                user = User.objects.get(id=user)
            except User.DoesNotExist:
                return False
        if user.is_staff or user.is_superuser:
            return True
        else:
            return user in self.all_organizers

    def apply_phase_migration(self, current_phase, next_phase, force_migration=False):
        """
        Does the actual migrating of submissions from current_phase to next_phase

        :param force_migration: overrides check for currently running submissions
        :param current_phase: The phase object to transfer submissions from
        :param next_phase: The new phase object we are entering
        """

        if (
            current_phase.competition_id != self.pk
            or next_phase.competition_id != self.pk
            or current_phase.pk == next_phase.pk
        ):
            logger.error(f"Invalid migration request on competition pk={self.pk}: phases pk={current_phase.pk} -> pk={next_phase.pk}")
            return

        if next_phase.end and next_phase.end <= now():
            logger.warning(f"Migration to phase pk={next_phase.pk} refused: the phase has ended ({next_phase.end})")
            return

        if not force_migration:
            logger.info(f"Checking for submissions that may still be running competition pk={self.pk}")
            if current_phase.submissions.filter(
                is_soft_deleted=False,
            ).exclude(
                status__in=(
                    Submission.CANCELLED,
                    Submission.FINISHED,
                    Submission.FAILED,
                    Submission.NONE,
                )
            ).exists():
                logger.info(f"Some submissions still marked as processing for competition pk={self.pk}")
                self.is_migrating_delayed = True
                self.save()
                return
            else:
                logger.info(f"No submissions running for competition pk={self.pk}")

        logger.info(f"Doing phase migration on competition pk={self.pk} "
                    f"from phase: {current_phase.index} to phase: {next_phase.index}")

        self.is_migrating = True
        self.save()

        submissions = Submission.objects.filter(
            phase=current_phase,
            is_migrated=False,
            is_soft_deleted=False,
            parent__isnull=True,
        ).filter(
            Q(leaderboard__isnull=False)
            | Q(
                children__leaderboard__isnull=False,
                children__is_soft_deleted=False,
            )
        ).distinct().prefetch_related('children')

        for submission in submissions:
            if not submission.can_migrate:
                continue

            new_submission = submission.migrate_to(
                next_phase,
                start=next_phase.start <= now(),
                mark_as_migrated=True,
            )

            if new_submission is None:
                logger.warning(
                    "Submission pk=%s could not be migrated.",
                    submission.pk,
                )
                continue

        next_phase.has_been_migrated = True
        next_phase.save()

        self.is_migrating_delayed = False
        self.save()

    def update_phase_statuses(self):
        current_phase = None
        for phase in self.phases.all():
            if phase.end is not None and phase.start < now() < phase.end:
                current_phase = phase
            elif phase.end is None:
                current_phase = phase

        if current_phase:
            current_index = current_phase.index
            previous_index = current_index - 1 if current_index >= 1 else None
            next_index = current_index + 1 if current_index < len(self.phases.all()) - 1 else None
        else:
            current_index = None

            next_phase = self.phases.filter(end__gt=now()).order_by('index').first()
            if next_phase:
                next_index = next_phase.index
                previous_index = next_index - 1 if next_index >= 1 else None
            else:
                next_index = None
                previous_index = None

        if current_index is not None:
            self.phases.filter(index=current_index).update(status=Phase.CURRENT)
        if next_index is not None:
            self.phases.filter(index=next_index).update(status=Phase.NEXT)
        if previous_index is not None:
            self.phases.filter(index=previous_index).update(status=Phase.PREVIOUS)

    def get_absolute_url(self):
        return reverse('competitions:detail', kwargs={'pk': self.pk})

    def make_logo_icon(self):
        if self.logo:
            # Read the content of the logo file
            self.logo.name
            self.logo_icon
            icon_dirname_only = os.path.dirname(self.logo.name)  # Get just the path
            icon_basename_only = os.path.basename(self.logo.name)  # Get just the filename
            file_name = os.path.splitext(icon_basename_only)[0]
            ext = os.path.splitext(icon_basename_only)[1]
            new_path = os.path.join(icon_dirname_only, f"{file_name}_icon{ext}")
            logo_content = self.logo.read()
            original_logo = Image.open(io.BytesIO(logo_content))
            # Resize the image to a smaller size for logo_icon
            width, height = original_logo.size
            new_width = 100  # Specify the desired width for the logo_icon
            new_height = int((new_width / width) * height)
            resized_logo = original_logo.resize((new_width, new_height))
            # Create a BytesIO object to save the resized image
            icon_content = io.BytesIO()
            resized_logo.save(icon_content, format='PNG')
            # Save the resized logo as logo_icon
            self.logo_icon.save(new_path, ContentFile(icon_content.getvalue()), save=False)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.logo:
            pass
        elif not self.logo_icon:
            self.make_logo_icon()
            self.save()
        elif os.path.dirname(self.logo.name) != os.path.dirname(self.logo_icon.name):
            self.make_logo_icon()
            self.save()
        to_create = User.objects.filter(
            Q(id=self.created_by_id) | Q(id__in=self.collaborators.all().values_list('id', flat=True))
        ).exclude(id__in=self.participants.values_list('user_id', flat=True)).distinct()
        new_participants = []
        for user in to_create:
            new_participants.append(CompetitionParticipant(user=user, competition=self, status='approved'))
        if new_participants:
            CompetitionParticipant.objects.bulk_create(new_participants)


class CompetitionCreationTaskStatus(models.Model):
    STARTING = "Starting"
    FINISHED = "Finished"
    FAILED = "Failed"

    STATUS_CHOICES = (
        (STARTING, "None"),
        (FINISHED, "Finished"),
        (FAILED, "Failed"),
    )

    dataset = models.ForeignKey('datasets.Data', on_delete=models.SET_NULL, null=True, related_name="competition_bundles")
    status = models.TextField(choices=STATUS_CHOICES, null=True, blank=True)
    details = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='competition_creation_task_statuses',
    )

    # The resulting competition is only made on success
    resulting_competition = models.ForeignKey(Competition, on_delete=models.CASCADE, null=True, blank=True,
                                              related_name='creation_statuses')

    def __str__(self):
        return f"pk: {self.pk} ({self.status})"


class Phase(models.Model):
    PREVIOUS = "Previous"
    CURRENT = "Current"
    NEXT = "Next"
    FINAL = "Final"

    STATUS_CHOICES = (
        (PREVIOUS, "Previous"),
        (CURRENT, "Current"),
        (NEXT, "Next"),
    )

    status = models.TextField(choices=STATUS_CHOICES, null=True, blank=True)
    is_final_phase = models.BooleanField(default=False)
    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, null=True, blank=True, related_name='phases')
    index = models.PositiveIntegerField()
    start = models.DateTimeField()
    end = models.DateTimeField(null=True, blank=True)
    is_parallel = models.BooleanField(default=False)
    is_locked_phase = models.BooleanField(default=False)
    name = models.CharField(max_length=256)
    description = models.TextField(null=True, blank=True)
    execution_time_limit = models.PositiveIntegerField(default=60 * 10)
    auto_migrate_to_this_phase = models.BooleanField(default=False)
    has_been_migrated = models.BooleanField(default=False)
    hide_output = models.BooleanField(default=False)
    hide_prediction_output = models.BooleanField(default=False)
    hide_score_output = models.BooleanField(default=False)

    has_max_submissions = models.BooleanField(default=True)
    max_submissions_per_day = models.PositiveIntegerField(default=5, null=True, blank=True)
    max_submissions_per_person = models.PositiveIntegerField(default=100, null=True, blank=True)

    PARTICIPANT_SCOPE = 'participant'
    ORGANIZATION_SCOPE = 'organization'
    MAX_SUBMISSIONS_SCOPE_CHOICES = (
        (PARTICIPANT_SCOPE, 'Participant'),
        (ORGANIZATION_SCOPE, 'Organization'),
    )
    max_submissions_scope = models.CharField(max_length=128, choices=MAX_SUBMISSIONS_SCOPE_CHOICES, default=PARTICIPANT_SCOPE)

    tasks = models.ManyToManyField('tasks.Task', blank=True, related_name='phases', through='PhaseTaskInstance')

    leaderboard = models.ForeignKey('leaderboards.Leaderboard', on_delete=models.DO_NOTHING, null=True, blank=True,
                                    related_name="phases")

    public_data = models.ForeignKey('datasets.Data', on_delete=models.SET_NULL, null=True, blank=True, related_name="phase_public_data")
    starting_kit = models.ForeignKey('datasets.Data', on_delete=models.SET_NULL, null=True, blank=True, related_name="phase_starting_kit")

    class Meta:
        ordering = ('index',)

    def __str__(self):
        return f"phase - {self.name} - For comp: {self.competition.title} - ({self.id})"

    @property
    def published(self):
        return self.competition.published

    def get_quota_submission_querysets(self, user):
        """Returns the submissions counted against the user's submission limits.

        Returns:
            [(organization, queryset)], organization is None when counting per participant
        """
        # Resubmissions are started by organizers and do not use the participant's quota
        qs = self.submissions.filter(parent__isnull=True, resubmitted_from__isnull=True).exclude(status='Failed')
        if self.max_submissions_scope == self.ORGANIZATION_SCOPE:
            # A team's usage is every submission made by its current (non-invited) members
            organizations = Organization.objects.filter(
                membership__user=user,
                membership__group__in=Membership.ALL_GROUP,
            ).distinct()
            querysets = [
                (organization, qs.filter(owner__in=Membership.objects.filter(
                    organization=organization,
                    group__in=Membership.ALL_GROUP,
                ).values('user')))
                for organization in organizations
            ]
            if querysets:
                return querysets
        return [(None, qs.filter(owner=user))]

    def can_user_make_submissions(self, user):
        """Takes a user and checks how many submissions they (or their teams) have made vs the max.

        Returns:
            (can_make_submissions, reason_if_not)
        """
        if self.is_locked_phase:
            return False, 'This phase is locked: it only accepts migrated submissions'
        if not self.has_max_submissions:
            return True, None

        for organization, qs in self.get_quota_submission_querysets(user):
            total_submission_count = qs.count()
            daily_submission_count = qs.filter(created_when__date=now().date()).count()

            if self.max_submissions_per_day:
                if daily_submission_count >= self.max_submissions_per_day:
                    if organization:
                        return False, f'Team "{organization.name}" has reached the maximum allowed submissions for today for this phase'
                    return False, 'Reached maximum allowed submissions for today for this phase'
            if self.max_submissions_per_person:
                if total_submission_count >= self.max_submissions_per_person:
                    if organization:
                        return False, f'Team "{organization.name}" has reached the maximum allowed submissions for this phase'
                    return False, 'Reached maximum allowed submissions for this phase'
        return True, None

    @property
    def is_active(self):
        """ Returns true when this phase of the competition is on-going. """
        if not self.end:
            return self.start < now()
        else:
            return self.start < now() < self.end

    def check_future_phase_submissions(self):
        """
        Checks for if we need to migrate current phase submissions to next phase.
        """
        next_phase = self
        current_phase = self.competition.phases.filter(index=self.index - 1).first()

        if current_phase is None:
            logger.error("This competition is missing the previous phase to migrate from.")
            return

        if not next_phase.has_been_migrated:
            logger.info(
                f"Checking for needed migrations on competition pk={self.competition.pk}, "
                f"current phase: {current_phase.index}, next phase: {next_phase.index}")
            self.competition.apply_phase_migration(current_phase, next_phase)


class PhaseTaskInstance(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE)
    phase = models.ForeignKey(Phase, on_delete=models.CASCADE, related_name="task_instances")
    order_index = models.PositiveIntegerField(default=999)

    class Meta:
        ordering = ["order_index", "task"]

    def __str__(self):
        return f'Task:{self.task.name}, Phase:{self.phase.name}, Order:{int(self.order_index)}'


class SubmissionDetails(models.Model):
    DETAILED_OUTPUT_NAMES_PREDICTION = [
        "prediction_stdout",
        "prediction_stderr",
        "prediction_ingestion_stdout",
        "prediction_ingestion_stderr",
    ]
    DETAILED_OUTPUT_NAMES_SCORING = [
        "scoring_stdout",
        "scoring_stderr",
        "scoring_ingestion_stdout",
        "scoring_ingestion_stderr",
    ]
    name = models.CharField(max_length=50)
    data_file = models.FileField(upload_to=PathWrapper('submission_details'), storage=BundleStorage)
    file_size = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)  # in Bytes
    submission = models.ForeignKey('Submission', on_delete=models.CASCADE, related_name='details')
    is_scoring = models.BooleanField(default=False)

    def save(self, *args, **kwargs):
        if self.data_file and (not self.file_size or self.file_size == -1):
            try:
                # self.data_file.size returns bytes
                self.file_size = self.data_file.size
            except TypeError:
                # -1 indicates an error
                self.file_size = -1
            except botocore.exceptions.ClientError:
                # file might not exist in the storage
                logger.warning(f"The data_file of SubmissionDetails id={self.id} does not exist in the storage. data_file and file_size has been cleared")
                self.file_size = Decimal(0)
                self.data_file = None
        return super().save(*args, **kwargs)


class Submission(models.Model):
    NONE = "None"
    SUBMITTING = "Submitting"
    SUBMITTED = "Submitted"
    PREPARING = "Preparing"
    RUNNING = "Running"
    SCORING = "Scoring"
    AWAITING_VALIDATION = "Awaiting validation"
    CANCELLED = "Cancelled"
    FINISHED = "Finished"
    FAILED = "Failed"

    STATUS_CHOICES = (
        (NONE, "None"),
        (SUBMITTING, "Submitting"),
        (SUBMITTED, "Submitted"),
        (PREPARING, "Preparing"),
        (RUNNING, "Running"),
        (SCORING, "Scoring"),
        (AWAITING_VALIDATION, "Awaiting validation"),
        (CANCELLED, "Cancelled"),
        (FINISHED, "Finished"),
        (FAILED, "Failed"),
    )

    RERUNNABLE_STATUSES = (FINISHED, FAILED, CANCELLED)

    description = models.CharField(max_length=240, default="", blank=True, null=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='submission', on_delete=models.DO_NOTHING)
    organization = models.ForeignKey(Organization, related_name='submissions', on_delete=models.DO_NOTHING, null=True)
    status = models.CharField(max_length=128, choices=STATUS_CHOICES, default=SUBMITTING, null=False, blank=False)
    status_details = models.TextField(null=True, blank=True)
    phase = models.ForeignKey(Phase, related_name='submissions', on_delete=models.CASCADE)
    appear_on_leaderboards = models.BooleanField(default=False)
    data = models.ForeignKey("datasets.Data", on_delete=models.SET_NULL, related_name='submission', null=True, blank=True)
    md5 = models.CharField(max_length=32, null=True, blank=True)

    prediction_result = models.FileField(upload_to=PathWrapper('prediction_result'), null=True, blank=True,
                                         storage=BundleStorage)
    scoring_result = models.FileField(upload_to=PathWrapper('scoring_result'), null=True, blank=True,
                                      storage=BundleStorage)
    detailed_result = models.FileField(upload_to=PathWrapper('detailed_result'), null=True, blank=True,
                                       storage=BundleStorage)

    prediction_result_file_size = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)  # in Bytes
    scoring_result_file_size = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)  # in Bytes
    detailed_result_file_size = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)  # in Bytes

    secret = models.UUIDField(default=uuid.uuid4)
    celery_task_id = models.UUIDField(null=True, blank=True)
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="submissions")
    leaderboard = models.ForeignKey("leaderboards.Leaderboard", on_delete=models.SET_NULL, related_name="submissions",
                                    null=True, blank=True)

    # Experimental
    name = models.CharField(max_length=120, default="", null=True, blank=True)
    participant = models.ForeignKey('CompetitionParticipant', related_name='submissions', on_delete=models.CASCADE,
                                    null=True, blank=True)
    created_when = models.DateTimeField(default=now)
    started_when = models.DateTimeField(null=True)
    is_public = models.BooleanField(default=False)
    is_specific_task_re_run = models.BooleanField(default=False)
    # Ingestion hostname
    ingestion_worker_hostname = models.CharField(max_length=255, blank=True, null=True)
    # Scoring hostname
    scoring_worker_hostname = models.CharField(max_length=255, blank=True, null=True)
    queue = models.ForeignKey('queues.Queue', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='submissions')
    selected_groups = models.ManyToManyField('profiles.CustomGroup', blank=True, related_name='submissions_selected_in')
    is_migrated = models.BooleanField(default=False)
    created_by_migration = models.ForeignKey(Phase, related_name='migrated_submissions', on_delete=models.CASCADE,
                                             null=True,
                                             blank=True)

    scores = models.ManyToManyField('leaderboards.SubmissionScore', related_name='submissions')

    has_children = models.BooleanField(default=False)
    parent = models.ForeignKey('Submission', on_delete=models.CASCADE, blank=True, null=True, related_name='children')
    # Set when an organizer resubmits a submission on the current phase tasks
    resubmitted_from = models.ForeignKey('Submission', on_delete=models.SET_NULL, blank=True, null=True, related_name='resubmissions')

    fact_sheet_answers = models.JSONField(null=True, blank=True, max_length=4096)

    # True when submission owner deletes a submission
    is_soft_deleted = models.BooleanField(default=False)
    # DataTime of when a submission is soft_deleted
    soft_deleted_when = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.phase.competition.title} submission PK={self.pk} by {self.owner.username}"

    class Meta:
        indexes = [
            models.Index(
                fields=['phase', 'is_soft_deleted', '-id'],
                name='sub_phase_del_id_idx',
            ),
            models.Index(
                fields=['phase', 'owner', 'created_when'],
                name='sub_phase_owner_created_idx',
            ),
            models.Index(
                fields=['phase'],
                condition=models.Q(
                    leaderboard__isnull=False,
                    is_soft_deleted=False,
                ),
                name='sub_phase_on_lb_idx',
            ),
            models.Index(
                fields=['-created_when', '-id'],
                condition=models.Q(is_soft_deleted=False),
                name='sub_active_created_idx',
            ),
            models.Index(
                fields=['status'],
                condition=models.Q(
                    is_soft_deleted=False,
                    status__in=[
                        'Submitting',
                        'Submitted',
                        'Preparing',
                        'Running',
                        'Scoring',
                    ],
                ),
                name='sub_pending_status_idx',
            ),
        ]

    def soft_delete(self):
        """
        Soft deletes the submission and its children: their records stay and are marked as soft deleted,
        everything else is deleted (logs, scores, zip and files). See SubmissionDeleter.
        """
        # Imported here because submission_deletion imports this module
        from competitions.submission_deletion import SubmissionDeleter
        SubmissionDeleter(submissions=[self]).soft_delete()

    def delete(self, **kwargs):
        """
        Deletes the submission with its children, logs, scores, zip and their files,
        and lowers the competition's submission count (see SubmissionDeleter)
        """
        # Imported here because submission_deletion imports this module
        from competitions.submission_deletion import SubmissionDeleter
        SubmissionDeleter(submissions=[self]).delete()

    def save(self, ignore_submission_limit=False, **kwargs):
        is_new = self.pk is None
        if is_new and not ignore_submission_limit:
            can_make_submission, reason_why_not = self.phase.can_user_make_submissions(self.owner)
            if not can_make_submission:
                raise PermissionError(reason_why_not)

        if self.status == Submission.RUNNING and not self.started_when:
            self.started_when = now()

        files_and_sizes_dict = {
            'prediction_result': 'prediction_result_file_size',
            'scoring_result': 'scoring_result_file_size',
            'detailed_result': 'detailed_result_file_size',
        }
        for file_path_attr, file_size_attr in files_and_sizes_dict.items():
            if getattr(self, file_path_attr) and (not getattr(self, file_size_attr) or getattr(self, file_size_attr) == -1):
                try:
                    # self.data_file.size returns bytes
                    setattr(self, file_size_attr, getattr(self, file_path_attr).size)
                except TypeError:
                    # -1 indicates an error
                    setattr(self, file_size_attr, Decimal(-1))
                except botocore.exceptions.ClientError:
                    # file might not exist in the storage
                    logger.warning(f"The {file_path_attr} of Submission id={self.id} does not exist in the storage. {file_path_attr} and {file_size_attr} has been cleared")
                    setattr(self, file_size_attr, Decimal(0))
                    setattr(self, file_path_attr, None)

        super().save(**kwargs)

        # Only increment when a submission is parent (do not count child submissions)
        if is_new and self.parent is None:
            # Increment the submissions_count for the competition
            self.phase.competition.submissions_count += 1
            self.phase.competition.save()

    def start(self, tasks=None, group_ids=None, create_only=False):
        from .tasks import run_submission
        run_submission(self.pk, tasks=tasks, group_ids=group_ids, create_only=create_only)

    def run(self):
        # get tasks from the phase
        tasks = self.phase.tasks.all()
        group_ids = list(self.selected_groups.values_list('id', flat=True))
        # start submission providing the tasks and groups ids
        self.start(tasks=tasks, group_ids=group_ids)
        return self

    def resubmit(self):
        """New submission with the same upload, run on the current phase tasks as if the participant submitted it again"""
        # A child only ran on one task, resubmit the whole parent submission instead
        if self.parent:
            return self.parent.resubmit()
        sub = Submission(
            owner=self.owner,
            participant=self.participant,
            phase=self.phase,
            data=self.data,
            md5=self.md5,
            name=self.name,
            description=self.description,
            fact_sheet_answers=self.fact_sheet_answers,
            queue=self.phase.competition.queue,
            organization=self.organization,
            resubmitted_from=self,
        )
        sub.save(ignore_submission_limit=True)
        sub.selected_groups.set(self.selected_groups.all())
        return sub.run()

    @property
    def can_migrate(self):
        """
        A standalone submission can migrate when it is Finished.

        A parent submission can migrate when all its non-deleted
        children are terminal and at least one is Finished.
        """
        if self.is_soft_deleted or self.parent_id:
            return False

        if not self.has_children:
            return self.status == Submission.FINISHED

        statuses = {
            child.status
            for child in self.children.all()
            if not child.is_soft_deleted
        }

        return (
            Submission.FINISHED in statuses
            and all(
                status in (
                    Submission.FINISHED,
                    Submission.FAILED,
                    Submission.CANCELLED,
                )
                for status in statuses
            )
        )

    def migrate_to(self, destination_phase, start=True, mark_as_migrated=False):
        with transaction.atomic():
            source = Submission.objects.select_for_update().filter(
                pk=self.pk,
                parent__isnull=True,
                is_soft_deleted=False,
            ).first()

            if source is None:
                return None

            if mark_as_migrated and source.is_migrated:
                return None

            if (
                destination_phase.competition_id != source.phase.competition_id
                or destination_phase.pk == source.phase_id
                or (
                    destination_phase.end
                    and destination_phase.end <= now()
                )
            ):
                return None

            if not source.can_migrate:
                return None

            pairs = []

            if source.has_children:
                finished = source.children.filter(
                    status=Submission.FINISHED,
                    is_soft_deleted=False,
                ).order_by('pk')

                dest_tasks = list(
                    destination_phase.tasks.order_by('pk')
                )

                dest_pks = [task.pk for task in dest_tasks]

                source_pks = list(
                    source.phase.tasks.order_by('pk').values_list(
                        'pk',
                        flat=True,
                    )
                )

                for child in finished:
                    if child.task_id in dest_pks:
                        task = dest_tasks[
                            dest_pks.index(child.task_id)
                        ]

                    elif (
                        child.task_id in source_pks
                        and source_pks.index(child.task_id) < len(dest_tasks)
                    ):
                        task = dest_tasks[
                            source_pks.index(child.task_id)
                        ]

                    else:
                        continue

                    pairs.append((child, task))

                if not pairs:
                    return None

            new_submission = Submission(
                created_by_migration=source.phase,
                participant=source.participant,
                phase=destination_phase,
                owner=source.owner,
                data=source.data,
                organization=source.organization,
                fact_sheet_answers=source.fact_sheet_answers,
                has_children=bool(pairs),
            )

            new_submission.save(ignore_submission_limit=True)

            for child, task in pairs:
                Submission(
                    owner=source.owner,
                    phase=destination_phase,
                    data=source.data,
                    participant=source.participant,
                    parent=new_submission,
                    task=task,
                    fact_sheet_answers=source.fact_sheet_answers,
                    queue=child.queue,
                    organization=source.organization,
                ).save(ignore_submission_limit=True)

            if mark_as_migrated:
                source.is_migrated = True
                source.save(update_fields=['is_migrated'])
                self.is_migrated = True

            if start and destination_phase.start <= now():
                transaction.on_commit(new_submission.start)

        return new_submission

    def _reset_for_rerun(self, status=SUBMITTING, shared_with_children=False):
        """
        Clears the results of a previous run so that this same row can be run again.
        """
        self.prediction_result.delete(save=False)
        self.scoring_result.delete(save=False)
        self.detailed_result.delete(save=False)
        self.prediction_result_file_size = None
        self.scoring_result_file_size = None
        self.detailed_result_file_size = None

        for detail in self.details.all():
            detail.data_file.delete(save=False)
            detail.delete()

        if shared_with_children:
            # Keep every score that a child still owns
            child_score_ids = SubmissionScore.objects.filter(submissions__parent=self).values('pk')
            self.scores.exclude(pk__in=child_score_ids).delete()
        else:
            own_scores = list(self.scores.all())
            if own_scores:
                if self.parent_id:
                    # Child: scores are shared with the parent, detach them before deleting
                    self.parent.scores.remove(*own_scores)
                for score in own_scores:
                    score.delete()

        self.leaderboard = None
        self.status = status
        self.status_details = None
        self.started_when = None
        self.celery_task_id = None
        self.ingestion_worker_hostname = None
        self.scoring_worker_hostname = None
        self.secret = uuid.uuid4()
        self.save()

    def re_run(self, task=None):
        """Re-run this submission in place, keeping its ID and tasks."""
        from competitions.tasks import send_submission_message

        with transaction.atomic():
            root = Submission.objects.select_for_update().filter(
                pk=self.parent_id or self.pk,
                is_soft_deleted=False,
            ).first()

            if root is None:
                return None

            if self.parent_id:
                submission = Submission.objects.select_for_update().filter(
                    pk=self.pk,
                    parent=root,
                    is_soft_deleted=False,
                ).first()

                if submission is None:
                    return None

                targets = [submission]

            else:
                submission = root

                if submission.has_children:
                    targets = list(
                        submission.children.select_for_update().filter(
                            is_soft_deleted=False,
                        ).order_by('pk')
                    )

                    if not targets:
                        return None

                else:
                    targets = [submission]

            if submission.status not in (
                Submission.FINISHED,
                Submission.FAILED,
                Submission.CANCELLED,
            ):
                return None

            if any(
                target.status not in (
                    Submission.FINISHED,
                    Submission.FAILED,
                    Submission.CANCELLED,
                )
                for target in targets
            ):
                return None

            if any(target.task_id is None for target in targets):
                logger.error(
                    "Cannot rerun submission %s because a task is missing.",
                    submission.pk,
                )
                return None

            # The family leaves the leaderboard.
            Submission.objects.filter(
                parent=root,
                is_soft_deleted=False,
            ).update(leaderboard=None)

            for target in targets:
                target._reset_for_rerun()

                transaction.on_commit(
                    lambda target=target: send_submission_message(
                        target,
                        {
                            "kind": "status_update",
                            "status": target.status,
                        },
                    ),
                    robust=True,
                )

            if submission.parent_id:
                root._reset_for_rerun(
                    status=Submission.SUBMITTED,
                    shared_with_children=True,
                )

                root.check_child_submission_statuses()

            elif submission.has_children:
                root._reset_for_rerun(
                    status=Submission.SUBMITTED,
                )

                root.check_child_submission_statuses()

            if submission.parent_id or submission.has_children:
                transaction.on_commit(
                    lambda: send_submission_message(
                        root,
                        {
                            "kind": "status_update",
                            "status": root.status,
                        },
                    ),
                    robust=True,
                )

            if submission.has_children:
                transaction.on_commit(submission.start)

            else:
                transaction.on_commit(
                    lambda: submission.start(
                        tasks=[submission.task]
                    )
                )

        self.refresh_from_db()
        return self

    def cancel(self, status=CANCELLED):
        from competitions.tasks import send_submission_message

        with transaction.atomic():
            root = Submission.objects.select_for_update().filter(
                pk=self.parent_id or self.pk,
                is_soft_deleted=False,
            ).first()

            if root is None:
                return False

            if self.parent_id:
                submission = Submission.objects.select_for_update().filter(
                    pk=self.pk,
                    parent=root,
                    is_soft_deleted=False,
                ).first()

                if submission is None:
                    return False

            else:
                submission = root

            previous_root_status = root.status

            if submission.has_children:
                targets = list(
                    submission.children.select_for_update().filter(
                        is_soft_deleted=False,
                    ).order_by('pk')
                )

            else:
                targets = [submission]

            cancelled = False

            for target in targets:
                if target.status in (
                    Submission.CANCELLED,
                    Submission.FAILED,
                    Submission.FINISHED,
                ):
                    continue

                if target.celery_task_id:
                    celery_app = app

                    if target.queue:
                        celery_app = app_for_vhost(
                            str(target.queue.vhost)
                        )

                    transaction.on_commit(
                        lambda celery_app=celery_app, task_id=str(target.celery_task_id):
                            celery_app.control.revoke(
                                task_id,
                                terminate=True),
                        robust=True,
                    )

                target.status = status
                target.save(update_fields=['status'])

                cancelled = True

                transaction.on_commit(
                    lambda target=target: send_submission_message(
                        target,
                        {
                            "kind": "status_update",
                            "status": target.status,
                        },
                    ),
                    robust=True,
                )

            if root.has_children:
                root.check_child_submission_statuses()

                if root.status != previous_root_status:
                    transaction.on_commit(
                        lambda: send_submission_message(
                            root,
                            {
                                "kind": "status_update",
                                "status": root.status,
                            },
                        ),
                        robust=True,
                    )

        self.refresh_from_db()

        return cancelled

    def check_child_submission_statuses(self):
        """
        Synchronize the parent status with its non-deleted children.

        The parent is Finished when all children are terminal and
        at least one child is Finished.
        """
        with transaction.atomic():
            parent = Submission.objects.select_for_update().filter(
                pk=self.pk,
                has_children=True,
                is_soft_deleted=False,
            ).first()

            if parent is None:
                return

            statuses = set(
                parent.children.filter(
                    is_soft_deleted=False
                ).values_list('status', flat=True)
            )

            if not statuses:
                new_status = Submission.CANCELLED

            elif statuses == {Submission.SUBMITTING}:
                new_status = Submission.SUBMITTING

            elif statuses.issubset({
                Submission.SUBMITTING,
                Submission.SUBMITTED,
            }):
                new_status = Submission.SUBMITTED

            elif any(
                status not in (
                    Submission.FINISHED,
                    Submission.FAILED,
                    Submission.CANCELLED,
                )
                for status in statuses
            ):
                new_status = Submission.RUNNING

            elif Submission.FINISHED in statuses:
                new_status = Submission.FINISHED

            elif Submission.FAILED in statuses:
                new_status = Submission.FAILED

            else:
                new_status = Submission.CANCELLED

            if parent.status != new_status:
                parent.status = new_status

                update_fields = ['status']

                if new_status == Submission.RUNNING and not parent.started_when:
                    parent.started_when = now()
                    update_fields.append('started_when')

                parent.save(update_fields=update_fields)

            self.status = parent.status
            self.started_when = parent.started_when

    def calculate_scores(self):
        # leaderboards = self.phase.competition.leaderboards.all()
        # for leaderboard in leaderboards:
        columns = self.phase.leaderboard.columns.exclude(computation__isnull=True).exclude(computation=Column.AVERAGE_RANK)
        for column in columns:
            scores = self.scores.filter(column__index__in=column.computation_indexes.split(',')).values_list('score',
                                                                                                             flat=True)
            if scores.exists():
                score = column.compute(scores)
                try:
                    sub_score = self.scores.get(column=column)
                    sub_score.score = score
                    sub_score.save()
                except SubmissionScore.DoesNotExist:
                    sub_score = SubmissionScore.objects.create(
                        column=column,
                        score=score
                    )
                    self.scores.add(sub_score)

    @property
    def on_leaderboard(self):
        if self.is_soft_deleted:
            return False

        if self.leaderboard_id:
            return True

        if self.has_children:
            return any(
                child.leaderboard_id is not None
                for child in self.children.all()
                if not child.is_soft_deleted
            )

        return False


class CompetitionParticipant(models.Model):
    UNKNOWN = 'unknown'
    DENIED = 'denied'
    APPROVED = 'approved'
    PENDING = 'pending'

    STATUS_CHOICES = (
        (UNKNOWN, 'unknown'),
        (DENIED, 'denied'),
        (APPROVED, 'approved'),
        (PENDING, 'pending'),
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=False, blank=False, related_name='competitions_im_in',
                             on_delete=models.DO_NOTHING)
    competition = models.ForeignKey(Competition, related_name='participants', on_delete=models.CASCADE)
    status = models.CharField(max_length=128, choices=STATUS_CHOICES, null=False, blank=False, default=UNKNOWN)
    reason = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        unique_together = ('user', 'competition')
        indexes = [
            models.Index(fields=['competition', 'status'], name='participant_comp_status_idx'),
        ]

    def __str__(self):
        return f"({self.id}) - User: {self.user.username} in Competition: {self.competition.title}"

    def save(self, *args, **kwargs):
        # Determine if this is a new participant (no existing record in DB)
        is_new = self.pk is None
        super().save(*args, **kwargs)

        if is_new:
            # Increment the participants_count for the competition
            self.competition.participants_count += 1
            self.competition.save()

    def delete(self, *args, **kwargs):
        # Decrement the participants_count for the competition
        competition = self.competition
        super().delete(*args, **kwargs)
        competition.participants_count -= 1
        competition.save()


class Page(models.Model):
    competition = models.ForeignKey(Competition, related_name='pages', on_delete=models.CASCADE)
    title = models.TextField(max_length=255)
    content = models.TextField(null=True, blank=True)
    index = models.PositiveIntegerField()

    class Meta:
        ordering = ('index',)


class CompetitionDump(models.Model):
    STARTING = "Starting"
    FINISHED = "Finished"
    FAILED = "Failed"

    STATUS_CHOICES = (
        (STARTING, "None"),
        (FINISHED, "Finished"),
        (FAILED, "Failed"),
    )

    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, related_name='dumps')
    dataset = models.ForeignKey('datasets.Data', on_delete=models.CASCADE, related_name="competition_dump_file")
    status = models.TextField(choices=STATUS_CHOICES, null=True, blank=True)
    details = models.TextField(null=True, blank=True)

    # The resulting competition is only made on success
    # resulting_competition = models.ForeignKey(Competition, on_delete=models.CASCADE, null=True, blank=True)

    def __str__(self):
        return f"Comp dump created by {self.dataset.created_by} - {self.status}"


# Competition White List Email Model class
# related to Competition Model
# Each Competition can have multiple white list emails
# These are used to auto approve if competition white list has this email
class CompetitionWhiteListEmail(models.Model):
    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, related_name='whitelist_emails')
    email = models.EmailField()

    def __str__(self):
        return f"{self.email} - Competition: {self.competition.title}"
