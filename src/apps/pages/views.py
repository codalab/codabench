from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.paginator import Paginator
from django.views.generic import TemplateView
from django.db.models import BigIntegerField, BooleanField, Case, Count, DurationField, Exists, ExpressionWrapper, F, Q, OuterRef, Subquery, Value, When, Min
from django.db.models.functions import Cast, Coalesce, Greatest, TruncHour, TruncDay, TruncWeek, TruncMonth, TruncYear
from django.utils.timezone import now
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils.cache import add_never_cache_headers

from competitions.models import Competition, Phase, Submission
from announcements.models import Announcement, NewsPost
from queues.models import Queue
from papers.models import Paper
from pages.home_page import get_featured_benchmarks, get_popular_benchmarks, get_recent_benchmarks
from pages.serializers import HomePageAnnouncementSerializer, HomePageNewsPostSerializer, HomePageBenchmarkSerializer

from utils.data import pretty_bytes
from datetime import date, datetime, time, timedelta, timezone


class HomeView(TemplateView):
    template_name = 'pages/home.html'

    def get_context_data(self, *args, **kwargs):
        context = super().get_context_data(*args, **kwargs)

        # Home page announcements, plus the ones meant for the home page and all pages.
        # Platform only announcements are shown in the banner above the header, not here.
        announcements = Announcement.objects.filter(
            is_active=True,
            placement__in=[Announcement.PLACEMENT_HOME_PAGE, Announcement.PLACEMENT_HOME_PAGE_AND_PLATFORM],
        ).order_by("priority", "-created_when")
        context['announcements'] = HomePageAnnouncementSerializer(announcements, many=True).data

        # Only the latest posts are shown on the home page, the rest are on the news page
        news_posts = NewsPost.objects.all().order_by('-id')[:3]
        context['news_posts'] = HomePageNewsPostSerializer(news_posts, many=True).data

        # Only the 3 latest citing papers are shown on the home page
        context['latest_papers'] = Paper.objects.filter(is_visible=True)[:3]

        # Recent leaves out the popular benchmarks so none is shown twice
        popular = get_popular_benchmarks()
        recent = get_recent_benchmarks(exclude_ids=[competition.id for competition in popular])
        context['featured_benchmarks'] = HomePageBenchmarkSerializer(get_featured_benchmarks(), many=True).data
        context['popular_benchmarks'] = HomePageBenchmarkSerializer(popular, many=True).data
        context['recent_benchmarks'] = HomePageBenchmarkSerializer(recent, many=True).data

        return context


class NewsView(TemplateView):
    template_name = 'pages/news.html'
    # Why: 12 fills 4 full rows of 3 cards
    posts_per_page = 12

    def get_context_data(self, *args, **kwargs):
        context = super().get_context_data(*args, **kwargs)

        # All posts, in the same order as the home page
        news_posts = NewsPost.objects.all().order_by('-id')
        paginator = Paginator(object_list=news_posts, per_page=self.posts_per_page)

        # get_page shows the first page for an invalid number and the last page for a number that is too high
        page = paginator.get_page(self.request.GET.get('page'))

        context['news_posts'] = HomePageNewsPostSerializer(page.object_list, many=True).data
        context['page'] = page

        return context


class ServerStatusView(LoginRequiredMixin, TemplateView):
    template_name = 'pages/server_status.html'

    SUBMITTING_TIMEOUT = 15 * 60
    SUBMITTED_TIMEOUT = 2 * 60 * 60
    PREPARING_MIN_TIMEOUT = 60 * 60

    EXECUTION_TIME_PADDING = 20 * 60
    HITL_SCORING_TIME_LIMIT = 25 * 60 * 60
    ACTIVITY_DEFAULT_RANGE = '24h'
    ACTIVITY_MAX_POINTS = 120
    STUCK_MONITORING_WINDOW = timedelta(hours=48)

    ACTIVITY_RANGES = {
        '24h': ('hour', 24),
        '7d': ('day', 7),
        '30d': ('day', 30),
        '90d': ('day', 90),
        '6m': ('week', 27),
        '1y': ('month', 12),
        '3y': ('month', 36),
        '5y': ('month', 60),
    }

    ACTIVITY_TRUNC_FUNCTIONS = {
        'hour': TruncHour,
        'day': TruncDay,
        'week': TruncWeek,
        'month': TruncMonth,
        'year': TruncYear,
    }

    ACTIVITY_LABEL_FORMATS = {
        'hour': '%H:%M',
        'day': '%d %b',
        'week': '%d %b %Y',
        'month': '%b %Y',
        'year': '%Y',
    }

    POTENTIALLY_STUCK_STATUSES = (
        Submission.SUBMITTING,
        Submission.SUBMITTED,
        Submission.PREPARING,
        Submission.RUNNING,
        Submission.SCORING,
    )

    @staticmethod
    def is_valid_id(value):
        return (
            value.isascii()
            and value.isdecimal()
            and len(value) <= 19
            and 0 < int(value) <= 2**63 - 1
        )

    @classmethod
    def annotate_potentially_stuck(cls, queryset, current_time=None):
        if current_time is None:
            current_time = now()

        execution_budget = ExpressionWrapper(
            (
                Cast(
                    F('phase__execution_time_limit'),
                    output_field=BigIntegerField(),
                )
                + Value(cls.EXECUTION_TIME_PADDING)
            ) * Value(timedelta(seconds=1)),
            output_field=DurationField(),
        )

        preparing_budget = Greatest(
            execution_budget,
            Value(timedelta(seconds=cls.PREPARING_MIN_TIMEOUT)),
            output_field=DurationField(),
        )

        total_execution_budget = Case(
            When(
                phase__competition__enable_human_in_the_loop=True,
                then=ExpressionWrapper(
                    execution_budget
                    + Value(
                        timedelta(seconds=cls.HITL_SCORING_TIME_LIMIT)
                    ),
                    output_field=DurationField(),
                ),
            ),
            default=ExpressionWrapper(
                execution_budget * Value(2),
                output_field=DurationField(),
            ),
            output_field=DurationField(),
        )

        time_since_creation = ExpressionWrapper(
            Value(current_time) - F('created_when'),
            output_field=DurationField(),
        )

        time_since_start = ExpressionWrapper(
            Value(current_time) - Coalesce(
                F('started_when'),
                F('created_when'),
            ),
            output_field=DurationField(),
        )

        has_active_children = Exists(
            Submission.objects.filter(
                parent_id=OuterRef('pk'),
                is_soft_deleted=False,
            )
        )

        migration_origin = (
            Q(created_by_migration__isnull=False)
            | Q(parent__created_by_migration__isnull=False)
        )

        submitting_cutoff = current_time - timedelta(
            seconds=cls.SUBMITTING_TIMEOUT
        )

        submitting_stuck = Q(
            status=Submission.SUBMITTING,
            monitoring_has_active_children=False,
            created_when__lt=submitting_cutoff,
        ) & (
            Q(parent__isnull=True)
            | Q(phase__competition__auto_run_submissions=True)
            | migration_origin
        ) & (
            ~migration_origin
            | Q(phase__start__lt=submitting_cutoff)
        )

        submitted_stuck = Q(
            status=Submission.SUBMITTED,
            created_when__lt=current_time - timedelta(
                seconds=cls.SUBMITTED_TIMEOUT
            ),
        )

        preparing_stuck = Q(
            status=Submission.PREPARING,
            monitoring_time_since_creation__gt=F(
                'monitoring_preparing_budget'
            ),
        )

        execution_stuck = Q(
            status__in=[
                Submission.RUNNING,
                Submission.SCORING,
            ],
            monitoring_time_since_start__gt=F(
                'monitoring_execution_budget'
            ),
        )

        return queryset.alias(
            monitoring_preparing_budget=preparing_budget,
            monitoring_execution_budget=total_execution_budget,
            monitoring_time_since_creation=time_since_creation,
            monitoring_time_since_start=time_since_start,
            monitoring_has_active_children=has_active_children,
        ).annotate(
            is_potentially_stuck=Case(
                When(
                    Q(
                        created_when__gte=(
                            current_time - cls.STUCK_MONITORING_WINDOW
                        ),
                        created_when__lte=current_time,
                    )
                    & (
                        submitting_stuck
                        | (
                            Q(has_children=False)
                            & (
                                submitted_stuck
                                | preparing_stuck
                                | execution_stuck
                            )
                        )
                    ),
                    then=Value(True),
                ),
                default=Value(False),
                output_field=BooleanField(),
            )
        )

    @staticmethod
    def truncate_activity_datetime(value, granularity):
        value = value.astimezone(timezone.utc)

        if granularity == 'hour':
            return value.replace(
                minute=0,
                second=0,
                microsecond=0,
            )

        value = value.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )

        if granularity == 'day':
            return value

        if granularity == 'week':
            return value - timedelta(days=value.weekday())

        if granularity == 'month':
            return value.replace(day=1)

        if granularity == 'year':
            return value.replace(month=1, day=1)

        raise ValueError('Invalid activity granularity')

    @staticmethod
    def shift_activity_datetime(value, granularity, offset):
        if granularity == 'hour':
            return value + timedelta(hours=offset)

        if granularity == 'day':
            return value + timedelta(days=offset)

        if granularity == 'week':
            return value + timedelta(weeks=offset)

        if granularity == 'month':
            month_index = value.year * 12 + value.month - 1 + offset
            year, month = divmod(month_index, 12)

            return value.replace(
                year=year,
                month=month + 1,
                day=1,
            )

        if granularity == 'year':
            return value.replace(
                year=value.year + offset,
                month=1,
                day=1,
            )

        raise ValueError('Invalid activity granularity')

    @classmethod
    def get_submission_activity(
        cls,
        queryset,
        activity_range=None,
        activity_start=None,
        activity_end=None,
    ):
        if activity_range is None:
            activity_range = cls.ACTIVITY_DEFAULT_RANGE

        config = cls.resolve_activity_range(
            queryset,
            activity_range,
            activity_start,
            activity_end,
        )

        start = config['start']
        end = config['end']
        granularity = config['granularity']
        buckets = config['buckets']

        trunc_function = cls.ACTIVITY_TRUNC_FUNCTIONS[granularity]

        activity_counts = dict(
            queryset.filter(
                created_when__gte=start,
                created_when__lt=end,
            )
            .order_by()
            .annotate(
                bucket=trunc_function(
                    'created_when',
                    tzinfo=timezone.utc,
                )
            )
            .values('bucket')
            .annotate(count=Count('pk'))
            .values_list('bucket', 'count')
        )

        counts = [
            activity_counts.get(bucket, 0)
            for bucket in buckets
        ]

        total = sum(counts)

        label_format = cls.ACTIVITY_LABEL_FORMATS[granularity]

        return {
            'range': activity_range,
            'granularity': granularity,
            'start': start.isoformat(),
            'end': end.isoformat(),
            'points': len(buckets),
            'labels': [
                bucket.strftime(label_format)
                for bucket in buckets
            ],
            'timestamps': [
                bucket.isoformat()
                for bucket in buckets
            ],
            'counts': counts,
            'total': total,
            'average': (
                round(total / len(counts), 1)
                if counts
                else 0
            ),
            'peak': max(counts, default=0),
        }

    @classmethod
    def get_activity_buckets(cls, start, end, granularity):
        buckets = []

        current = cls.truncate_activity_datetime(
            start,
            granularity,
        )

        while current < end:
            buckets.append(current)

            if len(buckets) > cls.ACTIVITY_MAX_POINTS:
                return None

            current = cls.shift_activity_datetime(
                current,
                granularity,
                1,
            )

        return buckets

    @classmethod
    def get_activity_granularity(cls, start, end):
        duration = end - start

        if duration <= timedelta(days=2):
            granularities = ('hour', 'day', 'week', 'month', 'year')

        elif duration <= timedelta(days=90):
            granularities = ('day', 'week', 'month', 'year')

        elif duration <= timedelta(days=180):
            granularities = ('week', 'month', 'year')

        else:
            granularities = ('month', 'year')

        for granularity in granularities:
            buckets = cls.get_activity_buckets(
                start,
                end,
                granularity,
            )

            if buckets is not None:
                return granularity, buckets

        raise ValueError('Activity range is too large')

    @classmethod
    def resolve_activity_range(
        cls,
        queryset,
        activity_range,
        activity_start=None,
        activity_end=None,
    ):
        current_time = now().astimezone(timezone.utc)

        if activity_range in cls.ACTIVITY_RANGES:
            granularity, points = cls.ACTIVITY_RANGES[activity_range]

            current_bucket = cls.truncate_activity_datetime(
                current_time,
                granularity,
            )

            start = cls.shift_activity_datetime(
                current_bucket,
                granularity,
                -(points - 1),
            )

            end = current_time

            buckets = [
                cls.shift_activity_datetime(
                    start,
                    granularity,
                    index,
                )
                for index in range(points)
            ]

        elif activity_range == 'all':
            earliest = queryset.filter(
                created_when__lt=current_time,
            ).aggregate(
                earliest=Min('created_when')
            )['earliest']

            start = (
                earliest.astimezone(timezone.utc)
                if earliest
                else current_time - timedelta(days=1)
            )

            end = current_time

            granularity, buckets = cls.get_activity_granularity(
                start,
                end,
            )

        elif activity_range == 'custom':
            if not activity_start or not activity_end:
                raise ValueError('Start and end dates are required')

            try:
                start_date = date.fromisoformat(activity_start)
                end_date = date.fromisoformat(activity_end)

                start = datetime.combine(
                    start_date,
                    time.min,
                    tzinfo=timezone.utc,
                )

                end = datetime.combine(
                    end_date + timedelta(days=1),
                    time.min,
                    tzinfo=timezone.utc,
                )

            except (ValueError, OverflowError):
                raise ValueError('Invalid activity dates')

            if start_date > end_date:
                raise ValueError('Start date must not exceed end date')

            if (
                start_date > current_time.date()
                or end_date > current_time.date()
            ):
                raise ValueError('Activity dates must not be in the future')
            end = min(end, current_time)

            granularity, buckets = cls.get_activity_granularity(
                start,
                end,
            )

        else:
            raise ValueError('Invalid activity range')

        return {
            'range': activity_range,
            'start': start,
            'end': end,
            'granularity': granularity,
            'buckets': buckets,
        }

    def get_submission_filters(self):
        params = self.request.GET

        return {
            'competition_id': params.get('competition_id', '').strip(),
            'status': params.get('status', '').strip(),
            'queue_id': params.get('queue_id', '').strip(),
            'username': params.get('username', '').strip(),
            'organization': params.get('organization', '').strip(),
            'show_child_submissions': (
                params.get('show_child_submissions', '').lower()
                in ('true', '1', 'on')
            ),
            'stuck_only': (
                params.get('stuck_only', '').lower()
                in ('true', '1', 'on')
            ),
        }

    def get_submission_queryset(self, filters):
        user = self.request.user
        qs = Submission.objects.filter(is_soft_deleted=False)

        if not user.is_superuser:
            owned_phases = Phase.objects.filter(
                competition__created_by_id=user.pk,
            ).order_by().values('pk')

            collaborated_phases = Phase.objects.filter(
                competition__collaborators=user,
            ).order_by().values('pk')

            managed_phases = owned_phases.union(
                collaborated_phases,
                all=True,
            )

            owned_queues = Queue.objects.filter(
                owner_id=user.pk,
            ).order_by().values('pk')

            organized_queues = Queue.objects.filter(
                organizers=user,
            ).order_by().values('pk')

            managed_queues = owned_queues.union(
                organized_queues,
                all=True,
            )

            qs = qs.filter(
                Q(owner_id=user.pk)
                | Q(phase_id__in=managed_phases)
                | Q(queue_id__in=managed_queues)
            )

        if not filters['show_child_submissions']:
            qs = qs.filter(parent__isnull=True)

        return qs

    def apply_submission_filters(self, queryset, filters):
        qs = queryset

        competition_id = filters['competition_id']
        queue_id = filters['queue_id']
        username = filters['username']
        organization = filters['organization']

        # Filter by competition
        if competition_id:
            if self.is_valid_id(competition_id):
                qs = qs.filter(
                    phase__competition_id=int(competition_id)
                )
            else:
                qs = qs.none()

        # Filter by queue
        if queue_id == 'default':
            qs = qs.filter(queue__isnull=True)

        elif queue_id:
            if self.is_valid_id(queue_id):
                qs = qs.filter(queue_id=int(queue_id))
            else:
                qs = qs.none()

        # Filter by submission owner
        if username:
            qs = qs.filter(
                Q(owner__username__icontains=username)
                | Q(owner__display_name__icontains=username)
            )

        # Filter by submission organization
        if organization:
            qs = qs.filter(
                organization__name__icontains=organization
            )

        return qs

    def get(self, request, *args, **kwargs):
        if request.GET.get('partial') == 'activity':
            return self.get_activity_response()

        return super().get(request, *args, **kwargs)

    def get_activity_response(self):
        params = self.request.GET

        activity_range = params.get(
            'activity_range',
            self.ACTIVITY_DEFAULT_RANGE,
        ).strip()

        activity_start = params.get('activity_start', '').strip()
        activity_end = params.get('activity_end', '').strip()

        filters = self.get_submission_filters()

        qs = self.get_submission_queryset(filters)
        qs = self.apply_submission_filters(qs, filters)

        try:
            activity = self.get_submission_activity(
                qs,
                activity_range=activity_range,
                activity_start=activity_start,
                activity_end=activity_end,
            )

        except ValueError as exc:
            response = JsonResponse(
                {
                    'success': False,
                    'error': str(exc),
                },
                status=400,
            )

        else:
            response = JsonResponse(
                {
                    'success': True,
                    'submission_activity': activity,
                    'updated_at': now().isoformat(),
                }
            )

        add_never_cache_headers(response)

        return response

    def get_context_data(self, *args, **kwargs):
        filters = self.get_submission_filters()

        page = self.request.GET.get('page', 1)
        submissions_per_page = 50

        competition_id = filters['competition_id']
        status = filters['status']
        queue_id = filters['queue_id']
        username = filters['username']
        organization = filters['organization']
        show_child_submissions = filters['show_child_submissions']
        stuck_only = filters['stuck_only']

        # Submission visibility and permissions
        qs = self.get_submission_queryset(filters)

        # Available submission statuses
        status_choices = Submission._meta.get_field('status').choices
        valid_statuses = {
            value for value, label in status_choices
        }

        # Available queues within the user's submission scope
        available_queues = Queue.objects.filter(
            Exists(
                qs.filter(queue_id=OuterRef('pk'))
            )
        ).order_by('name', 'pk').values('id', 'name')

        # Apply shared submission filters
        filtered_qs = self.apply_submission_filters(qs, filters)

        # Normalize identifiers for the filter form
        if self.is_valid_id(competition_id):
            competition_id = str(int(competition_id))

        if self.is_valid_id(queue_id):
            queue_id = str(int(queue_id))

        # Build initial activity chart only for full page rendering.
        is_partial = self.request.GET.get('partial') == '1'

        submission_activity = (
            None
            if is_partial
            else self.get_submission_activity(filtered_qs)
        )

        status_counts = dict(
            filtered_qs.order_by()
            .values('status')
            .annotate(count=Count('pk'))
            .values_list('status', 'count')
        )

        monitoring_time = now()

        qs = self.annotate_potentially_stuck(
            filtered_qs,
            current_time=monitoring_time,
        )
        stuck_qs = qs.filter(
            created_when__gte=(
                monitoring_time - self.STUCK_MONITORING_WINDOW
            ),
            created_when__lte=monitoring_time,
            status__in=self.POTENTIALLY_STUCK_STATUSES,
            is_potentially_stuck=True,
        )

        stuck_counts = dict(
            stuck_qs.order_by()
            .values('status')
            .annotate(count=Count('pk'))
            .values_list('status', 'count')
        )

        potentially_stuck_count = sum(stuck_counts.values())

        submission_counts = {
            'total': sum(status_counts.values()),
            'potentially_stuck': potentially_stuck_count,
            'pending': (
                status_counts.get(Submission.SUBMITTING, 0)
                + status_counts.get(Submission.SUBMITTED, 0)
            ),
            'running': (
                status_counts.get(Submission.PREPARING, 0)
                + status_counts.get(Submission.RUNNING, 0)
                + status_counts.get(Submission.SCORING, 0)
            ),
            'awaiting_validation': status_counts.get(
                Submission.AWAITING_VALIDATION, 0
            ),
            'finished': status_counts.get(Submission.FINISHED, 0),
            'failed': status_counts.get(Submission.FAILED, 0),
            'cancelled': status_counts.get(Submission.CANCELLED, 0),
            'other': status_counts.get(Submission.NONE, 0),
        }

        # Filter by submission status
        if status:
            if status in valid_statuses:
                qs = qs.filter(status=status)
            else:
                qs = qs.none()

        # Filter potentially stuck submissions
        if stuck_only:
            qs = stuck_qs
            if status:
                if status in valid_statuses:
                    qs = qs.filter(status=status)
                else:
                    qs = qs.none()

        matching_counts = stuck_counts if stuck_only else status_counts

        if status:
            matching_count = matching_counts.get(status, 0)
        else:
            matching_count = sum(matching_counts.values())

        # Paginate submission IDs before loading related objects.
        submission_ids = qs.order_by(
            '-created_when',
            '-id',
        ).values('pk')

        paginator = Paginator(
            submission_ids,
            submissions_per_page,
        )
        paginator.count = matching_count

        submissions = paginator.get_page(page)

        # Load related objects only for the selected page.
        page_queryset = Submission.objects.filter(
            pk__in=Subquery(submissions.object_list),
        )

        page_queryset = self.annotate_potentially_stuck(
            page_queryset,
            current_time=monitoring_time,
        )

        submissions.object_list = page_queryset.order_by('-created_when', '-id').select_related('phase__competition', 'owner', 'data', 'queue', 'organization').only(
            'id',
            'parent_id',
            'phase_id',
            'phase__competition_id',
            'phase__competition__title',
            'owner_id',
            'owner__username',
            'owner__display_name',
            'organization_id',
            'organization__name',
            'data_id',
            'data__file_size',
            'queue_id',
            'queue__name',
            'ingestion_worker_hostname',
            'scoring_worker_hostname',
            'created_when',
            'status',
        )

        context = super().get_context_data(*args, **kwargs)
        context['submissions'] = submissions
        context['show_child_submissions'] = show_child_submissions

        context['competition_id'] = competition_id
        context['selected_status'] = status
        context['selected_queue_id'] = queue_id
        context['selected_username'] = username
        context['selected_organization'] = organization
        context['status_choices'] = status_choices
        context['available_queues'] = available_queues
        context['status_counts'] = status_counts
        context['submission_counts'] = submission_counts
        context['stuck_only'] = stuck_only
        context['submission_activity'] = submission_activity

        for submission in context['submissions']:
            # Get filesize from each submissions's data
            if submission.data:
                submission.file_size = pretty_bytes(submission.data.file_size)
            else:
                submission.file_size = pretty_bytes(0)

            # Get queue from each submission
            submission.competition_queue = "*" if submission.queue is None else submission.queue.name

            # Add submission owner display name
            submission.owner_display_name = submission.owner.display_name if submission.owner.display_name else submission.owner.username

        context['paginator'] = paginator
        context['is_paginated'] = paginator.num_pages > 1

        pagination_params = self.request.GET.copy()
        for parameter in ('page', 'partial', 'include_activity'):
            pagination_params.pop(parameter, None)
        context['pagination_query'] = pagination_params.urlencode()

        return context

    def render_to_response(self, context, **response_kwargs):
        if self.request.GET.get('partial') != '1':
            response = super().render_to_response(
                context,
                **response_kwargs,
            )
            add_never_cache_headers(response)
            return response

        payload = {
            'counters_html': render_to_string(
                'pages/server_status/counters.html',
                context,
                request=self.request,
            ),
            'results_html': render_to_string(
                'pages/server_status/results.html',
                context,
                request=self.request,
            ),
            'page': context['submissions'].number,
            'updated_at': now().isoformat(),
        }

        response = JsonResponse(payload)
        add_never_cache_headers(response)

        return response


class MonitorQueuesView(PermissionRequiredMixin, TemplateView):
    permission_required = ('is_superuser',)
    template_name = 'pages/monitor_queues.html'
