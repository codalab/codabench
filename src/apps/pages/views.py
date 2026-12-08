from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.paginator import Paginator
from django.views.generic import TemplateView
from django.db.models import BigIntegerField, BooleanField, Case, Count, DurationField, ExpressionWrapper, F, Q, Value, When
from django.db.models.functions import Cast, Greatest, TruncHour
from django.utils.timezone import now
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils.cache import add_never_cache_headers

from competitions.models import Competition, Submission
from announcements.models import Announcement, NewsPost
from queues.models import Queue
from papers.models import Paper
from pages.home_page import get_featured_benchmarks, get_popular_benchmarks, get_recent_benchmarks
from pages.serializers import HomePageAnnouncementSerializer, HomePageNewsPostSerializer, HomePageBenchmarkSerializer

from utils.data import pretty_bytes
from datetime import timedelta, timezone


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
    ACTIVITY_HOURS = 24

    @staticmethod
    def is_valid_id(value):
        return (
            value.isascii()
            and value.isdecimal()
            and len(value) <= 19
            and 0 < int(value) <= 2**63 - 1
        )

    @classmethod
    def annotate_potentially_stuck(cls, queryset):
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
            Value(current_time) - F('started_when'),
            output_field=DurationField(),
        )

        submitting_stuck = Q(
            status=Submission.SUBMITTING,
            created_when__lt=current_time - timedelta(
                seconds=cls.SUBMITTING_TIMEOUT
            ),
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
            started_when__isnull=False,
            monitoring_time_since_start__gt=F(
                'monitoring_execution_budget'
            ),
        )

        return queryset.alias(
            monitoring_preparing_budget=preparing_budget,
            monitoring_execution_budget=total_execution_budget,
            monitoring_time_since_creation=time_since_creation,
            monitoring_time_since_start=time_since_start,
        ).annotate(
            is_potentially_stuck=Case(
                When(
                    submitting_stuck
                    | (
                        Q(has_children=False)
                        & (
                            submitted_stuck
                            | preparing_stuck
                            | execution_stuck
                        )
                    ),
                    then=Value(True),
                ),
                default=Value(False),
                output_field=BooleanField(),
            )
        )

    @classmethod
    def get_submission_activity(cls, queryset):
        current_time = now().astimezone(timezone.utc)

        current_hour = current_time.replace(
            minute=0,
            second=0,
            microsecond=0,
        )

        start_hour = current_hour - timedelta(
            hours=cls.ACTIVITY_HOURS - 1
        )

        hourly_counts = dict(
            queryset.filter(
                created_when__gte=start_hour,
                created_when__lte=current_time,
            )
            .order_by()
            .annotate(
                hour=TruncHour(
                    'created_when',
                    tzinfo=timezone.utc,
                )
            )
            .values('hour')
            .annotate(count=Count('pk'))
            .values_list('hour', 'count')
        )

        hours = [
            start_hour + timedelta(hours=index)
            for index in range(cls.ACTIVITY_HOURS)
        ]

        counts = [
            hourly_counts.get(hour, 0)
            for hour in hours
        ]

        return {
            'labels': [
                hour.strftime('%H:%M')
                for hour in hours
            ],
            'timestamps': [
                hour.isoformat()
                for hour in hours
            ],
            'counts': counts,
            'total': sum(counts),
            'average': round(sum(counts) / cls.ACTIVITY_HOURS, 1),
            'peak': max(counts, default=0),
        }

    def get_context_data(self, *args, **kwargs):

        show_child_submissions = (
            self.request.GET.get('show_child_submissions', '').lower()
            in ('true', '1', 'on')
        )
        page = self.request.GET.get('page', 1)
        submissions_per_page = 50

        competition_id = self.request.GET.get('competition_id', '').strip()
        status = self.request.GET.get('status', '').strip()
        queue_id = self.request.GET.get('queue_id', '').strip()

        stuck_only = (
            self.request.GET.get('stuck_only', '').lower()
            in ('true', '1', 'on')
        )

        user = self.request.user

        qs = Submission.objects.filter(is_soft_deleted=False)

        if not user.is_superuser:
            managed_competitions = Competition.objects.filter(
                Q(created_by_id=user.pk) |
                Q(collaborators=user)
            ).order_by().values('pk')

            managed_queues = Queue.objects.filter(
                Q(owner_id=user.pk) |
                Q(organizers=user)
            ).order_by().values('pk')

            qs = qs.filter(
                Q(owner_id=user.pk) |
                Q(phase__competition_id__in=managed_competitions) |
                Q(queue_id__in=managed_queues)
            )
        # Filter out child submissions
        if not show_child_submissions:
            qs = qs.filter(parent__isnull=True)

        # Available submission statuses
        status_choices = Submission._meta.get_field('status').choices
        valid_statuses = {value for value, label in status_choices}

        # Available queues within the user's submission scope
        available_queues = Queue.objects.filter(
            pk__in=qs.order_by().values('queue_id')
        ).order_by('name', 'pk').values('id', 'name')

        # Filter by competition
        if competition_id:
            if self.is_valid_id(competition_id):
                competition_id = str(int(competition_id))
                qs = qs.filter(phase__competition_id=int(competition_id))
            else:
                qs = qs.none()

        # Filter by queue
        if queue_id == 'default':
            qs = qs.filter(queue__isnull=True)
        elif queue_id:
            if self.is_valid_id(queue_id):
                queue_id = str(int(queue_id))
                qs = qs.filter(queue_id=int(queue_id))
            else:
                qs = qs.none()

        # Keep the filtered scope for status counters and activity chart
        filtered_qs = qs

        # Build activity chart only when requested
        is_partial = self.request.GET.get('partial') == '1'
        include_activity = (
            not is_partial
            or self.request.GET.get('include_activity') == '1'
        )
        submission_activity = (
            self.get_submission_activity(filtered_qs)
            if include_activity
            else None
        )

        # Detect potentially stuck submissions
        qs = self.annotate_potentially_stuck(filtered_qs)

        status_rows = list(
            qs.order_by()
            .values('status')
            .annotate(
                count=Count('pk'),
                stuck_count=Count(
                    'pk',
                    filter=Q(is_potentially_stuck=True),
                ),
            )
            .values_list('status', 'count', 'stuck_count')
        )

        status_counts = {
            status_value: count
            for status_value, count, stuck_count in status_rows
        }

        potentially_stuck_count = sum(
            stuck_count
            for status_value, count, stuck_count in status_rows
        )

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
            qs = qs.filter(is_potentially_stuck=True)

        qs = qs.order_by('-created_when', '-id').select_related('phase__competition', 'owner', 'data', 'queue').only(
            'id',
            'parent_id',
            'phase_id',
            'phase__competition_id',
            'phase__competition__title',
            'owner_id',
            'owner__username',
            'owner__display_name',
            'data_id',
            'data__file_size',
            'queue_id',
            'queue__name',
            'ingestion_worker_hostname',
            'scoring_worker_hostname',
            'created_when',
            'status',
        )

        # Paginate the queryset
        paginator = Paginator(qs, submissions_per_page)

        submissions = paginator.get_page(page)

        context = super().get_context_data(*args, **kwargs)
        context['submissions'] = submissions
        context['show_child_submissions'] = show_child_submissions

        context['competition_id'] = competition_id
        context['selected_status'] = status
        context['selected_queue_id'] = queue_id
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

        if context['submission_activity'] is not None:
            payload['submission_activity'] = context[
                'submission_activity'
            ]

        response = JsonResponse(payload)
        add_never_cache_headers(response)

        return response


class MonitorQueuesView(PermissionRequiredMixin, TemplateView):
    permission_required = ('is_superuser',)
    template_name = 'pages/monitor_queues.html'
