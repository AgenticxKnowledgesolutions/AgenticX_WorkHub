from django.urls import path, re_path, include
from django.views.generic import TemplateView
from django.views.static import serve
from django.conf import settings

urlpatterns = [
    # (Django's built-in /admin/ page is switched off: security fix 5 Dec 2026. Everything is done in WorkHub.)
    path('api/v1/', include('apps.accounts.urls')),
    path('api/v1/org/', include('apps.employees.urls')),
    path('api/v1/training/', include('apps.training.urls')),
    path('api/v1/work/', include('apps.tasks.urls')),
    path('api/v1/daily-work/', include('apps.daily_reports.urls')),
    path('api/v1/attendance-mgmt/', include('apps.attendance.urls')),
    path('api/v1/leave-mgmt/', include('apps.leave.urls')),
    path('api/v1/collab/', include('apps.meetings.urls')),
    path('api/v1/docs/', include('apps.documents.urls')),
    path('api/v1/audit-mgmt/', include('apps.audit.urls')),
    path('api/v1/analytics/', include('apps.analytics.urls')),
    path('api/v1/alerts/', include('apps.notifications.urls')),
    path('api/v1/payroll/', include('apps.payroll.urls')),

    # Serve Vite assets explicitly BEFORE SPA fallback
    re_path(r'^assets/(?P<path>.*)$', serve, {
        'document_root': settings.BASE_DIR.parent / 'frontend' / 'dist' / 'assets',
    }),
    re_path(r'^agenticx-logo\.png$', serve, {
        'document_root': settings.BASE_DIR.parent / 'frontend' / 'dist',
        'path': 'agenticx-logo.png',
    }),
    # (No public /media/ route: uploaded files are private and only downloadable after a permission check.)

    # SPA catch-all fallback
    re_path(r'^(?!api|admin|media).*$', TemplateView.as_view(template_name='index.html'), name='spa-entry'),
]
