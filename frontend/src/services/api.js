// AgenticX WorkHub API Service Client
const API_BASE = '/api/v1';

function getAuthHeader() {
  const token = localStorage.getItem('agenticx_token');
  return token ? { 'Authorization': `Token ${token}` } : {};
}

export function endSession(message) {
  localStorage.removeItem('agenticx_token');
  localStorage.removeItem('agenticx_user');
  if (message) sessionStorage.setItem('agenticx_login_notice', message);
  if (window.location.pathname !== '/set-password') window.location.href = '/';
}

async function request(endpoint, options = {}) {
  const headers = {
    'Content-Type': 'application/json',
    ...getAuthHeader(),
    ...options.headers,
  };

  try {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      ...options,
      headers,
    });

    if (res.status === 401 && getAuthHeader().Authorization) {
      // The saved login is no longer valid (password changed, account blocked, or logged out elsewhere).
      endSession('Your session has ended. Please log in again.');
      throw new Error('Your session has ended. Please log in again.');
    }

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      // Show the server's message: either "detail" or the first field error.
      let msg = err.detail;
      if (!msg && err && typeof err === 'object') {
        const first = Object.values(err)[0];
        msg = Array.isArray(first) ? first[0] : first;
      }
      if (Array.isArray(msg)) msg = msg.join(' ');
      if (res.status === 403 && !msg) msg = 'You do not have permission to do this.';
      const e = new Error(msg || `Request failed (${res.status})`);
      e.code = err && (Array.isArray(err.code) ? err.code[0] : err.code); // e.g. 'outside_office', 'cl_insufficient'
      e.status = res.status;
      e.retryAfter = (err && err.retry_after) || 0;   // seconds left on a pause (21 Dec 2026)
      throw e;
    }

    if (res.status === 204) return null;
    return await res.json();
  } catch (err) {
    console.warn(`API call ${endpoint} failed:`, err.message);
    throw err;
  }
}

export const api = {
  // Analytics & Dashboard
  getDashboardOverview: () => request('/analytics/dashboard-overview/'),

  // Employees & Organization
  getEmployees: (params = '') => request(`/org/employees/${params}`),
  getDepartments: () => request('/org/departments/'),
  getDesignations: () => request('/org/designations/?page_size=500'),
  getCustomRoles: () => request('/org/custom-roles/?page_size=500'),
  createCustomRole: (data) => request('/org/custom-roles/', { method: 'POST', body: JSON.stringify(data) }),
  updateCustomRole: (id, data) => request(`/org/custom-roles/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  createDesignation: (data) => request('/org/designations/', { method: 'POST', body: JSON.stringify(data) }),
  createDepartment: (data) => request('/org/departments/', { method: 'POST', body: JSON.stringify(data) }),
  updateDepartment: (id, data) => request(`/org/departments/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteDepartment: (id) => request(`/org/departments/${id}/`, { method: 'DELETE' }),
  updateDesignation: (id, data) => request(`/org/designations/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteDesignation: (id) => request(`/org/designations/${id}/`, { method: 'DELETE' }),
  deleteCustomRole: (id) => request(`/org/custom-roles/${id}/`, { method: 'DELETE' }),
  createEmployee: (data) => request('/org/employees/', { method: 'POST', body: JSON.stringify(data) }),
  updateEmployee: (id, data) => request(`/org/employees/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  getNextEmployeeId: () => request('/org/employees/next-id/'),
  getEmployeeLoginLink: (id) => request(`/org/employees/${id}/login-link/`, { method: 'POST', body: JSON.stringify({}) }),
  sendEmployeeInvite: (id) => request(`/org/employees/${id}/send-invite/`, { method: 'POST', body: JSON.stringify({}) }),

  // Passwords
  setPassword: async (uid, token, password) => {
    const res = await fetch(`${API_BASE}/auth/set-password/`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ uid, token, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((Array.isArray(data.detail) ? data.detail.join(' ') : data.detail) || 'Could not set the password.');
    return data;
  },
  forgotPassword: async (email) => {
    const res = await fetch(`${API_BASE}/auth/forgot-password/`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'Could not send the link. Please try again.');
    return data;
  },
  changePassword: (current_password, new_password) =>
    request('/auth/change-password/', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),

  // LMS & Training
  getCourses: () => request('/training/courses/?page_size=2000'),
  getBatches: () => request('/training/batches/?page_size=2000'),
  getClasses: (params = '') => request(`/training/classes/${params}`),
  createCourse: (data) => request('/training/courses/', { method: 'POST', body: JSON.stringify(data) }),
  updateCourse: (id, data) => request(`/training/courses/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteCourse: async (id) => {
    const res = await fetch(`${API_BASE}/training/courses/${id}/`, { method: 'DELETE', headers: getAuthHeader() });
    if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error((Array.isArray(d.detail) ? d.detail.join(' ') : d.detail) || 'Could not delete the course.'); }
  },
  employeeDeleteCheck: (id) => request(`/org/employees/${id}/delete-check/`),
  deleteEmployee: async (id, confirmId) => {
    const res = await fetch(`${API_BASE}/org/employees/${id}/?confirm=${encodeURIComponent(confirmId)}`, { method: 'DELETE', headers: getAuthHeader() });
    if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error((Array.isArray(d.detail) ? d.detail.join(' ') : d.detail) || 'Could not delete the employee.'); }
  },
  deleteBatch: async (id, confirmId) => {
    const res = await fetch(`${API_BASE}/training/batches/${id}/?confirm=${encodeURIComponent(confirmId)}`, { method: 'DELETE', headers: getAuthHeader() });
    if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error((Array.isArray(d.detail) ? d.detail.join(' ') : d.detail) || 'Could not delete the batch.'); }
  },
  createBatch: (data) => request('/training/batches/', { method: 'POST', body: JSON.stringify(data) }),
  updateBatch: (id, data) => request(`/training/batches/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  createClass: (data) => request('/training/classes/', { method: 'POST', body: JSON.stringify(data) }),
  updateClass: (id, data) => request(`/training/classes/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  cancelClass: (id, reason) => request(`/training/classes/${id}/cancel/`, { method: 'POST', body: JSON.stringify({ reason }) }),
  getStudents: (batchId) => request(`/training/students/?batch=${batchId}&page_size=2000`),
  addStudent: (data) => request('/training/students/', { method: 'POST', body: JSON.stringify(data) }),
  updateStudent: (id, data) => request(`/training/students/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteStudent: async (id) => {
    const res = await fetch(`${API_BASE}/training/students/${id}/`, { method: 'DELETE', headers: getAuthHeader() });
    if (!res.ok) throw new Error('Could not remove the student.');
  },
  importStudents: async (batchId, file) => {
    const form = new FormData();
    form.append('file', file);
    const res = await fetch(`${API_BASE}/training/batches/${batchId}/import-students/`, { method: 'POST', headers: getAuthHeader(), body: form });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'Import failed.');
    return data;
  },
  checkClassConflict: (trainerId, date, startTime, endTime) =>
    request(`/training/classes/check-conflict/?trainer_id=${trainerId}&date=${date}&start_time=${startTime}&end_time=${endTime}`),
  completeClass: (id, notes, studentsPresent) =>
    request(`/training/classes/${id}/complete/`, {
      method: 'POST',
      body: JSON.stringify({ completion_notes: notes, students_present_count: studentsPresent })
    }),
  // Create all classes of a batch from a weekly timetable (Director only).
  generateClasses: (batchId, data) =>
    request(`/training/batches/${batchId}/generate-classes/`, { method: 'POST', body: JSON.stringify(data) }),
  assignSubstitute: (id, substituteTrainerId, reason) =>
    request(`/training/classes/${id}/substitute/`, {
      method: 'POST',
      body: JSON.stringify({ substitute_trainer_id: substituteTrainerId, substitution_reason: reason })
    }),

  // Tasks & Workflow
  getTasks: (params = '') => request(`/work/tasks/${params}`),
  createTask: (data) => request('/work/tasks/', { method: 'POST', body: JSON.stringify(data) }),
  acknowledgeTask: (id) => request(`/work/tasks/${id}/acknowledge/`, { method: 'POST' }),
  startTask: (id) => request(`/work/tasks/${id}/start/`, { method: 'POST' }),
  submitReviewTask: (id, notes) => request(`/work/tasks/${id}/submit-review/`, { method: 'POST', body: JSON.stringify({ notes }) }),
  requestReworkTask: (id, reason) => request(`/work/tasks/${id}/request-rework/`, { method: 'POST', body: JSON.stringify({ reason }) }),
  markTaskDone: (id) => request(`/work/tasks/${id}/mark-done/`, { method: 'POST' }),
  approveTask: (id, feedback) => request(`/work/tasks/${id}/approve/`, { method: 'POST', body: JSON.stringify({ feedback }) }),
  deleteTask: (id) => request(`/work/tasks/${id}/`, { method: 'DELETE' }),
  cancelTask: (id, reason) => request(`/work/tasks/${id}/cancel/`, { method: 'POST', body: JSON.stringify({ reason }) }),
  addTaskComment: (id, comment) => request(`/work/tasks/${id}/comment/`, { method: 'POST', body: JSON.stringify({ comment }) }),

  // Daily Work Reports
  getDailyReports: (params = '') => request(`/daily-work/reports/${params}`),
  submitDailyReport: (data) => request('/daily-work/reports/', { method: 'POST', body: JSON.stringify(data) }),
  getMissingReports: (date) => request(`/daily-work/reports/missing/${date ? `?date=${date}` : ''}`),
  updateDailyReport: (id, data) => request(`/daily-work/reports/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  getMyTodayReport: () => request('/daily-work/reports/today/'),
  deleteDailyReport: (id) => request(`/daily-work/reports/${id}/`, { method: 'DELETE' }),
  reviewDailyReport: (id, comment) => request(`/daily-work/reports/${id}/review/`, { method: 'POST', body: JSON.stringify({ comment }) }),

  // Attendance
  getAttendance: (params = '') => request(`/attendance-mgmt/records/${params}`),
  checkIn: (data) => request('/attendance-mgmt/records/check-in/', { method: 'POST', body: JSON.stringify(data) }),
  checkOut: (data) => request('/attendance-mgmt/records/check-out/', { method: 'POST', body: JSON.stringify(data) }),
  getAttendanceToday: () => request('/attendance-mgmt/records/today/'),
  markNoCheckin: (data) => request('/attendance-mgmt/records/mark-no-checkin/', { method: 'POST', body: JSON.stringify(data) }),
  getAttendanceCalendar: (month, employee) => request(`/attendance-mgmt/records/calendar/?month=${month}${employee ? `&employee=${employee}` : ''}`),
  getLopStart: () => request('/attendance-mgmt/lop-start/'),
  setLopStart: (date) => request('/attendance-mgmt/lop-start/', { method: 'POST', body: JSON.stringify({ date }) }),
  getOffices: () => request('/attendance-mgmt/offices/'),
  saveOffice: (data) => (data.id
    ? request(`/attendance-mgmt/offices/${data.id}/`, { method: 'PATCH', body: JSON.stringify(data) })
    : request('/attendance-mgmt/offices/', { method: 'POST', body: JSON.stringify(data) })),
  deleteOffice: (id) => request(`/attendance-mgmt/offices/${id}/`, { method: 'DELETE' }),
  correctAttendance: (id, newStatus, notes, checkOut) =>
    request(`/attendance-mgmt/records/${id}/correction/`, {
      method: 'POST',
      body: JSON.stringify({ status: newStatus, correction_notes: notes, ...(checkOut ? { check_out_time: checkOut } : {}) })
    }),
  // Holidays & company leave days (Director/Admin add/remove; everyone sees)
  getHolidays: (year) => request(`/attendance-mgmt/holidays/${year ? `?year=${year}` : ''}`),
  addHoliday: (data) => request('/attendance-mgmt/holidays/', { method: 'POST', body: JSON.stringify(data) }),
  deleteHoliday: (id) => request(`/attendance-mgmt/holidays/${id}/`, { method: 'DELETE' }),
  removeHolidays: (ids) => request('/attendance-mgmt/holidays/remove/', { method: 'POST', body: JSON.stringify({ ids }) }),
  getPublicHolidays: (year) => request(`/attendance-mgmt/holidays/public/?year=${year}`),
  loadPublicHolidays: (year) => request('/attendance-mgmt/holidays/public/', { method: 'POST', body: JSON.stringify({ year }) }),
  getClassProblems: () => request('/training/classes/problems/'),

  // Leave Management
  getLeaveTypes: () => request('/leave-mgmt/types/'),
  getLeaveBalances: (empId) => request(`/leave-mgmt/balances/${empId ? `?employee=${empId}` : ''}`),
  getMyLeaveBalances: (year) => request(`/leave-mgmt/balances/?mine=1&year=${year}`),
  getLeaveRequests: (params = '') => request(`/leave-mgmt/requests/${params}`),
  getLeaveSummary: (employeeId) => request(`/leave-mgmt/requests/summary/${employeeId ? `?employee=${employeeId}` : ''}`),
  getLeaveBalanceList: () => request('/leave-mgmt/requests/balances/'),
  getWfhRequests: (params = '') => request(`/leave-mgmt/wfh/${params}`),
  applyWfh: (data) => request('/leave-mgmt/wfh/', { method: 'POST', body: JSON.stringify(data) }),
  approveWfh: (id, remarks) => request(`/leave-mgmt/wfh/${id}/approve/`, { method: 'POST', body: JSON.stringify({ remarks }) }),
  rejectWfh: (id, remarks) => request(`/leave-mgmt/wfh/${id}/reject/`, { method: 'POST', body: JSON.stringify({ remarks }) }),
  cancelWfh: (id) => request(`/leave-mgmt/wfh/${id}/cancel/`, { method: 'POST', body: JSON.stringify({}) }),
  getCompOffs: (params = '') => request(`/leave-mgmt/comp-offs/${params}`),
  grantCompOff: (data) => request('/leave-mgmt/comp-offs/', { method: 'POST', body: JSON.stringify(data) }),
  deleteCompOff: (id) => request(`/leave-mgmt/comp-offs/${id}/`, { method: 'DELETE' }),
  applyLeave: (data) => request('/leave-mgmt/requests/', { method: 'POST', body: JSON.stringify(data) }),
  approveLeave: (id, remarks) => request(`/leave-mgmt/requests/${id}/approve/`, { method: 'POST', body: JSON.stringify({ remarks }) }),
  deleteLeave: (id) => request(`/leave-mgmt/requests/${id}/`, { method: 'DELETE' }),
  cancelLeave: (id) => request(`/leave-mgmt/requests/${id}/cancel/`, { method: 'POST', body: JSON.stringify({}) }),
  revokeLeave: (id, dates, reason) => request(`/leave-mgmt/requests/${id}/revoke/`, { method: 'POST', body: JSON.stringify({ dates, reason }) }),
  rejectLeave: (id, remarks) => request(`/leave-mgmt/requests/${id}/reject/`, { method: 'POST', body: JSON.stringify({ remarks }) }),

  // Collaboration & Meetings
  getMeetings: (when = '') => request(`/collab/meetings/?page_size=500${when ? `&when=${when}` : ''}`),
  createMeeting: (data) => request('/collab/meetings/', { method: 'POST', body: JSON.stringify(data) }),
  updateMeeting: (id, data) => request(`/collab/meetings/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteMeeting: (id) => request(`/collab/meetings/${id}/`, { method: 'DELETE' }),
  cancelMeeting: (id, reason) => request(`/collab/meetings/${id}/cancel/`, { method: 'POST', body: JSON.stringify({ reason }) }),
  addMeetingAction: (data) => request('/collab/actions/', { method: 'POST', body: JSON.stringify(data) }),
  removeMeetingAction: async (id) => {
    const res = await fetch(`${API_BASE}/collab/actions/${id}/`, { method: 'DELETE', headers: getAuthHeader() });
    if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error((Array.isArray(d.detail) ? d.detail.join(' ') : d.detail) || 'Could not remove.'); }
  },
  markMeetingActionDone: (id, done = true) => request(`/collab/actions/${id}/done/`, { method: 'POST', body: JSON.stringify({ done }) }),
  convertActionToTask: (actionId) => request(`/collab/actions/${actionId}/convert-to-task/`, { method: 'POST' }),

  // Documents
  getDocCategories: () => request('/docs/categories/?page_size=500'),
  createDocCategory: (name) => request('/docs/categories/', { method: 'POST', body: JSON.stringify({ name }) }),
  getDocuments: (params = '') => request(`/docs/files/${params}`),
  getDocEmployees: () => request('/docs/files/employees/'),
  updateDocument: (id, data) => request(`/docs/files/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  archiveDocument: (id, archive = true) => request(`/docs/files/${id}/archive/`, { method: 'POST', body: JSON.stringify({ archive }) }),
  deleteDocument: (id) => request(`/docs/files/${id}/`, { method: 'DELETE' }),
  uploadDocument: async (formData) => {
    const res = await fetch(`${API_BASE}/docs/files/`, { method: 'POST', headers: getAuthHeader(), body: formData });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) { endSession('Your session has ended. Please log in again.'); throw new Error('Session ended.'); }
    if (!res.ok) {
      const first = data.detail || Object.values(data)[0];
      throw new Error((Array.isArray(first) ? first.join(' ') : first) || 'Upload failed.');
    }
    return data;
  },
  downloadDocument: async (id, filename) => {
    const res = await fetch(`${API_BASE}/docs/files/${id}/download/`, { headers: getAuthHeader() });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || 'Download failed.');
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = filename || 'document';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  // Nightly backups (Admin, hosting 10 Dec 2026)
  // Admin: test data clean-up (9 Dec 2026, brought back 17 Dec 2026)
  getCleanup: () => request('/admin-tools/cleanup/'),
  cleanupCategories: (categories) => request('/admin-tools/cleanup/', { method: 'POST', body: JSON.stringify({ categories, confirm: 'DELETE' }) }),
  cleanupPerson: (employee) => request('/admin-tools/cleanup/person/', { method: 'POST', body: JSON.stringify({ employee, confirm: 'DELETE' }) }),
  getBackups: () => request('/admin-tools/backups/'),
  makeBackup: () => request('/admin-tools/backups/', { method: 'POST' }),
  downloadBackup: async (name) => {
    const res = await fetch(`${API_BASE}/admin-tools/backups/${encodeURIComponent(name)}/`, { headers: getAuthHeader() });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || 'Download failed.');
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  // Payroll (owner, 3 Dec 2026): Admin manages; everyone sees their own pay
  getMySalary: () => request('/payroll/summary/me/'),
  getPayrollAdminSummary: () => request('/payroll/summary/admin/'),
  getSalaryOverview: () => request('/payroll/salaries/overview/'),
  getSalaryHistory: (employeeId) => request(`/payroll/salaries/?employee=${employeeId}`),
  setSalary: (data) => request('/payroll/salaries/', { method: 'POST', body: JSON.stringify(data) }),
  deleteSalary: (id) => request(`/payroll/salaries/${id}/`, { method: 'DELETE' }),
  getPayrollMonth: (month) => request(`/payroll/runs/month/?month=${month}`),
  preparePayroll: (month) => request('/payroll/runs/prepare/', { method: 'POST', body: JSON.stringify({ month }) }),
  finalizePayroll: (month) => request('/payroll/runs/finalize/', { method: 'POST', body: JSON.stringify({ month }) }),
  reopenPayroll: (month, reason) => request('/payroll/runs/reopen/', { method: 'POST', body: JSON.stringify({ month, reason }) }),
  markSalariesPaid: (month, paid, ids) => request('/payroll/runs/mark-paid/', { method: 'POST', body: JSON.stringify({ month, paid, ...(ids ? { ids } : {}) }) }),
  adjustPayslip: (id, data) => request(`/payroll/payslips/${id}/`, { method: 'PATCH', body: JSON.stringify(data) }),
  getPayDetails: (employeeId) => request(`/payroll/pay-details/?employee=${employeeId}`),
  savePayDetails: (data) => request('/payroll/pay-details/', { method: 'POST', body: JSON.stringify(data) }),
  getMyPayDetails: () => request('/payroll/pay-details/mine/'),
  saveMyPayDetails: (data) => request('/payroll/pay-details/mine/', { method: 'POST', body: JSON.stringify(data) }),
  getAdvances: () => request('/payroll/advances/'),
  requestAdvance: (data) => request('/payroll/advances/', { method: 'POST', body: JSON.stringify(data) }),
  approveAdvance: (id, note, confirmOver) => request(`/payroll/advances/${id}/approve/`, { method: 'POST', body: JSON.stringify({ note, ...(confirmOver ? { confirm_over: true } : {}) }) }),
  rejectAdvance: (id, note) => request(`/payroll/advances/${id}/reject/`, { method: 'POST', body: JSON.stringify({ note }) }),
  cancelAdvance: (id) => request(`/payroll/advances/${id}/cancel/`, { method: 'POST', body: '{}' }),
  downloadPayrollCSV: async (month) => {
    const res = await fetch(`${API_BASE}/payroll/runs/csv/?month=${month}`, { headers: getAuthHeader() });
    if (!res.ok) throw new Error('Download failed.');
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = `AgenticX_Payroll_${month}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  // Audit Logs
  getAuditLogs: (params = '') => request(`/audit-mgmt/logs/${params}`),
  // Admin: test data clean-up (9 Dec 2026)
  getAuditFilters: () => request('/audit-mgmt/logs/filters/'),

  // Notifications (bell)
  getNotificationSummary: () => request('/alerts/notifications/summary/'),
  getNotifications: (params = '') => request(`/alerts/notifications/${params}`),
  markNotificationRead: (id) => request(`/alerts/notifications/${id}/read/`, { method: 'POST' }),
  markAllNotificationsRead: () => request('/alerts/notifications/read-all/', { method: 'POST' }),

  // Export CSV Reports
  downloadTasksCSV: () => `${API_BASE}/analytics/export/tasks/`,
  downloadAttendanceCSV: () => `${API_BASE}/analytics/export/attendance/`,
  downloadDailyReportsCSV: () => `${API_BASE}/analytics/export/daily-reports/`,
  downloadTrainingCSV: () => `${API_BASE}/analytics/export/training/`,
};

