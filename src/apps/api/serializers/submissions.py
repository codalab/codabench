from os.path import basename

from django.db import transaction
from django.core.cache import cache
from django.core.exceptions import ValidationError
from profiles.models import CustomGroup
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from api.mixins import DefaultUserCreateMixin
from api.serializers import leaderboards
from api.serializers.tasks import TaskSerializer
from api.serializers.submission_leaderboard import SubmissionScoreSerializer
from competitions.models import Submission, SubmissionDetails, CompetitionParticipant, Phase
from competitions.views import _group_display_name
from datasets.models import Data
from utils.data import make_url_sassy

from tasks.models import Task
from queues.models import Queue


class SubmissionSerializer(serializers.ModelSerializer):
    scores = serializers.SerializerMethodField(read_only=True)
    filename = serializers.SerializerMethodField(read_only=True)
    owner = serializers.CharField(source='owner.username')
    phase_name = serializers.CharField(source='phase.name')
    on_leaderboard = serializers.BooleanField(read_only=True)
    can_migrate = serializers.BooleanField(read_only=True)
    task = TaskSerializer()
    created_when = serializers.DateTimeField()
    auto_run = serializers.SerializerMethodField(read_only=True)
    can_make_submissions_public = serializers.SerializerMethodField(read_only=True)
    participant_group_name = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Submission
        fields = (
            'phase_name',
            'name',
            'filename',
            'description',
            'created_when',
            'started_when',
            'is_public',
            'is_specific_task_re_run',
            'status',
            'status_details',
            'owner',
            'has_children',
            'parent',
            'children',
            'pk',
            'id',
            'phase',
            'scores',
            'fact_sheet_answers',
            'leaderboard',
            'on_leaderboard',
            'can_migrate',
            'task',
            'auto_run',
            'can_make_submissions_public',
            'is_soft_deleted',
            'participant_group_name',
        )
        read_only_fields = (
            'pk',
            'phase',
            'scores',
            'started_when',
            'is_specific_task_re_run',
            'leaderboard',
            'on_leaderboard',
            'can_migrate',
        )

    def get_filename(self, instance):
        if instance.data and instance.data.data_file:
            return basename(instance.data.data_file.name)
        # NOTE: if submission data is None, it means it is soft deleted
        return "Deleted File"

    def get_scores(self, instance):
        # Hidden columns are private to the competition admins
        scores = instance.scores.all()
        if not self.shows_hidden_scores(instance.phase.competition):
            scores = [score for score in scores if not score.column.hidden]
        return SubmissionScoreSerializer(scores, many=True, context=self.context).data

    def shows_hidden_scores(self, competition):
        # Cached per competition: a list view serializes many submissions of the same one
        cache = self.__dict__.setdefault('_shows_hidden_scores', {})
        if competition.id not in cache:
            request = self.context.get('request')
            cache[competition.id] = request is not None and competition.user_has_admin_permission(request.user)
        return cache[competition.id]

    def get_auto_run(self, instance):
        # returns this submission's competition auto_run_submissions Flag
        return instance.phase.competition.auto_run_submissions

    def get_can_make_submissions_public(self, instance):
        # returns this submission's competition can_participants_make_submissions_public Flag
        return instance.phase.competition.can_participants_make_submissions_public

    def get_participant_group_name(self, instance):
        if not instance.queue_id or not instance.phase_id:
            return None

        competition = instance.phase.competition

        for group in competition.participant_groups.all():
            if group.queue_id != instance.queue_id:
                continue

            if any(user.pk == instance.owner_id for user in group.user_set.all()):
                return _group_display_name(group.name, competition.pk)

        return None


class SubmissionCreationSerializer(DefaultUserCreateMixin, serializers.ModelSerializer):
    """Used for creation _and_ status updates..."""
    data = serializers.SlugRelatedField(queryset=Data.objects.all(), required=False, allow_null=True, slug_field='key')
    filename = serializers.SerializerMethodField(read_only=True)
    tasks = serializers.PrimaryKeyRelatedField(queryset=Task.objects.all(), required=False, write_only=True, many=True)
    selected_groups = serializers.PrimaryKeyRelatedField(queryset=CustomGroup.objects.all(), required=False, write_only=True, many=True)
    phase = serializers.PrimaryKeyRelatedField(queryset=Phase.objects.all(), required=True)
    queue = serializers.PrimaryKeyRelatedField(queryset=Queue.objects.all(), required=False, allow_null=True)
    selected_groups = serializers.PrimaryKeyRelatedField(queryset=CustomGroup.objects.all(), required=False, write_only=True, many=True)
    created_when = serializers.DateTimeField(format="%Y-%m-%d %H:%M", required=False)
    scores = SubmissionScoreSerializer(many=True, required=False)

    class Meta:
        model = Submission
        user_field = 'owner'
        fields = (
            'id',
            'data',
            'phase',
            'status',
            'status_details',
            'filename',
            'description',
            'secret',
            'md5',
            'tasks',
            'selected_groups',
            'fact_sheet_answers',
            'organization',
            'queue',
            'created_when',
            'scores'
        )
        extra_kwargs = {
            'secret': {"write_only": True},
            'description': {"read_only": True},
            # 'status': {"read_only": True},
        }

    def get_filename(self, instance):
        if instance.data and instance.data.data_file:
            return basename(instance.data.data_file.name)
        return None

    def create(self, validated_data):
        tasks = validated_data.pop('tasks', None)
        selected_groups = validated_data.pop('selected_groups', None)
        sub = super().create(validated_data)

        # Save the group(s) selected by the user, useful for when Auto-Run Submission is unchecked
        if sub.phase.competition.auto_run_submissions:
            group_ids = [g.id for g in selected_groups] if selected_groups is not None else None
            sub.start(tasks=tasks, group_ids=group_ids)
        else:
            # Use the groups received in the request, not the DB (not visible yet here)
            group_ids = [g.id for g in selected_groups] if selected_groups is not None else None
            sub.start(tasks=None, group_ids=group_ids, create_only=True)

        return sub

    def validate(self, attrs):
        data = super().validate(attrs)

        if attrs.get('fact_sheet_answers'):
            fact_sheet_answers = data['fact_sheet_answers']
            fact_sheet = data['phase'].competition.fact_sheet
            if set(fact_sheet_answers.keys()) != set(fact_sheet.keys()):
                raise ValidationError("Fact Sheet keys do not match Answer keys")
            for key, value in fact_sheet_answers.items():
                if not fact_sheet[key] and not isinstance(value, str):
                    raise ValidationError(f'{value} should be string not {type(value)}')
                elif value not in fact_sheet[key]['selection'] and fact_sheet[key]['selection']:
                    raise ValidationError(f'{key}: {value} is not a valid selection from {fact_sheet[key]}')
                elif not value and fact_sheet[key]['is_required'] == 'true' and not isinstance(value, bool):
                    raise ValidationError(f'{fact_sheet[key]["title"]}({key}) requires an answer')

        if attrs.get('tasks'):
            if not all(_ in attrs['phase'].tasks.all() for _ in attrs['tasks']):
                raise ValidationError("All tasks must be part of the current phase.")

        if attrs.get('selected_groups'):
            competition = data['phase'].competition
            user = self.context['request'].user
            valid_group_ids = set(
                competition.participant_groups.filter(user=user).values_list('id', flat=True)
            )
            submitted_ids = set(g.id for g in attrs['selected_groups'])
            if not submitted_ids.issubset(valid_group_ids):
                raise ValidationError("You can only submit to groups you are a member of.")

        if not self.instance:
            is_in_competition = data["phase"].competition.participants.filter(
                user=self.context["request"].user,
                status=CompetitionParticipant.APPROVED
            ).exists()
            if not is_in_competition:
                raise PermissionDenied("You do not have access to this competition to make a submission")

            if not data["phase"].is_active:
                raise ValidationError("This phase is not currently accepting submissions.")

            can_make_submission, reason_why_not = data["phase"].can_user_make_submissions(self.context["request"].user)
            if not can_make_submission:
                raise ValidationError(reason_why_not)

        return data

    def update(self, submission, validated_data):
        from competitions.tasks import run_submission, send_submission_message

        with transaction.atomic():
            parent = None

            # Always lock the parent before the child.
            if submission.parent_id:
                parent = Submission.objects.select_for_update().get(
                    pk=submission.parent_id
                )

            submission = Submission.objects.select_for_update().get(
                pk=submission.pk
            )

            # Validate the current secret after acquiring the lock.
            if submission.secret != validated_data.get('secret'):
                raise PermissionDenied("Submission secret invalid")

            if "task" in validated_data:
                raise PermissionDenied(
                    "Task of a submission cannot be updated"
                )

            if submission.is_soft_deleted or (
                parent is not None and parent.is_soft_deleted
            ):
                raise PermissionDenied("Submission has been deleted")

            previous_status = submission.status
            requested_status = validated_data.get("status")

            # Ignore late status updates on terminal submissions.
            if previous_status in (
                Submission.FINISHED,
                Submission.FAILED,
                Submission.CANCELLED,
            ):
                if (
                    requested_status is not None
                    and requested_status != previous_status
                ):
                    return submission

            # Persist the update before triggering any side effects.
            response = super().update(submission, validated_data)

            status_changed = response.status != previous_status

            if status_changed:
                transaction.on_commit(
                    lambda: send_submission_message(
                        response,
                        {
                            "kind": "status_update",
                            "status": response.status,
                        },
                    ),
                    robust=True,
                )

            if parent is not None:
                previous_parent_status = parent.status

                parent.check_child_submission_statuses()

                if parent.status != previous_parent_status:
                    transaction.on_commit(
                        lambda: send_submission_message(
                            parent,
                            {
                                "kind": "status_update",
                                "status": parent.status,
                            },
                        ),
                        robust=True,
                    )

            # Start scoring only when entering the Scoring status.
            if status_changed and response.status == Submission.SCORING:
                transaction.on_commit(
                    lambda: run_submission(
                        response.pk,
                        tasks=[response.task],
                        is_scoring=True,
                    )
                )

            elif status_changed and response.status == Submission.FINISHED:
                transaction.on_commit(
                    lambda: cache.delete(
                        f"submission-{response.pk}-log"
                    ),
                    robust=True,
                )

        return response


class SubmissionDetailSerializer(serializers.ModelSerializer):
    data_file = serializers.SerializerMethodField()

    class Meta:
        model = SubmissionDetails
        fields = (
            'name',
            'data_file',
        )

    def get_data_file(self, instance):
        return make_url_sassy(instance.data_file.name)


class SubmissionFilesSerializer(serializers.ModelSerializer):
    logs = serializers.SerializerMethodField()
    data_file = serializers.SerializerMethodField()
    prediction_result = serializers.SerializerMethodField()
    scoring_result = serializers.SerializerMethodField()
    detailed_result = serializers.SerializerMethodField()
    leaderboards = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = (
            'logs',
            'data_file',
            'prediction_result',
            'detailed_result',
            'scoring_result',
            'leaderboards',
            'fact_sheet_answers',
        )

    def get_logs(self, instance):
        if instance.phase.hide_output and not instance.phase.competition.user_has_admin_permission(self.context['request'].user):
            return []
        return SubmissionDetailSerializer(instance.details.all(), many=True).data

    def get_data_file(self, instance):
        return make_url_sassy(instance.data.data_file.name)

    def get_prediction_result(self, instance):
        if instance.prediction_result.name:
            if (instance.phase.hide_output or instance.phase.hide_prediction_output) and not instance.phase.competition.user_has_admin_permission(self.context['request'].user):
                return None
            return make_url_sassy(instance.prediction_result.name)

    def get_detailed_result(self, instance):
        if instance.detailed_result.name:
            if not instance.phase.competition.enable_detailed_results:
                return None
            return make_url_sassy(instance.detailed_result.name)

    def get_scoring_result(self, instance):
        if instance.scoring_result.name:
            if (instance.phase.hide_output or instance.phase.hide_score_output) and not instance.phase.competition.user_has_admin_permission(self.context['request'].user):
                return None
            return make_url_sassy(instance.scoring_result.name)

    def get_leaderboards(self, instance):
        if instance.phase.hide_output and not instance.phase.competition.user_has_admin_permission(self.context['request'].user):
            return None
        boards = list(set([score.column.leaderboard for score in instance.scores.all().select_related('column__leaderboard')]))
        return [leaderboards.LeaderboardSerializer(lb).data for lb in boards]
