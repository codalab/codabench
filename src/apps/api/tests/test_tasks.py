import os
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework import status

from factories import UserFactory, DataFactory, TaskFactory, PhaseFactory, CompetitionFactory

# Removed this test because of the changes of this PR : https://github.com/codalab/codabench/pull/1963
# class TestTasks(APITestCase):
#    def test_task_shown_as_validated_properly(self):
#        user = UserFactory(username='test')
#        solution = SolutionFactory(md5="12345")
#        task = TaskFactory(created_by=user, solutions=[solution])
#        competition = CompetitionFactory(created_by=user)
#        phase = PhaseFactory(competition=competition, tasks=[task])
#        submission = SubmissionFactory(md5="12345", phase=phase, status=Submission.FINISHED)
#        url = reverse('task-detail', kwargs={'pk': task.id})
#        self.client.login(username=user.username, password='test')

#        # task should be validated because we have a successful submission matching
#        # our solution
#        resp = self.client.get(url)
#        assert resp.status_code == 200
#        assert resp.data["validated"]

#        # make submission anything but Submission.FINISHED, task -> invalidated
#        submission.status = Submission.FAILED
#        submission.save()
#        resp = self.client.get(url)
#        assert resp.status_code == 200
#        assert not resp.data["validated"]

#        # make submission Submission.Finished, task -> re-validated
#        submission.status = Submission.FINISHED
#        submission.save()
#        resp = self.client.get(url)
#        assert resp.status_code == 200
#        assert resp.data["validated"]

#        # delete submission, task -> re-invalidated
#        submission.delete()
#        resp = self.client.get(url)
#        assert resp.status_code == 200
#        assert not resp.data["validated"]

#        # make submission with different Sha -> still invalid
#        SubmissionFactory(md5="different", phase=phase, status=Submission.FINISHED)
#        resp = self.client.get(url)
#        assert resp.status_code == 200
#        assert not resp.data["validated"]


class TestUploadTask(APITestCase):
    def setUp(self):
        self.user = UserFactory(username='user', password='password')
        self.user_low_quota = UserFactory(username='user_low_quota', password='password_low_quota', quota=0)
        self.user2 = UserFactory(username='user2', password='password2')

        uuid1 = "96187a93-94ea-40a1-b394-af2e7e3edb2e"
        uuid2 = "a0f80316-8c46-4c04-a5d4-6184904bdb69"
        uuid3 = "6c3e6dde-d0fa-4c22-af66-030187dbfd4f"
        uuid4 = "c4179c3f-498c-486a-8ac5-1e194036a3ed"
        uuid5 = "f861a11c-36cb-4907-9f82-4aa609b4e822"

        self.ingestion_program = DataFactory(created_by=self.user, type='ingestion_program', key=uuid1)
        self.scoring_program = DataFactory(created_by=self.user, type='scoring_program', key=uuid2)
        self.input_data = DataFactory(created_by=self.user, type='input_data', key=uuid3)
        self.reference_data = DataFactory(created_by=self.user, type='reference_data', key=uuid4)

        self.ingestion_program_from_user2 = DataFactory(created_by=self.user2, type='ingestion_program', key=uuid5)

    def test_file_not_uploaded(self):
        self.client.login(username=self.user.username, password='password')

        response = self.client.post(reverse('tasks:upload_task'), {}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "No attached file found, please try again!" == response.data['error']

    def test_quota_not_enough(self):
        self.client.login(username=self.user_low_quota.username, password='password_low_quota')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'valid_task_with_files.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_507_INSUFFICIENT_STORAGE
        assert "Insufficient space! Please free up some space and try again. You can manage your files in the Resources page." == response.data['error']

    def test_yaml_not_found_in_zip(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'no_yaml.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "task.yaml not found in the zip file" == response.data['error']

    def test_yaml_cannot_be_parsed(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'invalid_yaml.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Error parsing task.yaml:" in response.data['error']

    def test_yaml_missing_name(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'missing_name.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Missing: name, task must have a name" == response.data['error']

    def test_yaml_missing_description(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'missing_description.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Missing: description, task must have a description" == response.data['error']

    def test_yaml_missing_scoring_program(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'missing_scoring_program.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Missing: scoring_program, task must have a scoring_program" == response.data['error']

    def test_dataset_not_belongs_to_user(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'invalid_ingestion_key.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "ingestion_program with key 'f861a11c-36cb-4907-9f82-4aa609b4e822' not found." == response.data['error']

    def test_missing_key_and_zip_for_scoring_program(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'scoring_program_missing_key_and_zip.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "scoring_program must have either a key or zip" == response.data['error']

    def test_dataset_file_missing_in_zip(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'missing_ingestion_zip.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Dataset file 'iris-ingestion-program.zip' not found in the uploaded zip file." == response.data['error']

    def test_dataset_file_not_zip(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'invalid_ingestion_zip.zip')
        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Dataset file 'iris-ingestion-program.txt' should be a zip file." == response.data['error']

    def test_task_created_successfully_with_keys(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'valid_task_with_keys.zip')

        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_201_CREATED
        assert "Task 'Iris Task' created successfully!" == response.data['message']

    def test_task_created_successfully_with_zips(self):
        self.client.login(username=self.user.username, password='password')

        file_path = os.path.join(os.path.dirname(__file__), 'upload_task_test_files', 'valid_task_with_files.zip')

        with open(file_path, 'rb') as zip_file:
            response = self.client.post(reverse('tasks:upload_task'), {'file': zip_file}, format='multipart')
        assert response.status_code == status.HTTP_201_CREATED
        assert "Task 'Iris Task' created successfully!" == response.data['message']


class TestUpdateTaskPermissions(APITestCase):
    def setUp(self):
        self.owner = UserFactory()
        self.collaborator = UserFactory()
        self.stranger = UserFactory()
        self.task = TaskFactory(created_by=self.owner)
        self.scoring_program = DataFactory(created_by=self.owner, type='scoring_program')
        competition = CompetitionFactory(created_by=self.owner, collaborators=[self.collaborator])
        PhaseFactory(competition=competition, tasks=[self.task])

    def update_task(self, user, **extra):
        self.client.force_login(user)
        return self.client.put(
            reverse('task-detail', kwargs={'pk': self.task.pk}),
            {'name': 'Updated', 'description': self.task.description, 'scoring_program': self.scoring_program.key, **extra},
            format='json',
        )

    def test_competition_collaborator_can_update_task_used_by_the_competition(self):
        """A co-organizer must be able to fix a task in place instead of replacing it and losing existing scores"""
        resp = self.update_task(self.collaborator)
        assert resp.status_code == status.HTTP_200_OK
        self.task.refresh_from_db()
        assert self.task.name == 'Updated'

    def test_user_who_is_not_organizer_cannot_update_task(self):
        resp = self.update_task(self.stranger)
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        self.task.refresh_from_db()
        assert self.task.name != 'Updated'

    def test_user_cannot_update_task_by_attaching_it_to_their_own_competition(self):
        """Otherwise anyone could edit a public task (scoring program, reference data) of another competition"""
        competition = CompetitionFactory(created_by=self.stranger)
        PhaseFactory(competition=competition, tasks=[self.task])
        resp = self.update_task(self.stranger)
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        self.task.refresh_from_db()
        assert self.task.name != 'Updated'

    def test_user_cannot_update_task_by_adding_its_creator_as_collaborator_of_their_competition(self):
        """Collaborators can be added without their consent, so this must not grant edit rights"""
        competition = CompetitionFactory(created_by=self.stranger, collaborators=[self.owner])
        PhaseFactory(competition=competition, tasks=[self.task])
        resp = self.update_task(self.stranger)
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        self.task.refresh_from_db()
        assert self.task.name != 'Updated'

    def test_user_the_task_is_shared_with_cannot_update_task(self):
        """Sharing a task lets a user see and reuse it, not edit it"""
        self.task.shared_with.add(self.stranger)
        resp = self.update_task(self.stranger)
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    def test_collaborator_cannot_change_is_public_or_shared_with(self):
        assert self.update_task(self.collaborator, is_public=not self.task.is_public).status_code == status.HTTP_403_FORBIDDEN
        assert self.update_task(self.collaborator, shared_with=[self.stranger.pk]).status_code == status.HTTP_403_FORBIDDEN
        self.task.refresh_from_db()
        assert self.task.name != 'Updated'
        assert not self.task.shared_with.exists()
        # The edit form always sends the current is_public value
        assert self.update_task(self.collaborator, is_public=self.task.is_public).status_code == status.HTTP_200_OK

    def test_collaborator_cannot_delete_task(self):
        self.client.force_login(self.collaborator)
        resp = self.client.delete(reverse('task-detail', kwargs={'pk': self.task.pk}))
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert resp.data['error'] == 'Cannot delete a task that is not yours'
        self.task.refresh_from_db()

    def list_tasks(self, user, **params):
        self.client.force_login(user)
        resp = self.client.get(reverse('task-list'), params)
        assert resp.status_code == status.HTTP_200_OK
        return {task['id']: task for task in resp.data['results']}

    def test_collaborator_sees_editable_task_only_when_asking_for_collaborations(self):
        assert self.task.pk not in self.list_tasks(self.collaborator)
        tasks = self.list_tasks(self.collaborator, collaborations=True)
        assert tasks[self.task.pk]['can_edit'] is True
        # The owner sees their task as editable too, with or without the filter
        assert self.list_tasks(self.owner)[self.task.pk]['can_edit'] is True

    def test_collaborator_can_open_editable_task(self):
        self.client.force_login(self.collaborator)
        resp = self.client.get(reverse('task-detail', kwargs={'pk': self.task.pk}))
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data['can_edit'] is True

    def test_task_not_listed_for_competition_owner_who_added_task_creator_as_collaborator(self):
        competition = CompetitionFactory(created_by=self.stranger, collaborators=[self.owner])
        PhaseFactory(competition=competition, tasks=[self.task])
        assert self.task.pk not in self.list_tasks(self.stranger, collaborations=True)

    def test_public_task_is_not_editable_by_other_users(self):
        self.task.is_public = True
        self.task.save()
        assert self.list_tasks(self.stranger, public=True)[self.task.pk]['can_edit'] is False


class TestTaskCompetitions(APITestCase):
    def setUp(self):
        self.owner = UserFactory()
        self.collaborator = UserFactory()
        self.stranger = UserFactory()
        self.task = TaskFactory(created_by=self.owner)
        TaskFactory(created_by=self.owner)
        self.competition = CompetitionFactory(created_by=self.owner, collaborators=[self.collaborator], published=False)
        PhaseFactory(competition=self.competition, tasks=[self.task])

    def list_tasks(self, user, **params):
        self.client.force_login(user)
        resp = self.client.get(reverse('task-list'), params)
        assert resp.status_code == status.HTTP_200_OK
        return {task['id']: task for task in resp.data['results']}

    def test_competition_filter_lists_tasks_of_the_competition(self):
        assert set(self.list_tasks(self.owner, competition=self.competition.pk)) == {self.task.pk}
        # Without the Show Co-organized Tasks checkbox, so the link from the competition editor always works
        tasks = self.list_tasks(self.collaborator, competition=self.competition.pk)
        assert tasks[self.task.pk]['competitions'] == [{'id': self.competition.pk, 'title': self.competition.title}]

    def test_private_competition_is_not_revealed(self):
        """A public task can be used by someone else's private competition, whose title must not leak"""
        self.task.is_public = True
        self.task.save()
        assert self.list_tasks(self.stranger, competition=self.competition.pk) == {}
        task = self.list_tasks(self.stranger, public=True)[self.task.pk]
        assert task['competitions'] == []
        assert task['is_used_in_competitions'] is True


class TestTaskContentUpdatedWhen(APITestCase):
    """content_updated_when only moves when a change affects how submissions are run"""
    def setUp(self):
        self.owner = UserFactory()
        self.scoring_program = DataFactory(created_by=self.owner, type='scoring_program')
        self.task = TaskFactory(created_by=self.owner, scoring_program=self.scoring_program)

    def update_task(self, **data):
        self.client.force_login(self.owner)
        resp = self.client.put(
            reverse('task-detail', kwargs={'pk': self.task.pk}),
            {'name': self.task.name, 'is_public': False, 'scoring_program': self.scoring_program.key, **data},
            format='json',
        )
        assert resp.status_code == status.HTTP_200_OK
        self.task.refresh_from_db()

    def test_new_task_has_no_content_update(self):
        assert self.task.content_updated_when is None

    def test_renaming_task_does_not_set_content_updated_when(self):
        self.update_task(name='Renamed', description='New description')
        assert self.task.name == 'Renamed'
        assert self.task.content_updated_when is None

    def test_changing_scoring_program_sets_content_updated_when(self):
        new_program = DataFactory(created_by=self.owner, type='scoring_program')
        self.update_task(scoring_program=new_program.key)
        assert self.task.scoring_program == new_program
        assert self.task.content_updated_when is not None

    def test_changing_ingestion_mode_sets_content_updated_when(self):
        self.task.ingestion_only_during_scoring = True
        self.task.save(update_fields=['ingestion_only_during_scoring'])
        self.task.refresh_from_db()
        assert self.task.content_updated_when is not None
