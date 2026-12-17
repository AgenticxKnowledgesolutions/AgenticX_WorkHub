"""Hosting helpers (Render free plan, 10 Dec 2026).

- GET  /api/v1/server/health/          public, tiny: "ok" (Render's health check).
- POST /api/v1/server/jobs/            outside timer: header X-Jobs-Token or ?key= equal to settings.JOBS_TOKEN.
- GET  /api/v1/admin-tools/backups/            Admin: list of nightly backups.
- GET  /api/v1/admin-tools/backups/<name>/     Admin: download one (encrypted file).
"""
import hmac
import re

from django.conf import settings
from django.http import HttpResponse
from rest_framework import permissions, status, views
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.audit.recorder import log_event

from . import server_jobs


class HealthView(views.APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({'ok': True})


class RunJobsView(views.APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        expected = settings.JOBS_TOKEN
        # Header X-Jobs-Token, or ?key= in the address (some timer services don't send headers reliably).
        given = (request.headers.get('X-Jobs-Token') or request.query_params.get('key') or '').strip()
        if not expected:
            raise NotFound()                       # switched off unless JOBS_TOKEN is set
        if not hmac.compare_digest(given.encode(), expected.encode()):
            return Response({'detail': 'Not allowed.'}, status=status.HTTP_403_FORBIDDEN)
        result = server_jobs.run_due_jobs()
        return Response(result)


class _AdminOnly(views.APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.user.role != 'admin':
            raise PermissionDenied('Only the Admin can see backups.')


class BackupListView(_AdminOnly):
    def get(self, request):
        return Response({'backups': server_jobs.list_backups(), 'keep_days': settings.BACKUP_KEEP_DAYS,
                         'online_storage': bool(settings.DOCUMENT_S3)})

    def post(self, request):
        """Make a backup right now (replaces today's)."""
        name = server_jobs.run_backup_if_due(force=True)
        log_event('Backup made by hand', 'Accounts', '', name or '', request=request)
        return Response({'saved': name, 'backups': server_jobs.list_backups()})


class BackupDownloadView(_AdminOnly):
    def get(self, request, name):
        if not re.fullmatch(r'workhub_\d{4}-\d{2}-\d{2}(_cleanup_\d{6})?\.json\.gz\.enc', name):
            raise NotFound()
        storage = server_jobs._storage()
        path = f'{server_jobs.BACKUP_DIR}/{name}'
        try:
            with storage.open(path, 'rb') as fh:
                data = fh.read()
        except Exception:
            raise NotFound('This backup is no longer there.')
        log_event('Backup downloaded', 'Accounts', '', name, request=request)
        resp = HttpResponse(data, content_type='application/octet-stream')
        resp['Content-Disposition'] = f'attachment; filename="{name}"'
        return resp
