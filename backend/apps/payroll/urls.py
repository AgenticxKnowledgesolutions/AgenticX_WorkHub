from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (SalaryViewSet, PayrollRunViewSet, PayslipViewSet, SalaryAdvanceViewSet, PayrollSummaryViewSet,
                    PayProfileViewSet)

router = DefaultRouter()
router.register('salaries', SalaryViewSet, basename='salaries')
router.register('runs', PayrollRunViewSet, basename='payroll-runs')
router.register('payslips', PayslipViewSet, basename='payslips')
router.register('advances', SalaryAdvanceViewSet, basename='salary-advances')
router.register('summary', PayrollSummaryViewSet, basename='payroll-summary')
router.register('pay-details', PayProfileViewSet, basename='pay-details')

urlpatterns = [path('', include(router.urls))]
