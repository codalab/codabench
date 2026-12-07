import json
import random
import csv
import uuid
from zipfile import ZipFile
from io import StringIO, BytesIO
from unittest import mock
from django.urls import reverse
from rest_framework.test import APITestCase

from api.serializers.competitions import CompetitionSerializer, CompetitionDetailSerializer
from apps.competitions.tasks import _run_submission, manual_migration
from competitions.models import CompetitionParticipant, Submission, Competition
from factories import UserFactory, CompetitionFactory, CompetitionParticipantFactory, PhaseFactory, LeaderboardFactory, \
    ColumnFactory, SubmissionFactory, SubmissionScoreFactory, TaskFactory, QueueFactory


class CompetitionTests(APITestCase):
    def setUp(self):
        self.creator = UserFactory(username='creator', password='creator')
        self.other_user = UserFactory(username='other_user', password='other')
        self.comp = CompetitionFactory(created_by=self.creator)
        self.leaderboard = LeaderboardFactory()
        PhaseFactory(competition=self.comp, leaderboard=self.leaderboard)
        ColumnFactory(leaderboard=self.leaderboard)

    def _prepare_competition_data(self, url):
        resp = self.client.get(url)
        data = resp.data
        data.pop('id')

        # We don't want to post back the logo url, since it's expecting JSON data with
        # the base64 of the logo in it
        data["logo"] = None
        # Just get the key from the task and pass that instead of the object
        data["phases"][0]["tasks"] = [data["phases"][0]["tasks"][0]["key"]]
        return data

    # TODO: Do we have competition permissions tests?
    # def test_cant_edit_someone_elses_competition?

    def test_adding_organizer_creates_accepted_participant(self):
        self.client.login(username='creator', password='creator')
        url = reverse('competition-detail', kwargs={"pk": self.comp.pk})

        # Get comp data to work with
        data = self._prepare_competition_data(url)

        data["collaborators"] = [self.other_user.pk]

        resp = self.client.put(url, data=json.dumps(data), content_type="application/json")
        assert resp.status_code == 200

        assert CompetitionParticipant.objects.filter(
            user=self.other_user,
            competition=self.comp,
            status=CompetitionParticipant.APPROVED
        ).count() == 1

    def test_adding_organizer_accepts_them_if_they_were_existing_participant(self):
        CompetitionParticipantFactory(
            user=self.other_user,
            competition=self.comp,
            status=CompetitionParticipant.PENDING
        )
        self.client.login(username='creator', password='creator')
        url = reverse('competition-detail', kwargs={"pk": self.comp.pk})

        # Get comp data to work with
        data = self._prepare_competition_data(url)

        data["collaborators"] = [self.other_user.pk]
        resp = self.client.put(url, data=json.dumps(data), content_type="application/json")
        assert resp.status_code == 200
        assert CompetitionParticipant.objects.filter(
            user=self.other_user,
            competition=self.comp,
            status=CompetitionParticipant.APPROVED
        ).count() == 1

    def test_delete_own_competition(self):
        self.client.login(username='creator', password='creator')
        url = reverse('competition-detail', kwargs={"pk": self.comp.pk})
        resp = self.client.delete(url)
        assert resp.status_code == 204
        assert not Competition.objects.filter(pk=self.comp.pk).exists()


class CompetitionDetailTests(APITestCase):
    """
    Tests for the competition detail API: who can access public and private competitions,
    which fields admins and non-admins see, and that the queue only includes its id and name.
    """
    def setUp(self):
        self.creator = UserFactory(username='creator', password='creator')
        self.collaborator = UserFactory(username='collaborator', password='collaborator')
        self.participant = UserFactory(username='participant', password='participant')
        self.pending_participant = UserFactory(username='pending_participant', password='pending_participant')
        self.other_user = UserFactory(username='other_user', password='other_user')
        self.superuser = UserFactory(username='superuser', password='superuser', is_superuser=True, is_staff=True)
        self.queue_owner = UserFactory(username='queue_owner', password='queue_owner')
        # Mock RabbitMQ so saving the queue doesn't create a real vhost; return a fake vhost UUID instead
        with mock.patch('queues.models.rabbit.create_queue') as rabbit_create_queue:
            rabbit_create_queue.return_value = uuid.uuid4()
            self.queue = QueueFactory(owner=self.queue_owner, is_public=True)

        self.public_comp = CompetitionFactory(
            created_by=self.creator, collaborators=[self.collaborator], queue=self.queue, published=True
        )
        self.private_comp = CompetitionFactory(
            created_by=self.creator, collaborators=[self.collaborator], queue=self.queue, published=False
        )
        for comp in (self.public_comp, self.private_comp):
            CompetitionParticipantFactory(user=self.participant, competition=comp, status='approved')
            CompetitionParticipantFactory(user=self.pending_participant, competition=comp, status='pending')
        self.queue_owner_comp = CompetitionFactory(created_by=self.queue_owner, queue=self.queue, published=True)

        # One visible and one hidden leaderboard on the public competition
        self.visible_leaderboard = LeaderboardFactory(hidden=False)
        self.hidden_leaderboard = LeaderboardFactory(hidden=True)
        PhaseFactory(competition=self.public_comp, leaderboard=self.visible_leaderboard)
        PhaseFactory(competition=self.public_comp, leaderboard=self.hidden_leaderboard)

        # None means a logged-out user
        self.admins = [self.creator, self.collaborator, self.superuser]
        self.non_admins = [None, self.participant, self.pending_participant, self.other_user]

    def _get(self, competition, user=None, **params):
        """Request the detail API of `competition` as `user`, or logged out when `user` is None."""
        self.client.logout()
        if user:
            self.client.force_login(user)
        url = reverse('competition-detail', kwargs={"pk": competition.pk})
        return self.client.get(url, params)

    # ---------- Access ----------

    def test_anyone_can_access_public_competition(self):
        """
        Admins, participants, other users and logged-out users request a published competition.
        Expects a 200 response for all of them.
        """
        for user in self.admins + self.non_admins:
            assert self._get(self.public_comp, user).status_code == 200

    def test_organizers_approved_participants_and_superusers_can_access_private_competition(self):
        """
        The creator, a collaborator, an approved participant and a superuser request an unpublished competition.
        Expects a 200 response for all of them.
        """
        for user in [self.creator, self.collaborator, self.participant, self.superuser]:
            assert self._get(self.private_comp, user).status_code == 200

    def test_other_users_cannot_access_private_competition(self):
        """
        A logged-out user, an unrelated user and a pending participant request an unpublished competition
        without a secret key.
        Expects a 404 response for all of them.
        """
        for user in [None, self.other_user, self.pending_participant]:
            assert self._get(self.private_comp, user).status_code == 404

    def test_valid_secret_key_gives_access_to_private_competition(self):
        """
        A logged-out user, an unrelated user and a pending participant request an unpublished competition
        with its secret key.
        Expects a 200 response for all of them.
        """
        for user in [None, self.other_user, self.pending_participant]:
            resp = self._get(self.private_comp, user, secret_key=str(self.private_comp.secret_key))
            assert resp.status_code == 200

    def test_invalid_secret_key_does_not_give_access_to_private_competition(self):
        """
        A logged-out user and an unrelated user request an unpublished competition with a wrong secret key.
        Expects a 404 response for both.
        """
        for user in [None, self.other_user]:
            resp = self._get(self.private_comp, user, secret_key=str(uuid.uuid4()))
            assert resp.status_code == 404

    # ---------- Fields ----------

    def test_admins_see_all_fields(self):
        """
        The creator, a collaborator and a superuser request a published competition.
        Expects every field in the response.
        """
        for user in self.admins:
            resp = self._get(self.public_comp, user)
            assert resp.status_code == 200
            for field in CompetitionDetailSerializer.Meta.fields:
                assert field in resp.data, field

    def test_non_admins_do_not_see_admin_only_fields(self):
        """
        Participants, an unrelated user and a logged-out user request a published competition.
        Expects no admin-only field in the response.
        """
        for user in self.non_admins:
            resp = self._get(self.public_comp, user)
            assert resp.status_code == 200
            for field in CompetitionDetailSerializer.Meta.admin_fields:
                assert field not in resp.data, field

    def test_non_admins_see_fields_used_by_competition_page(self):
        """
        Participants, an unrelated user and a logged-out user request a published competition.
        Expects every field the competition page uses for non-admins in the response.
        """
        # Listed here instead of using Meta.public_fields, so moving one of them to admin_fields fails this test
        fields_used_by_competition_page = [
            'fact_sheet',
            'registration_auto_approve',
            'make_programs_available',
            'make_input_data_available',
            'enable_detailed_results',
            'show_detailed_results_in_submission_panel',
            'show_detailed_results_in_leaderboard',
            'forum',
            'forum_enabled',
        ]
        for user in self.non_admins:
            resp = self._get(self.public_comp, user)
            assert resp.status_code == 200
            for field in fields_used_by_competition_page:
                assert field in resp.data, field

    def test_non_admins_with_secret_key_do_not_see_admin_only_fields(self):
        """
        A logged-out user and an unrelated user open an unpublished competition with its secret key.
        Expects a 200 response without any admin-only field.
        """
        for user in [None, self.other_user]:
            resp = self._get(self.private_comp, user, secret_key=str(self.private_comp.secret_key))
            assert resp.status_code == 200
            for field in CompetitionDetailSerializer.Meta.admin_fields:
                assert field not in resp.data, field

    def test_admins_see_hidden_leaderboards(self):
        """
        The creator, a collaborator and a superuser request a competition with a visible and a hidden leaderboard.
        Expects both leaderboards in the response.
        """
        for user in self.admins:
            resp = self._get(self.public_comp, user)
            leaderboard_ids = {lb['id'] for lb in resp.data['leaderboards']}
            assert leaderboard_ids == {self.visible_leaderboard.id, self.hidden_leaderboard.id}

    def test_non_admins_do_not_see_hidden_leaderboards(self):
        """
        Participants, an unrelated user and a logged-out user request a competition
        with a visible and a hidden leaderboard.
        Expects only the visible leaderboard in the response.
        """
        for user in self.non_admins:
            resp = self._get(self.public_comp, user)
            leaderboard_ids = {lb['id'] for lb in resp.data['leaderboards']}
            assert leaderboard_ids == {self.visible_leaderboard.id}

    # ---------- Queue ----------

    def test_admins_see_only_queue_id_and_name(self):
        """
        The creator and a collaborator (neither owns the queue) and a superuser request a competition
        that uses someone else's queue.
        Expects the queue to have only id and name.
        """
        for user in self.admins:
            resp = self._get(self.public_comp, user)
            assert resp.status_code == 200
            assert resp.data['queue'] == {'id': self.queue.id, 'name': self.queue.name}

    def test_queue_owner_sees_only_queue_id_and_name_on_own_competition(self):
        """
        The queue owner requests the detail API of their own competition that uses their queue.
        Expects the queue to have only id and name.
        Queue owners can get the broker URL from the queues API instead.
        """
        resp = self._get(self.queue_owner_comp, self.queue_owner)
        assert resp.status_code == 200
        assert resp.data['queue'] == {'id': self.queue.id, 'name': self.queue.name}

    def test_non_admins_do_not_see_queue(self):
        """
        Participants, an unrelated user and a logged-out user request a competition that uses a queue.
        Expects no queue field in the response.
        """
        for user in self.non_admins:
            resp = self._get(self.public_comp, user)
            assert resp.status_code == 200
            assert 'queue' not in resp.data

    def test_admins_see_null_queue_when_competition_has_no_queue(self):
        """
        The creator requests a competition that doesn't use a custom queue.
        Expects the queue field to be None.
        """
        comp = CompetitionFactory(created_by=self.creator, queue=None, published=True)
        resp = self._get(comp, self.creator)
        assert resp.status_code == 200
        assert resp.data['queue'] is None


class CompetitionListTests(APITestCase):
    def setUp(self):
        self.user = UserFactory(username='user', password='user')
        self.client.force_authenticate(user=self.user)

    def test_list_endpoint_is_paginated(self):
        # Create 3 competitions organized by the user
        for _ in range(3):
            CompetitionFactory(created_by=self.user)

        url = reverse('competition-list')
        response = self.client.get(url, {'mine': 'true', 'type': 'any', 'page_size': 2})

        assert response.status_code == 200
        assert set(response.data.keys()) == {'next', 'previous', 'count', 'page_size', 'results'}
        assert response.data['count'] == 3
        assert len(response.data['results']) == 2
        assert response.data['next'] is not None
        assert response.data['previous'] is None

    def test_participating_in_excludes_organized_competitions(self):
        # Competition the user organizes: they're auto-added as an approved participant
        # under the hood (see Competition.save()), but this should NOT show up as "participating"
        organized = CompetitionFactory(created_by=self.user)

        # Competition the user genuinely participates in
        other_creator = UserFactory(username='other_creator', password='other')
        participated = CompetitionFactory(created_by=other_creator, published=True)
        CompetitionParticipantFactory(user=self.user, competition=participated, status='approved')

        url = reverse('competition-list')
        response = self.client.get(url, {'participating_in': 'true'})

        assert response.status_code == 200
        returned_ids = [c['id'] for c in response.data['results']]
        assert participated.id in returned_ids
        assert organized.id not in returned_ids

    def test_mine_returns_organized_competitions(self):
        # Sanity check that the "organizing" filter is unaffected by the participating_in fix
        organized = CompetitionFactory(created_by=self.user)

        other_creator = UserFactory(username='other_creator', password='other')
        participated = CompetitionFactory(created_by=other_creator, published=True)
        CompetitionParticipantFactory(user=self.user, competition=participated, status='approved')

        url = reverse('competition-list')
        response = self.client.get(url, {'mine': 'true', 'type': 'any'})

        assert response.status_code == 200
        returned_ids = [c['id'] for c in response.data['results']]
        assert organized.id in returned_ids
        assert participated.id not in returned_ids


class PhaseMigrationTests(APITestCase):
    def setUp(self):
        self.creator = UserFactory(username='creator', password='creator')
        self.other_user = UserFactory(username='other_user', password='other')
        self.comp = CompetitionFactory(created_by=self.creator)
        self.leaderboard = LeaderboardFactory()
        self.phase_1 = PhaseFactory(competition=self.comp, leaderboard=self.leaderboard, index=0)
        self.phase_2 = PhaseFactory(competition=self.comp, leaderboard=self.leaderboard, index=1)
        ColumnFactory(leaderboard=self.leaderboard)

    def test_manual_migration_checks_permissions_must_be_collaborator_to_migrate(self):
        self.client.login(username='other_user', password='other')

        url = reverse('phases-manually_migrate', kwargs={"pk": self.phase_1.pk})
        resp = self.client.post(url)
        assert resp.status_code == 403
        assert resp.data["detail"] == "You do not have administrative permissions for this competition"

        # add user as a collaborator and check they can do it
        self.comp.collaborators.add(self.other_user)
        resp = self.client.post(url)
        assert resp.status_code == 200

    from competitions.tasks import manual_migration

    def test_manual_migration_makes_submissions_from_one_phase_in_another(self):
        self.client.login(username='creator', password='creator')

        for _ in range(5):
            SubmissionFactory(
                owner=self.creator,
                phase=self.phase_1,
                status=Submission.FINISHED,
                leaderboard=self.leaderboard,
            )

        assert self.phase_1.submissions.count() == 5
        assert self.phase_2.submissions.count() == 0

        # Execute the Celery task synchronously instead of enqueueing it.
        with (
            mock.patch("competitions.tasks.run_submission") as run_submission_mock,
            mock.patch(
                "competitions.tasks.manual_migration.apply_async",
                side_effect=lambda args: manual_migration(*args),
            ),
        ):
            url = reverse(
                'phases-manually_migrate',
                kwargs={"pk": self.phase_1.pk},
            )
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(url)

            assert resp.status_code == 200
            assert run_submission_mock.call_count == 5

        self.phase_2.refresh_from_db()
        assert self.phase_1.submissions.count() == 5
        assert self.phase_2.submissions.count() == 5

    def test_manual_migration_ignores_cancelled_and_deleted_children(self):
        self.client.login(username="creator", password="creator")

        source_tasks = [TaskFactory() for _ in range(3)]
        dest_tasks = [TaskFactory() for _ in range(3)]

        self.phase_1.tasks.add(*source_tasks)
        self.phase_2.tasks.add(*dest_tasks)

        parent = SubmissionFactory(
            owner=self.creator,
            phase=self.phase_1,
            has_children=True,
            status=Submission.FINISHED,
            task=None,
            leaderboard=self.leaderboard,
        )

        # Only the first child should be migrated:
        # - first: FINISHED and not deleted -> migrated
        # - second: CANCELLED -> ignored
        # - third: FINISHED but soft-deleted -> ignored
        for task, status, deleted in zip(
            source_tasks,
            [
                Submission.FINISHED,
                Submission.CANCELLED,
                Submission.FINISHED,
            ],
            [
                False,
                False,
                True,
            ],
        ):
            SubmissionFactory(
                owner=self.creator,
                phase=self.phase_1,
                parent=parent,
                status=status,
                task=task,
                is_soft_deleted=deleted,
            )

        # Execute the asynchronous migration task synchronously.
        with mock.patch(
            "competitions.tasks.manual_migration.apply_async",
            side_effect=lambda args, **kwargs: manual_migration(*args),
        ):
            # Execute the submission task synchronously as well.
            with mock.patch(
                "competitions.tasks._run_submission.apply_async",
                side_effect=lambda args, **kwargs: _run_submission(*args),
            ):
                with mock.patch("competitions.tasks._send_to_compute_worker"):
                    resp = self.client.post(
                        reverse(
                            "phases-manually_migrate",
                            kwargs={"pk": self.phase_1.pk},
                        )
                    )

        assert resp.status_code == 200

        children = self.phase_2.submissions.filter(
            parent__isnull=False,
            is_soft_deleted=False,
        )

        assert children.count() == 1
        assert children.first().task == dest_tasks[0]


class CompetitionResultDatatypesTests(APITestCase):
    def setUp(self):
        self.creator = UserFactory(username='creator2', password='creator2')
        self.client.login(username='creator2', password='creator2')
        self.comp = CompetitionFactory(created_by=self.creator)
        self.leaderboard = LeaderboardFactory(primary_index=0)
        self.phases = []
        for i in range(2):
            self.phases.append(PhaseFactory(leaderboard=self.leaderboard, leaderboard_id=self.leaderboard.id,
                                            competition=self.comp, index=0))
        self.column_title_to_id = {}

        self.users = [self.creator]
        for standard_users in range(3):
            user = UserFactory()
            self.users.append(user)

        self.user_keys = set()
        self.columns = []
        self.tasks = []
        for i in range(2):
            column = ColumnFactory(leaderboard=self.leaderboard, index=i)
            self.columns.append(column)
            self.column_title_to_id.update({column.title: column.id})
            task = TaskFactory()
            self.tasks.append(task)
        for user in self.users:
            for phase in self.phases:
                parent_sub = SubmissionFactory(owner=user, phase=phase, leaderboard=self.leaderboard)
                self.user_keys.add(f'{user.username}-{parent_sub.id}')
                for task in self.tasks:
                    phase.tasks.add(task)
                    submission = SubmissionFactory(parent=parent_sub, task=task)
                    for col in self.columns:
                        submission.scores.add(SubmissionScoreFactory(column=col))

    def test_get_competition_leaderboard_as_json(self):
        # gets makes sure to get JSON response and that it has all leaderboards and users
        url = reverse('competition-results', kwargs={"pk": self.comp.id})[0:-1] + '.json'
        response = self.client.get(url, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 200)
        content = json.loads(response.content)

        response_titles = set()
        response_users = set()
        for key in content.keys():
            title, id = key.rsplit("(", 1)
            response_titles.add(title)
            for user in content[key].keys():
                response_users.add(user)
        assert self.user_keys == response_users

        response_title = str(list(response_titles)[0]).split(' ')[0]
        assert self.leaderboard.title in response_title

    def test_get_competition_leaderboard_by_id_as_json(self):
        # Make sure when getting leaderboard by id you get exactly one leaderboard with matching title
        phase_choice = random.choice(self.phases)
        url = reverse('competition-results', kwargs={"pk": self.comp.id})[0:-1] + f'.json?phase={phase_choice.id}'
        response = self.client.get(url, HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 200)
        content = json.loads(response.content)

        response_title = list(content.keys())
        assert len(response_title) == 1
        assert response_title[0] == f'{self.leaderboard.title} - {phase_choice.name}({phase_choice.id})'

    def test_get_competition_leaderboard_by_id_as_csv(self):
        phase_choice = random.choice(self.phases).id
        url = reverse('competition-results', kwargs={"pk": self.comp.id})[0:-1] + f'.csv?phase={phase_choice}'
        response = self.client.get(url, HTTP_ACCEPT='text/csv')
        self.assertEqual(response.status_code, 200)

        content = response.content.decode('utf-8')
        csv_reader = csv.reader(StringIO(content))
        csv_header = list(csv_reader)[0]
        csv_header.pop(0)

        for task in self.tasks:
            for column in self.columns:
                assert f'{task.name}({task.id})-{column.title}' in csv_header

    def test_get_competition_leaderboard_as_zip(self):
        url = reverse('competition-results', kwargs={"pk": self.comp.id})[0:-1] + '.zip'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        assert response['content-type'] == 'application/x-zip-compressed'
        assert response['Content-Disposition'] == f'attachment; filename={self.comp.title}.zip'

        with BytesIO(response.content) as file:
            zipped_file = ZipFile(file, 'r')
            self.assertIsNone(zipped_file.testzip())
            for phase in self.phases:
                self.assertIn(f'{self.leaderboard.title} - {phase.name}({phase.id}).csv', zipped_file.namelist())


class CompetitionResultsHiddenColumnTests(APITestCase):
    """
    The results export is for the competition admins: it includes the hidden
    columns, and `all_submissions=true` lists every finished submission of the
    phase, on the leaderboard or not, with its creation date.
    """

    def setUp(self):
        self.creator = UserFactory(username='rhc_creator', password='test')
        self.participant = UserFactory(username='rhc_participant', password='test')
        self.comp = CompetitionFactory(created_by=self.creator)
        self.leaderboard = LeaderboardFactory(primary_index=0)
        self.task = TaskFactory()
        self.phase = PhaseFactory(competition=self.comp, leaderboard=self.leaderboard, tasks=[self.task])
        self.visible_column = ColumnFactory(leaderboard=self.leaderboard, index=0, key='visible_col', title='Visible')
        self.hidden_column = ColumnFactory(
            leaderboard=self.leaderboard, index=1, key='hidden_col', title='Hidden', hidden=True)

        self.on_leaderboard = self.make_submission(leaderboard=self.leaderboard)
        self.off_leaderboard = self.make_submission(leaderboard=None)
        SubmissionFactory(owner=self.participant, phase=self.phase, task=self.task, status=Submission.FAILED)

    def make_submission(self, leaderboard):
        submission = SubmissionFactory(
            owner=self.participant, phase=self.phase, task=self.task, leaderboard=leaderboard,
            status=Submission.FINISHED)
        SubmissionScoreFactory(submissions=[submission], column=self.visible_column)
        SubmissionScoreFactory(submissions=[submission], column=self.hidden_column)
        return submission

    def get_rows(self, **params):
        self.client.force_login(self.creator)
        url = reverse('competition-results', kwargs={"pk": self.comp.id})[0:-1] + '.json'
        resp = self.client.get(url, {'phase': self.phase.id, **params})
        assert resp.status_code == 200
        (rows,) = json.loads(resp.content).values()
        return rows

    def row_key(self, submission):
        return f'{self.participant.username}-{submission.id}'

    def test_results_include_hidden_column(self):
        rows = self.get_rows()
        assert list(rows) == [self.row_key(self.on_leaderboard)]
        hidden_score = self.on_leaderboard.scores.get(column=self.hidden_column).score
        column_title = f'{self.task.name}({self.task.id})-{self.hidden_column.title}'
        assert float(rows[self.row_key(self.on_leaderboard)][column_title]) == float(hidden_score)

    def test_results_of_all_finished_submissions(self):
        rows = self.get_rows(all_submissions='true')
        assert set(rows) == {self.row_key(self.on_leaderboard), self.row_key(self.off_leaderboard)}
        assert rows[self.row_key(self.on_leaderboard)]['on_leaderboard'] is True
        assert rows[self.row_key(self.off_leaderboard)]['on_leaderboard'] is False
        assert all(row['created_when'] for row in rows.values())


class TestCompetitionFactSheets(APITestCase):
    def setUp(self):
        self.leaderboard = LeaderboardFactory()
        self.phase = PhaseFactory()
        self.phase.leaderboard = self.leaderboard
        self.phase.save()
        self.competition = CompetitionFactory()
        self.competition.phases.add(self.phase)
        self.competition.save()
        self.competition_data = CompetitionSerializer(self.competition).data
        self.competition_data['logo'] = None
        self.competition_fact_sheet = {
            "bool_question": {
                "key": "bool_question",
                "type": "checkbox",
                "title": "boolean",
                "selection": [True, False],
                "is_required": "false",
                "is_on_leaderboard": "false"
            },
            "text_question": {
                "key": "text_question",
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
                "key": "selection",
                "type": "select",
                "title": "selection",
                "selection": ["", "v1", "v2", "v3"],
                "is_required": "false",
                "is_on_leaderboard": "true"
            }
        }

    def test_competition_fact_sheet_working(self):
        new_comp_data = self.competition_data
        new_comp_data['fact_sheet'] = self.competition_fact_sheet
        competition_serializer = CompetitionSerializer(instance=self.competition, data=new_comp_data)
        assert competition_serializer.is_valid(raise_exception=True)
        comp = competition_serializer.save()
        assert comp.fact_sheet == self.competition_fact_sheet

    def test_competition_fact_sheet_with_missing_values(self):
        new_comp_data = self.competition_data
        new_comp_data['fact_sheet'] = {
            "boolean": {
                "key": "boolean",
                "type": "checkbox",
                "title": "boolean",
                "selection": [True, False],
                "is_required": "false",
            }
        }
        competition_serializer = CompetitionSerializer(data=new_comp_data)
        assert not competition_serializer.is_valid()

    def test_competition_fact_sheet_with_mismatched_keys(self):
        new_comp_data = self.competition_data
        new_comp_data['fact_sheet'] = {
            "key_value1": {
                "key": "different_key_value",
                "type": "checkbox",
                "title": "boolean",
                "selection": [True, False],
                "is_required": "false",
                "is_on_leaderboard": "false"
            }
        }
        competition_serializer = CompetitionSerializer(data=new_comp_data)
        assert not competition_serializer.is_valid()

    def test_competition_fact_sheet_bad_question_type(self):
        new_comp_data = self.competition_data
        new_comp_data['fact_sheet'] = {
            "text_required": {
                "key": "text_required",
                "type": "invalid_question",
                "title": "text",
                "selection": "",
                "is_required": "true",
                "is_on_leaderboard": "false"
            },
        }
        competition_serializer = CompetitionSerializer(data=new_comp_data)
        assert not competition_serializer.is_valid()
