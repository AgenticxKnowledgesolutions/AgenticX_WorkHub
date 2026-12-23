import React, { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { niceDate, niceRange, niceDays, niceDayList } from '../utils/dates';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import Badge from '../components/Badge';
import Modal from '../components/Modal';
import {
  Calendar,
  Plus,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Clock,
  RefreshCw,
  GraduationCap,
  Home,
  Gift,
  Trash2
} from 'lucide-react';

export default function LeavePortal() {
  const { user, isDirector, isAdmin } = useAuth();
  // Only Director/Admin can see everyone's requests and approve or reject them.
  const canManage = isDirector || isAdmin;
  const todayStr = new Date().toLocaleDateString('en-CA');
  const [requests, setRequests] = useState([]);
  const [leaveFilter, setLeaveFilter] = useState('all');
  const shownRequests = requests.filter((r) => leaveFilter === 'all' || (leaveFilter === 'closed'
    ? ['REJECTED', 'CANCELLED', 'REVOKED'].includes(r.status) : r.status === leaveFilter));
  const [balances, setBalances] = useState([]);
  const [types, setTypes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [isApplyModalOpen, setIsApplyModalOpen] = useState(false);

  // Form state
  const [leaveTypeId, setLeaveTypeId] = useState('');
  const [startDate, setStartDate] = useState(todayStr);
  const [endDate, setEndDate] = useState(todayStr);
  const [reason, setReason] = useState('');
  const [halfDay, setHalfDay] = useState(''); // '' | 'FIRST' | 'SECOND' (owner, 1 Dec 2026)

  // Review state
  const [selectedRequest, setSelectedRequest] = useState(null);
  const [reviewRemarks, setReviewRemarks] = useState('');
  const [isReviewModalOpen, setIsReviewModalOpen] = useState(false);
  const [revokeFor, setRevokeFor] = useState(null); // { req, days: [{date, picked}], reason }
  // Leave rules (owner, 1 Dec 2026): monthly CL, comp-off, WFH.
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get('tab') || 'leave';
  const setTab = (t) => setSearchParams(t === 'leave' ? {} : { tab: t });
  const [summary, setSummary] = useState(null);
  const [wfhList, setWfhList] = useState([]);
  const [compList, setCompList] = useState([]);
  const [wfhForm, setWfhForm] = useState(null);   // { start_date, end_date, reason }
  const [compForm, setCompForm] = useState(null); // { employee, earned_on, reason }
  const [people, setPeople] = useState([]);

  useEffect(() => {
    loadLeaveData();
  }, []);

  const loadLeaveData = async () => {
    try {
      setLoading(true);
      const [reqs, bals, tps, sum, wfh, comp] = await Promise.all([
        api.getLeaveRequests().catch(() => ({ results: [] })),
        api.getMyLeaveBalances(new Date().getFullYear()).catch(() => ({ results: [] })),
        api.getLeaveTypes().catch(() => ({ results: [] })),
        api.getLeaveSummary().catch(() => null),
        api.getWfhRequests().catch(() => ({ results: [] })),
        api.getCompOffs().catch(() => ({ results: [] })),
      ]);
      setSummary(sum);
      setWfhList(wfh.results || wfh || []);
      setCompList(comp.results || comp || []);

      setRequests(reqs.results || reqs || []);
      setBalances(bals.results || bals || []);
      const typeList = tps.results || tps || [];
      setTypes(typeList);
      if (typeList.length) setLeaveTypeId((cur) => cur || String(typeList[0].id));
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleApply = async (e, allowLop = false, holidaysOk = false) => {
    if (e) e.preventDefault();
    try {
      // The server fills in who is applying and counts the working days.
      await api.applyLeave({
        leave_type: parseInt(leaveTypeId),
        start_date: startDate,
        end_date: halfDay ? startDate : endDate,
        half_day: halfDay,
        reason,
        ...(allowLop ? { allow_lop: true } : {}),
        ...(holidaysOk ? { holidays_ok: true } : {}),
      });
      // Owner, 9 Dec 2026: the Admin's leave needs no approval; the Director's goes to the Admin.
      if (user?.role === 'admin') ui.toast.success('Leave recorded (no approval needed).');
      else if (allowLop) ui.toast.success('Leave applied: Casual Leave first, then comp-off, then Loss of Pay.');
      else ui.toast.success(user?.role === 'director' ? 'Leave request sent to the Admin.' : 'Leave request sent for approval.');

      setIsApplyModalOpen(false);
      setReason('');
      setHalfDay('');
      loadLeaveData();
    } catch (err) {
      if (err.code === 'holidays_in_range' && !holidaysOk) {
        // Owner, 23 Dec 2026: the dates include holidays; leave is only for the working days.
        const ok = await ui.confirm({
          title: 'Your dates include a holiday',
          message: `${err.message}\n\nApply for these days?`,
          confirmText: 'Apply for working days',
        });
        if (ok) handleApply(null, allowLop, true);
        return;
      }
      if (err.code === 'cl_insufficient' && !allowLop) {
        // Not enough Casual Leave (owner, 1 Dec 2026): offer the extra days as Loss of Pay.
        const ok = await ui.confirm({
          title: 'Not enough Casual Leave',
          message: `${err.message}\n\nApply like this?${err.message.includes('Loss of Pay') ? ' LOP days are unpaid.' : ''}`,
          confirmText: err.message.includes('Loss of Pay') ? 'Apply with LOP' : 'Apply',
        });
        if (ok) handleApply(null, true, holidaysOk);
        return;
      }
      ui.toast.error(err.message);
    }
  };

  const handleApprove = async () => {
    if (!selectedRequest) return;
    try {
      await api.approveLeave(selectedRequest.id, reviewRemarks.trim() || 'Approved');
      setIsReviewModalOpen(false);
      loadLeaveData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const handleReject = async () => {
    if (!selectedRequest) return;
    if (!reviewRemarks.trim()) {
      ui.toast.error('Please enter a reason for rejecting this leave.');
      return;
    }
    try {
      await api.rejectLeave(selectedRequest.id, reviewRemarks.trim());
      setIsReviewModalOpen(false);
      loadLeaveData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const handleCancel = async (req) => {
    const ok = await ui.confirm({
      title: 'Cancel leave request?',
      message: `${req.leave_type_name}: ${niceDayList(req.leave_dates, req.start_date, req.end_date)} (${niceDays(req.total_days)})`,
      confirmText: 'Cancel Request', cancelText: 'Keep Request', danger: true,
    });
    if (!ok) return;
    try {
      await api.cancelLeave(req.id);
      ui.toast.success('Leave request cancelled.');
      loadLeaveData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const myCode = user?.employee_id;

  // Permanent delete (owner, 9 Dec 2026): Director/Admin. Approved leave is undone first
  // (days back to the balance, "On leave" marks removed).
  const handleDelete = async (req) => {
    const ok = await ui.confirm({
      title: 'Delete leave request permanently?',
      message: `${req.employee_name}: ${req.leave_type_name}, ${niceRange(req.start_date, req.end_date)} (${niceDays(req.total_days)}).${req.status === 'APPROVED' ? ' The days go back to their leave balance and the "On leave" marks in attendance are removed.' : ''} This cannot be undone.`,
      confirmText: 'Delete', danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteLeave(req.id);
      ui.toast.success('Leave request deleted.');
      loadLeaveData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  // Revoke approved leave (owner, 28 Nov 2026): the person came to work, so the chosen days
  // are returned to their leave balance.
  const leaveDaysLeft = (req) => {
    // 23 Dec 2026 gap fix: the server's list already leaves out Sundays, holidays and given-back days.
    if (Array.isArray(req.leave_dates)) return req.leave_dates;
    const out = [];
    const revoked = new Set(req.revoked_dates || []);
    const d = new Date(`${req.start_date}T00:00:00`);
    const end = new Date(`${req.end_date}T00:00:00`);
    while (d <= end) {
      const iso = d.toLocaleDateString('en-CA');
      if (d.getDay() !== 0 && !revoked.has(iso)) out.push(iso);
      d.setDate(d.getDate() + 1);
    }
    return out;
  };
  const openRevoke = (req) => setRevokeFor({ req, days: leaveDaysLeft(req).map((date) => ({ date, picked: true })), reason: 'Came to work' });
  const saveRevoke = async () => {
    const dates = revokeFor.days.filter((d) => d.picked).map((d) => d.date);
    if (!dates.length) { ui.toast.error('Tick at least one day.'); return; }
    if (!revokeFor.reason.trim()) { ui.toast.error('Please give a reason.'); return; }
    try {
      await api.revokeLeave(revokeFor.req.id, dates, revokeFor.reason.trim());
      ui.toast.success(`${dates.length} day(s) returned to ${revokeFor.req.employee_name}'s leave balance.`);
      setRevokeFor(null);
      loadLeaveData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div className="min-w-0 lg:max-w-xl">
          <div className="flex items-center gap-2">
            <Calendar className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">Leave & Work From Home</h1>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {['1 Casual Leave a month (carry up to 3)', 'Comp-off: use in the same month', 'Work from home: needs approval'].map((t) => (
              <span key={t} className="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 text-[11px] font-semibold text-slate-600">{t}</span>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0 lg:justify-end">
          <button
            onClick={() => setIsApplyModalOpen(true)}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-md shadow-blue-900/30 transition-all flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            <span>Apply for Leave</span>
          </button>
          <button
            onClick={() => setWfhForm({ start_date: todayStr, end_date: todayStr, reason: '' })}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-700 text-white shadow-md transition-all flex items-center gap-1.5"
          >
            <Home className="w-4 h-4" />
            <span>Apply WFH</span>
          </button>
          {canManage && (
            <button
              onClick={async () => {
                if (!people.length) { try { const r = await api.getEmployees('?page_size=500'); setPeople((r.results || r || []).filter((p) => p.employment_status === 'ACTIVE')); } catch { /* ignore */ } }
                setCompForm({ employee: '', earned_on: todayStr, reason: '' });
              }}
              className="px-4 py-2 rounded-xl text-xs font-bold bg-white border border-emerald-300 text-emerald-700 hover:bg-emerald-50 transition-all flex items-center gap-1.5"
            >
              <Gift className="w-4 h-4" />
              <span>Grant Comp-off</span>
            </button>
          )}
          <button
            onClick={loadLeaveData}
            className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200 transition-all"
            title="Refresh Leave Data"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* My leave position (owner rules, 1 Dec 2026) */}
      {summary && <LeaveSummaryCards summary={summary} />}
      {summary?.by_month && <MonthWiseLeave summary={summary} />}

      <div className="flex border-b border-slate-200 gap-5 overflow-x-auto">
        {[['leave', `Leave requests (${requests.length})`], ['wfh', `Work from home (${wfhList.length})`], ['comp', `Comp-off (${compList.length})`], ['balance', 'Leave Balance']].map(([id, text]) => (
          <button key={id} onClick={() => setTab(id)} className={`pb-3 text-xs font-bold border-b-2 whitespace-nowrap ${tab === id ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{text}</button>
        ))}
      </div>

      {tab === 'wfh' && <WfhTable rows={wfhList} canManage={canManage} myCode={myCode} reload={loadLeaveData} />}
      {tab === 'comp' && <CompTable rows={compList} canManage={canManage} reload={loadLeaveData} />}
      {tab === 'balance' && <BalanceTable canManage={canManage} />}

      {/* Leave Requests Table */}
      {tab === 'leave' && <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-100 bg-slate-50/50 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
            {canManage ? 'Leave requests' : 'My leave requests'}
          </h3>
          <div className="flex flex-wrap gap-1 bg-slate-100 p-1 rounded-lg border border-slate-200">
            {[['all', 'All', requests.length], ['PENDING', 'Waiting for approval', requests.filter((r) => r.status === 'PENDING').length],
              ['APPROVED', 'Approved', requests.filter((r) => r.status === 'APPROVED').length],
              ['closed', 'Rejected / cancelled', requests.filter((r) => ['REJECTED', 'CANCELLED', 'REVOKED'].includes(r.status)).length]].map(([id, t, n]) => (
              <button key={id} onClick={() => setLeaveFilter(id)} className={`px-2.5 py-1 rounded-md text-[11px] font-bold ${leaveFilter === id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>{t} ({n})</button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
              <tr>
                {canManage && <th className="px-5 py-3.5 font-bold">Employee</th>}
                <th className="px-5 py-3.5 font-bold">Leave Type</th>
                <th className="px-5 py-3.5 font-bold">Dates Requested</th>
                <th className="px-5 py-3.5 font-bold">Days</th>
                <th className="px-5 py-3.5 font-bold">Classes affected</th>
                <th className="px-5 py-3.5 font-bold">Status</th>
                <th className="px-5 py-3.5 font-bold text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shownRequests.length === 0 && <tr><td colSpan={7} className="px-5 py-10 text-center text-slate-400">Nothing here.</td></tr>}
              {shownRequests.map((req) => (
                <tr key={req.id} className="hover:bg-slate-50/70 transition-colors">
                  {canManage && <td className="px-5 py-3.5 font-bold text-slate-900">
                    {req.employee_name}
                    <span className="text-[10px] text-slate-400 block font-normal">{req.employee_id_code}</span>
                  </td>}
                  <td className="px-5 py-3.5 font-medium text-slate-700">{req.leave_type_name} ({req.leave_type_code})</td>
                  <td className="px-5 py-3.5 text-slate-600">{req.half_day ? <>{niceDate(req.start_date)}<span className="block text-[10px] font-semibold text-amber-700">Half day: {req.half_day === 'FIRST' ? 'first half (morning)' : 'second half (afternoon)'}</span></> : niceDayList(req.leave_dates, req.start_date, req.end_date)}</td>
                  <td className="px-5 py-3.5 font-semibold text-slate-800 whitespace-nowrap">{niceDays(req.total_days)}
                    {(req.lop_days > 0 || req.comp_days > 0) && <span className="block text-[10px] font-bold text-rose-600">{splitLabel(req)}</span>}
                    {req.auto_marked && <span className="inline-block mt-0.5 text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200" title="Marked automatically after 5 PM because there was no check-in">No check-in</span>}
                    {Number(req.revoked_days) > 0 && <span className="block text-[10px] font-normal text-violet-700">{niceDays(req.revoked_days)} returned</span>}
                  </td>
                  <td className="px-5 py-3.5">
                    {req.affected_classes_count > 0 && ['PENDING', 'APPROVED'].includes(req.status) ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-bold text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
                        <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
                        <span>{req.affected_classes_count} class{req.affected_classes_count === 1 ? '' : 'es'}: substitute needed</span>
                      </span>
                    ) : (
                      <span className="text-[11px] text-slate-300">—</span>
                    )}
                  </td>
                  <td className="px-5 py-3.5"><Badge variant={req.status}>{req.status.replace(/_/g, ' ')}</Badge></td>
                  <td className="px-5 py-3.5 text-right">
                    {req.status === 'PENDING' && req.employee_id_code === myCode ? (
                      <button
                        onClick={() => handleCancel(req)}
                        className="px-3 py-1 text-xs font-semibold text-rose-600 bg-rose-50 hover:bg-rose-100 rounded-lg transition-colors"
                      >
                        Cancel
                      </button>
                    ) : req.status === 'APPROVED' && canManage && (req.employee_id_code !== myCode || user?.role === 'admin') ? (
                      <button
                        onClick={() => openRevoke(req)}
                        title="The person came to work: return leave days to their balance"
                        className="px-3 py-1 text-xs font-semibold text-violet-700 bg-violet-50 hover:bg-violet-100 rounded-lg transition-colors"
                      >
                        Revoke
                      </button>
                    ) : req.status === 'PENDING' && canManage ? (
                      <button
                        onClick={() => {
                          setSelectedRequest(req);
                          setReviewRemarks('');
                          setIsReviewModalOpen(true);
                        }}
                        className="px-3 py-1 text-xs font-semibold text-blue-600 bg-blue-50 hover:bg-blue-100 rounded-lg transition-colors"
                      >
                        Review
                      </button>
                    ) : (
                      <span className="text-slate-400 text-xs italic">{req.review_remarks || (req.status === 'PENDING' ? 'Awaiting Director/Admin' : '—')}</span>
                    )}
                    {canManage && (req.employee_id_code !== myCode || user?.role === 'admin') && (
                      <button onClick={() => handleDelete(req)} title="Delete permanently" className="ml-1 p-1.5 rounded-lg text-slate-400 hover:text-rose-700 hover:bg-rose-50 align-middle"><Trash2 className="w-3.5 h-3.5" /></button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>}

      {/* Apply WFH */}
      <Modal isOpen={!!wfhForm} onClose={() => setWfhForm(null)} title="Apply for Work From Home">
        {wfhForm && (
          <form className="space-y-4" onSubmit={async (e) => {
            e.preventDefault();
            const send = async (holidaysOk) => {
              try {
                await api.applyWfh(holidaysOk ? { ...wfhForm, holidays_ok: true } : wfhForm);
                ui.toast.success(user?.role === 'admin' ? 'Work from home recorded (no approval needed).'
                  : user?.role === 'director' ? 'Work from home requested. The Admin will review it.' : 'Work from home requested. The Director/Admin will review it.');
                setWfhForm(null);
                loadLeaveData();
              } catch (err) {
                if (err.code === 'holidays_in_range' && !holidaysOk) {
                  // 23 Dec 2026 gap fix: same holiday message as leave.
                  const ok = await ui.confirm({ title: 'Your dates include a holiday', message: `${err.message}\n\nApply for these days?`,
                    confirmText: 'Apply for working days' });
                  if (ok) send(true);
                  return;
                }
                ui.toast.error(err.message);
              }
            };
            send(false);
          }}>
            <p className="text-xs font-bold text-indigo-700 bg-indigo-50 border border-indigo-100 rounded-lg px-3 py-2">{WFH_SUB}: work online from home or any other place.</p>
            <p className="text-[11px] text-slate-500">Apply in advance. For today, apply at least 30 minutes before your start time and before checking in. On a WFH day, choose "Work from home" when you check in.
              {summary ? ` This week so far: ${summary.wfh.this_week} day(s).` : ''}</p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div><label className="block text-xs font-bold text-slate-700 mb-1">From Date</label>
                <input type="date" required min={todayStr} value={wfhForm.start_date} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
                  onChange={(e) => { const v = e.target.value < todayStr ? todayStr : e.target.value; setWfhForm({ ...wfhForm, start_date: v, end_date: wfhForm.end_date < v ? v : wfhForm.end_date }); }} /></div>
              <div><label className="block text-xs font-bold text-slate-700 mb-1">To Date</label>
                <input type="date" required min={wfhForm.start_date} value={wfhForm.end_date} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
                  onChange={(e) => setWfhForm({ ...wfhForm, end_date: e.target.value < wfhForm.start_date ? wfhForm.start_date : e.target.value })} /></div>
            </div>
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Reason *</label>
              <textarea rows={3} required value={wfhForm.reason} onChange={(e) => setWfhForm({ ...wfhForm, reason: e.target.value })} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg" placeholder="Why do you need to work from home?" /></div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setWfhForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="submit" className="px-4 py-2 text-xs font-bold rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white">Submit WFH Request</button>
            </div>
          </form>
        )}
      </Modal>

      {/* Grant comp-off (Director/Admin) */}
      <Modal isOpen={!!compForm} onClose={() => setCompForm(null)} title="Grant Compensatory Off">
        {compForm && (
          <form className="space-y-4" onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api.grantCompOff({ ...compForm, employee: parseInt(compForm.employee, 10) });
              ui.toast.success('Comp-off granted. The employee has been notified.');
              setCompForm(null);
              loadLeaveData();
            } catch (err) { ui.toast.error(err.message); }
          }}>
            <p className="text-[11px] text-slate-500">Give 1 comp-off to someone who worked on an off day (Sunday, holiday). They must use it in the same month.</p>
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Employee *</label>
              <select required value={compForm.employee} onChange={(e) => setCompForm({ ...compForm, employee: e.target.value })} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg">
                <option value="">Choose…</option>
                {people.filter((p) => (user?.role === 'admin' || p.employee_id !== myCode) && !(user?.role === 'director' && p.user_role === 'admin')).map((p) => <option key={p.id} value={p.id}>{p.full_name} ({p.employee_id})</option>)}
              </select></div>
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Off day they worked *</label>
              <input type="date" required max={todayStr} value={compForm.earned_on} onChange={(e) => setCompForm({ ...compForm, earned_on: e.target.value })} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg" /></div>
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Reason *</label>
              <input required value={compForm.reason} onChange={(e) => setCompForm({ ...compForm, reason: e.target.value })} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg" placeholder="e.g. Worked on Sunday for the admission fair" /></div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setCompForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="submit" className="px-4 py-2 text-xs font-bold rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white">Grant 1 Comp-off</button>
            </div>
          </form>
        )}
      </Modal>

      {/* Revoke Modal */}
      <Modal isOpen={!!revokeFor} onClose={() => setRevokeFor(null)} title={`Revoke leave: ${revokeFor?.req.employee_name || ''}`}>
        {revokeFor && (
          <div className="space-y-4">
            <p className="text-xs text-slate-600">
              Use this when {revokeFor.req.employee_name} came to work on approved leave days. The ticked days are taken off the
              leave and <strong>returned to their {revokeFor.req.leave_type_name} balance</strong>. Their attendance for those days is updated.
            </p>
            <div>
              <div className="text-xs font-bold text-slate-700 mb-1.5">Days they came to work</div>
              {revokeFor.days.length === 0 ? <p className="text-xs text-slate-400">No days left to revoke.</p> : (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {revokeFor.days.map((d, i) => (
                    <label key={d.date} className={`flex items-center gap-2 p-2 rounded-lg border text-xs cursor-pointer ${d.picked ? 'border-violet-300 bg-violet-50' : 'border-slate-200'}`}>
                      <input type="checkbox" checked={d.picked} onChange={() => setRevokeFor({ ...revokeFor, days: revokeFor.days.map((x, j) => (j === i ? { ...x, picked: !x.picked } : x)) })} />
                      {new Date(`${d.date}T00:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })}
                    </label>
                  ))}
                </div>
              )}
            </div>
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Reason *</label>
              <input className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500" value={revokeFor.reason} onChange={(e) => setRevokeFor({ ...revokeFor, reason: e.target.value })} />
            </div>
            {revokeFor.req.revoke_notes && <p className="text-[11px] text-slate-500 whitespace-pre-line p-2 rounded-lg bg-slate-50 border border-slate-200">{revokeFor.req.revoke_notes}</p>}
            <div className="flex justify-end gap-2">
              <button onClick={() => setRevokeFor(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Close</button>
              <button onClick={saveRevoke} className="px-4 py-2 text-xs font-bold rounded-lg bg-violet-600 hover:bg-violet-700 text-white">
                Revoke {revokeFor.days.filter((d) => d.picked).length} day(s) & return to balance
              </button>
            </div>
          </div>
        )}
      </Modal>

      {/* Review Modal */}
      <Modal
        isOpen={isReviewModalOpen}
        onClose={() => setIsReviewModalOpen(false)}
        title={`Review Leave Application: ${selectedRequest?.employee_name}`}
      >
        <div className="space-y-4">
          <div className="p-3 bg-slate-50 rounded-xl border border-slate-200 text-xs space-y-1">
            <p><strong>Dates:</strong> {niceDayList(selectedRequest?.leave_dates, selectedRequest?.start_date, selectedRequest?.end_date)} ({niceDays(selectedRequest?.total_days)}){selectedRequest?.half_day ? ` • ${selectedRequest.half_day_label}` : ''}</p>
            {selectedRequest?.comp_days > 0 && <p className="text-emerald-700 font-semibold">Includes {selectedRequest.comp_days} day(s) Compensatory Off: {(selectedRequest.comp_dates || []).join(', ')}</p>}
            {selectedRequest?.lop_days > 0 && <p className="text-rose-700 font-semibold">Includes {selectedRequest.lop_days} day(s) Loss of Pay (not enough Casual Leave): {(selectedRequest.lop_dates || []).join(', ')}</p>}
            <p><strong>Reason:</strong> {selectedRequest?.reason}</p>
            {selectedRequest?.affected_classes_count > 0 && (
              <p className="text-amber-800 font-bold flex items-center gap-1 mt-2">
                <AlertTriangle className="w-4 h-4" />
                <span>Trainer has {selectedRequest.affected_classes_count} scheduled class during this window. Allocate substitute in Timetable module.</span>
              </p>
            )}
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Remarks (required when rejecting)</label>
            <textarea
              rows={3}
              value={reviewRemarks}
              onChange={(e) => setReviewRemarks(e.target.value)}
              placeholder="Approval note or feedback on alternative coverage..."
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              onClick={handleReject}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-rose-600 hover:bg-rose-700 text-white"
            >
              Reject Request
            </button>
            <button
              onClick={handleApprove}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white"
            >
              Approve & Update Attendance
            </button>
          </div>
        </div>
      </Modal>

      {/* Apply Leave Modal */}
      <Modal
        isOpen={isApplyModalOpen}
        onClose={() => setIsApplyModalOpen(false)}
        title="Apply for Leave"
      >
        <form onSubmit={handleApply} className="space-y-4">
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Leave Category</label>
            <select
              value={leaveTypeId}
              onChange={(e) => setLeaveTypeId(e.target.value)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            >
              {types.map((t) => (
                <option key={t.id} value={t.id}>{t.name} ({t.code})</option>
              ))}
            </select>
            {summary && (() => {
              const t = types.find((x) => String(x.id) === String(leaveTypeId));
              if (!t) return null;
              if (t.code === 'CL') return <p className="text-[11px] text-slate-500 mt-1">This month you can take {summary.cl.this_month_after_pending} Casual Leave (after pending requests). For a later month, the month's own credit plus what is carried forward (max 3) applies. Days beyond that can be taken as Loss of Pay (unpaid).</p>;
              if (t.code === 'COMP') return <p className="text-[11px] text-slate-500 mt-1">{summary.comp.this_month_after_pending} comp-off available this month (use by {summary.comp.expires_on}).</p>;
              return null;
            })()}
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Duration</label>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              {[['', 'Full day(s)'], ['FIRST', 'Half day: morning'], ['SECOND', 'Half day: afternoon']].map(([id, text]) => (
                <button key={id || 'full'} type="button" onClick={() => { setHalfDay(id); if (id) setEndDate(startDate); }}
                  className={`px-3 py-2 rounded-lg text-xs font-semibold border-2 ${halfDay === id ? 'border-blue-600 bg-blue-50 text-blue-800' : 'border-slate-200 text-slate-600 hover:border-slate-300'}`}>{text}</button>
              ))}
            </div>
            {halfDay && <p className="text-[11px] text-slate-500 mt-1">Counts as 0.5 day. You still check in for the other half of the day.</p>}
          </div>

          <div className={`grid grid-cols-1 ${halfDay ? '' : 'sm:grid-cols-2'} gap-3`}>
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">{halfDay ? 'Date' : 'From Date'}</label>
              <input
                type="date"
                required
                value={startDate}
                min={new Date().toLocaleDateString('en-CA')}
                onChange={(e) => {
                  // No past dates (owner, 28 Nov 2026): a typed past date snaps back to today.
                  const today = new Date().toLocaleDateString('en-CA');
                  let v = e.target.value;
                  if (v && v < today) { v = today; ui.toast.info('Leave can only be applied from today onwards.'); }
                  setStartDate(v);
                  if (endDate && v > endDate) setEndDate(v);
                }}
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              />
            </div>
            <div className={halfDay ? 'hidden' : ''}>
              <label className="block text-xs font-bold text-slate-700 mb-1">To Date</label>
              <input
                type="date"
                required
                value={endDate}
                min={startDate || new Date().toLocaleDateString('en-CA')}
                onChange={(e) => {
                  const floor = startDate || new Date().toLocaleDateString('en-CA');
                  setEndDate(e.target.value && e.target.value < floor ? floor : e.target.value);
                }}
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              />
            </div>
          </div>

          <p className="text-[11px] text-slate-500">
            Sundays are not counted. Your request goes to Director/Admin for approval.
          </p>

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Reason for Leave *</label>
            <textarea
              rows={3}
              required
              placeholder="State reason (e.g. personal exigency, medical, seminar attendance)..."
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setIsApplyModalOpen(false)}
              className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white"
            >
              Submit Application
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}


// ---------- Leave position cards (owner rules, 1 Dec 2026) ----------
function LeaveSummaryCards({ summary }) {
  const cl = summary.cl;
  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-slate-500 uppercase tracking-wider">Casual Leave (CL)</span>
          <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-blue-50 text-blue-700">{cl.this_month.name}</span>
        </div>
        <div className="mt-3 flex items-baseline gap-2">
          <span className="text-3xl font-extrabold text-slate-900">{cl.this_month.remaining}</span>
          <span className="text-xs text-slate-400">of {cl.this_month.available} available this month</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">{cl.year_used} used this year{cl.lop_year ? ` • ${cl.lop_year} LOP` : ''}{cl.next_month ? ` • ${cl.next_month.name}: up to ${cl.next_month.available}` : ''}</p>
        <div className="mt-3 grid grid-cols-12 gap-0.5" title="Month by month: available / used">
          {cl.months.map((m) => (
            <div key={m.month} title={`${m.name}: ${m.available} available, ${m.used} used`}
              className={`h-6 rounded text-[9px] flex items-center justify-center font-bold ${m.month === cl.this_month.month ? 'ring-2 ring-blue-500' : ''} ${m.used ? 'bg-blue-600 text-white' : m.available ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-300'}`}>
              {m.name[0]}
            </div>
          ))}
        </div>
      </div>
      <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-slate-500 uppercase tracking-wider">Compensatory Off</span>
          <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-emerald-50 text-emerald-700">{summary.comp.this_month.name}</span>
        </div>
        <div className="mt-3 flex items-baseline gap-2">
          <span className="text-3xl font-extrabold text-slate-900">{summary.comp.this_month.remaining}</span>
          <span className="text-xs text-slate-400">available this month</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          {summary.comp.this_month.earned ? `Earned ${summary.comp.this_month.earned} this month • use by ${summary.comp.expires_on}` : 'Earned by working on an off day (granted by the Director/Admin).'}
        </p>
      </div>
      <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div className="flex items-center justify-between">
          <div>
            <span className="text-xs font-bold text-slate-500 uppercase tracking-wider block">Work From Home</span>
            <span className="text-[10px] font-semibold text-indigo-600">{WFH_SUB}</span>
          </div>
          <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-50 text-indigo-700">This week</span>
        </div>
        <div className="mt-3 flex items-baseline gap-2">
          <span className="text-3xl font-extrabold text-slate-900">{summary.wfh.this_week}</span>
          <span className="text-xs text-slate-400">day(s) this week</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">Apply in advance or on the day. Pending requests count too.</p>
      </div>
    </div>
  );
}

const range = (a, b) => niceRange(a, b);
const WFH_SUB = 'Remote work · Online, from anywhere'; // owner, 2 Dec 2026: standard WFH sub-heading

// '2 CL + 1 Comp-off + 1 LOP' for one request.
function splitLabel(req) {
  const comp = Number(req.comp_days) || 0, lop = Number(req.lop_days) || 0;
  const main = Number(req.total_days) - comp - lop;
  return [main > 0 && `${main} ${req.leave_type_code}`, comp > 0 && `${comp} Comp-off`, lop > 0 && `${lop} LOP`].filter(Boolean).join(' + ');
}

// ---------- Month-wise leave taken (owner, 2 Dec 2026) ----------
function MonthWiseLeave({ summary }) {
  const [open, setOpen] = useState(false);
  const rows = summary.by_month;
  const t = summary.year_totals;
  const thisMonth = new Date(summary.today).getMonth() + 1;
  const n = (v) => (v ? v : <span className="text-slate-300">–</span>);
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
      <button onClick={() => setOpen(!open)} className="w-full p-4 flex items-center justify-between gap-3 text-left hover:bg-slate-50">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">Month-wise leave taken ({summary.year})</h3>
          <p className="text-[11px] text-slate-500 mt-0.5">
            {t.total} day(s) taken this year: {t.cl} CL • {t.comp} Comp-off • {t.lop} LOP{t.no_checkin ? ` • ${t.no_checkin} no check-in (LOP)` : ''}{t.other ? ` • ${t.other} other` : ''}{t.pending ? ` • ${t.pending} waiting for approval` : ''}
          </p>
        </div>
        <span className="text-xs font-bold text-blue-600 whitespace-nowrap">{open ? 'Hide' : 'Show'}</span>
      </button>
      {open && (
        <div className="overflow-x-auto border-t border-slate-100">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600 uppercase tracking-wider text-[11px]">
              <tr>
                <th className="px-4 py-2.5 font-bold">Month</th>
                <th className="px-4 py-2.5 font-bold text-right">Casual Leave</th>
                <th className="px-4 py-2.5 font-bold text-right">Comp-off</th>
                <th className="px-4 py-2.5 font-bold text-right">Loss of Pay</th>
                <th className="px-4 py-2.5 font-bold text-right" title="Unpaid days with no check-in and no leave request (see the Attendance page)">No check-in (LOP)</th>
                <th className="px-4 py-2.5 font-bold">Loss of Pay dates</th>
                <th className="px-4 py-2.5 font-bold text-right">Total taken</th>
                <th className="px-4 py-2.5 font-bold text-right">Waiting approval</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((m) => (
                <tr key={m.month} className={m.month === thisMonth ? 'bg-blue-50/50' : ''}>
                  <td className="px-4 py-2 font-semibold text-slate-800">{m.name}{m.month === thisMonth && <span className="ml-2 text-[10px] font-bold text-blue-600">this month</span>}</td>
                  <td className="px-4 py-2 text-right text-slate-700">{n(m.cl)}</td>
                  <td className="px-4 py-2 text-right text-emerald-700">{n(m.comp)}</td>
                  <td className="px-4 py-2 text-right text-rose-600 font-semibold">{n(m.lop)}</td>
                  <td className="px-4 py-2 text-right text-rose-600 font-semibold">{n(m.no_checkin)}</td>
                  <td className="px-4 py-2 text-[11px] text-rose-700">{m.lop_dates?.length ? m.lop_dates.map((x) => `${niceDate(x.date)}${x.half ? ' (½)' : ''}${x.why === 'no check-in' ? ' – no check-in' : ''}`).join(', ') : <span className="text-slate-300">–</span>}</td>
                  <td className="px-4 py-2 text-right font-bold text-slate-900">{n(m.total)}</td>
                  <td className="px-4 py-2 text-right text-amber-700">{n(m.pending)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot className="bg-slate-50 font-bold text-slate-900">
              <tr>
                <td className="px-4 py-2.5">Year total</td>
                <td className="px-4 py-2.5 text-right">{t.cl}</td>
                <td className="px-4 py-2.5 text-right">{t.comp}</td>
                <td className="px-4 py-2.5 text-right text-rose-600">{t.lop}</td>
                <td className="px-4 py-2.5 text-right text-rose-600">{t.no_checkin || 0}</td>
                <td className="px-4 py-2.5" />
                <td className="px-4 py-2.5 text-right">{t.total}</td>
                <td className="px-4 py-2.5 text-right">{t.pending}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  );
}

function WfhTable({ rows, canManage, myCode, reload }) {
  const review = async (r, approve) => {
    const remarks = await ui.prompt({
      title: `${approve ? 'Approve' : 'Reject'} work from home: ${r.employee_name}`, message: `${range(r.start_date, r.end_date)} (${r.total_days} day(s))\nReason: ${r.reason}`,
      label: approve ? 'Note (optional)' : 'Reason for rejecting', required: !approve, multiline: true,
      confirmText: approve ? 'Approve' : 'Reject', danger: !approve,
    });
    if (remarks === null) return;
    try {
      const res = await (approve ? api.approveWfh(r.id, remarks) : api.rejectWfh(r.id, remarks));
      ui.toast.success(approve ? 'Approved.' : 'Rejected.');
      if (res?.worked_days?.length) {
        ui.alert({ title: 'Already worked from home', message: `${r.employee_name} had already checked in from home on ${res.worked_days.join(', ')}. That attendance stays as Work from home, with a note. If it should be different, correct it on the Attendance page.` });
      }
      reload();
    } catch (err) { ui.toast.error(err.message); }
  };
  const cancel = async (r) => {
    if (!(await ui.confirm({ title: 'Cancel this WFH request?', message: range(r.start_date, r.end_date), confirmText: 'Cancel request', danger: true }))) return;
    try { const res = await api.cancelWfh(r.id); ui.toast.success(res?.detail || 'Cancelled.'); reload(); } catch (err) { ui.toast.error(err.message); }
  };
  const today = new Date().toLocaleDateString('en-CA');
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-x-auto">
      <div className="p-4 border-b border-slate-100 bg-slate-50/50">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">Work From Home Requests ({rows.length})</h3>
        <p className="text-[11px] font-semibold text-indigo-600 mt-0.5">{WFH_SUB}</p>
      </div>
      <table className="w-full text-left text-xs min-w-[720px]">
        <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
          <tr><th className="px-5 py-3 font-bold">Employee</th><th className="px-5 py-3 font-bold">Dates</th><th className="px-5 py-3 font-bold">Days</th><th className="px-5 py-3 font-bold">Reason</th><th className="px-5 py-3 font-bold">Status</th><th className="px-5 py-3 font-bold text-right">Action</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.length === 0 && <tr><td colSpan={6} className="px-5 py-10 text-center text-slate-400">No work-from-home requests.</td></tr>}
          {rows.map((r) => {
            const mine = r.employee_id_code === myCode;
            return (
              <tr key={r.id} className="hover:bg-slate-50/70">
                <td className="px-5 py-3 font-bold text-slate-900">{r.employee_name}<span className="text-[10px] text-slate-400 block font-normal">{r.employee_id_code}</span></td>
                <td className="px-5 py-3 text-slate-600">{niceDayList(r.leave_dates, r.start_date, r.end_date)}</td>
                <td className="px-5 py-3 font-semibold">{r.total_days} d</td>
                <td className="px-5 py-3 text-slate-600 max-w-[260px]">{r.reason}{r.review_remarks && <span className="block text-[10px] text-slate-400">Note: {r.review_remarks}</span>}</td>
                <td className="px-5 py-3"><Badge variant={r.status}>{r.status}</Badge></td>
                <td className="px-5 py-3 text-right whitespace-nowrap">
                  {r.status === 'PENDING' && canManage && !mine && (
                    <span className="inline-flex gap-1">
                      <button onClick={() => review(r, true)} className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-emerald-50 text-emerald-700 hover:bg-emerald-100">Approve</button>
                      <button onClick={() => review(r, false)} className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-rose-50 text-rose-700 hover:bg-rose-100">Reject</button>
                    </span>
                  )}
                  {mine && ['PENDING', 'APPROVED'].includes(r.status) && r.end_date >= today && (
                    <button onClick={() => cancel(r)} className="px-2.5 py-1 rounded-lg text-[11px] font-semibold text-rose-600 bg-rose-50 hover:bg-rose-100">Cancel</button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function CompTable({ rows, canManage, reload }) {
  const remove = async (c) => {
    if (!(await ui.confirm({ title: 'Remove this comp-off?', message: `${c.employee_name}, earned on ${c.earned_on}`, confirmText: 'Remove', danger: true }))) return;
    try { await api.deleteCompOff(c.id); ui.toast.success('Removed.'); reload(); } catch (err) { ui.toast.error(err.message); }
  };
  const expires = (d) => { const x = new Date(`${d}T00:00:00`); return new Date(x.getFullYear(), x.getMonth() + 1, 0).toLocaleDateString('en-CA'); };
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-x-auto">
      <table className="w-full text-left text-xs min-w-[640px]">
        <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
          <tr><th className="px-5 py-3 font-bold">Employee</th><th className="px-5 py-3 font-bold">Off day worked</th><th className="px-5 py-3 font-bold">Use by</th><th className="px-5 py-3 font-bold">Reason</th><th className="px-5 py-3 font-bold">Granted by</th>{canManage && <th className="px-5 py-3" />}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.length === 0 && <tr><td colSpan={canManage ? 6 : 5} className="px-5 py-10 text-center text-slate-400">No compensatory offs yet.</td></tr>}
          {rows.map((c) => (
            <tr key={c.id} className="hover:bg-slate-50/70">
              <td className="px-5 py-3 font-bold text-slate-900">{c.employee_name}<span className="text-[10px] text-slate-400 block font-normal">{c.employee_id_code}</span></td>
              <td className="px-5 py-3">{c.earned_on}</td>
              <td className="px-5 py-3">{expires(c.earned_on)}</td>
              <td className="px-5 py-3 text-slate-600">{c.reason}</td>
              <td className="px-5 py-3 text-slate-600">{c.granted_by_name || '—'}</td>
              {canManage && <td className="px-5 py-3 text-right"><button onClick={() => remove(c)} className="p-1.5 rounded-lg text-rose-600 hover:bg-rose-50" title="Remove"><Trash2 className="w-3.5 h-3.5" /></button></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- Leave Balance tab (owner, 16 Dec 2026) ----------
// Everyone has the tab: Director/Admin see every active employee, others see only themselves.
function BalanceTable({ canManage }) {
  const [data, setData] = useState(null);
  const [q, setQ] = useState('');
  useEffect(() => { api.getLeaveBalanceList().then(setData).catch((e) => { ui.toast.error(e.message); setData({ results: [] }); }); }, []);
  if (!data) return <div className="bg-white rounded-2xl border border-slate-200 p-10 text-center text-xs text-slate-400">Loading…</div>;
  const term = q.trim().toLowerCase();
  const rows = data.results.filter((r) => !term || `${r.employee_name} ${r.employee_id_code} ${r.designation} ${r.department}`.toLowerCase().includes(term));
  const num = (v, tone) => <span className={`font-extrabold ${Number(v) ? tone : 'text-slate-300'}`}>{Number(v) ? v : 0}</span>;
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
      <div className="p-4 border-b border-slate-100 bg-slate-50/50 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">{canManage ? 'Leave balance: everyone' : 'My leave balance'}</h3>
          <p className="text-[11px] text-slate-500 mt-0.5">Leave you can still take in {data.month} {data.year} (pending requests already taken off).</p>
        </div>
        {canManage && data.results.length > 5 && (
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, ID, job…" className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg w-full sm:w-56" />
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs min-w-[720px]">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
            <tr>
              <th className="px-5 py-3 font-bold">Employee</th>
              <th className="px-5 py-3 font-bold text-center">Casual Leave available</th>
              <th className="px-5 py-3 font-bold text-center">Comp-off available</th>
              <th className="px-5 py-3 font-bold text-center">CL used this year</th>
              <th className="px-5 py-3 font-bold text-center">Loss of Pay this year</th>
              <th className="px-5 py-3 font-bold text-center">Waiting for approval</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 && <tr><td colSpan={6} className="px-5 py-10 text-center text-slate-400">No one to show.</td></tr>}
            {rows.map((r) => (
              <tr key={r.employee} className="hover:bg-slate-50/70">
                <td className="px-5 py-3"><span className="font-bold text-slate-900">{r.employee_name}</span>
                  <span className="text-[10px] text-slate-400 block">{[r.employee_id_code, r.designation].filter(Boolean).join(' • ')}</span></td>
                <td className="px-5 py-3 text-center"><span className="text-base">{num(r.cl_available, 'text-blue-700')}</span><span className="text-[10px] text-slate-400"> of {r.cl_month_total}</span></td>
                <td className="px-5 py-3 text-center text-base">{num(r.comp_available, 'text-emerald-700')}</td>
                <td className="px-5 py-3 text-center">{num(r.cl_used_year, 'text-slate-700')}</td>
                <td className="px-5 py-3 text-center">{num(r.lop_year, 'text-rose-600')}</td>
                <td className="px-5 py-3 text-center">{num(r.pending_days, 'text-amber-600')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
