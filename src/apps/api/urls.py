from django.conf import settings
from django.conf.urls import include
from django.urls import path


from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView


from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import SimpleRouter
from rest_framework.urlpatterns import format_suffix_patterns

from .views import (
    analytics,
    competitions,
    dashboard,
    datasets,
    external_competitions,
    profiles,
    leaderboards,
    submissions,
    tasks,
    queues,
    quota
)


router = SimpleRouter()
router.register('competitions', competitions.CompetitionViewSet)
router.register('phases', competitions.PhaseViewSet, 'phases')
router.register('tags', competitions.TagViewSet, 'tags')
router.register('submissions', submissions.SubmissionViewSet)
router.register('datasets', datasets.DataViewSet)
router.register('leaderboards', leaderboards.LeaderboardViewSet)
router.register('submission_scores', leaderboards.SubmissionScoreViewSet, 'submission_scores')
router.register('tasks', tasks.TaskViewSet)
router.register('participants', competitions.CompetitionParticipantViewSet, 'participants')
router.register('queues', queues.QueueViewSet, 'queues')
router.register('users', profiles.UserViewSet, 'users')
router.register('organizations', profiles.OrganizationViewSet, 'organizations')


urlpatterns = [
    path('my_profile/', profiles.GetMyProfile.as_view()),
    path('datasets/completed/<uuid:key>/', datasets.upload_completed),
    path('upload_submission_scores/<int:submission_pk>/', submissions.upload_submission_scores),
    path('can_make_submission/<phase_id>/', submissions.can_make_submission, name="can_make_submission"),
    path('user_lookup/', profiles.user_lookup),
    path('analytics/', analytics.AnalyticsView.as_view(), name='analytics_api'),
    path('dashboard/', dashboard.DashboardCompetitionsView.as_view(), name='dashboard_api'),

    path('api-auth/', include('rest_framework.urls', namespace='rest_framework')),
    path('api-token-auth/', obtain_auth_token),

    # User quota and cleanup
    path('user_quota_cleanup/', quota.user_quota_cleanup, name="user_quota_cleanup"),
    path('user_quota/', quota.user_quota, name="user_quota"),
    path('delete_unused_tasks/', quota.delete_unused_tasks, name="delete_unused_tasks"),
    path('delete_unused_datasets/', quota.delete_unused_datasets, name="delete_unused_datasets"),
    path('delete_unused_submissions/', quota.delete_unused_submissions, name="delete_unused_submissions"),
    path('delete_failed_submissions/', quota.delete_failed_submissions, name="delete_failed_submissions"),
    path('delete_unused_starting_kits/', quota.delete_unused_starting_kits, name="delete_unused_starting_kits"),
    path('delete_unused_competition_bundles_and_dumps/', quota.delete_unused_competition_bundles_and_dumps, name="delete_unused_competition_bundles_and_dumps"),

    # User account
    path('delete_account/', profiles.delete_account, name="delete_account"),

    # Analytics
    path('analytics/storage_usage_history/', analytics.storage_usage_history, name='storage_usage_history'),
    path('analytics/competitions_usage/', analytics.competitions_usage, name='competitions_usage'),
    path('analytics/users_usage/', analytics.users_usage, name='users_usage'),
    path('analytics/orphan-files/scan/', analytics.start_orphan_files_scan, name='start_orphan_files_scan'),
    path('analytics/orphan-files/scan/<uuid:task_id>/', analytics.orphan_files_scan_status, name='orphan_files_scan_status'),
    path("analytics/orphan-files/cleanup/", analytics.start_orphan_files_cleanup, name="start_orphan_files_cleanup"),
    path("analytics/orphan-files/cleanup/<uuid:task_id>/", analytics.orphan_files_cleanup_status, name="orphan_files_cleanup_status"),
    path("analytics/orphan-files/current/", analytics.current_orphan_files_job, name="current_orphan_files_job"),
    path("analytics/orphan-files/jobs/<uuid:task_id>/cancel/", analytics.cancel_orphan_files_job, name="cancel_orphan_files_job"),

    # API Docs
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='schema-swagger-ui'),
    path('redoc/', SpectacularRedocView.as_view(url_name='schema'), name='schema-redoc'),

    # Include this at the end so our URLs above run first, like /datasets/completed/<pk>/ before /datasets/<pk>/
    path('', include(format_suffix_patterns(router.urls, allowed=['html', 'json', 'csv', 'zip']))),
]

if settings.EXTERNAL_COMPETITIONS_ENABLED:
    urlpatterns += [
        path('external_competitions/', external_competitions.ExternalCompetitionListView.as_view(), name='external_competition_list'),
        path('external_competitions/platforms/', external_competitions.ExternalPlatformListView.as_view(), name='external_platform_list'),
    ]
