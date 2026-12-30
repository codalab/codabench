from django.contrib.auth.mixins import PermissionRequiredMixin
from django.views.generic import TemplateView


class AnalyticsView(PermissionRequiredMixin, TemplateView):
	permission_required = ('is_superuser',)
	template_name = 'analytics/analytics.html'
