"""Answer Render's health check straight away (10 Dec 2026).

Render checks /api/v1/server/health/ from inside its network, with its own host name and plain http.
This runs before the https redirect and the ALLOWED_HOSTS check, so the check never fails because of
them. It returns only "ok" and touches no data.
"""
from django.http import JsonResponse

HEALTH_PATH = '/api/v1/server/health/'


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == HEALTH_PATH and request.method in ('GET', 'HEAD'):
            return JsonResponse({'ok': True})
        return self.get_response(request)
