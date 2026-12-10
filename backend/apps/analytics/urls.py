from django.urls import path
from .views import (
    DashboardOverviewView,
    ExportTasksCSVView,
    ExportAttendanceCSVView,
    ExportDailyReportsCSVView,
    ExportTrainingCSVView,
)

urlpatterns = [
    path('dashboard-overview/', DashboardOverviewView.as_view(), name='dashboard-overview'),
    path('export/tasks/', ExportTasksCSVView.as_view(), name='export-tasks'),
    path('export/attendance/', ExportAttendanceCSVView.as_view(), name='export-attendance'),
    path('export/daily-reports/', ExportDailyReportsCSVView.as_view(), name='export-daily-reports'),
    path('export/training/', ExportTrainingCSVView.as_view(), name='export-training'),
]
