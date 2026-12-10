from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DailyReportViewSet

router = DefaultRouter()
router.register('reports', DailyReportViewSet, basename='daily-reports')

urlpatterns = [
    path('', include(router.urls)),
]

