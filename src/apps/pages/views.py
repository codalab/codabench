from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.paginator import Paginator
from django.views.generic import TemplateView
from django.db.models import Q

from competitions.models import Competition, Submission
from announcements.models import Announcement, NewsPost
from queues.models import Queue
from papers.models import Paper
from pages.home_page import get_featured_benchmarks, get_popular_benchmarks, get_recent_benchmarks
from pages.serializers import HomePageAnnouncementSerializer, HomePageNewsPostSerializer, HomePageBenchmarkSerializer

from utils.data import pretty_bytes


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

    def get_context_data(self, *args, **kwargs):

        show_child_submissions = (
            self.request.GET.get('show_child_submissions', '').lower()
            in ('true', '1', 'on')
        )
        page = self.request.GET.get('page', 1)
        submissions_per_page = 50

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
        # Filter out child submissions i.e. submission has no parent
        if not show_child_submissions:
            qs = qs.filter(parent__isnull=True)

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

        return context


class MonitorQueuesView(PermissionRequiredMixin, TemplateView):
    permission_required = ('is_superuser',)
    template_name = 'pages/monitor_queues.html'
