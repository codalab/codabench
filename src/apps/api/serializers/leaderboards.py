from django.db.models import Prefetch, Sum, Q, F
from drf_writable_nested import WritableNestedModelSerializer
from rest_framework import serializers

from api.serializers.submission_leaderboard import SubmissionLeaderBoardSerializer

from competitions.models import Submission, Phase
from leaderboards.models import Leaderboard, Column, SubmissionScore

from .fields import CharacterSeparatedField
from .tasks import PhaseTaskInstanceSmallSerializer


class ColumnSerializer(WritableNestedModelSerializer):
    computation_indexes = CharacterSeparatedField(allow_null=True, required=False)

    class Meta:
        model = Column
        fields = (
            'id',
            'computation',
            'computation_indexes',
            'title',
            'key',
            'sorting',
            'index',
            'hidden',
            'precision',
        )

    def validate(self, attrs):
        if 'computation' in attrs and 'computation_indexes' not in attrs:
            raise serializers.ValidationError(
                "Column with computation must have at least 1 column selected for the computation to act upon")

        if 'computation_indexes' in attrs and attrs['computation_indexes']:
            if 'computation' not in attrs:
                raise serializers.ValidationError("Cannot add computation columns without a computation function set")

            if str(attrs["index"]) in attrs["computation_indexes"].split(","):
                raise serializers.ValidationError(
                    f"Column with index {attrs['index']} referencing itself. Cannot self-reference, must be other columns.")

        return attrs


class LeaderboardSerializer(WritableNestedModelSerializer):
    columns = ColumnSerializer(many=True)

    class Meta:
        model = Leaderboard
        fields = (
            'id',
            'primary_index',
            'title',
            'key',
            'columns',
            'hidden',
            'submission_rule',
        )

    def validate_columns(self, columns):
        if not columns:
            raise serializers.ValidationError("Leaderboards require at least 1 column")

        # Make sure all column indexes are unique
        indexes = [column['index'] for column in columns]
        if len(set(indexes)) != len(columns):
            raise serializers.ValidationError("Columns must have unique indexes!")

        # Make sure all column keys are unique
        keys = [column["key"] for column in columns]
        if len(set(keys)) != len(columns):
            raise serializers.ValidationError("Columns must have unique keys!")

        # Validate that column.computation_indexes points to valid columns
        for column in columns:
            if 'computation_indexes' in column and column['computation_indexes']:
                for index in column['computation_indexes'].split(","):
                    try:
                        if int(index) not in indexes:
                            raise serializers.ValidationError(
                                f"Column index {index} does not exist in available indexes {indexes}")
                    except ValueError:
                        raise serializers.ValidationError(
                            f"Bad value for index, should be an integer but received: {index}.")

        return columns


class LeaderboardEntriesSerializer(serializers.ModelSerializer):
    submissions = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Leaderboard
        fields = (
            'submissions',
        )

    def get_submissions(self, instance):
        primary_col = instance.columns.get(index=instance.primary_index)
        # Hidden columns are private to the competition admins
        request = self.context.get('request')
        phase = instance.phases.select_related('competition__created_by').first()
        scores_qs = SubmissionScore.objects.select_related('column', 'column__leaderboard')
        if not (request and phase and phase.competition.user_has_admin_permission(request.user)):
            scores_qs = scores_qs.filter(column__hidden=False)
        submissions_qs = (
            Submission.objects.filter(
                leaderboard=instance,
                is_specific_task_re_run=False
            )
            .select_related(
                'owner',
                'organization',
                'queue',
                'parent',
                'phase',
                'phase__competition',
                'phase__competition__queue',
            )
            .prefetch_related(
                Prefetch('scores', queryset=scores_qs)
            )
        )

        # AVERAGE_RANK columns have no stored scores; skip DB-level sort and re-sort in the view.
        if primary_col.computation == Column.AVERAGE_RANK:
            ordering = ['created_when']
            submissions = submissions_qs
        else:
            ordering = [
                F('primary_col').desc(nulls_last=True)
                if primary_col.sorting == 'desc'
                else F('primary_col').asc(nulls_last=True)
            ]
            submissions = submissions_qs.annotate(primary_col=Sum('scores__score', filter=Q(scores__column=primary_col)))

        for column in instance.columns.exclude(id=primary_col.id).order_by('index'):
            if column.computation == Column.AVERAGE_RANK:
                continue
            col_name = f'col{column.index}'
            ordering.append(
                F(col_name).desc(nulls_last=True)
                if column.sorting == 'desc'
                else F(col_name).asc(nulls_last=True)
            )
            submissions = submissions.annotate(**{
                col_name: Sum('scores__score', filter=Q(scores__column__index=column.index))
            })

        submissions = submissions.order_by(*ordering, 'created_when')
        return SubmissionLeaderBoardSerializer(submissions, many=True).data


class LeaderboardPhaseSerializer(serializers.ModelSerializer):
    submissions = serializers.SerializerMethodField(read_only=True)
    columns = serializers.SerializerMethodField()
    tasks = PhaseTaskInstanceSmallSerializer(source='task_instances', many=True)
    primary_index = serializers.SerializerMethodField()

    class Meta:
        model = Phase
        fields = (
            'id',
            'name',
            'submissions',
            'tasks',
            'leaderboard',
            'columns',
            'primary_index',
        )
        depth = 1

    def _leaderboard_columns(self, instance):
        """Une seule requête pour les colonnes (déjà triées par index), mise en cache par leaderboard."""
        cache = self.__dict__.setdefault('_columns_cache', {})
        if instance.leaderboard_id not in cache:
            cache[instance.leaderboard_id] = list(
                instance.leaderboard.columns.order_by('index')
            )
        return cache[instance.leaderboard_id]

    def get_columns(self, instance):
        # `show_hidden`: the caller is a competition admin
        columns = self._leaderboard_columns(instance)
        if not self.context.get('show_hidden'):
            columns = [c for c in columns if not c.hidden]
        if not columns:
            raise serializers.ValidationError("No columns exist on the leaderboard")
        return ColumnSerializer(columns, many=True).data

    def get_primary_index(self, instance):
        return instance.leaderboard.primary_index

    def get_submissions(self, instance):
        all_columns = self._leaderboard_columns(instance)
        primary_col = next((c for c in all_columns if c.index == instance.leaderboard.primary_index), None)
        if primary_col is None:
            raise Column.DoesNotExist("Primary column not found on the leaderboard")

        # `all_submissions`: every finished submission, on the leaderboard or not
        if self.context.get('all_submissions'):
            selection = {'status': Submission.FINISHED}
        else:
            selection = {'leaderboard': instance.leaderboard}

        submissions_qs = Submission.objects.filter(
            phase=instance,
            is_soft_deleted=False,
            is_specific_task_re_run=False,
            has_children=False,
            **selection,
        ).select_related(
            'owner',
            'organization',
            'queue',
            'parent',
            'phase',
            'phase__competition',
            'phase__competition__queue',
        ).prefetch_related(
            Prefetch(
                'scores',
                queryset=SubmissionScore.objects.select_related('column__leaderboard'),
            )
        )
        if primary_col.computation == Column.AVERAGE_RANK:
            ordering = ['created_when']
            submissions = submissions_qs
        else:
            ordering = [
                F('primary_col').desc(nulls_last=True)
                if primary_col.sorting == 'desc'
                else F('primary_col').asc(nulls_last=True)
            ]
            submissions = submissions_qs.annotate(primary_col=Sum('scores__score', filter=Q(scores__column=primary_col)))

        for column in all_columns:
            if column.hidden or column.id == primary_col.id or column.computation == Column.AVERAGE_RANK:
                continue
            col_name = f'col{column.index}'
            ordering.append(
                F(col_name).desc(nulls_last=True)
                if column.sorting == 'desc'
                else F(col_name).asc(nulls_last=True)
            )
            submissions = submissions.annotate(**{
                col_name: Sum('scores__score', filter=Q(scores__column__index=column.index))
            })

        submissions = submissions.order_by(*ordering, 'created_when')
        return SubmissionLeaderBoardSerializer(submissions, many=True).data
