from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import LeaveTypeViewSet, LeaveBalanceViewSet, LeaveRequestViewSet, CompOffViewSet, WFHRequestViewSet

router = DefaultRouter()
router.register('types', LeaveTypeViewSet, basename='leave-types')
router.register('balances', LeaveBalanceViewSet, basename='leave-balances')
router.register('requests', LeaveRequestViewSet, basename='leave-requests')
router.register('comp-offs', CompOffViewSet, basename='comp-offs')
router.register('wfh', WFHRequestViewSet, basename='wfh-requests')

urlpatterns = [
    path('', include(router.urls)),
]

