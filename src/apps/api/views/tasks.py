import io
import yaml
import zipfile
from django.core.files.uploadedfile import InMemoryUploadedFile
from collections import defaultdict

from django.db.models import F, Q, Value, BooleanField
from django.db import transaction

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet
from rest_framework.filters import SearchFilter
from django_filters.rest_framework import DjangoFilterBackend

from api.pagination import BasicPagination
from api.serializers import tasks as serializers
from competitions.models import Competition, PhaseTaskInstance
from profiles.models import User
from tasks.models import Task
from datasets.models import Data
from utils.data import pretty_bytes, gb_to_bytes


def collaborator_tasks_filter(user):
    """Tasks the user can edit as a co-organizer: used by a competition created by the task creator, where the user is a collaborator.
    Being a collaborator of a competition created by someone else is not enough, because a competition owner
    can add anyone as a collaborator without their consent"""
    return Q(phases__competition__created_by=F('created_by'), phases__competition__collaborators=user)


def visible_competitions_filter(user):
    """Competitions a user may see listed next to a task: published ones and the ones they organize.
    Why: a public task can be used by someone else's private competition, whose title must not leak"""
    if user.is_superuser:
        return Q()
    return Q(published=True) | Q(created_by=user) | Q(collaborators=user)


# TODO: TaskViewSimple uses simple serializer from tasks, which exists purely for the use of Select2 on phase modal
#   is there a better way to do it using get_serializer_class() method?
class TaskViewSet(ModelViewSet):
    queryset = Task.objects.all()
    serializer_class = serializers.TaskSerializer
    filterset_fields = ('created_by', 'is_public')
    filter_backends = (DjangoFilterBackend, SearchFilter)
    search_fields = ('name', 'description',)
    pagination_class = BasicPagination

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.method == 'GET':
            qs = qs.select_related(
                'input_data',
                'reference_data',
                'ingestion_program',
                'scoring_program'
            ).prefetch_related(
                'solutions',
                'solutions__data'
            )
            # `competition` lists the tasks of one competition, e.g. from the competition editor
            competition = self.request.query_params.get('competition')
            task_filter = Q(created_by=self.request.user) | Q(shared_with=self.request.user)
            # when there is `public` in the query params, it means user has checked on the front-end
            # the Show public tasks checkbox.
            # When a user clicks that public task that may not belong to the user, we want to show
            # the public task to the user and hence we check the `retrieve` action
            # Why competition: the tasks of a competition should all be listed, whatever the checkboxes say
            if self.request.query_params.get('public') or self.action == 'retrieve' or competition:
                task_filter |= Q(is_public=True)
            # `collaborations` is sent when the user checks Show Co-organized Tasks on the front-end
            # retrieve is needed to open the edit form of these tasks
            if self.request.query_params.get('collaborations') or self.action == 'retrieve' or competition:
                task_filter |= collaborator_tasks_filter(self.request.user)
            # Removed the "task validation" process (https://github.com/codalab/codabench/pull/1962)
            # We now always set "validated" to False. The "task validation" was only partly implemented and never used.
            qs = qs.filter(task_filter)
            if competition:
                if not competition.isdigit():
                    raise ValidationError({'competition': 'Must be a competition id'})
                # Only competitions the user can see, so the filter does not tell which public tasks a private competition uses
                visible_competitions = Competition.objects.filter(visible_competitions_filter(self.request.user), pk=competition)
                qs = qs.filter(phases__competition__in=visible_competitions)
            qs = qs.annotate(validated=Value(False, output_field=BooleanField()))
        return qs.order_by('-created_when').distinct()

    def get_serializer_class(self):
        if self.request.method == 'GET':
            if self.action == 'list':
                return serializers.TaskListSerializer
            return serializers.TaskDetailSerializer
        return serializers.TaskSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        qs = self.get_queryset()
        task_ids = qs.values_list('pk', flat=True)

        # Competitions using each task: `used_task_ids` counts them all, `task_competitions` only the visible ones
        visible_competition_ids = set(
            Competition.objects.filter(visible_competitions_filter(self.request.user), phases__tasks__in=task_ids).values_list('pk', flat=True)
        )
        context['used_task_ids'] = set()
        context['task_competitions'] = defaultdict(list)
        task_instances = PhaseTaskInstance.objects.filter(task__in=task_ids).values(
            'task_id', 'phase__competition_id', 'phase__competition__title'
        ).order_by('phase__competition_id').distinct()
        for instance in task_instances:
            context['used_task_ids'].add(instance['task_id'])
            if instance['phase__competition_id'] in visible_competition_ids:
                context['task_competitions'][instance['task_id']].append({
                    'id': instance['phase__competition_id'],
                    'title': instance['phase__competition__title'],
                })

        users = User.objects.filter(shared_tasks__pk__in=task_ids)
        context['shared_with'] = defaultdict(list)
        for user in users.values('username', 'shared_tasks__pk'):
            context['shared_with'][user['shared_tasks__pk']].append(user['username'])

        # Tasks the user can edit as a co-organizer, for the can_edit field
        context['editable_task_ids'] = set(qs.filter(collaborator_tasks_filter(self.request.user)).values_list('pk', flat=True))

        return context

    # Atomic, so the fields cleared below are not lost if the update then fails validation
    @transaction.atomic
    def update(self, request, *args, **kwargs):

        # Get task
        task = self.get_object()

        if not self.can_update(request.user, task):
            raise PermissionDenied("Cannot update a task that is not yours or not used by a competition you organize")

        # Only the owner can share the task or change its visibility
        # The edit form always sends is_public, so only a change of value is refused
        is_owner = request.user == task.created_by or request.user.is_superuser
        if not is_owner and ('shared_with' in request.data or request.data.get('is_public', task.is_public) != task.is_public):
            raise PermissionDenied("Only the task owner can change who the task is shared with or whether it is public")

        # Check if 'is_public' is sent in the data
        # This means that from the front end the update is_public api is calle
        # with `is_public` in the data
        if 'is_public' in request.data:
            # Perform the update using the parent class's update method
            super().update(request, *args, **kwargs)
        else:
            # If the key is not in the request data, set the corresponding field to None
            # No condition for scoring program because a task must have a scoring program
            if "ingestion_program" not in request.data:
                task.ingestion_program = None
            if "input_data" not in request.data:
                task.input_data = None
            if "reference_data" not in request.data:
                task.reference_data = None

            # Save the task to apply the changes
            task.save()
            super().update(request, *args, **kwargs)

        # Fetch the updated task from the database to ensure it reflects all changes
        task.refresh_from_db()

        # Serialize the updated task using TaskDetailSerializer
        task_detail_serializer = serializers.TaskSerializer(task)

        # Return the serialized data as a response
        return Response(task_detail_serializer.data)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        error = self.check_delete_permissions(request, instance)

        if error:
            return Response(
                {'error': error},
                status=status.HTTP_400_BAD_REQUEST
            )

        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=('POST',))
    def delete_many(self, request):
        qs = Task.objects.filter(id__in=request.data)
        errors = {}

        for task in qs:
            error = self.check_delete_permissions(request, task)
            if error:
                errors[task.name] = error

        if not errors:
            qs.delete()

        return Response(
            errors if errors else {'detail': 'Tasks deleted successfully'},
            status=status.HTTP_400_BAD_REQUEST if errors else status.HTTP_200_OK
        )

    @action(detail=False, methods=('POST',))
    def upload_task(self, request):

        """
        This function is used to upload a task. To upload a task, a zip file is created from the components of the task:
            - task.yaml (required)
            - ingestion_program.zip (optional)
            - scoring_program.zip (optional)
            - input_data.zip (optional)
            - reference_data.zip (optional)

        task.yaml has the following structure:
            name: Task Name
            description: Task Description
            is_public: true/false
            input_data:
                key: Your dataset key
            reference_data:
                key: Your dataset key
            scoring_program:
                zip: scoring_program.zip
            ingestion_program:
                zip: ingestion_program.zip

            Note:
             - You can upload a task.yaml file without any other files if you want to create a task from existing datasets/programs using keys
             - You can use a mix of key and zip to upload a task e.g. to use already uploaded input data and reference data but upload new ingestion and scoring programs
             - You can choose to upload all the datasets and programs without using the key

        """

        # Access uploaded file
        uploaded_file = request.FILES.get('file')

        # -----------
        # Check File
        # -----------

        # Check if a file is provided
        if not uploaded_file:
            return Response({"error": "No attached file found, please try again!"}, status=status.HTTP_400_BAD_REQUEST)

        # ------------
        # Check Quota
        # ------------

        # Check if user has enough quota to proceed
        storage_used = float(request.user.get_used_storage_space())
        # User quota is in GB
        quota = float(request.user.quota)
        # Convert user quota to bytes
        quota = gb_to_bytes(quota)
        file_size = uploaded_file.size
        if storage_used + file_size > quota:
            file_size = pretty_bytes(file_size)
            return Response({'error': "Insufficient space! Please free up some space and try again. You can manage your files in the Resources page."}, status=status.HTTP_507_INSUFFICIENT_STORAGE)

        # ----------------------
        # Process Task zip file
        # ----------------------
        try:
            # Process the zip file
            with zipfile.ZipFile(uploaded_file, 'r') as zip_file:

                # ------------------
                # Process yaml file
                # ------------------

                # Check if 'task.yaml' exists
                if 'task.yaml' not in zip_file.namelist():
                    return Response({"error": "task.yaml not found in the zip file"}, status=status.HTTP_400_BAD_REQUEST)

                # Read the task.yaml file
                with zip_file.open('task.yaml') as task_file:
                    try:
                        task_data = yaml.safe_load(task_file)
                    except yaml.YAMLError as e:
                        return Response({"error": f"Error parsing task.yaml: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)

                    # ------------------
                    # Yaml file checks
                    # ------------------

                    # Check if task has a name
                    if "name" not in task_data:
                        return Response({"error": "Missing: name, task must have a name"}, status=status.HTTP_400_BAD_REQUEST)

                    # Check if task has a description
                    if "description" not in task_data:
                        return Response({"error": "Missing: description, task must have a description"}, status=status.HTTP_400_BAD_REQUEST)

                    # Check if task has a scoring program
                    if Data.SCORING_PROGRAM not in task_data:
                        return Response({"error": "Missing: scoring_program, task must have a scoring_program"}, status=status.HTTP_400_BAD_REQUEST)

                    # ------------------------------
                    # Process datasets and programs
                    # ------------------------------

                    # Begin atomic transaction to ensure rollback if any error occurs
                    with transaction.atomic():
                        # Initialize task fields
                        task_kwargs = {
                            'name': task_data.get('name'),
                            'description': task_data.get('description'),
                            'created_by': request.user,
                            'is_public': task_data.get('is_public', False),
                            'ingestion_only_during_scoring': task_data.get('ingestion_only_during_scoring', False),
                        }

                        # Function to create or get dataset from either zip or key
                        # If both key and zip are present, key is used and zip is ignored
                        def create_or_get_data(data_type, data_info):
                            # Process dataset/program if data_info is not empty i.e. provided in the yaml file
                            if data_info:
                                key = data_info.get('key', None)
                                zip_name = data_info.get('zip', None)

                                if key:
                                    # Retrieve dataset by key if provided
                                    try:
                                        return Data.objects.get(key=key, created_by=request.user, type=data_type)
                                    except Data.DoesNotExist:
                                        raise ValueError(f"{data_type} with key '{key}' not found.")
                                elif zip_name:
                                    # Check that the zip file exists in the main zip and create dataset
                                    if zip_name not in zip_file.namelist():
                                        raise ValueError(f"Dataset file '{zip_name}' not found in the uploaded zip file.")
                                    if not zip_name.endswith(".zip"):
                                        raise ValueError(f"Dataset file '{zip_name}' should be a zip file.")
                                    try:
                                        # Createa a new dataset using the zip file for dataset/program
                                        with zip_file.open(zip_name) as data_zip_file:
                                            # Read file content
                                            file_content = data_zip_file.read()

                                            # Get the file size in bytes
                                            file_size = len(file_content)

                                            # Create a BytesIO object for the dataset file
                                            data_file = InMemoryUploadedFile(
                                                file=io.BytesIO(file_content),
                                                field_name='data_file',
                                                name=zip_name,
                                                content_type='application/zip',
                                                size=file_size,
                                                charset=None
                                            )
                                            # Create dataset
                                            dataset = Data.objects.create(
                                                name=zip_name,
                                                created_by=request.user,
                                                data_file=data_file,
                                                type=data_type
                                            )
                                            return dataset
                                    except zipfile.BadZipFile:
                                        raise ValueError(f"{zip_name} is not a valid ZIP file.")
                                    except Exception as e:
                                        raise ValueError(f"Error processing {zip_name}: {str(e)}")

                            # For scoring program key or zip is required because task must have a scoring program
                            if data_type == Data.SCORING_PROGRAM:
                                raise ValueError(f"{data_type} must have either a key or zip")
                            else:
                                return None

                        # Create datasets based on task.yaml contents
                        # Loop over all possible datasets and programs and create or get that dataset.
                        # If a dataset is not provided in the yaml, use None value for it
                        datasets_and_programs = [Data.INGESTION_PROGRAM, Data.SCORING_PROGRAM, Data.INPUT_DATA, Data.REFERENCE_DATA]
                        for dataset in datasets_and_programs:
                            task_kwargs[dataset] = create_or_get_data(data_type=dataset, data_info=task_data.get(dataset, {}))

                        # Create the Task using the task kwrgs created from yaml and datasets/programs
                        task = Task.objects.create(**task_kwargs)

                        # Return a success message
                        return Response({"message": f"Task '{task.name}' created successfully!"}, status=status.HTTP_201_CREATED)

        except ValueError as e:
            # catch all value errors here
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            # catch all other unexpected errors here
            return Response({"error": f"An error occurred while creating the task.\n {e}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def can_update(self, user, task):
        """Creator, superuser, and co-organizers (see collaborator_tasks_filter).
        Lets a co-organizer fix a task in place instead of replacing it, which keeps existing scores comparable.
        Requiring the task creator to have created the competition stops anyone from attaching a task to their own competition to edit it"""
        if user.is_superuser or user == task.created_by:
            return True
        return Task.objects.filter(pk=task.pk).filter(collaborator_tasks_filter(user)).exists()

    # This function allows for multiple errors when deleting multiple objects
    def check_delete_permissions(self, request, task):
        if request.user != task.created_by:
            return "Cannot delete a task that is not yours"
        if task.phases.exists():
            return 'Cannot delete task: task is being used by a phase'
