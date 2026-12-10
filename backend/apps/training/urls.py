from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CourseViewSet, BatchViewSet, ClassScheduleViewSet, StudentViewSet

router = DefaultRouter()
router.register('courses', CourseViewSet, basename='courses')
router.register('batches', BatchViewSet, basename='batches')
router.register('classes', ClassScheduleViewSet, basename='classes')
router.register('students', StudentViewSet, basename='students')

urlpatterns = [
    path('', include(router.urls)),
]

