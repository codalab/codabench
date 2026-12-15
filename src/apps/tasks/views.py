from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse
from django.views.generic import TemplateView, RedirectView


class TaskManagement(LoginRequiredMixin, TemplateView):
    template_name = 'tasks/management.html'


class QuotaView(LoginRequiredMixin, TemplateView):
    template_name = 'tasks/quota.html'


class TaskDetailView(LoginRequiredMixin, RedirectView):
    """Short link to a task: opens its detail modal on the Resources page, where it can also be edited"""

    def get_redirect_url(self, *args, **kwargs):
        return f"{reverse('tasks:task_management')}?task={kwargs['pk']}"
