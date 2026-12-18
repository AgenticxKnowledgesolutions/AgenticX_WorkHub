from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CustomRoleViewSet, DepartmentViewSet, DesignationViewSet, EmployeeViewSet

router = DefaultRouter()
router.register('departments', DepartmentViewSet, basename='departments')
router.register('designations', DesignationViewSet, basename='designations')
router.register('custom-roles', CustomRoleViewSet, basename='custom-roles')
router.register('employees', EmployeeViewSet, basename='employees')

urlpatterns = [
    path('', include(router.urls)),
]

