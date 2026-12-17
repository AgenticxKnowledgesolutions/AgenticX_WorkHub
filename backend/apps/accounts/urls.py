from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .server_views import HealthView, RunJobsView, BackupListView, BackupDownloadView
from .cleanup_views import CleanupView, CleanupPersonView
from .views import LoginView, LogoutView, MeView, DynamicRoleViewSet, UserViewSet, SetPasswordView, ChangePasswordView, ForgotPasswordView


router = DefaultRouter()
router.register('roles', DynamicRoleViewSet, basename='roles')
router.register('users', UserViewSet, basename='users')

urlpatterns = [
    path('auth/login/', LoginView.as_view(), name='login'),
    path('auth/logout/', LogoutView.as_view(), name='logout'),
    path('auth/me/', MeView.as_view(), name='me'),
    path('auth/set-password/', SetPasswordView.as_view(), name='set-password'),
    path('auth/forgot-password/', ForgotPasswordView.as_view(), name='forgot-password'),
    path('auth/change-password/', ChangePasswordView.as_view(), name='change-password'),
    # Hosting (Render free plan, 10 Dec 2026)
    path('server/health/', HealthView.as_view(), name='server-health'),
    path('server/jobs/', RunJobsView.as_view(), name='server-jobs'),
    path('admin-tools/cleanup/', CleanupView.as_view(), name='cleanup'),
    path('admin-tools/cleanup/person/', CleanupPersonView.as_view(), name='cleanup-person'),
    path('admin-tools/backups/', BackupListView.as_view(), name='backups'),
    path('admin-tools/backups/<str:name>/', BackupDownloadView.as_view(), name='backup-download'),
    path('', include(router.urls)),
]

