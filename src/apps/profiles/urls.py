from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = 'profiles'

urlpatterns = [
	# url(r'^signup', views.sign_up, name="signup"),
	path('activate/<uidb64>/<token>', views.activate, name='activate'),
	path(
		'organizations/', views.OrganizationListView.as_view(), name='organization_list'
	),
	path(
		'organization/create/',
		views.OrganizationCreateView.as_view(),
		name='organization_create',
	),
	path(
		'organization/accept_invite/',
		views.OrganizationInviteView.as_view(),
		name='organization_accept_invite',
	),
	path(
		'organization/<int:pk>/edit/',
		views.OrganizationEditView.as_view(),
		name='organization_edit',
	),
	path(
		'organization/<int:pk>/',
		views.OrganizationDetailView.as_view(),
		name='organization_profile',
	),
	path(
		'user/<slug:username>/',
		RedirectView.as_view(pattern_name='users:profile', permanent=True),
	),
]
