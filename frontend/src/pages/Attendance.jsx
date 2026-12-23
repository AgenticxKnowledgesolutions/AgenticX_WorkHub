import React, { useState, useEffect } from 'react';
import TimeInput from '../components/TimeInput';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { niceDate, niceRange, niceDays, ampm } from '../utils/dates';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import Badge from '../components/Badge';
import Modal from '../components/Modal';
import PunchPanel from '../components/PunchPanel';
import { getDeviceLocation, mapLink } from '../utils/location';
import {
  Clock,
  UserCheck,
  Calendar,
  AlertTriangle,
  CheckCircle2,
  Home,
  ShieldCheck,
  RefreshCw,
  LogOut,
  Edit,
  MapPin,
  Building2,
  Crosshair,
  Trash2,
  Search,
  ChevronLeft,
  ChevronRight,
  CalendarDays,
  ListChecks,
  Ban
} from 'lucide-react';

export default function Attendance() {
  const { user, isDirector, isAdmin } = useAuth();
  // Owner, 8 Dec 2026: the calendar has its own tab so the page is not crowded.
  const [searchParams, setSearchParams] = useSearchParams();
  // Tabs (owner, 8 Dec 2026): Director/Admin = Today & register / Calendar;
  // staff = Today / My records / My Attendance (calendar).
  const rawTab = searchParams.get('tab');
  const pageTab = rawTab === 'calendar' ? 'calendar' : (rawTab === 'records' && !(isDirector || isAdmin) ? 'records' : 'today');
  const setPageTab = (t) => setSearchParams(t === 'today' ? {} : { tab: t }, { replace: true });
  // Only Director/Admin see the full register; everyone else sees only their own records.
  const canSeeRegister = isDirector || isAdmin;
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedRecord, setSelectedRecord] = useState(null);
  const [isCorrectionModalOpen, setIsCorrectionModalOpen] = useState(false);
  const [correctedStatus, setCorrectedStatus] = useState('PRESENT');
  const [correctionNotes, setCorrectionNotes] = useState('');
  const [correctedOut, setCorrectedOut] = useState('');

  // Register shows today's attendance by default (owner, 28 Nov 2026). Earlier days:
  // pick a date, switch to a whole month, and/or search a name or ID.
  const todayISO = new Date().toLocaleDateString('en-CA');
  const [view, setView] = useState('day'); // 'day' | 'month'
  const [day, setDay] = useState(todayISO);
  const [month, setMonth] = useState(todayISO.slice(0, 7));
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const query = view === 'day' ? `?date=${day}&page_size=500` : `?month=${month}&page_size=2000`;
  const queryRef = React.useRef(query);
  queryRef.current = query;

  useEffect(() => { loadAttendance(); }, [query]);
  useEffect(() => {
    const onChange = () => loadAttendance();
    window.addEventListener('attendance-changed', onChange);
    return () => window.removeEventListener('attendance-changed', onChange);
  }, []);

  const loadAttendance = async () => {
    try {
      setLoading(true);
      const res = await api.getAttendance(queryRef.current);
      setRecords(res.results || res || []);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleCorrection = async () => {
    if (!selectedRecord) return;
    if (!correctionNotes.trim()) {
      ui.toast.error('Please enter a reason for the correction.');
      return;
    }
    try {
      await api.correctAttendance(selectedRecord.id, correctedStatus, correctionNotes, correctedOut);
      setIsCorrectionModalOpen(false);
      loadAttendance();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const shiftDay = (n) => { const d = new Date(`${day}T00:00:00`); d.setDate(d.getDate() + n); setDay(d.toLocaleDateString('en-CA')); };
  const q = search.trim().toLowerCase();
  const shown = records
    .filter((r) => !q || [r.employee_name, r.employee_id_code, r.department_name].some((v) => v && v.toLowerCase().includes(q)))
    .filter((r) => !statusFilter || (statusFilter === 'LATE' ? r.is_late : statusFilter === 'NOLOP' ? r.no_checkin_lop : r.status === statusFilter));
  const counts = {
    in: records.filter((r) => r.check_in_time).length,
    office: records.filter((r) => r.check_in_time && r.status !== 'WFH').length,
    wfh: records.filter((r) => r.status === 'WFH').length,
    late: records.filter((r) => r.is_late).length,
    leave: records.filter((r) => r.status === 'LEAVE').length,
    nolop: records.filter((r) => r.no_checkin_lop).length,
  };
  // Owner, 5 Dec 2026: "no check-in" Loss of Pay is shown here, not as a leave request.
  const removeLop = async (rec) => {
    const reason = await ui.prompt({
      title: 'Remove Loss of Pay?',
      message: `${rec.employee_name || 'This person'} was marked Loss of Pay on ${niceDate(rec.date)} because there was no check-in. Remove it only if they were at work. The day becomes Present.`,
      label: 'Reason', placeholder: 'e.g. Was at work, forgot to check in', required: true, confirmText: 'Remove LOP',
    });
    if (reason === null) return;
    try {
      await api.revokeLeave(rec.no_checkin_lop.id, [rec.date], reason);
      ui.toast.success('Loss of Pay removed. The day is now Present.');
      loadAttendance();
    } catch (err) {
      ui.toast.error(err.message || 'Could not remove it.');
    }
  };
  const fmtDay = (d) => new Date(`${d}T00:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <Clock className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">Attendance & Working Hours</h1>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {['Each person has their own working hours (default 9:30 AM – 5:00 PM)', 'Late: check-in after the start time', 'Left early: check-out before the end time', 'Half day under 4 hours (short shifts: under half)', 'Office check-in only inside the office', 'Work from home: anywhere'].map((t) => (
              <span key={t} className="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 text-[11px] font-semibold text-slate-600">{t}</span>
            ))}
          </div>
        </div>

        <button
          onClick={loadAttendance}
          className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200 transition-all self-start sm:self-auto"
          title="Refresh Attendance"
        >
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>

      {/* Page tabs: Director/Admin = register + everyone's calendar; staff = today + my calendar */}
      <div className="flex border-b border-slate-200 gap-6">
        {(canSeeRegister
          ? [['today', 'Today & register', Clock], ['calendar', 'Calendar', CalendarDays]]
          : [['today', 'Today', Clock], ['records', 'My records', ListChecks], ['calendar', 'My Attendance', CalendarDays]]
        ).map(([id, text, Icon]) => (
          <button key={id} onClick={() => setPageTab(id)}
            className={`pb-3 text-sm font-bold border-b-2 flex items-center gap-1.5 ${pageTab === id ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-4 h-4" /> {text}
          </button>
        ))}
      </div>

      {pageTab === 'calendar' ? <AttendanceCalendar canPick={canSeeRegister} /> : (<>
      {/* Punch (trusted attendance, 27 Nov 2026) */}
      {pageTab === 'today' && <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5">
          <div className="flex items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">Today's attendance</h3>
              <p className="text-[11px] text-slate-500">{user?.name}{user?.employee_id ? ` • ${user.employee_id}` : ''}</p>
            </div>
            <ShieldCheck className="w-5 h-5 text-emerald-600" />
          </div>
          <PunchPanel />
        </div>
        <div className="space-y-5">
          {/* Owner, 16 Dec 2026: Director and Admin both manage the no-check-in rule; office location stays Admin only */}
          {canSeeRegister && <LopStartCard />}
          {user?.role === 'admin' && <OfficeLocationCard canEdit />}
          <HolidaysCard canEdit={canSeeRegister} />
        </div>
      </div>}

      {/* Attendance Register Table (Director/Admin: under Today; staff: My records tab) */}
      {(canSeeRegister || pageTab === 'records') && <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-100 bg-slate-50/50 space-y-3">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                {canSeeRegister ? 'Attendance Register' : 'My records'}
              </h3>
              <p className="text-[11px] text-slate-500">
                {view === 'day' ? (day === todayISO ? `Today, ${fmtDay(day)}` : fmtDay(day)) : new Date(`${month}-01T00:00:00`).toLocaleDateString([], { month: 'long', year: 'numeric' })}
                {' • '}{shown.length} record{shown.length === 1 ? '' : 's'}{(q || statusFilter) && shown.length !== records.length ? ` of ${records.length}` : ''}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex bg-slate-100 p-1 rounded-lg">
                {[['day', 'Day'], ['month', 'Month']].map(([id, text]) => (
                  <button key={id} onClick={() => setView(id)} className={`px-3 py-1 rounded-md text-[11px] font-semibold ${view === id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'}`}>{text}</button>
                ))}
              </div>
              {view === 'day' ? (
                <div className="flex items-center gap-1">
                  <button onClick={() => shiftDay(-1)} className="px-2 py-1.5 rounded-lg border border-slate-200 bg-white text-xs hover:bg-slate-100" title="Previous day">‹</button>
                  <input type="date" value={day} max={todayISO} onChange={(e) => setDay(e.target.value || todayISO)} className="px-2 py-1.5 text-xs border border-slate-200 rounded-lg bg-white" />
                  <button onClick={() => shiftDay(1)} disabled={day >= todayISO} className="px-2 py-1.5 rounded-lg border border-slate-200 bg-white text-xs hover:bg-slate-100 disabled:opacity-40" title="Next day">›</button>
                  {day !== todayISO && <button onClick={() => setDay(todayISO)} className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-[11px] font-semibold hover:bg-slate-100">Today</button>}
                </div>
              ) : (
                <input type="month" value={month} max={todayISO.slice(0, 7)} onChange={(e) => setMonth(e.target.value || todayISO.slice(0, 7))} className="px-2 py-1.5 text-xs border border-slate-200 rounded-lg bg-white" />
              )}
            </div>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            {canSeeRegister && (
              <div className="relative flex-1">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name, employee ID or department" className="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg bg-white" />
              </div>
            )}
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white sm:w-48">
              <option value="">All statuses</option>
              <option value="PRESENT">Present</option>
              <option value="WFH">Work from home</option>
              <option value="LATE">Late arrivals</option>
              <option value="HALF_DAY">Half day</option>
              <option value="LEAVE">On leave</option>
              <option value="ABSENT">Absent</option>
              <option value="NOLOP">No check-in (Loss of Pay)</option>
            </select>
          </div>
          {canSeeRegister && view === 'day' && (
            <div className="flex flex-wrap gap-2 text-[11px]">
              {[['Checked in', counts.in, 'text-slate-800'], ['In office', counts.office, 'text-emerald-700'], ['WFH', counts.wfh, 'text-indigo-700'], ['Late', counts.late, 'text-rose-700'], ['On leave', counts.leave, 'text-slate-600'], ...(counts.nolop ? [['No check-in (LOP)', counts.nolop, 'text-rose-700']] : [])].map(([k, v, c]) => (
                <span key={k} className="px-2.5 py-1 rounded-lg bg-white border border-slate-200">{k}: <strong className={c}>{v}</strong></span>
              ))}
            </div>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
              <tr>
                <th className="px-5 py-3.5 font-bold">Date</th>
                {canSeeRegister && <th className="px-5 py-3.5 font-bold">Employee</th>}
                {canSeeRegister && <th className="px-5 py-3.5 font-bold">Department</th>}
                <th className="px-5 py-3.5 font-bold">Check-In</th>
                <th className="px-5 py-3.5 font-bold">Check-Out</th>
                <th className="px-5 py-3.5 font-bold">Location</th>
                <th className="px-5 py-3.5 font-bold">Total Hours</th>
                <th className="px-5 py-3.5 font-bold">Status</th>
                <th className="px-5 py-3.5 font-bold">On time?</th>
                {canSeeRegister && (
                  <th className="px-5 py-3.5 font-bold text-right">Action</th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shown.length === 0 && (
                <tr><td colSpan={canSeeRegister ? 10 : 7} className="px-5 py-10 text-center text-slate-400">
                  {loading ? 'Loading…' : records.length ? 'No records match your search.' : view === 'day' ? (day === todayISO ? (canSeeRegister ? 'No one has checked in yet today.' : "You haven't checked in today.") : 'No attendance record for this day.') : 'No attendance records for this month.'}
                </td></tr>
              )}
              {shown.map((rec) => (
                <tr key={rec.id} className="hover:bg-slate-50/70 transition-colors">
                  <td className="px-5 py-3.5 font-semibold text-slate-700 whitespace-nowrap">{niceDate(rec.date)}</td>
                  {canSeeRegister && <td className="px-5 py-3.5 font-bold text-slate-900">
                    {rec.employee_name}
                    <span className="text-[10px] text-slate-400 block font-normal">{rec.employee_id_code}</span>
                  </td>}
                  {canSeeRegister && <td className="px-5 py-3.5 text-slate-500">{rec.department_name}</td>}
                  <td className="px-5 py-3.5 font-mono text-slate-700 whitespace-nowrap">{ampm(rec.check_in_time) || '—'}</td>
                  <td className="px-5 py-3.5 font-mono text-slate-700 whitespace-nowrap">{ampm(rec.check_out_time) || (rec.missed_check_out
                    ? <span className="font-sans text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200" title="Checked in but never checked out. Use Correct to enter the time.">Missed check-out</span> : '—')}</td>
                  <td className="px-5 py-3.5"><LocationCell rec={rec} /></td>
                  <td className="px-5 py-3.5 font-semibold text-slate-800">{rec.total_hours} hrs</td>
                  <td className="px-5 py-3.5">
                    <Badge variant={rec.status}>{rec.status}</Badge>
                    {rec.no_checkin_lop && (
                      <span className="block w-fit mt-1 text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 whitespace-nowrap"
                        title="No check-in all day and no leave request, so this day is unpaid (Loss of Pay).">
                        No check-in · {rec.no_checkin_lop.half_day ? '½ day ' : ''}Loss of Pay
                      </span>
                    )}
                  </td>
                  <td className="px-5 py-3.5">
                    {!rec.check_in_time ? <span className="text-slate-300">—</span> : (
                      <div className="flex flex-col items-start gap-1 whitespace-nowrap">
                        {rec.is_late
                          ? <span className="text-[11px] font-bold text-rose-600 bg-rose-50 px-2 py-0.5 rounded border border-rose-200">Late (+{rec.late_minutes}m)</span>
                          : <span className="text-[11px] text-emerald-600 font-medium">On time</span>}
                        {rec.left_early && <span className="text-[11px] font-bold text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">Left early (−{rec.early_minutes}m)</span>}
                        {rec.shift_start && rec.shift_end && <span className="text-[10px] text-slate-400">Hours {ampm(rec.shift_start)}–{ampm(rec.shift_end)}</span>}
                      </div>
                    )}
                  </td>
                  {canSeeRegister && (
                    <td className="px-5 py-3.5 text-right whitespace-nowrap">
                      {rec.no_checkin_lop && (
                        <button onClick={() => removeLop(rec)} className="px-2.5 py-1 text-xs font-semibold text-rose-600 hover:bg-rose-50 rounded-lg mr-1">Remove LOP</button>
                      )}
                      {user?.role === 'director' && rec.employee_id_code === user?.employee_id ? (
                        <span className="text-[11px] text-slate-400" title="Your own attendance is corrected by the Admin.">Ask the Admin</span>
                      ) : (
                      <button
                        onClick={() => {
                          setSelectedRecord(rec);
                          setCorrectedStatus(rec.status);
                          setCorrectedOut(rec.check_out_time ? rec.check_out_time.slice(0, 5) : '');
                          setCorrectionNotes('');
                          setIsCorrectionModalOpen(true);
                        }}
                        className="px-2.5 py-1 text-xs font-semibold text-blue-600 hover:bg-blue-50 rounded-lg transition-colors inline-flex items-center gap-1"
                      >
                        <Edit className="w-3 h-3" />
                        <span>Correct</span>
                      </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>}
      </>)}

      {/* Correction Modal */}
      <Modal
        isOpen={isCorrectionModalOpen}
        onClose={() => setIsCorrectionModalOpen(false)}
        title={`Administrative Correction: ${selectedRecord?.employee_name} (${selectedRecord?.date})`}
      >
        <div className="space-y-4">
          <p className="text-xs text-slate-500">
            Each correction is saved with the reason, the date and who made it. Earlier corrections are kept.
          </p>
          {selectedRecord?.no_checkin_lop && (
            <p className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-[11px] text-rose-700">
              This day is Loss of Pay because there was no check-in. Changing it to Present, Work from home or Half day removes the Loss of Pay.
            </p>
          )}
          {selectedRecord?.correction_notes && (
            <div className="p-3 bg-slate-50 rounded-xl border border-slate-200 text-[11px] text-slate-600 whitespace-pre-line">
              <strong className="block text-slate-700 mb-1">Previous corrections</strong>
              {selectedRecord.correction_notes}
            </div>
          )}

          {selectedRecord?.check_in_time && (
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Check-out time {selectedRecord?.missed_check_out && !selectedRecord?.check_out_time ? '(they forgot to check out)' : '(optional)'}</label>
              <TimeInput allowEmpty ariaLabel="Check-out time" value={correctedOut} onChange={setCorrectedOut} />
              <p className="text-[10px] text-slate-500 mt-1">Checked in at {ampm(selectedRecord.check_in_time)}. Hours and Half day are worked out from this time.</p>
            </div>
          )}

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">New Attendance Status</label>
            <select
              value={correctedStatus}
              onChange={(e) => setCorrectedStatus(e.target.value)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            >
              <option value="PRESENT">Present</option>
              <option value="HALF_DAY">Half Day</option>
              <option value="WFH">Work From Home</option>
              <option value="LEAVE">On Leave</option>
              <option value="ABSENT">Absent</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Reason for Adjustment *</label>
            <textarea
              rows={3}
              required
              placeholder="e.g. Employee was on approved client site visit / biometric discrepancy..."
              value={correctionNotes}
              onChange={(e) => setCorrectionNotes(e.target.value)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              onClick={() => setIsCorrectionModalOpen(false)}
              className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              onClick={handleCorrection}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white"
            >
              Save Adjustment & Audit
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}


// Where the person checked in (register column).
function LocationCell({ rec }) {
  if (!rec.check_in_time) return <span className="text-slate-300">—</span>;
  const far = (m) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${m} m`);
  const link = rec.check_in_latitude ? mapLink(rec.check_in_latitude, rec.check_in_longitude) : null;
  let badge;
  if (rec.status === 'WFH') {
    badge = <span className="text-[11px] font-semibold text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded">WFH</span>;
  } else if (rec.check_in_verified) {
    badge = <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded whitespace-nowrap" title={rec.check_in_office_name}>In office ✓ {rec.check_in_distance_m != null ? far(rec.check_in_distance_m) : ''}</span>;
  } else if (!rec.check_in_latitude) {
    badge = <span className="text-[11px] text-slate-400" title="No location was recorded (before location checks, or no office location set)">No location</span>;
  } else {
    badge = <span className="text-[11px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded" title="Checked in before the office location was set, or without location">Not verified</span>;
  }
  return (
    <div className="space-y-0.5">
      {badge}
      {rec.status === 'WFH' && rec.check_in_distance_m != null && <div className="text-[10px] text-slate-400">{far(rec.check_in_distance_m)} from office</div>}
      {link && <a href={link} target="_blank" rel="noopener noreferrer" className="text-[10px] text-blue-600 hover:underline flex items-center gap-0.5"><MapPin className="w-3 h-3" /> Map</a>}
    </div>
  );
}

// Director sets the office location used to verify office check-ins. Admin can view.
function OfficeLocationCard({ canEdit }) {
  const [offices, setOffices] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState('');

  const load = async () => {
    try { const r = await api.getOffices(); setOffices(r.results || r || []); } catch (err) { ui.toast.error(err.message); setOffices([]); }
  };
  useEffect(() => { load(); }, []);

  const useHere = async () => {
    try {
      setBusy('Finding your location…');
      const loc = await getDeviceLocation();
      setForm((f) => ({ ...f, latitude: loc.latitude, longitude: loc.longitude }));
      ui.toast.success(`Location found (accurate to about ${loc.accuracy} m).${loc.accuracy > 100 ? ' For better accuracy, try from a phone with GPS.' : ''}`);
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const save = async (e) => {
    e.preventDefault();
    try {
      setBusy('Saving…');
      await api.saveOffice({ ...form, radius_m: parseInt(form.radius_m, 10) });
      ui.toast.success('Office location saved. Office check-ins are now checked against it.');
      setForm(null);
      load();
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const remove = async (o) => {
    const ok = await ui.confirm({ title: `Remove ${o.name}?`, message: 'Office check-ins will no longer be checked against this location.', confirmText: 'Remove', danger: true });
    if (!ok) return;
    try { await api.deleteOffice(o.id); ui.toast.success('Office location removed.'); load(); } catch (err) { ui.toast.error(err.message); }
  };

  const input = 'w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500';

  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5"><Building2 className="w-4 h-4 text-blue-600" /> Office location</h3>
          <p className="text-[11px] text-slate-500">Office check-in is accepted only within this distance of the office.</p>
        </div>
        {canEdit && !form && (
          <button onClick={() => setForm({ name: offices?.length ? 'Branch office' : 'Main office', latitude: '', longitude: '', radius_m: 150, is_active: true })}
            className="px-3 py-1.5 rounded-lg text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white">{offices?.length ? 'Add office' : 'Set office location'}</button>
        )}
      </div>

      {offices === null ? <p className="text-xs text-slate-400">Loading…</p> : offices.length === 0 && !form ? (
        <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800">
          No office location is set yet, so office check-ins are not being checked. {canEdit ? 'Stand inside the office and press "Set office location".' : 'The Admin needs to set it.'}
        </div>
      ) : (
        <div className="space-y-2">
          {offices.map((o) => (
            <div key={o.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50 flex items-center justify-between gap-3 text-xs">
              <div className="min-w-0">
                <div className="font-bold text-slate-900">{o.name} {!o.is_active && <span className="text-[10px] text-slate-400">(off)</span>}</div>
                <div className="text-slate-500">Within {o.radius_m} m • <a className="text-blue-600 hover:underline" href={mapLink(o.latitude, o.longitude)} target="_blank" rel="noopener noreferrer">View on map</a></div>
                {o.updated_by_name && <div className="text-[10px] text-slate-400">Set by {o.updated_by_name}</div>}
              </div>
              {canEdit && (
                <div className="flex items-center gap-1 flex-shrink-0">
                  <button onClick={() => setForm({ ...o })} className="px-2.5 py-1 rounded-lg text-[11px] font-semibold border border-slate-200 hover:bg-white">Edit</button>
                  <button onClick={() => remove(o)} className="p-1.5 rounded-lg text-rose-600 hover:bg-rose-50" title="Remove"><Trash2 className="w-3.5 h-3.5" /></button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {form && (
        <form onSubmit={save} className="p-4 rounded-xl border border-blue-200 bg-blue-50/40 space-y-3">
          <div><label className="block text-xs font-bold text-slate-700 mb-1">Office name</label><input required className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <button type="button" onClick={useHere} disabled={!!busy} className="w-full px-3 py-2 rounded-lg text-xs font-bold bg-white border border-blue-300 text-blue-700 hover:bg-blue-50 flex items-center justify-center gap-1.5">
            <Crosshair className="w-4 h-4" /> {busy === 'Finding your location…' ? busy : 'Use my current location (stand inside the office)'}
          </button>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Latitude</label><input required type="number" step="0.000001" className={input} value={form.latitude} onChange={(e) => setForm({ ...form, latitude: e.target.value })} placeholder="e.g. 8.893200" /></div>
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Longitude</label><input required type="number" step="0.000001" className={input} value={form.longitude} onChange={(e) => setForm({ ...form, longitude: e.target.value })} placeholder="e.g. 76.614100" /></div>
          </div>
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Allowed distance: {form.radius_m} m</label>
            <input type="range" min="50" max="500" step="10" value={form.radius_m} onChange={(e) => setForm({ ...form, radius_m: e.target.value })} className="w-full" />
            <p className="text-[10px] text-slate-500">150 m suits most offices. Use more if the building is large or phones show poor accuracy indoors.</p>
          </div>
          {form.latitude && form.longitude && <a href={mapLink(form.latitude, form.longitude)} target="_blank" rel="noopener noreferrer" className="text-[11px] text-blue-600 hover:underline flex items-center gap-1"><MapPin className="w-3 h-3" /> Check this point on Google Maps</a>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-white">Cancel</button>
            <button type="submit" disabled={!!busy} className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-70">Save office location</button>
          </div>
        </form>
      )}
    </div>
  );
}


// ---------- Holidays & company leave days (logic-gap fix, 2 Dec 2026) ----------
// Not working days: no Loss of Pay for missing check-in, not counted in leave/WFH, no daily report,
// skipped when generating classes. Director/Admin add and remove; everyone sees the list.
function HolidaysCard({ canEdit }) {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [list, setList] = useState(null);
  const [form, setForm] = useState(null);
  const [publicInfo, setPublicInfo] = useState(null); // Kerala public holidays known for this year
  const load = async () => {
    try { const r = await api.getHolidays(year); setList(Array.isArray(r) ? r : r.results || []); } catch { setList([]); }
    if (canEdit) { try { setPublicInfo(await api.getPublicHolidays(year)); } catch { setPublicInfo(null); } }
  };
  useEffect(() => { load(); }, [year]);
  const addPublic = async () => {
    if (!(await ui.confirm({ title: `Add Kerala public holidays for ${year}?`, message: `${publicInfo.missing} public holiday(s) from the Government of Kerala list will be added. You can remove any day the company works.`, confirmText: 'Add holidays' }))) return;
    try { const r = await api.loadPublicHolidays(year); ui.toast.success(`${r.added} public holiday(s) added.`); load(); } catch (err) { ui.toast.error(err.message); }
  };
  const today = new Date().toLocaleDateString('en-CA');
  const save = async (e) => {
    e.preventDefault();
    try {
      const r = await api.addHoliday({ ...form, end_date: form.end_date || form.date });
      const days = r.added === 1 ? '1 day' : `${r.added} days`;
      ui.toast.success(r.classes_that_day ? `Holiday added (${days}). ${r.classes_that_day} class(es) fall on it: move or cancel them in LMS.` : `Holiday added (${days}).`);
      setForm(null); load();
    } catch (err) { ui.toast.error(err.message); }
  };
  const remove = async (g) => {
    const when = g.items.length > 1 ? `${fmtD(g.from)} to ${fmtD(g.to)} (${g.items.length} days)` : fmtD(g.from);
    if (!(await ui.confirm({ title: 'Remove this holiday?', message: `${g.name}: ${when}. ${g.items.length > 1 ? 'These become normal working days' : 'It becomes a normal working day'} again.`, confirmText: 'Remove', danger: true }))) return;
    // 23 Dec 2026: a whole break is removed in one go (one alert per person whose leave changes).
    try { await api.removeHolidays(g.items.map((h) => h.id)); load(); } catch (err) { ui.toast.error(err.message); load(); }
  };
  // Days in a row with the same name (Sundays in between allowed) show as one line, e.g. a Christmas break.
  const groups = [];
  (list || []).forEach((h) => {
    const g = groups[groups.length - 1];
    const gap = g ? (new Date(`${h.date}T00:00:00`) - new Date(`${g.to}T00:00:00`)) / 86400000 : 99;
    if (g && g.name === h.name && g.kind === h.kind && gap <= 2) { g.to = h.date; g.items.push(h); }
    else groups.push({ name: h.name, kind: h.kind, from: h.date, to: h.date, items: [h] });
  });
  const fmtD = (d) => new Date(`${d}T00:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
  return (
    <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">Holidays {year}</h3>
          <p className="text-[11px] text-slate-500">Public holidays and company leave days are off and paid, like Sunday.</p>
          {canEdit && publicInfo?.missing > 0 && (
            <button onClick={addPublic} className="mt-1 text-[11px] font-bold text-blue-600 hover:underline">+ Add Kerala public holidays ({publicInfo.missing})</button>
          )}
        </div>
        <div className="flex items-center gap-1">
          <button onClick={() => setYear(year - 1)} className="px-2 py-1 text-xs rounded-lg hover:bg-slate-100">‹</button>
          <button onClick={() => setYear(year + 1)} className="px-2 py-1 text-xs rounded-lg hover:bg-slate-100">›</button>
          {canEdit && <button onClick={() => setForm({ date: today, end_date: '', name: '', kind: 'PUBLIC' })} className="ml-1 px-3 py-1.5 text-xs font-bold rounded-lg bg-blue-600 text-white hover:bg-blue-700 whitespace-nowrap">+ Add</button>}
        </div>
      </div>
      {list === null ? <p className="text-xs text-slate-400">Loading…</p> : list.length === 0 ? (
        <p className="text-xs text-slate-400">No holidays added for {year}.{canEdit ? ' Use + Add.' : ''}</p>
      ) : (
        <ul className="divide-y divide-slate-100 max-h-64 overflow-y-auto">
          {groups.map((g) => (
            <li key={g.items[0].id} className={`py-2 flex items-center justify-between gap-2 text-xs ${g.to < today ? 'opacity-50' : ''}`}>
              <span className="min-w-0">
                <span className="font-semibold text-slate-800 block sm:inline-block sm:w-40">{g.items.length > 1 ? `${fmtD(g.from)} – ${fmtD(g.to)}` : fmtD(g.from)}</span>
                <span className="text-slate-700">{g.name}</span>
                {g.items.length > 1 && <span className="ml-1 text-[10px] text-slate-400">({g.items.length} days)</span>}
                <span className={`ml-2 text-[10px] font-bold px-1.5 py-0.5 rounded ${g.kind === 'COMPANY' ? 'bg-violet-50 text-violet-700' : 'bg-emerald-50 text-emerald-700'}`}>{g.kind === 'COMPANY' ? 'Company leave' : 'Public holiday'}</span>
              </span>
              {canEdit && <button onClick={() => remove(g)} className="text-[11px] font-semibold text-rose-600 hover:underline shrink-0">Remove</button>}
            </li>
          ))}
        </ul>
      )}
      <Modal isOpen={!!form} onClose={() => setForm(null)} title="Add holiday">
        {form && (
          <form onSubmit={save} className="space-y-3">
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Name *</label>
              <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Christmas break" className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg" /></div>
            <div><label className="block text-xs font-bold text-slate-700 mb-1">Type</label>
              <div className="grid grid-cols-2 gap-2">
                {[['PUBLIC', 'Public holiday', 'e.g. Onam, Christmas Day'], ['COMPANY', 'Company leave', 'e.g. Christmas break 24–28 Dec']].map(([v, t, ex]) => (
                  <button type="button" key={v} onClick={() => setForm({ ...form, kind: v })}
                    className={`text-left p-2.5 rounded-lg border text-xs ${form.kind === v ? 'border-blue-500 bg-blue-50 text-blue-800' : 'border-slate-200 text-slate-600'}`}>
                    <span className="font-bold block">{t}</span><span className="text-[10px] text-slate-500">{ex}</span>
                  </button>
                ))}
              </div></div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div><label className="block text-xs font-bold text-slate-700 mb-1">From *</label>
                <input type="date" required value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value, end_date: form.end_date && form.end_date < e.target.value ? e.target.value : form.end_date })} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg" /></div>
              <div><label className="block text-xs font-bold text-slate-700 mb-1">To <span className="font-normal text-slate-400">(for more than one day)</span></label>
                <input type="date" min={form.date} value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg" /></div>
            </div>
            <p className="text-[11px] text-slate-500">Sundays inside the range are skipped. Leave already approved on these days is given back automatically.</p>
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setForm(null)} className="px-4 py-2 text-xs font-semibold rounded-lg border border-slate-200">Cancel</button>
              <button type="submit" className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 text-white">Save</button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Owner, 8 Dec 2026: the automatic "no check-in = Loss of Pay" rule starts on the go-live date.
function LopStartCard() {
  const [info, setInfo] = useState(null);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const todayISO = new Date().toLocaleDateString('en-CA');
  const load = async () => {
    try { const r = await api.getLopStart(); setInfo(r); setValue(r.date || ''); } catch { setInfo({ date: null }); }
  };
  useEffect(() => { load(); }, []);
  const save = async (date) => {
    setBusy(true);
    try {
      const r = await api.setLopStart(date);
      setInfo(r); setValue(r.date || '');
      ui.toast.success(date ? `Automatic Loss of Pay starts on ${niceDate(date)}.` : 'Automatic Loss of Pay is paused.');
    } catch (err) { ui.toast.error(err.message); }
    setBusy(false);
  };
  if (!info) return null;
  const on = !!info.date;
  return (
    <div className={`rounded-2xl border shadow-sm p-5 ${on ? 'bg-white border-slate-200' : 'bg-amber-50 border-amber-200'}`}>
      <div className="flex items-start gap-3">
        <Ban className={`w-5 h-5 flex-shrink-0 ${on ? 'text-rose-500' : 'text-amber-600'}`} />
        <div className="flex-1 min-w-0">
          <h3 className="text-sm font-bold text-slate-900">No check-in = Loss of Pay</h3>
          <p className="text-[11px] text-slate-600 mt-0.5">
            {on
              ? <>On from <strong>{niceDate(info.date)}</strong>. A working day with no check-in and no leave is marked Loss of Pay the next morning.</>
              : <>Paused. Set the day WorkHub goes live; from then, a working day with no check-in and no leave is marked Loss of Pay.</>}
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <input type="date" min={todayISO} value={value} onChange={(e) => setValue(e.target.value)} className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-white" />
            <button disabled={busy || !value || value === info.date} onClick={() => save(value)} className="px-3 py-1.5 text-xs font-bold rounded-lg bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50">Save start date</button>
            {on && <button disabled={busy} onClick={() => save('')} className="px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:bg-slate-100">Pause</button>}
          </div>
        </div>
      </div>
    </div>
  );
}

// One person's month as a calendar (owner, 8 Dec 2026; made calmer the same day: "standard way, not
// congested"). Grid on the left, summary on the right. Loss of Pay days are exactly the ones payroll cuts.
const DAY_STYLE = {
  present: { label: 'Present', pill: 'bg-emerald-100 text-emerald-800', dot: 'bg-emerald-500' },
  late: { label: 'Late', pill: 'bg-amber-100 text-amber-800', dot: 'bg-amber-500' },
  wfh: { label: 'WFH', pill: 'bg-indigo-100 text-indigo-800', dot: 'bg-indigo-500' },
  half_day: { label: 'Half day', pill: 'bg-orange-100 text-orange-800', dot: 'bg-orange-500' },
  leave: { label: 'Leave', pill: 'bg-sky-100 text-sky-800', dot: 'bg-sky-500' },
  pending: { label: 'Leave?', pill: 'bg-sky-50 text-sky-600 border border-dashed border-sky-300', dot: 'bg-sky-300' },
  lop: { label: 'LOP', pill: 'bg-rose-100 text-rose-700', dot: 'bg-rose-500' },
  no_checkin: { label: 'LOP', pill: 'bg-rose-100 text-rose-700', dot: 'bg-rose-500' },
  holiday: { label: 'Holiday', pill: 'bg-purple-100 text-purple-800', dot: 'bg-purple-500' },
  not_marked: { label: 'No record', pill: 'bg-slate-100 text-slate-500', dot: 'bg-slate-300' },
  absent: { label: 'Absent', pill: 'bg-rose-50 text-rose-600', dot: 'bg-rose-300' },
  wfh_planned: { label: 'WFH', pill: 'bg-indigo-50 text-indigo-600 border border-dashed border-indigo-300', dot: 'bg-indigo-300' },
  left: { label: 'Left', pill: 'bg-slate-100 text-slate-400', dot: 'bg-slate-200' },
  today: { label: 'Today', pill: 'bg-blue-100 text-blue-700', dot: 'bg-blue-500' },
  sunday: { label: '', pill: '', dot: '' },
  future: { label: '', pill: '', dot: '' },
  not_joined: { label: '', pill: '', dot: '' },
};
const LEGEND = [['present', 'Present'], ['late', 'Late'], ['wfh', 'Work from home'], ['half_day', 'Half day'], ['leave', 'Leave'], ['lop', 'Loss of Pay'], ['holiday', 'Holiday']];
const LOP_WHY = { 'no check-in': 'no check-in', 'absent': 'absent', 'half day worked': 'half day worked', 'leave': 'leave beyond balance', 'half day': 'half-day leave beyond balance' };
const KIND_WORD = { cl: 'Casual Leave', comp: 'Comp-off', lop: 'Loss of Pay (leave beyond balance)', no_checkin: 'Loss of Pay (no check-in)' };

export function AttendanceCalendar({ canPick }) {
  const { user } = useAuth();
  const thisMonth = new Date().toLocaleDateString('en-CA').slice(0, 7);
  const todayISO = new Date().toLocaleDateString('en-CA');
  const [month, setMonth] = useState(thisMonth);
  const lastMonth = (() => { const d = new Date(); d.setMonth(d.getMonth() + 12); return d.toLocaleDateString('en-CA').slice(0, 7); })();
  const [people, setPeople] = useState([]);
  const [who, setWho] = useState('');
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState(null);
  const [loading, setLoading] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!canPick) return;
    api.getEmployees('?page_size=500').then((r) => {
      // Logic-gap fix 9 Dec 2026: Director/Admin can open their own month, and former staff stay viewable.
      // Owner, 9 Dec 2026: the Director starts on their own month and never sees the Admin's;
      // the Admin sees everyone.
      const isDir = user?.role === 'director';
      const all = (r.results || r || []).filter((e) => !(isDir && e.user_role === 'admin'));
      setPeople(all);
      const self = all.find((e) => e.employee_id === user?.employee_id);
      const first = (isDir && self)
        || all.find((e) => e.employment_status === 'ACTIVE' && !['director', 'admin'].includes(e.user_role))
        || self || all[0];
      if (first) setWho(String(first.id));
    }).catch(() => setPeople([]));
  }, [canPick]);

  useEffect(() => {
    if (canPick && !who) return;
    setLoading(true);
    api.getAttendanceCalendar(month, canPick ? who : '')
      .then((r) => { setData(r); setPicked((cur) => r.days.find((d) => d.date === (cur?.date || todayISO)) || null); })
      .catch((err) => { ui.toast.error(err.message); setData(null); })
      .finally(() => setLoading(false));
  }, [month, who, canPick, reloadKey]);

  const shift = (n) => {
    const [y, m] = month.split('-').map(Number);
    const d = new Date(y, m - 1 + n, 1);
    setMonth(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`);
  };
  const monthLabel = new Date(`${month}-01T00:00:00`).toLocaleDateString([], { month: 'long', year: 'numeric' });
  const lead = data ? data.days[0].weekday : 0; // Monday = 0
  const t = data?.totals;

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2">
      {canPick && (
        <select value={who} onChange={(e) => setWho(e.target.value)} className="px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white min-w-[200px]">
          {[
            ...(user?.role === 'director' ? [['You', people.filter((p) => p.employee_id === user?.employee_id)]] : []),
            ['Staff', people.filter((p) => p.employment_status === 'ACTIVE' && !['director', 'admin'].includes(p.user_role))],
            ...(user?.role === 'director' ? [] : [['Director & Admin', people.filter((p) => p.employment_status === 'ACTIVE' && ['director', 'admin'].includes(p.user_role))]]),
            ['Former staff', people.filter((p) => p.employment_status !== 'ACTIVE' && p.employee_id !== user?.employee_id)],
          ].filter(([, list]) => list.length).map(([g, list]) => (
            <optgroup key={g} label={g}>
              {list.map((p) => <option key={p.id} value={p.id}>{p.full_name}{p.employee_id === user?.employee_id ? ' (you)' : ''}</option>)}
            </optgroup>
          ))}
        </select>
      )}
      <div className="flex items-center gap-1">
        <button onClick={() => shift(-1)} className="p-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50" title="Previous month"><ChevronLeft className="w-4 h-4" /></button>
        <button onClick={() => shift(1)} disabled={month >= lastMonth} className="p-2 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-30" title="Next month"><ChevronRight className="w-4 h-4" /></button>
        {month !== thisMonth && <button onClick={() => setMonth(thisMonth)} className="ml-1 px-3 py-2 text-xs font-bold rounded-lg border border-slate-200 bg-white hover:bg-slate-50">Today</button>}
      </div>
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">{monthLabel}</h2>
          <p className="text-xs text-slate-500">
            {data ? `${data.employee.name} • ${data.employee.code} • hours ${ampm(data.employee.work_start)}–${ampm(data.employee.work_end)}` : 'Each day of the month at a glance'}
          </p>
        </div>
        {toolbar}
      </div>

      {canPick && !people.length ? (
        <p className="p-10 text-center text-sm text-slate-400 bg-white rounded-2xl border border-slate-200">No staff to show.</p>
      ) : !data ? (
        <p className="p-10 text-center text-sm text-slate-400 bg-white rounded-2xl border border-slate-200">{loading ? 'Loading…' : 'Nothing to show.'}</p>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_300px] gap-4 items-start">
          {/* Calendar */}
          <div className={`bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden ${loading ? 'opacity-60' : ''}`}>
            <div className="grid grid-cols-7 border-b border-slate-200 bg-slate-50">
              {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => (
                <div key={d} className="py-2 text-center text-[11px] font-bold uppercase tracking-wide text-slate-500">{d}</div>
              ))}
            </div>
            <div className="grid grid-cols-7">
              {Array.from({ length: lead }).map((_, i) => <div key={`e${i}`} className="border-b border-r border-slate-100 bg-slate-50/40" />)}
              {data.days.map((d) => {
                const st = DAY_STYLE[d.kind] || DAY_STYLE.not_marked;
                const sel = picked?.date === d.date;
                const isToday = d.date === todayISO;
                const muted = ['sunday', 'future', 'not_joined', 'left'].includes(d.kind);
                return (
                  <button key={d.date} onClick={() => setPicked(d)}
                    className={`relative h-16 sm:h-20 border-b border-r border-slate-100 p-1.5 sm:p-2 text-left flex flex-col gap-1 transition-colors
                      ${muted ? 'bg-slate-50/60' : 'bg-white hover:bg-blue-50/40'} ${sel ? 'ring-2 ring-inset ring-blue-500 z-10' : ''}`}>
                    <span className={`text-xs sm:text-sm font-semibold w-6 h-6 flex items-center justify-center rounded-full
                      ${isToday ? 'bg-blue-600 text-white' : muted ? 'text-slate-300' : 'text-slate-700'}`}>{Number(d.date.slice(8))}</span>
                    {st.label && (
                      <>
                        <span className={`hidden sm:inline-block self-start px-1.5 py-0.5 rounded text-[10px] font-bold ${st.pill}`}>{st.label}</span>
                        <span className={`sm:hidden w-2 h-2 rounded-full ${st.dot}`} />
                      </>
                    )}
                    {(d.missed_check_out || d.half_leave) && (
                      <span className="hidden sm:block text-[9px] font-semibold leading-tight truncate">
                        {d.missed_check_out && <span className="text-rose-600">No check-out </span>}
                        {d.half_leave && <span className="text-sky-700">½ leave</span>}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
            <div className="px-4 py-3 border-t border-slate-100 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
              {LEGEND.map(([k, label]) => <span key={k} className="flex items-center gap-1.5"><span className={`w-2 h-2 rounded-full ${DAY_STYLE[k].dot}`} />{label}</span>)}
            </div>
          </div>

          {/* Summary + day details */}
          <div className="space-y-4">
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-3">This month</h3>
              <dl className="space-y-2 text-sm">
                {[['Present', t.present, 'bg-emerald-500'], ['Late', t.late, 'bg-amber-500'], ['Work from home', t.wfh, 'bg-indigo-500'],
                  ['Half day', t.half_day, 'bg-orange-500'], ['Leave', t.leave, 'bg-sky-500'], ['Loss of Pay', t.lop, 'bg-rose-500'],
                  ...(t.left_early ? [['Left early', t.left_early, 'bg-amber-300']] : []),
                  ...(t.not_marked ? [['No record', t.not_marked, 'bg-slate-300']] : [])].map(([k, v, c]) => (
                  <div key={k} className="flex items-center justify-between">
                    <dt className="flex items-center gap-2 text-slate-600"><span className={`w-2 h-2 rounded-full ${c}`} />{k}</dt>
                    <dd className={`font-bold ${k === 'Loss of Pay' && v ? 'text-rose-600' : 'text-slate-900'}`}>{v}</dd>
                  </div>
                ))}
              </dl>
              <div className="mt-4 pt-3 border-t border-slate-100">
                <div className="text-xs font-bold text-slate-700 mb-1.5">Loss of Pay days</div>
                {data.lop_dates.length ? (
                  <ul className="space-y-1">
                    {data.lop_dates.map((x) => (
                      <li key={x.date + x.why} className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-rose-700">{niceDate(x.date)}</span>
                        <span className="text-slate-500 text-right">{LOP_WHY[x.why] || x.why}</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-xs text-emerald-700">None this month.</p>}
              </div>
            </div>
            {picked ? <DayDetails d={picked} canManage={canPick} employee={data.employee}
              isSelf={data.employee.code === user?.employee_id}
              leadRole={['director', 'admin'].includes(people.find((p) => String(p.id) === String(who))?.user_role)} onChanged={() => setReloadKey((k) => k + 1)} /> : (
              <p className="text-xs text-slate-400 text-center p-4 bg-white rounded-2xl border border-dashed border-slate-200">Click a day to see its details.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function DayDetails({ d, canManage, employee, isSelf, leadRole, onChanged }) {
  const r = d.record;
  const todayISO = new Date().toLocaleDateString('en-CA');
  const worked = r && (r.check_in || ['PRESENT', 'WFH', 'HALF_DAY'].includes(r.status));
  const fullLeave = d.leaves.some((l) => !l.half_day);
  const autoLop = d.leaves.find((l) => l.kind === 'no_checkin' && l.status === 'APPROVED');
  // Owner, 16 Dec 2026: Director/Admin mark and correct "no check-in" days, and mark holidays, from the calendar.
  // Director/Admin are never marked for no check-in (owner, 16 Dec 2026: rules are for staff only).
  const canMarkLop = canManage && !isSelf && !leadRole && d.date <= todayISO && !worked && !fullLeave && !autoLop
    && !d.holiday && d.weekday !== 6 && !['not_joined', 'left'].includes(d.kind);
  const markLop = async () => {
    const reason = await ui.prompt({
      title: `Mark no check-in: ${employee.name}`, message: `${niceDate(d.date)} becomes Loss of Pay (unpaid). ${employee.name} is told.`,
      label: 'Reason', placeholder: 'e.g. Absent without informing', required: true, confirmText: 'Mark Loss of Pay', danger: true,
    });
    if (reason === null) return;
    try { await api.markNoCheckin({ employee: employee.id, date: d.date, reason }); ui.toast.success('Marked as no check-in (Loss of Pay).'); onChanged(); }
    catch (err) { ui.toast.error(err.message); }
  };
  const removeLop = async () => {
    const reason = await ui.prompt({
      title: `Remove Loss of Pay: ${employee.name}`, message: `${niceDate(d.date)} will no longer be unpaid.`,
      label: 'Reason', placeholder: 'e.g. Was at work, forgot to check in', required: true, confirmText: 'Remove LOP',
    });
    if (reason === null) return;
    try { await api.revokeLeave(autoLop.id, [d.date], reason); ui.toast.success('Loss of Pay removed.'); onChanged(); }
    catch (err) { ui.toast.error(err.message); }
  };
  const markHoliday = async () => {
    const name = await ui.prompt({
      title: 'Mark as holiday', message: `${niceDate(d.date)} becomes a holiday for everyone (paid, no check-in needed). Leave or Loss of Pay on that day is given back.`,
      label: 'Holiday name', placeholder: 'e.g. Office closed', required: true, confirmText: 'Mark holiday',
    });
    if (name === null) return;
    try {
      const res = await api.addHoliday({ date: d.date, end_date: d.date, name, kind: 'COMPANY' });
      ui.toast.success(res.classes_that_day ? `Holiday added. ${res.classes_that_day} class(es) fall on it: move or cancel them in LMS.` : 'Holiday added.');
      onChanged();
    } catch (err) { ui.toast.error(err.message); }
  };
  const removeHoliday = async () => {
    if (!(await ui.confirm({ title: 'Remove this holiday?', message: `${d.holiday}, ${niceDate(d.date)}. It becomes a normal working day for everyone.`, confirmText: 'Remove holiday', danger: true }))) return;
    try {
      const list = await api.getHolidays(d.date.slice(0, 4));
      const h = (Array.isArray(list) ? list : list.results || []).find((x) => x.date === d.date);
      if (h) await api.deleteHoliday(h.id);
      ui.toast.success('Holiday removed.'); onChanged();
    } catch (err) { ui.toast.error(err.message); }
  };
  const st = DAY_STYLE[d.kind] || DAY_STYLE.not_marked;
  const label = d.kind === 'no_checkin' ? 'Loss of Pay (no check-in)' : d.kind === 'lop' ? 'Loss of Pay' : d.kind === 'sunday' ? 'Sunday'
    : d.kind === 'future' ? 'Upcoming' : d.kind === 'left' ? 'After leaving' : d.kind === 'wfh_planned' ? 'Work from home (planned)' : st.label === 'WFH' ? 'Work from home' : st.label;
  const row = (k, v) => <div className="flex justify-between gap-3"><dt className="text-slate-500">{k}</dt><dd className="font-semibold text-slate-800 text-right">{v}</dd></div>;
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 text-xs space-y-3">
      <div className="flex items-center justify-between gap-2">
        <strong className="text-sm text-slate-900">{niceDate(d.date)}</strong>
        {label && <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${st.pill || 'bg-slate-100 text-slate-500'}`}>{label}</span>}
      </div>
      {d.holiday && <p className="text-purple-700">{d.holiday}</p>}
      {r && r.check_in ? (
        <dl className="space-y-1.5">
          {row('Check-in', <>{ampm(r.check_in)}{r.is_late && <span className="text-amber-700"> · late {r.late_minutes} min</span>}</>)}
          {row('Check-out', <>{ampm(r.check_out) || (r.missed_check_out ? 'Missed' : '—')}{r.left_early && <span className="text-amber-700"> · early {r.early_minutes} min</span>}</>)}
          {row('Hours', `${r.hours} h`)}
          {row('Place', r.status === 'WFH' ? 'Work from home' : r.verified ? 'Office (verified)' : 'Office')}
        </dl>
      ) : r && ['PRESENT', 'WFH', 'HALF_DAY', 'LEAVE', 'ABSENT'].includes(r.status) && r.notes ? (
        <p className="text-slate-600">Marked by the Director/Admin (no check-in time recorded).</p>
      ) : d.kind === 'left' ? <p className="text-slate-500">After the last working day.</p>
        : (!['sunday', 'future', 'not_joined', 'holiday', 'wfh_planned'].includes(d.kind) && <p className="text-slate-500">No check-in on this day.</p>)}
      {d.wfh && !r && <p className="text-indigo-700">Work from home{d.wfh === 'PENDING' ? ' — waiting for approval' : ' approved'}.</p>}
      {d.leaves.map((l) => (
        <p key={l.id + l.kind} className="text-sky-800">
          {KIND_WORD[l.kind] || l.type}{l.half_day ? (l.half_day === 'FIRST' ? ' (morning)' : ' (afternoon)') : ''}{l.status === 'PENDING' ? ' — waiting for approval' : ''}
        </p>
      ))}
      {d.lop && <p className="p-2 rounded-lg bg-rose-50 text-rose-700 font-semibold">Unpaid day in salary ({LOP_WHY[d.lop] || d.lop}).</p>}
      {r?.notes && <p className="text-[11px] text-slate-500 whitespace-pre-line border-t border-slate-100 pt-2">{r.notes}</p>}
      {canManage && (canMarkLop || (autoLop && !isSelf) || d.weekday !== 6) && (
        <div className="flex flex-wrap gap-1.5 border-t border-slate-100 pt-3">
          {canMarkLop && <button onClick={markLop} className="px-2.5 py-1.5 rounded-lg text-[11px] font-bold bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200">Mark no check-in (LOP)</button>}
          {autoLop && !isSelf && <button onClick={removeLop} className="px-2.5 py-1.5 rounded-lg text-[11px] font-bold bg-white text-rose-600 hover:bg-rose-50 border border-rose-200">Remove LOP</button>}
          {d.weekday !== 6 && (d.holiday
            ? <button onClick={removeHoliday} className="px-2.5 py-1.5 rounded-lg text-[11px] font-bold bg-white text-purple-700 hover:bg-purple-50 border border-purple-200">Remove holiday</button>
            : <button onClick={markHoliday} className="px-2.5 py-1.5 rounded-lg text-[11px] font-bold bg-purple-50 text-purple-700 hover:bg-purple-100 border border-purple-200">Mark as holiday</button>)}
        </div>
      )}
    </div>
  );
}
