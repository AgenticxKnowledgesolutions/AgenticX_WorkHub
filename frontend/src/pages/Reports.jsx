import React, { useState, useEffect } from 'react';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import { useAuth } from '../context/AuthContext';
import {
  FileSpreadsheet,
  Download,
  Calendar,
  CheckSquare,
  Clock,
  GraduationCap,
  FileText,
  TrendingUp,
  RefreshCw,
  BarChart3
} from 'lucide-react';

export default function Reports() {
  const { isDirector, isAdmin } = useAuth();
  // The attendance register export is for Director/Admin only.
  const canSeeAttendance = isDirector || isAdmin;
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadOverview();
  }, []);

  const loadOverview = async () => {
    try {
      setLoading(true);
      const data = await api.getDashboardOverview();
      setOverview(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = (exportUrl, filename) => {
    const token = localStorage.getItem('agenticx_token');
    fetch(exportUrl, {
      headers: {
        'Authorization': `Token ${token}`
      }
    })
    .then(response => response.blob())
    .then(blob => {
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    })
    .catch(err => ui.toast.error('Download error: ' + err.message));
  };

  const reportsList = [
    {
      id: 'tasks',
      title: 'Tasks Report',
      description: 'All tasks you can see, with priority, status, assignees, due date and completion time.',
      icon: CheckSquare,
      color: 'blue',
      metrics: [
        { label: 'Total Tasks', value: overview?.tasks?.total ?? '—' },
        { label: 'Completed', value: overview?.tasks?.completed ?? '—' },
        { label: 'In Review Queue', value: overview?.tasks?.review_queue ?? '—' },
      ],
      url: api.downloadTasksCSV(),
      filename: 'AgenticX_Tasks_Report.csv',
    },
    {
      id: 'attendance',
      title: 'Attendance Register',
      description: 'Check-in, check-out, working hours, late arrivals (after 9:30 AM) and status for every day.',
      icon: Clock,
      color: 'emerald',
      metrics: [
        { label: 'Present Today', value: overview?.attendance?.present ?? '—' },
        { label: 'Late Arrivals', value: overview?.attendance?.late ?? '—' },
        { label: 'On Leave', value: overview?.attendance?.leave ?? '—' },
      ],
      url: api.downloadAttendanceCSV(),
      filename: 'AgenticX_Attendance_Report.csv',
    },
    {
      id: 'training',
      title: 'Training Classes Report',
      description: 'Classes per batch with date, time, trainer, substitute, status, students present and topics covered.',
      icon: GraduationCap,
      color: 'cyan',
      metrics: [
        { label: 'Running Batches', value: overview?.training?.active_batches ?? '—' },
        { label: 'Active Students', value: overview?.training?.total_students_enrolled ?? '—' },
        { label: 'Today Completed', value: overview?.training?.classes_completed_today ?? '—' },
      ],
      url: api.downloadTrainingCSV(),
      filename: 'AgenticX_Training_Schedules.csv',
    },
    {
      id: 'daily-reports',
      title: 'Daily Work Reports',
      description: 'Daily reports with completed work, work in progress, blockers and plans for the next day.',
      icon: FileText,
      color: 'purple',
      metrics: [
        { label: 'Submitted Today', value: overview?.operations?.submitted_daily_reports_today ?? '—' },
        { label: 'Missing Today', value: overview?.operations?.missing_daily_reports_today ?? '—' },
      ],
      url: api.downloadDailyReportsCSV(),
      filename: 'AgenticX_Daily_Reports.csv',
    },
  ];

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">Reports & Downloads</h1>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Download reports as CSV files (open them in Excel). Each report contains only what you are allowed to see.
          </p>
        </div>

        <button
          onClick={loadOverview}
          className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200 transition-all self-start sm:self-auto"
          title="Refresh Reports Data"
        >
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>

      {/* Reports Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {reportsList.filter((rep) => rep.id !== 'attendance' || canSeeAttendance).map((rep) => {
          const Icon = rep.icon;
          return (
            <div
              key={rep.id}
              className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm hover:shadow-md transition-all flex flex-col justify-between"
            >
              <div className="space-y-4">
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-3 rounded-xl bg-blue-50 text-blue-600 border border-blue-100">
                      <Icon className="w-6 h-6" />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-slate-900">{rep.title}</h3>
                      <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Download for Excel
                      </span>
                    </div>
                  </div>
                </div>

                <p className="text-xs text-slate-600 leading-relaxed">
                  {rep.description}
                </p>

                {/* Quick Metric Chips */}
                <div className="grid grid-cols-3 gap-2 pt-2">
                  {rep.metrics.map((m, idx) => (
                    <div key={idx} className="p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-center">
                      <span className="text-[10px] text-slate-400 block font-medium">{m.label}</span>
                      <strong className="text-sm font-bold text-slate-900">{m.value}</strong>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-6 pt-4 border-t border-slate-100 flex items-center justify-between">
                <span className="text-[11px] text-slate-400">Opens in Excel</span>
                <button
                  onClick={() => handleDownload(rep.url, rep.filename)}
                  className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-sm transition-all flex items-center gap-1.5"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download Report</span>
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

