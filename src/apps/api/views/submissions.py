import json
import uuid
from django.db import transaction
from django.utils.timezone import now
from django.db.models import Q, Prefetch
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.viewsets import ModelViewSet
from rest_framework_csv import renderers
from django.core.files.base import ContentFile

from profiles.models import Organization, Membership, CustomGroup
from api.pagination import DynamicChoicePagination
from api.serializers.submissions import SubmissionCreationSerializer, SubmissionSerializer, SubmissionFilesSerializer
from competitions.models import Submission, SubmissionDetails, Phase, CompetitionParticipant
from leaderboards.strategies import put_on_leaderboard_by_submission_rule
from leaderboards.models import SubmissionScore, Column, Leaderboard
import logging

from utils.data import make_url_sassy
logger = logging.getLogger(__name__)


class SubmissionViewSet(ModelViewSet):
    queryset = Submission.objects.all().order_by('-pk')
    permission_classes = []
    filter_backends = (DjangoFilterBackend, SearchFilter)
    filterset_fields = ('phase__competition', 'phase', 'status', 'is_soft_deleted')
    search_fields = ('data__data_file', 'description', 'name', 'owner__username')
    renderer_classes = api_settings.DEFAULT_RENDERER_CLASSES + [renderers.CSVRenderer]
    pagination_class = DynamicChoicePagination

    def check_object_permissions(self, request, obj):
        if self.action in ['submission_leaderboard_connection']:
            if obj.is_specific_task_re_run:
                raise PermissionDenied("Cannot add task-specific submission re-runs to leaderboards.")
            return
        if self.request and self.request.method in ('POST', 'PUT', 'PATCH'):
            dir(self.request)
            # Set hostname of submission
            if "status_details" in self.request.data.keys():
                # Check ingestion hostname
                if request.data['status_details'].find('ingestion_hostname') != -1:
                    hostname = request.data['status_details'].replace('ingestion_hostname-', '')
                    obj.ingestion_worker_hostname = hostname
                    obj.save()
                # Check socring hostname
                if request.data['status_details'].find('scoring_hostname') != -1:
                    hostname = request.data['status_details'].replace('scoring_hostname-', '')
                    obj.scoring_worker_hostname = hostname
                    obj.save()

            # check if type is in request data. type can have the following values
            # - Docker_Image_Pull_Fail
            # - Execution_Time_Limit_Exceeded
            if "type" in self.request.data.keys():

                if request.data["type"] in ["Docker_Image_Pull_Fail", "Execution_Time_Limit_Exceeded"]:

                    # Get the error message
                    error_message = request.data['error_message']

                    # Set file name to ingestion std error as default
                    error_file_name = "prediction_ingestion_stderr"

                    # Change error file name to scoring_stderr when error occurs during scoring
                    if request.data.get("is_scoring", "False") == "True":
                        error_file_name = "scoring_stderr"

                    try:
                        # Get submission detail for this submission
                        submission_detail = SubmissionDetails.objects.get(
                            name=error_file_name,
                            submission=obj,
                        )

                        # Read the existing content from the file
                        existing_content = submission_detail.data_file.read().decode("utf-8")

                        # Append the new error message to the existing content
                        modified_content = existing_content + "\n" + error_message

                        # write error message to the file
                        submission_detail.data_file.save(submission_detail.data_file.name, ContentFile(modified_content.encode("utf-8")))

                    except SubmissionDetails.DoesNotExist:
                        logger.error("SubmissionDetails object not found.")

            if self.action in ['update_fact_sheet', 'run_submission', 're_run_submission', 'resubmit_submission', 'migrate_to_phase', 'migrate_many_submissions']:
                # get_queryset will stop us from re-running something we're not supposed to
                pass
            else:
                try:
                    if request.data.get('secret') is None or uuid.UUID(request.data.get('secret')) != obj.secret:
                        raise PermissionDenied("Submission secrets do not match")
                    if request.data.get('task'):
                        raise PermissionDenied("Submission task cannot be updated")
                except TypeError:
                    raise ValidationError(f"Secret: ({request.data.get('secret')}) not a valid UUID")

    def get_serializer_class(self):
        if self.request and self.request.method in ('POST', 'PUT', 'PATCH'):
            return SubmissionCreationSerializer
        else:
            return SubmissionSerializer

    def get_queryset(self):
        # On GETs lets optimize the query to reduce DB calls
        qs = super().get_queryset()
        if self.request.method == 'GET':
            if not self.request.user.is_authenticated:
                # Anonymous users get nothing here. This endpoint returns full
                # submission records (filenames, status details, fact sheet
                # answers, internal ids, ...); the public leaderboard view is
                # served separately by PhaseViewSet.get_leaderboard, which uses
                # a restricted serializer.
                return qs.none()

            # Check if admin is requesting to see soft-deleted submissions
            show_is_soft_deleted = self.request.query_params.get('show_is_soft_deleted', 'false').lower() == 'true'

            if not self.request.user.is_superuser and not self.request.user.is_staff:
                # if you're the creator of the submission or a collaborator on the competition
                qs = qs.filter(
                    Q(owner=self.request.user) |
                    Q(phase__competition__created_by=self.request.user) |
                    Q(phase__competition__collaborators__in=[self.request.user.pk])
                ).distinct()

            # By default, exclude soft-deleted submissions unless explicitly requested by an admin
            if not show_is_soft_deleted:
                qs = qs.filter(is_soft_deleted=False)

            qs = qs.select_related(
                'phase',
                'phase__competition',
                'participant',
                'participant__user',
                'owner',
                'data',
                'task',
                'task__input_data',
                'task__ingestion_program',
                'task__reference_data',
                'task__scoring_program',
            ).prefetch_related(
                'children',
                'task__shared_with',
                Prefetch(
                    'scores',
                    queryset=SubmissionScore.objects.select_related(
                        'column__leaderboard',
                    ),
                ),
                Prefetch(
                    'phase__competition__participant_groups',
                    queryset=CustomGroup.objects.prefetch_related('user_set'),
                ),
            )
        elif self.action in ['delete_many', 're_run_many_submissions', 'resubmit_many_submissions', 'cancel_many_submissions']:
            try:
                pks = list(self.request.data)
            except TypeError as err:
                raise ValidationError(f'Error {err}')
            qs = qs.filter(pk__in=pks)
            # Bulk actions are for competition organizers only
            if not self.request.user.is_superuser and not self.request.user.is_staff:
                if qs.exclude(
                    Q(phase__competition__created_by=self.request.user) |
                    Q(phase__competition__collaborators__in=[self.request.user.pk])
                ).exists():
                    raise PermissionDenied("Request Contained Submissions you don't have authorization for")
            if self.action in ['re_run_many_submissions', 'resubmit_many_submissions']:
                qs = qs.filter(status__in=[Submission.FINISHED, Submission.FAILED, Submission.CANCELLED])
        return qs

    def create(self, request, *args, **kwargs):
        if 'organization' in request.data and request.data['organization'] is not None:
            organization = get_object_or_404(Organization, pk=request.data['organization'])
            try:
                membership = organization.membership_set.get(user=request.user)
            except Membership.DoesNotExist:
                raise ValidationError('You must be apart of a organization to submit for them')
            if membership.group not in Membership.PARTICIPANT_GROUP:
                raise ValidationError('You do not have participant permissions for this group')
        return super(SubmissionViewSet, self).create(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        """
        - Superuser / organizer (or collaborator): hard delete.
        - Participant: soft delete only (quota not reset).
        - Everyone else: dismissed.
        """
        submission = self.get_object()

        if self.has_admin_permission(request.user, submission):
            self.perform_destroy(submission)
            return Response(status=status.HTTP_204_NO_CONTENT)

        if request.user.is_authenticated and request.user == submission.owner:
            return self._soft_delete_as_owner(request, submission)

        raise PermissionDenied("You do not have permission to delete this submission!")

    def _soft_delete_as_owner(self, request, submission):
        """Shared by destroy and soft_delete."""
        if submission.owner != request.user:
            return Response({'error': 'You are not allowed to delete this submission'}, status=status.HTTP_403_FORBIDDEN)

        if submission.is_soft_deleted:
            return Response({'error': 'Submission already deleted'}, status=status.HTTP_400_BAD_REQUEST)

        if submission.status == Submission.FINISHED and submission.on_leaderboard:
            return Response({'error': 'You are not allowed to delete a leaderboard submission'}, status=status.HTTP_403_FORBIDDEN)

        if submission.status not in [Submission.FAILED, Submission.FINISHED, Submission.CANCELLED]:
            return Response({'error': 'You are not allowed to delete a running submission'}, status=status.HTTP_403_FORBIDDEN)

        submission.soft_delete()
        return Response({'message': 'Submission deleted successfully'}, status=status.HTTP_200_OK)

    @action(detail=True, methods=('DELETE',))
    def soft_delete(self, request, pk):
        submission = self.get_object()
        return self._soft_delete_as_owner(request, submission)

    def check_submission_permissions(self, request, submissions):
        # Check permissions
        if not request.user.is_authenticated:
            raise PermissionDenied("You must be logged in to download submissions")
        # Allow admins
        if request.user.is_superuser or request.user.is_staff:
            allowed = True
        else:
            # Build one Q object for "owner OR organizer"
            organiser_q = (
                Q(phase__competition__created_by=request.user) |
                Q(phase__competition__collaborators=request.user)
            )
            # Submissions that violate the rule
            disallowed = submissions.exclude(Q(owner=request.user) | organiser_q)
            allowed = not disallowed.exists()
        if not allowed:
            raise PermissionDenied(
                "You do not have permission to download one or more of the requested submissions"
            )

    @action(detail=False, methods=('DELETE',))
    def delete_many(self, request, *args, **kwargs):
        qs = self.get_queryset()
        if not qs:
            return Response({'Submission search returned empty'}, status=status.HTTP_404_NOT_FOUND)
        for submission in qs:
            submission.delete()  # This will trigger the model's `delete` method
        return Response({})

    def get_renderer_context(self):
        """We override this to pass some context to the CSV renderer"""
        context = super().get_renderer_context()
        # The CSV renderer will only include these fields in context["header"]
        # Human names for the fields
        context["labels"] = {
            'id': 'Submission ID',
            'filename': 'File Name',
            'owner': 'Owner',
            'created_when': 'Created When',
            'status': 'Status',
            'phase_name': 'Phase',
            'task.name': 'Task',
            'scores.0.score': 'Score',
            'on_leaderboard': 'On Leaderboard'
        }
        context["header"] = [k for k in context["labels"].keys()]
        return context

    def has_admin_permission(self, user, submission):
        competition = submission.phase.competition
        return user.is_authenticated and (user.is_superuser or user in competition.all_organizers)

    @action(detail=True, methods=('POST', 'DELETE'))
    def submission_leaderboard_connection(self, request, pk):

        # get submission
        submission = self.get_object()

        # get submission phase
        phase = submission.phase

        # only super user, owner of submission and competition organizer can proceed
        if not (
            request.user.is_superuser or
            request.user == submission.owner or
            request.user in phase.competition.all_organizers
        ):
            raise PermissionDenied("You cannot perform this action, contact the competition organizer!")

        # only super user and with these leaderboard rules (FORCE_LAST, FORCE_BEST, FORCE_LATEST_MULTIPLE) can proceed
        if submission.phase.leaderboard.submission_rule in Leaderboard.AUTO_SUBMISSION_RULES and not request.user.is_superuser:
            raise PermissionDenied("Users are not allowed to edit the leaderboard on this Competition")

        if request.method == 'POST':
            # Removing any existing submissions on leaderboard unless multiples are allowed
            if submission.phase.leaderboard.submission_rule != Leaderboard.ADD_DELETE_MULTIPLE:
                Submission.objects.filter(phase=phase, owner=submission.owner).update(leaderboard=None)
            leaderboard = phase.leaderboard

            if submission.has_children:
                Submission.objects.filter(
                    parent=submission,
                    is_soft_deleted=False,
                ).update(leaderboard=leaderboard)
            else:
                submission.leaderboard = leaderboard
                submission.save(update_fields=['leaderboard'])

        if request.method == 'DELETE':
            if submission.phase.leaderboard.submission_rule not in [Leaderboard.ADD_DELETE, Leaderboard.ADD_DELETE_MULTIPLE]:
                raise PermissionDenied("You are not allowed to remove a submission on this phase")
            submission.leaderboard = None
            submission.save()
            Submission.objects.filter(parent=submission).update(leaderboard=None)

        return Response({})

    @action(detail=True, methods=('GET',))
    def cancel_submission(self, request, pk):
        submission = self.get_object()

        if not self.has_admin_permission(request.user, submission):
            if submission.owner != request.user:
                raise PermissionDenied('You do not have permission to cancel submissions')

        if submission.is_soft_deleted:
            raise PermissionDenied('Cannot cancel a deleted submission')

        canceled = submission.cancel()

        return Response({'canceled': canceled})

    @action(detail=False, methods=('POST',))
    def cancel_many_submissions(self, request):
        # cancel() skips submissions that are already done and cancels children too
        qs = list(self.get_queryset())
        selected = {s.pk for s in qs}
        count = sum(s.cancel() for s in qs if s.parent_id not in selected)
        return Response({'count': count})

    @action(detail=True, methods=('POST',))
    def run_submission(self, request, pk):
        submission = self.get_object()

        if not self.has_admin_permission(request.user, submission):
            raise PermissionDenied('You do not have permission to run this submission')

        if submission.is_soft_deleted:
            raise PermissionDenied('Cannot run a deleted submission')

        if submission.parent_id and submission.parent.is_soft_deleted:
            raise PermissionDenied('Cannot run a child of a deleted submission')

        if submission.has_children or submission.children.exists():
            has_pending_children = submission.children.filter(
                status=Submission.SUBMITTING,
                is_soft_deleted=False,
            ).exists()

            if not has_pending_children:
                raise PermissionDenied(
                    'Cannot run a submission which has no non-deleted child in submitting status'
                )

        elif submission.status != Submission.SUBMITTING:
            raise PermissionDenied(
                'Cannot run a submission which is not in submitting status'
            )

        submission.run()

        return Response({'id': submission.id})

    @action(detail=True, methods=('POST',))
    def re_run_submission(self, request, pk):
        submission = self.get_object()

        if not self.has_admin_permission(request.user, submission):
            raise PermissionDenied('You do not have permission to re-run submissions')

        if submission.is_soft_deleted:
            raise PermissionDenied('Cannot re-run a deleted submission')

        if submission.parent_id and submission.parent.is_soft_deleted:
            raise PermissionDenied('Cannot re-run a child of a deleted submission')

        if submission.status not in (
            Submission.FINISHED,
            Submission.FAILED,
            Submission.CANCELLED,
        ):
            raise PermissionDenied(
                'Only Finished, Failed or Cancelled submissions can be re-run'
            )

        if submission.re_run() is None:
            return Response({
                "error_msg": "You cannot rerun this submission because one or more tasks this submission was running are deleted, resubmit the submission or contact the competition organizer!"},
                status=status.HTTP_404_NOT_FOUND
            )
        return Response({'id': submission.id})

    @action(detail=False, methods=('POST',))
    def re_run_many_submissions(self, request):
        submissions = list(
            self.get_queryset().filter(is_soft_deleted=False)
        )

        selected = {submission.pk for submission in submissions}

        targets = [
            submission
            for submission in submissions
            if submission.parent_id not in selected
        ]

        # Validate all targets before starting any re-run.
        for submission in targets:
            if not self.has_admin_permission(request.user, submission):
                raise PermissionDenied(
                    'You do not have permission to re-run submissions'
                )

            if submission.parent_id and submission.parent.is_soft_deleted:
                raise PermissionDenied(
                    'Cannot re-run a child of a deleted submission'
                )

            if submission.status not in (
                Submission.FINISHED,
                Submission.FAILED,
                Submission.CANCELLED,
            ):
                raise PermissionDenied(
                    'Only Finished, Failed or Cancelled submissions can be re-run'
                )

        for submission in targets:
            submission.re_run()

        return Response({})

    def get_resubmittable(self, submission):
        """Returns the submission to resubmit (the parent for a child), or raises if it cannot be resubmitted"""
        submission = submission.parent or submission
        if not self.has_admin_permission(self.request.user, submission):
            raise PermissionDenied('You do not have permission to resubmit submissions')
        if submission.is_soft_deleted or submission.data is None:
            raise PermissionDenied('Cannot resubmit a deleted submission')
        if submission.status not in (Submission.FINISHED, Submission.FAILED, Submission.CANCELLED):
            raise PermissionDenied('Cannot resubmit a submission that has not finished processing.')
        if not submission.phase.tasks.exists():
            raise ValidationError('Cannot resubmit a submission on a phase without tasks')
        return submission

    @action(detail=True, methods=('POST',))
    def resubmit_submission(self, request, pk):
        """Unlike re-run, which keeps the original task, this runs the same upload on the current phase tasks"""
        submission = self.get_resubmittable(self.get_object())
        return Response({'id': submission.resubmit().id})

    @action(detail=False, methods=('POST',))
    def resubmit_many_submissions(self, request):
        # Set of parents, so selecting a parent and its children only resubmits once
        # Everything is checked before resubmitting, so a refused request creates nothing
        submissions = {self.get_resubmittable(submission) for submission in self.get_queryset()}
        for submission in submissions:
            submission.resubmit()
        return Response({'count': len(submissions)})

    @action(detail=True, methods=('POST',))
    def migrate_to_phase(self, request, pk):
        submission = self.get_object()

        if not self.has_admin_permission(request.user, submission):
            raise PermissionDenied('You do not have permission to migrate this submission')

        if submission.parent_id is not None:
            raise PermissionDenied('Only parent submissions can be migrated individually')

        if submission.is_soft_deleted:
            raise PermissionDenied('Cannot migrate a deleted submission')

        if not submission.can_migrate:
            raise PermissionDenied(
                'Cannot migrate this submission: all non-deleted children must be '
                'Finished, Failed or Cancelled, with at least one Finished child'
                if submission.has_children
                else 'Cannot migrate a submission that has not finished processing'
            )

        destination_phase_id = request.data.get('destination_phase_id')
        if not destination_phase_id:
            raise ValidationError('destination_phase_id is required')

        destination_phase = get_object_or_404(
            Phase,
            pk=destination_phase_id,
            competition=submission.phase.competition
        )

        if destination_phase.pk == submission.phase_id:
            raise ValidationError('Destination phase must be different from the current one')

        if destination_phase.end and destination_phase.end <= now():
            raise ValidationError('The destination phase has ended and cannot receive submissions')

        new_submission = submission.migrate_to(
            destination_phase,
            start=destination_phase.start <= now(),
        )

        if new_submission is None:
            raise ValidationError(
                'Submission is no longer eligible for migration or no finished '
                'child matches the destination phase tasks'
            )

        return Response({'id': new_submission.id})

    @action(detail=False, methods=('POST',))
    def migrate_many_submissions(self, request):
        pks = request.data.get('pks')
        destination_phase_id = request.data.get('destination_phase_id')
        if not isinstance(pks, list) or not pks:
            raise ValidationError('`pks` must be a non-empty list')
        if not destination_phase_id:
            raise ValidationError('destination_phase_id is required')

        destination_phase = get_object_or_404(
            Phase,
            pk=destination_phase_id,
        )

        submissions = Submission.objects.filter(pk__in=pks).select_related('phase__competition').prefetch_related('children')

        start_now = destination_phase.start <= now()
        migrated, skipped = [], []
        for submission in submissions:
            reason = None
            if not self.has_admin_permission(request.user, submission):
                reason = 'no permission'
            elif submission.phase.competition_id != destination_phase.competition_id:
                reason = 'destination phase belongs to another competition'
            elif submission.parent_id is not None:
                reason = 'child submission'
            elif submission.is_soft_deleted:
                reason = 'deleted submission'
            elif not submission.can_migrate:
                reason = 'not eligible for migration'
            elif destination_phase.pk == submission.phase_id:
                reason = 'destination phase is the same as the current one'
            elif destination_phase.end and destination_phase.end <= now():
                reason = 'destination phase has ended'

            if reason:
                skipped.append({'id': submission.id, 'reason': reason})
                continue

            new_submission = submission.migrate_to(
                destination_phase,
                start=start_now,
            )

            if new_submission is None:
                skipped.append({
                    'id': submission.id,
                    'reason': (
                        'submission is no longer eligible for migration '
                        'or no finished child matches the destination phase tasks'
                    ),
                })
                continue

            migrated.append(new_submission.id)

        return Response({'migrated': migrated, 'skipped': skipped})

    # TODO: The 3 functions download many should be bundled inside a generic with the function like "get_prediction_result" as a parameter instead of the same code 3 times
    @action(detail=False, methods=('POST',))
    def download_many_submissions(self, request):
        return self._download_many_files(request=request, file_type='submission')

    @action(detail=False, methods=('POST',))
    def download_many_prediction_results(self, request):
        return self._download_many_files(request=request, file_type='prediction_result')

    @action(detail=False, methods=('POST',))
    def download_many_scoring_results(self, request):
        return self._download_many_files(request=request, file_type='scoring_result')

    def _download_many_files(self, request, file_type):
        """
        Returns a list of {name, url} for one file of each requested submission.
        `file_type` is one of 'submission', 'prediction_result' or 'scoring_result'.
        """
        # Only allow authenticated users to proceed
        if not request.user.is_authenticated:
            raise PermissionDenied("You must be logged in to download submissions")

        pks = request.data.get('pks')
        if not pks:
            return Response({"error": "`pks` field is required"}, status=400)

        # pks is already parsed as a list if JSON was sent properly
        if not isinstance(pks, list):
            return Response({"error": "`pks` must be a list"}, status=400)

        # Get submissions
        submissions = Submission.objects.filter(pk__in=pks).select_related(
            "owner",
            "phase__competition",
            "data"
        )

        if len(list(submissions)) != len(pks):
            return Response({"error": "One or more submission IDs are invalid"}, status=404)

        # Admins can download any submission. Everyone else can only download
        # submissions they own or that belong to a competition they organize.
        is_admin = request.user.is_superuser or request.user.is_staff
        if not is_admin:
            can_download = (
                Q(owner=request.user) |
                Q(phase__competition__created_by=request.user) |
                Q(phase__competition__collaborators=request.user)
            )
            # Deny if any requested submission is one this user is not allowed to download
            if submissions.exclude(can_download).exists():
                raise PermissionDenied(
                    "You do not have permission to download one or more of the requested submissions"
                )

        serializer = SubmissionFilesSerializer(context=self.get_serializer_context())
        files = []
        for sub in submissions:
            # Results are only downloaded for finished submissions
            if file_type != 'submission' and sub.status != Submission.FINISHED:
                continue

            if file_type == 'submission':
                file = sub.data.data_file
                url = serializer.get_data_file(instance=sub)
                prefix = 'sub_'
            elif file_type == 'prediction_result':
                file = sub.prediction_result
                url = serializer.get_prediction_result(instance=sub)
                prefix = 'pred_res_'
            else:
                file = sub.scoring_result
                url = serializer.get_scoring_result(instance=sub)
                prefix = 'sco_res_'

            # url is None when the file doesn't exist, or when the serializer hides it
            # from this user (phase hide_output / hide_prediction_output / hide_score_output)
            if not url:
                continue
            file_path = file.name.split('/')[-1]
            download_name = f"{prefix}{sub.id}_{sub.owner}_PhaseId{sub.phase.id}_{sub.data.created_when.strftime('%Y-%m-%d:%M-%S')}_{file_path}"
            files.append({"name": download_name, "url": url})

        return Response(files)

    @action(detail=True, methods=('GET',))
    def get_details(self, request, pk):
        submission = super().get_object()

        is_owner = request.user.is_authenticated and request.user == submission.owner
        is_admin = self.has_admin_permission(request.user, submission)

        # Admin (orgnaizer + super admin) can access details without any restriction
        # Owner can only access details when phase.hide_ouptut is False
        # Other users cannot access submission details
        if not is_admin:
            if not is_owner:
                raise PermissionDenied("You do not have permission to view this submission's details.")
            if submission.phase.hide_output:
                raise PermissionDenied("Cannot access submission details while phase marked to hide output.")

        data = SubmissionFilesSerializer(submission, context=self.get_serializer_context()).data
        return Response(data)

    @action(detail=True, methods=('GET',))
    def get_detail_result(self, request, pk):
        # Soft-deleted submissions are not found
        submission = get_object_or_404(Submission.objects.select_related('phase', 'phase__competition', 'owner', 'data',), pk=pk, is_soft_deleted=False)
        competition = submission.phase.competition
        user = request.user

        # No one can see the detailed result when detailed results are disabled
        if not competition.enable_detailed_results:
            return Response(
                {"error_msg": "Detailed results are disabled for this competition!"},
                status=status.HTTP_404_NOT_FOUND
            )

        # Admin (organizer + super admin) can see the detailed result without any restriction
        if not self.has_admin_permission(user, submission):

            # No one can see the detailed result when phase.hide_output is True
            if submission.phase.hide_output:
                return Response(
                    {"error_msg": "Cannot access detailed result while phase marked to hide output."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Approved participants can see the detailed result of their own submissions,
            # and of leaderboard submissions when detailed results are shown in the leaderboard,
            # whether the competition is public or private
            is_approved_participant = user.is_authenticated and CompetitionParticipant.objects.filter(
                competition=competition,
                user=user,
                status=CompetitionParticipant.APPROVED,
            ).exists()
            is_visible_to_participant = is_approved_participant and (
                submission.owner == user
                or (competition.show_detailed_results_in_leaderboard and submission.on_leaderboard)
            )

            # Everyone else can only see the detailed result of a leaderboard submission
            # when the competition is public and detailed results are shown in the leaderboard
            is_public_leaderboard_submission = (
                competition.published
                and competition.show_detailed_results_in_leaderboard
                and submission.on_leaderboard
            )

            if not is_visible_to_participant and not is_public_leaderboard_submission:
                return Response(
                    {"error_msg": "You do not have permission to see the detailed result."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        url = (
            make_url_sassy(submission.detailed_result.name)
            if submission.detailed_result.name else None
        )
        return Response(url, status=status.HTTP_200_OK)

    @action(detail=True, methods=('GET',))
    def toggle_public(self, request, pk):
        submission = super().get_object()
        if not submission.phase.competition.can_participants_make_submissions_public:
            raise PermissionDenied("You do not have permission to make this submissions public/private")
        is_public = not submission.is_public
        submission.data.is_public = is_public
        submission.data.save(send=False)
        submission.is_public = is_public
        submission.save()
        return Response({})

    @action(detail=True, methods=('PATCH',))
    def update_fact_sheet(self, request, pk):
        if not isinstance(request.data, dict):
            if isinstance(request.data, str):
                try:
                    request_data = json.loads(request.data)
                except ValueError:
                    return ValidationError('Invalid JSON')
        else:
            request_data = request.data
        request_submission = super().get_object()
        top_level_submission = request_submission.parent or request_submission
        # Validate fact_sheet using serializer
        data = self.get_serializer(top_level_submission).data
        data['fact_sheet_answers'] = request.data
        serializer = self.get_serializer(data=data, instance=top_level_submission)
        serializer.is_valid(raise_exception=True)
        # Use Queryset to update Submissions
        Submission.objects.filter(Q(parent=top_level_submission) | Q(id=top_level_submission.id)).update(fact_sheet_answers=request_data)
        return Response({})

    def paginate_queryset(self, queryset):
        """
        Paginate submission IDs before loading related objects.
        Disable pagination for CSV exports.
        """
        if getattr(getattr(self.request, "accepted_renderer", None), "format", None) == "csv":
            return None

        ids_queryset = (
            queryset
            .select_related(None)
            .prefetch_related(None)
            .values_list('pk', flat=True)
        )

        page_ids = super().paginate_queryset(ids_queryset)

        if page_ids is None:
            return None

        return list(queryset.filter(pk__in=page_ids))


@api_view(['POST'])
@permission_classes((AllowAny,))  # permissions are checked via the submission secret
def upload_submission_scores(request, submission_pk):
    submission = get_object_or_404(Submission, pk=submission_pk)
    submission_rule = submission.phase.leaderboard.submission_rule

    try:
        if uuid.UUID(request.data.get("secret")) != submission.secret:
            raise PermissionDenied("Submission secrets do not match")
    except TypeError:
        raise ValidationError("Secret not a valid UUID")

    if "scores" not in request.data:
        raise ValidationError("'scores' required.")

    # Create all score rows and update the leaderboard in one transaction, so a crash halfway cannot leave
    # partial scores behind that would make every retry of this upload get a 409.
    with transaction.atomic():
        parent = None

        # Always lock the parent before the child.
        if submission.parent_id is not None:
            parent = Submission.objects.select_for_update().filter(
                pk=submission.parent_id,
                is_soft_deleted=False,
            ).first()

            if parent is None:
                raise PermissionDenied(
                    "Parent submission has been deleted"
                )

        submission = Submission.objects.select_for_update().filter(
            pk=submission.pk,
            is_soft_deleted=False,
        ).first()

        if submission is None:
            raise PermissionDenied(
                "Submission has been deleted"
            )

        # Revalidate the secret after acquiring the lock.
        if uuid.UUID(request.data.get("secret")) != submission.secret:
            raise PermissionDenied(
                "Submission secrets do not match"
            )

        if submission.status in (
            Submission.CANCELLED,
            Submission.FAILED,
        ):
            raise PermissionDenied(
                "Cannot upload scores to a cancelled or failed submission"
            )

        # Reject the upload if this submission already has scores, so a repeated upload does not add duplicate score rows
        if submission.scores.filter(column__leaderboard=submission.phase.leaderboard).exists():
            logger.warning(f"Rejected score upload for submission {submission_pk}: scores already uploaded")
            return Response(
                {"detail": "Scores have already been uploaded for this submission."},
                status=status.HTTP_409_CONFLICT,
            )

        competition_columns = submission.phase.leaderboard.columns.values_list('key', flat=True)

        for column_key, score in request.data.get("scores").items():
            if column_key not in competition_columns:
                continue
            score = SubmissionScore.objects.create(
                score=score,
                column=Column.objects.get(leaderboard=submission.phase.leaderboard, key=column_key)
            )
            submission.scores.add(score)
            if submission.parent:
                submission.parent.scores.add(score)
                submission.parent.calculate_scores()
            else:
                submission.calculate_scores()

        put_on_leaderboard_by_submission_rule(request, submission_pk, submission_rule)
    return Response()


@api_view(('GET',))
def can_make_submission(request, phase_id):
    phase = get_object_or_404(Phase, id=phase_id)
    user_is_approved = phase.competition.participants.filter(
        user=request.user,
        status=CompetitionParticipant.APPROVED
    ).exists()

    if user_is_approved:
        can_make_submission, reason_why_not = phase.can_user_make_submissions(request.user)
    else:
        can_make_submission, reason_why_not = False, "User not approved to participate in this competition"

    return Response({
        "can": can_make_submission,
        "reason": reason_why_not,
    })
