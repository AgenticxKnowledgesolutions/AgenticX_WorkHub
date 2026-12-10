from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import MeetingViewSet, MeetingActionItemViewSet

router = DefaultRouter()
router.register('meetings', MeetingViewSet, basename='meetings')
router.register('actions', MeetingActionItemViewSet, basename='meeting-actions')

urlpatterns = [
    path('', include(router.urls)),
]

