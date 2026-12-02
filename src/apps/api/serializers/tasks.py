import logging

from drf_writable_nested import WritableNestedModelSerializer
from rest_framework import serializers
from api.mixins import DefaultUserCreateMixin
from api.serializers.datasets import DataDetailSerializer, DataSimpleSerializer
from competitions.models import PhaseTaskInstance, Phase
from datasets.models import Data
from tasks.models import Task, Solution
from competitions.models import CompetitionCreationTaskStatus, CompetitionDump

logger = logging.getLogger(__name__)


class SolutionSerializer(WritableNestedModelSerializer):
    tasks = serializers.SlugRelatedField(queryset=Task.objects.all(), required=False, allow_null=True, slug_field='key', many=True)
    data = serializers.SlugRelatedField(queryset=Data.objects.all(), required=False, allow_null=True, slug_field='key')
    size = serializers.SerializerMethodField()

    class Meta:
        model = Solution
        fields = [
            'name',
            'description',
            'key',
            'tasks',
            'data',
            'md5',
            'size',
        ]

    def get_size(self, instance):
        try:
            return instance.data.file_size
        except AttributeError:
            logger.info("This solution has no data associated with it...might be a test")
            return None


class SolutionListSerializer(serializers.ModelSerializer):
    data = DataDetailSerializer()

    class Meta:
        model = Solution
        fields = (
            'name',
            'data'
        )


class TaskSerializer(DefaultUserCreateMixin, WritableNestedModelSerializer):

    input_data = serializers.SlugRelatedField(queryset=Data.objects.all(), required=False, allow_null=True, slug_field='key')
    ingestion_program = serializers.SlugRelatedField(queryset=Data.objects.all(), required=False, allow_null=True, slug_field='key')
    reference_data = serializers.SlugRelatedField(queryset=Data.objects.all(), required=False, allow_null=True, slug_field='key')
    scoring_program = serializers.SlugRelatedField(queryset=Data.objects.all(), required=False, allow_null=True, slug_field='key')
    validated = serializers.SerializerMethodField()

    class Meta:
        model = Task
        user_field = 'created_by'
        fields = (
            'id',
            'name',
            'description',
            'key',
            'created_by',
            'created_when',
            'is_public',
            'ingestion_only_during_scoring',
            'validated',

            # Data pieces
            'input_data',
            'ingestion_program',
            'reference_data',
            'scoring_program',
            'shared_with',
        )
        read_only_fields = (
            'created_by',
        )

    def get_validated(self, instance):
        # We should get the results of TaskViewSet's evaluation
        # for whether a task is validated or not vs just whether
        # or not the attribute 'validated' exists...it could be false.
        return getattr(instance, 'validated', False)


def can_edit_task(context, task):
    """Same rule as TaskViewSet.can_update, using the editable task ids computed once by the view"""
    user = context['request'].user
    return user.is_superuser or task.created_by_id == user.id or task.pk in context['editable_task_ids']


class TaskDetailSerializer(WritableNestedModelSerializer):
    created_by = serializers.CharField(source='created_by.username', read_only=True)
    owner_display_name = serializers.SerializerMethodField()
    input_data = DataSimpleSerializer(read_only=True)
    ingestion_program = DataSimpleSerializer(read_only=True)
    reference_data = DataSimpleSerializer(read_only=True)
    scoring_program = DataSimpleSerializer(read_only=True)
    solutions = SolutionSerializer(many=True, required=False, read_only=True)
    validated = serializers.SerializerMethodField(required=False)
    shared_with = serializers.SerializerMethodField()
    competitions = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = (
            'id',
            'name',
            'description',
            'created_by',
            'owner_display_name',
            'created_when',
            'is_public',
            'validated',
            'shared_with',
            'competitions',
            'can_edit',

            # Data pieces
            'input_data',
            'ingestion_program',
            'reference_data',
            'scoring_program',
            'solutions',
        )

    def get_validated(self, instance):
        # We should get the results of TaskViewSet's evaluation
        # for whether a task is validated or not vs just whether
        # or not the attribute 'validated' exists...it could be false.
        return getattr(instance, 'validated', False)

    def get_competitions(self, instance):
        # Competitions using this task that the user can see, computed by the view
        return self.context['task_competitions'][instance.pk]

    def get_shared_with(self, instance):
        # Fetch the users with whom the task is shared
        shared_users = instance.shared_with.all()
        return [user.username for user in shared_users]

    def get_can_edit(self, instance):
        return can_edit_task(self.context, instance)

    def get_owner_display_name(self, instance):
        # Get the user's display name if not None, otherwise return username
        return instance.created_by.display_name if instance.created_by.display_name else instance.created_by.username


class TaskListSerializer(serializers.ModelSerializer):
    solutions = SolutionListSerializer(many=True, required=False, read_only=True)
    value = serializers.CharField(source='key', required=False)
    created_by = serializers.CharField(source='created_by.username', read_only=True)
    owner_display_name = serializers.SerializerMethodField()
    is_used_in_competitions = serializers.SerializerMethodField()
    competitions = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = (
            'id',
            'created_when',
            'created_by',
            'owner_display_name',
            'key',
            'name',
            'description',
            'solutions',
            'ingestion_only_during_scoring',
            # Value is used for Semantic Multiselect dropdown api calls
            'value',
            'is_public',
            'is_used_in_competitions',
            'competitions',
            'can_edit',
        )

    def get_is_used_in_competitions(self, instance):
        # True even when the competitions are not visible to the user, e.g. before deleting the task
        return instance.pk in self.context['used_task_ids']

    def get_competitions(self, instance):
        # Competitions using this task that the user can see, computed by the view
        return self.context['task_competitions'][instance.pk]

    def get_shared_with(self, instance):
        return self.context['shared_with'][instance.pk]

    def get_can_edit(self, instance):
        return can_edit_task(self.context, instance)

    def get_owner_display_name(self, instance):
        # Get the user's display name if not None, otherwise return username
        return instance.created_by.display_name if instance.created_by.display_name else instance.created_by.username


class PhaseTaskInstanceSerializer(serializers.HyperlinkedModelSerializer):
    task = serializers.SlugRelatedField(queryset=Task.objects.all(), required=True, allow_null=False, slug_field='key',
                                        many=False)
    phase = serializers.PrimaryKeyRelatedField(many=False, queryset=Phase.objects.all())
    id = serializers.IntegerField(source='task.id', required=False)
    value = serializers.CharField(source='task.key', required=False)
    key = serializers.CharField(source='task.key', required=False)
    created_when = serializers.DateTimeField(source='task.created_when', required=False)
    content_updated_when = serializers.DateTimeField(source='task.content_updated_when', read_only=True)
    name = serializers.CharField(source='task.name', required=False)
    solutions = serializers.SerializerMethodField()
    public_datasets = serializers.SerializerMethodField()

    class Meta:
        model = PhaseTaskInstance
        fields = (
            'task',
            'order_index',
            'phase',
            'id',
            # Value is used for Semantic Multiselect dropdown api calls
            'value',
            'key',
            'created_when',
            'content_updated_when',
            'name',
            'solutions',
            'public_datasets'
        )

    def get_solutions(self, instance):
        qs = instance.task.solutions.all()
        return SolutionSerializer(qs, many=True).data

    def get_public_datasets(self, instance):
        task = instance.task
        datasets = {
            d.pk: d for d in (
                task.input_data, task.reference_data, task.ingestion_program, task.scoring_program
            ) if d
        }
        if not datasets:
            return []
        try:
            orphan_ids = [pk for pk, d in datasets.items() if d.competition_id is None]
            bundle_competitions, dump_competitions = {}, {}
            if orphan_ids:
                bundle_competitions = {
                    s.dataset_id: s.resulting_competition
                    for s in CompetitionCreationTaskStatus.objects
                    .filter(dataset_id__in=orphan_ids).select_related('resulting_competition')
                }
                dump_competitions = {
                    d.dataset_id: d.competition
                    for d in CompetitionDump.objects
                    .filter(dataset_id__in=orphan_ids).select_related('competition')
                }
            context = {
                **self.context,
                'bundle_competitions': bundle_competitions,
                'dump_competitions': dump_competitions,
            }
            return DataDetailSerializer(
                sorted(datasets.values(), key=lambda d: d.pk), many=True, context=context
            ).data
        except Exception:
            return []


class PhaseTaskInstanceSmallSerializer(PhaseTaskInstanceSerializer):
    solutions = None
    public_datasets = None

    class Meta(PhaseTaskInstanceSerializer.Meta):
        fields = (
            'task', 'order_index', 'phase', 'id',
            'value', 'key', 'created_when', 'content_updated_when', 'name',
        )
