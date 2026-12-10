from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AttendanceViewSet, OfficeLocationViewSet, HolidayViewSet, LopStartView

router = DefaultRouter()
router.register('records', AttendanceViewSet, basename='attendance')
router.register('offices', OfficeLocationViewSet, basename='office-locations')
router.register('holidays', HolidayViewSet, basename='holidays')
router.register('lop-start', LopStartView, basename='lop-start')

urlpatterns = [
    path('', include(router.urls)),
]

