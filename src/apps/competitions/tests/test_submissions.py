import json
import uuid
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from api.serializers.submissions import SubmissionCreationSerializer
from api.serializers.competitions import CompetitionSerializer, PhaseDetailSerializer
from competitions.models import Phase, Submission
from competitions.tasks import _run_submission, run_submission, submission_status_cleanup

from factories import SubmissionFactory, UserFactory, CompetitionFactory, PhaseFactory, TaskFactory, LeaderboardFactory, OrganizationFactory
from leaderboards.models import Leaderboard
from profiles.models import Membership


class SubmissionTestCase(TestCase):
    def setUp(self):
        self.user = UserFactory(username='test')
        self.competition = CompetitionFactory(created_by=self.user)
        self.phase = PhaseFactory(competition=self.competition)

    def make_submission(self, **kwargs):
        kwargs.setdefault('owner', self.user)
        kwargs.setdefault('phase', self.phase)
        kwargs.setdefault('created_when', timezone.now())
        return SubmissionFactory(**kwargs)


class MaxSubmissionsTests(SubmissionTestCase):
    def set_max_submissions(self, phase=None, per_person=None, per_day=None):
        phase = self.phase if phase is None else phase
        phase.has_max_submissions = True
        phase.max_submissions_per_person = per_person
        phase.max_submissions_per_day = per_day
        phase.save()

    def test_creating_submission_checks_max_submission_per_day_not_exceeded(self):
        self.set_max_submissions(per_day=1)
        self.make_submission()
        self.assertRaises(PermissionError, self.make_submission)

    def test_creating_submission_checks_max_submission_per_person_not_exceeded(self):
        self.set_max_submissions(per_person=1)
        self.make_submission()
        self.assertRaises(PermissionError, self.make_submission)

    def test_failed_submissions_not_counted_towards_max(self):
        self.set_max_submissions(per_person=1, per_day=1)
        self.make_submission(status="Failed")
        try:
            self.make_submission()
        except PermissionError:
            assert False, "This counted failed submissions"

    def test_max_per_day_not_counting_previous_days_submissions(self):
        self.set_max_submissions(per_day=1)
        yesterday = timezone.now() - timedelta(days=1)
        self.make_submission(created_when=yesterday)
        try:
            self.make_submission()
        except PermissionError:
            assert False, "This counted yesterday's submissions"

    def test_max_submissions_not_counting_other_user_submissions(self):
        self.set_max_submissions(per_person=1, per_day=1)
        other_user = UserFactory()
        self.make_submission(owner=other_user)
        try:
            self.make_submission()
        except PermissionError:
            assert False, "This counted other user's submissions"

    def test_submission_not_created_if_max_reached(self):
        self.set_max_submissions(per_person=1)
        self.make_submission()
        self.assertRaises(PermissionError, self.make_submission)
        assert not Submission.objects.filter(name='Find Me').exists()

    def test_children_submissions_dont_count_toward_max(self):
        self.make_submission(parent=self.make_submission())
        self.set_max_submissions(per_person=2)
        self.make_submission()
        self.assertRaises(PermissionError, self.make_submission)


class TeamMaxSubmissionsTests(SubmissionTestCase):
    def setUp(self):
        super().setUp()
        self.teammate = UserFactory()
        self.organization = OrganizationFactory()
        self.add_member(self.user, self.organization, Membership.PARTICIPANT)
        self.add_member(self.teammate, self.organization, Membership.MEMBER)

    def add_member(self, user, organization, group):
        Membership.objects.create(user=user, organization=organization, group=group)

    def set_max_submissions(self, per_person=None, per_day=None, scope=Phase.ORGANIZATION_SCOPE):
        self.phase.has_max_submissions = True
        self.phase.max_submissions_per_person = per_person
        self.phase.max_submissions_per_day = per_day
        self.phase.max_submissions_scope = scope
        self.phase.save()

    def test_members_share_team_max_across_tagged_and_untagged_submissions(self):
        self.set_max_submissions(per_person=2)
        self.make_submission(organization=self.organization)
        self.make_submission(owner=self.teammate)
        with self.assertRaisesMessage(PermissionError, f'Team "{self.organization.name}" has reached the maximum allowed submissions for this phase'):
            self.make_submission()
        self.assertRaises(PermissionError, self.make_submission, owner=self.teammate)

    def test_team_max_per_day(self):
        self.set_max_submissions(per_day=1)
        submission = self.make_submission(owner=self.teammate)
        with self.assertRaisesMessage(PermissionError, f'Team "{self.organization.name}" has reached the maximum allowed submissions for today for this phase'):
            self.make_submission()
        Submission.objects.filter(pk=submission.pk).update(created_when=timezone.now() - timedelta(days=1))
        self.make_submission()

    def test_default_scope_counts_per_participant(self):
        assert PhaseFactory(competition=self.competition).max_submissions_scope == Phase.PARTICIPANT_SCOPE
        self.set_max_submissions(per_person=1, scope=Phase.PARTICIPANT_SCOPE)
        self.make_submission(owner=self.teammate)
        self.make_submission()
        self.assertRaises(PermissionError, self.make_submission)

    def test_user_without_team_counts_per_participant(self):
        self.set_max_submissions(per_person=1)
        loner = UserFactory()
        self.make_submission()
        self.make_submission(owner=loner)
        with self.assertRaisesMessage(PermissionError, 'Reached maximum allowed submissions for this phase'):
            self.make_submission(owner=loner)

    def test_user_in_two_teams_blocked_when_either_is_full(self):
        self.set_max_submissions(per_person=1)
        other_organization = OrganizationFactory()
        other_member = UserFactory()
        self.add_member(self.user, other_organization, Membership.MEMBER)
        self.add_member(other_member, other_organization, Membership.MEMBER)
        self.make_submission(owner=other_member)
        with self.assertRaisesMessage(PermissionError, f'Team "{other_organization.name}" has reached the maximum allowed submissions for this phase'):
            self.make_submission()
        self.make_submission(owner=self.teammate)

    def test_invited_users_are_not_team_members(self):
        self.set_max_submissions(per_person=1)
        invited = UserFactory()
        self.add_member(invited, self.organization, Membership.INVITED)
        self.make_submission(owner=invited)
        self.make_submission()
        # Invited users fall back to their own per participant limit
        self.assertRaises(PermissionError, self.make_submission, owner=invited)

    def test_used_submissions_show_team_usage(self):
        self.set_max_submissions(per_person=10, per_day=10)
        submission = self.make_submission(owner=self.teammate)
        Submission.objects.filter(pk=submission.pk).update(created_when=timezone.now() - timedelta(days=1))
        self.make_submission(organization=self.organization)
        self.make_submission(owner=UserFactory())
        data = PhaseDetailSerializer(self.phase, context={'request': mock.Mock(user=self.user)}).data
        assert data['max_submissions_scope'] == Phase.ORGANIZATION_SCOPE
        assert data['used_submissions_per_day'] == 1
        assert data['used_submissions_per_person'] == 2

        # A user in several teams sees the usage of the team closest to its limits
        other_organization = OrganizationFactory()
        other_member = UserFactory()
        self.add_member(self.user, other_organization, Membership.MEMBER)
        self.add_member(other_member, other_organization, Membership.MEMBER)
        for _ in range(3):
            self.make_submission(owner=other_member)
        data = PhaseDetailSerializer(self.phase, context={'request': mock.Mock(user=self.user)}).data
        # The user's own submission also counts for their new team
        assert data['used_submissions_per_day'] == 4
        assert data['used_submissions_per_person'] == 4


class SubmissionManagerTests(SubmissionTestCase):
    def test_re_run_submission_keeps_same_row(self):
        sub = self.make_submission()

        with mock.patch('competitions.tasks._send_to_compute_worker'):
            sub.start()
            sub.refresh_from_db()

            sub.status = Submission.FINISHED
            sub.save(update_fields=['status'])

            with self.captureOnCommitCallbacks(execute=True):
                result = sub.re_run()

        assert Submission.objects.count() == 1
        assert result.pk == sub.pk
        assert result.owner == sub.owner
        assert result.phase == sub.phase
        assert result.data == sub.data

    def test_cancel_submission_sets_status(self):
        sub = self.make_submission()
        assert sub.cancel(), 'Cancel returned False, meaning the submission could not be cancelled when it should'
        assert sub.status == 'Cancelled'
        assert sub.status == 'Cancelled'

    def test_cancel_does_nothing_if_status_is_cancelled_failed_or_finished(self):
        sub = self.make_submission()
        for status in [
            Submission.FAILED,
            Submission.CANCELLED,
            Submission.FINISHED,
        ]:
            sub.status = status
            sub.save(update_fields=['status'])

            assert not sub.cancel(), (
                "Cancel returned True, meaning submission could be cancelled "
                "when it shouldn't"
            )

            sub.refresh_from_db()

            assert sub.status == status, (
                'Status was changed and should not have been'
            )

    def test_adding_submission_to_leaderboard_adds_all_children(self):
        parent_sub = SubmissionFactory(has_children=True)
        leaderboard = LeaderboardFactory()
        parent_sub.phase.leaderboard = leaderboard
        parent_sub.phase.save()

        for _ in range(10):
            SubmissionFactory(parent=parent_sub)

        self.client.force_login(parent_sub.owner)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': parent_sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 200
        for submission in Submission.objects.filter(parent=parent_sub):
            assert submission.leaderboard

    def test_remove_submission_from_leaderboard(self):
        parent_sub = SubmissionFactory(has_children=True)
        leaderboard = LeaderboardFactory(submission_rule=Leaderboard.ADD_DELETE)
        parent_sub.phase.leaderboard = leaderboard
        parent_sub.phase.save()

        for _ in range(10):
            SubmissionFactory(parent=parent_sub)

        self.client.force_login(parent_sub.owner)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': parent_sub.pk})
        self.client.post(url)
        resp = self.client.delete(url)
        assert resp.status_code == 200
        for submission in Submission.objects.filter(parent=parent_sub):
            assert submission.leaderboard is None

    def test_only_owner_can_add_submission_to_leaderboard(self):
        parent_sub = SubmissionFactory(has_children=True)
        leaderboard = LeaderboardFactory()
        parent_sub.phase.leaderboard = leaderboard
        parent_sub.phase.save()

        different_user = UserFactory()
        self.client.force_login(different_user)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': parent_sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 403
        assert resp.data["detail"] == "You cannot perform this action, contact the competition organizer!"

    def test_only_owner_can_remove_submission_from_leaderboard(self):
        parent_sub = SubmissionFactory(has_children=True)
        leaderboard = LeaderboardFactory()
        parent_sub.phase.leaderboard = leaderboard
        parent_sub.phase.save()

        different_user = UserFactory()
        self.client.force_login(different_user)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': parent_sub.pk})
        resp = self.client.delete(url)
        assert resp.status_code == 403
        assert resp.data["detail"] == "You cannot perform this action, contact the competition organizer!"

    def test_adding_submission_removes_other_submissions_from_owner(self):
        leaderboard = LeaderboardFactory()
        phase = PhaseFactory(leaderboard=leaderboard)
        user = UserFactory()
        first_parent_sub = SubmissionFactory(has_children=True, phase=phase, owner=user)
        second_parent_sub = SubmissionFactory(has_children=True, phase=phase, owner=user)

        for _ in range(10):
            SubmissionFactory(parent=first_parent_sub, owner=user, phase=phase)
            SubmissionFactory(parent=second_parent_sub, owner=user, phase=phase)

        self.client.force_login(user)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': first_parent_sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 200
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': second_parent_sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 200
        for submission in Submission.objects.filter(parent=first_parent_sub):
            assert submission.leaderboard is None
        for submission in Submission.objects.filter(parent=second_parent_sub):
            assert submission.leaderboard == leaderboard

    def test_adding_multiple_submissions_to_leaderboard(self):
        leaderboard = LeaderboardFactory(submission_rule=Leaderboard.ADD_DELETE_MULTIPLE)
        phase = PhaseFactory(leaderboard=leaderboard)
        user = UserFactory()
        first_parent_sub = SubmissionFactory(has_children=True, phase=phase, owner=user)
        second_parent_sub = SubmissionFactory(has_children=True, phase=phase, owner=user)

        for _ in range(10):
            SubmissionFactory(parent=first_parent_sub, phase=phase, owner=user)
            SubmissionFactory(parent=second_parent_sub, phase=phase, owner=user)

        self.client.force_login(user)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': first_parent_sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 200
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': second_parent_sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 200
        for submission in Submission.objects.filter(parent=first_parent_sub):
            assert submission.leaderboard == leaderboard
        for submission in Submission.objects.filter(parent=second_parent_sub):
            assert submission.leaderboard == leaderboard

    def test_cannot_add_task_specific_submission_to_leaderboard(self):
        sub = SubmissionFactory(is_specific_task_re_run=True)
        leaderboard = LeaderboardFactory()
        sub.phase.leaderboard = leaderboard
        sub.phase.save()

        self.client.force_login(sub.owner)
        url = reverse('submission-submission-leaderboard-connection', kwargs={'pk': sub.pk})
        resp = self.client.post(url)
        assert resp.status_code == 403


class MultipleTasksPerPhaseTests(SubmissionTestCase):
    def setUp(self):
        self.user = UserFactory()
        self.comp = CompetitionFactory()
        self.tasks = [TaskFactory() for _ in range(2)]
        self.phase = PhaseFactory(competition=self.comp, tasks=self.tasks)

    def mock_run_submission(self, submission, task=None):
        with mock.patch("competitions.tasks.app.send_task") as celery_app:
            with mock.patch("competitions.tasks.make_url_sassy") as mock_sassy:
                with mock.patch(
                    "competitions.tasks._run_submission.apply_async",
                    side_effect=lambda args, **kwargs: _run_submission(*args),
                ):
                    class Task:
                        def __init__(self):
                            self.id = uuid.uuid4()

                    if task is None:
                        task = Task()

                    celery_app.return_value = task
                    mock_sassy.return_value = ""

                    with self.captureOnCommitCallbacks(execute=True):
                        run_submission(submission.pk)

                return celery_app

    def test_making_submission_creates_parent_sub_and_additional_sub_per_task(self):
        self.sub = self.make_submission()
        with mock.patch('competitions.tasks.send_parent_status'):
            with mock.patch('competitions.tasks.send_child_id'):
                resp = self.mock_run_submission(self.sub)
        assert resp.call_count == 2
        sub = Submission.objects.get(id=self.sub.id)
        assert sub.has_children
        assert sub.children.count() == 2

    def test_children_always_created_in_the_same_order(self):
        self.sub = self.make_submission()
        with mock.patch('competitions.tasks.send_parent_status'):
            with mock.patch('competitions.tasks.send_child_id'):
                resp = self.mock_run_submission(self.sub)
        assert resp.call_count == 2

        self.sub = Submission.objects.get(id=self.sub.id)
        children = self.sub.children.order_by('id').values_list('id', flat=True)
        first_call_args = resp.call_args_list[0][1]['args'][0]
        second_call_args = resp.call_args_list[1][1]['args'][0]
        assert first_call_args['id'] == children[0]
        assert second_call_args['id'] == children[1]

    def test_making_submission_to_phase_with_one_task_does_not_create_parents_or_children(self):
        self.single_phase = PhaseFactory(competition=self.comp)
        self.sub = self.make_submission(phase=self.single_phase)
        resp = self.mock_run_submission(self.sub)
        assert resp.call_count == 1
        sub = Submission.objects.get(id=self.sub.id)
        assert not sub.has_children

    def test_adding_task_to_phase_runs_submissions_on_new_task(self):
        leaderboard = LeaderboardFactory()
        self.comp.phases.all().update(leaderboard=leaderboard)
        SubmissionFactory(owner=self.user, phase=self.phase)
        competition_data = CompetitionSerializer(self.comp).data
        new_task = TaskFactory()
        competition_data["phases"][0]['tasks'].append(new_task.key)
        competition_data['logo'] = None

        for task_index, task in enumerate(competition_data["phases"][0]['tasks']):
            competition_data["phases"][0]['tasks'][task_index] = str(task)
        url = reverse("competition-detail", args=(self.comp.pk,))

        self.client.force_login(self.comp.created_by)

        # during our put we should expect 1 new run to happen
        with mock.patch('api.views.competitions.CompetitionViewSet.run_new_task_submissions') as run_new_task_submission:
            self.client.put(url, json.dumps(competition_data), content_type="application/json")
            run_new_task_submission.assert_called_once()


class FactSheetTests(SubmissionTestCase):
    def setUp(self):
        super().setUp()
        self.competition.fact_sheet = {
            "boolean": {
                "key": "boolean",
                "type": "checkbox",
                "title": "boolean",
                "selection": [True, False],
                "is_required": "false",
                "is_on_leaderboard": "false"
            },
            "text": {
                "key": "text",
                "type": "text",
                "title": "text",
                "selection": "",
                "is_required": "false",
                "is_on_leaderboard": "false"
            },
            "text_required": {
                "key": "text_required",
                "type": "text",
                "title": "text",
                "selection": "",
                "is_required": "true",
                "is_on_leaderboard": "false"
            },
            "selection": {
                "key": "select",
                "type": "select",
                "title": "selection",
                "selection": ["", "v1", "v2", "v3"],
                "is_required": "false",
                "is_on_leaderboard": "true"
            }
        }
        self.competition.save()

    def test_fact_sheet_valid(self):
        submission = SubmissionCreationSerializer(super().make_submission()).data
        submission['fact_sheet_answers'] = {
            "boolean": True,
            "selection": "v3",
            "text_required": "accept_text",
            "text": "",
        }
        serializer = SubmissionCreationSerializer(data=submission, instance=Submission)
        assert serializer.is_valid(raise_exception=True)

    def test_fact_sheet_with_extra_keys_is_not_valid(self):
        submission = SubmissionCreationSerializer(super().make_submission()).data
        submission['fact_sheet_answers'] = {
            "boolean": True,
            "selection": "value3",
            "text_required": "accept_text",
            "text": "accept any",
            "extrakey": True,
            "extrakey2": "NotInFactSheet",
        }
        serializer = SubmissionCreationSerializer(data=submission, instance=Submission)
        assert not serializer.is_valid()

    def test_fact_sheet_with_missing_key_is_not_valid(self):
        submission = SubmissionCreationSerializer(super().make_submission()).data
        submission['fact_sheet_answers'] = {
            "boolean": True,
            "selection": "value3",
        }
        serializer = SubmissionCreationSerializer(data=submission, instance=Submission)
        assert not serializer.is_valid()

    def test_fact_sheet_with_wrong_selection_is_not_valid(self):
        submission = SubmissionCreationSerializer(super().make_submission()).data
        submission['fact_sheet_answers'] = {
            "boolean": True,
            "selection": "new_value",
            "text": "accept any",
        }
        serializer = SubmissionCreationSerializer(data=submission, instance=Submission)
        assert not serializer.is_valid()

    def test_fact_sheet_with_blank_required_text_is_not_valid(self):
        submission = SubmissionCreationSerializer(super().make_submission()).data
        submission['fact_sheet_answers'] = {
            "boolean": True,
            "selection": "v3",
            "text_required": "",
            "text": "",
        }
        serializer = SubmissionCreationSerializer(data=submission, instance=Submission)
        assert not serializer.is_valid()

    def test_edit_fact_sheet_endpoint(self):
        submission = super().make_submission()
        self.client.login(username=self.user.username, password=self.user.password)
        url = reverse('submission-update-fact-sheet', args=[submission.id])
        data = {
            "boolean": True,
            "selection": "v3",
            "text_required": "accept_text",
            "text": "",
        }
        data = json.dumps(data)
        resp = self.client.patch(url, data, content_type='application/json')
        assert resp.status_code == 200
        submission.refresh_from_db()
        assert json.loads(data) == submission.fact_sheet_answers


class TestSubmissionTasks(SubmissionTestCase):
    def test_submissions_are_cancelled_if_running_24_hours_past_execution_time_limit(self):
        self.submission_fail, self.submission_pass = self.make_submission(), self.make_submission()
        self.submission_fail.status = self.submission_pass.status = Submission.RUNNING
        self.submission_fail.started_when = timezone.now() - timedelta(
            milliseconds=(3600000 * 24) + self.submission_fail.phase.execution_time_limit
        )
        self.submission_fail.save()
        self.submission_pass.save()
        submission_status_cleanup()
        self.submission_fail.refresh_from_db()
        self.submission_pass.refresh_from_db()
        assert self.submission_pass.status == Submission.RUNNING
        assert self.submission_fail.status == Submission.FAILED

    def test_cleanup_recovers_stuck_submitted_submissions(self):
        """Submissions stuck in Submitted should be recovered by cleanup."""
        sub = self.make_submission()
        sub.status = Submission.SUBMITTED
        sub.created_when = timezone.now() - timedelta(hours=48)
        sub.save(ignore_submission_limit=True)

        submission_status_cleanup()
        sub.refresh_from_db()
        assert sub.status == Submission.FAILED

    def test_cleanup_recovers_stuck_preparing_submissions(self):
        """Submissions stuck in Preparing should be recovered by cleanup."""
        sub = self.make_submission()
        sub.status = Submission.PREPARING
        sub.created_when = timezone.now() - timedelta(hours=48)
        sub.save(ignore_submission_limit=True)

        submission_status_cleanup()
        sub.refresh_from_db()
        assert sub.status == Submission.FAILED

    def test_cleanup_recovers_stuck_scoring_submissions(self):
        """Submissions stuck in Scoring should be recovered by cleanup."""
        sub = self.make_submission()
        sub.status = Submission.SCORING
        sub.created_when = timezone.now() - timedelta(hours=48)
        sub.save(ignore_submission_limit=True)

        submission_status_cleanup()
        sub.refresh_from_db()
        assert sub.status == Submission.FAILED

    def test_cleanup_does_not_touch_recent_non_terminal_submissions(self):
        """Recent submissions in non-terminal states should NOT be cleaned up."""
        for status in [Submission.SUBMITTED, Submission.PREPARING, Submission.SCORING]:
            sub = self.make_submission()
            sub.status = status
            sub.created_when = timezone.now()
            sub.save(ignore_submission_limit=True)

            submission_status_cleanup()
            sub.refresh_from_db()
            assert sub.status == status, f"Recent {status} submission should not be cleaned up"

    def test_cancelling_parent_submission_cancels_all_children(self):
        self.parent_submission = self.make_submission()
        self.parent_submission.has_children = True
        self.parent_submission.save()
        for i in range(2):
            sub = self.make_submission()
            sub.parent = self.parent_submission
            sub.save()

        assert self.parent_submission.status != Submission.FAILED
        for sub in self.parent_submission.children.all():
            assert sub.status != Submission.FAILED

        self.parent_submission.cancel(status=Submission.FAILED)
        self.parent_submission.refresh_from_db()

        assert self.parent_submission.status == Submission.FAILED
        for sub in self.parent_submission.children.all():
            assert sub.status == Submission.FAILED


class PhaseIsActiveTests(SubmissionTestCase):
    """Tests for Phase.is_active"""

    def test_active_when_started_and_no_end_date(self):
        self.phase.start = timezone.now() - timedelta(days=1)
        self.phase.end = None
        assert self.phase.is_active

    def test_not_active_when_not_yet_started_and_no_end_date(self):
        self.phase.start = timezone.now() + timedelta(days=1)
        self.phase.end = None
        assert not self.phase.is_active

    def test_not_active_when_not_yet_started_and_end_date_in_future(self):
        self.phase.start = timezone.now() + timedelta(days=1)
        self.phase.end = timezone.now() + timedelta(days=2)
        assert not self.phase.is_active

    def test_active_when_within_start_and_end_range(self):
        self.phase.start = timezone.now() - timedelta(days=1)
        self.phase.end = timezone.now() + timedelta(days=1)
        assert self.phase.is_active

    def test_not_active_when_end_date_has_passed(self):
        self.phase.start = timezone.now() - timedelta(days=2)
        self.phase.end = timezone.now() - timedelta(days=1)
        assert not self.phase.is_active


class ResubmitTests(SubmissionTestCase):
    def test_resubmit_runs_same_upload_on_current_phase_task(self):
        sub = self.make_submission()

        with mock.patch(
            "competitions.tasks._run_submission.apply_async",
            side_effect=lambda args, **kwargs: _run_submission(*args),
        ):
            with mock.patch("competitions.tasks._send_to_compute_worker"):
                sub.start()

                new_task = TaskFactory()
                self.phase.tasks.set([new_task])
                new_sub = sub.resubmit()

                new_sub.refresh_from_db()
                assert new_sub.pk != sub.pk
                assert new_sub.owner == sub.owner
                assert new_sub.data == sub.data
                assert new_sub.task == new_task
                assert not new_sub.is_specific_task_re_run

                sub.refresh_from_db()
                sub.status = Submission.FINISHED
                sub.save(update_fields=['status'])

                with self.captureOnCommitCallbacks(execute=True):
                    result = sub.re_run()

                assert result is not None
                assert result.pk == sub.pk
                assert result.task == sub.task
