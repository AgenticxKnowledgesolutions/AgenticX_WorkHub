import React, { useState, useEffect, useMemo } from 'react';
import TimeInput from '../components/TimeInput';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import { useAuth } from '../context/AuthContext';
import { useSearchParams } from 'react-router-dom';
import Badge from '../components/Badge';
import Modal from '../components/Modal';
import { PROGRAMS, programByView, programByType } from '../utils/programs';
import { niceRange, ampm } from '../utils/dates';
import {
  GraduationCap,
  BookOpen,
  Calendar,
  CheckCircle2,
  Plus,
  RefreshCw,
  Users,
  Pencil,
  ChevronLeft,
  ChevronRight,
  Upload,
  Trash2,
  Lock,
  Briefcase,
  CalendarPlus,
} from 'lucide-react';

// Access (owner decision, 17 Nov 2026):
// Director manages everything; Admin views everything; Trainer sees own batches/classes
// and records completion of own classes. Other roles have no access.

const input = 'w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500';
const label = 'block text-xs font-bold text-slate-700 mb-1';
const btnPrimary = 'px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white';
const btnGhost = 'px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100';
const listOf = (res) => (res && res.results) || res || [];
const todayStr = () => new Date().toLocaleDateString('en-CA');

const BATCH_STATUS = [
  { id: 'UPCOMING', label: 'Upcoming' },
  { id: 'ONGOING', label: 'Ongoing' },
  { id: 'COMPLETED', label: 'Completed (past)' },
  { id: 'PAUSED', label: 'Paused' },
];

const MODES = [
  { id: 'OFFLINE', label: 'Offline (classroom)' },
  { id: 'ONLINE', label: 'Online' },
  { id: 'HYBRID', label: 'Hybrid' },
];
const COURSE_MODES = [
  { id: 'HYBRID', label: 'Hybrid' },
  { id: 'OFFLINE', label: 'Offline' },
  { id: 'ONLINE', label: 'Online' },
];
const STUDENT_STATUS = [
  { id: 'ACTIVE', label: 'Active' },
  { id: 'INACTIVE', label: 'Inactive' },
  { id: 'COMPLETED', label: 'Completed' },
  { id: 'DROPPED', label: 'Dropped' },
];
const batchLabel = (b) => `${b.name} (${b.batch_id})`;
const courseDuration = (c) => c.duration_text || (c.duration_weeks ? `${c.duration_weeks} weeks` : '');
// Same rule as the server: before start = Upcoming, after end = Completed, otherwise Ongoing.
const statusForDates = (start, end) => {
  const t = todayStr();
  if (start && start > t) return 'UPCOMING';
  if (end && end < t) return 'COMPLETED';
  return 'ONGOING';
};
const isRunningBatch = (b) => ['UPCOMING', 'ONGOING'].includes(b.status);

const CLASS_STATUS_LABEL = {
  SCHEDULED: 'Scheduled',
  IN_PROGRESS: 'Scheduled',
  RESCHEDULED: 'Scheduled',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
};
const roomOf = (c) => c.classroom || c.batch_venue || '';
const isOpenClass = (c) => ['SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED'].includes(c.status);

function mondayOf(dateStr) {
  const d = new Date(`${dateStr}T00:00:00`);
  const day = (d.getDay() + 6) % 7; // Monday = 0
  d.setDate(d.getDate() - day);
  return d;
}
const fmt = (d) => d.toLocaleDateString('en-CA');

export default function LmsTraining() {
  const { user, isDirector, isTrainer } = useAuth();
  const canManage = isDirector;
  const hasAccess = ['director', 'admin', 'trainer'].includes(user?.role);

  // The open tab lives in the address (?tab=...) so the sidebar sub-menu can open each view directly.
  // Two separate pages: ?view=courses | internships. Each has its own tabs: catalog, batches, classes.
  const [searchParams, setSearchParams] = useSearchParams();
  // One page per programme type: courses, internships, workshops, orientations, fdps, webinars.
  const prog = programByView(searchParams.get('view'), searchParams.get('tab'));
  const view = prog.view;
  const TABS = ['catalog', 'batches', 'classes'];
  const defaultTab = isTrainer ? 'classes' : 'catalog';
  const activeTab = TABS.includes(searchParams.get('tab')) ? searchParams.get('tab') : defaultTab;
  const setActiveTab = (id) => setSearchParams({ view, tab: id });
  const setView = (v) => { setSearchParams({ view: v }); setClassBatch(''); };
  const [courses, setCourses] = useState([]);
  const [allBatches, setBatches] = useState([]);
  const [allClasses, setClasses] = useState([]);
  const [trainers, setTrainers] = useState([]);
  const [loading, setLoading] = useState(true);

  // Filters
  const [classView, setClassView] = useState('day'); // day | week | list | attention
  const [dayDate, setDayDate] = useState(todayStr());
  const [classTrainer, setClassTrainer] = useState('');
  const [classSearch, setClassSearch] = useState('');
  const [listRange, setListRange] = useState('next7'); // next7 | next30 | past30 | all
  const [listLimit, setListLimit] = useState(50);
  const [detailId, setDetailId] = useState(null);
  const [classFilter, setClassFilter] = useState('upcoming'); // upcoming | completed | cancelled | all
  const [classBatch, setClassBatch] = useState('');
  const [classScope, setClassScope] = useState('page'); // page | all
  const [weekStart, setWeekStart] = useState(mondayOf(todayStr()));
  // Month view (owner, 2 Dec 2026): Director/Admin see the month and who is free, to plan new batches.
  const [monthStart, setMonthStart] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [monthMode, setMonthMode] = useState('trainers'); // trainers | calendar
  const [approvedLeave, setApprovedLeave] = useState([]);
  const [problems, setProblems] = useState([]); // upcoming classes with a trainer/holiday/date problem
  const [holidays, setHolidays] = useState({});
  const isLeader = ['director', 'admin'].includes(user?.role);
  const [batchFilter, setBatchFilter] = useState('ALL');
  const [openCourse, setOpenCourse] = useState(null); // course card showing its full description + syllabus

  // Modals
  const [courseForm, setCourseForm] = useState(null);
  const [batchForm, setBatchForm] = useState(null);
  const [classForm, setClassForm] = useState(null);
  const [completeFor, setCompleteFor] = useState(null);
  const [substituteFor, setSubstituteFor] = useState(null);
  const [studentsFor, setStudentsFor] = useState(null);
  const [genFor, setGenFor] = useState(null); // Generate Classes form: { batch, days, start_time, end_time, trainer, busy, result }

  useEffect(() => {
    if (hasAccess) loadLmsData();
  }, []);

  const loadLmsData = async () => {
    try {
      setLoading(true);
      const [crs, bch, cls] = await Promise.all([
        api.getCourses().catch(() => ({ results: [] })),
        api.getBatches().catch(() => ({ results: [] })),
        api.getClasses('?page_size=2000').catch(() => ({ results: [] })),
      ]);
      setCourses(listOf(crs));
      setBatches(listOf(bch));
      setClasses(listOf(cls));
      if (['director', 'admin'].includes(user?.role)) {
        const [emps, lv, pr, hol] = await Promise.all([
          api.getEmployees('?page_size=1000').catch(() => ({ results: [] })),
          api.getLeaveRequests('?status=APPROVED&page_size=1000').catch(() => ({ results: [] })),
          api.getClassProblems().catch(() => []),
          api.getHolidays().catch(() => []),
        ]);
        setTrainers(listOf(emps).filter((e) => e.user_role === 'trainer' && (e.employment_status || 'ACTIVE') === 'ACTIVE'));
        setApprovedLeave(listOf(lv));
        setProblems(Array.isArray(pr) ? pr : []);
        setHolidays(Object.fromEntries(listOf(hol).map((h) => [h.date, h.name])));
      }
    } catch (err) {
      console.error('Error loading LMS data:', err);
    } finally {
      setLoading(false);
    }
  };

  // Keep only the batches/classes that belong to this page (courses or internships).
  // Each batch and class carries its own type, so substitute classes from other batches are kept too.
  const isOtherType = (x) => (x.program_type || 'COURSE') !== prog.type;
  const { batches, classes } = useMemo(() => ({
    batches: allBatches.filter((x) => (x.program_type || 'COURSE') === prog.type),
    classes: allClasses.filter((x) => (x.program_type || 'COURSE') === prog.type),
  }), [allBatches, allClasses, prog.type]);

  // Class Schedule can show this page only, or courses + internships together (whole week in one place).
  const scopeClasses = classScope === 'all' ? allClasses : classes;
  const scopeBatches = classScope === 'all' ? allBatches : batches;

  // Batch / trainer / search filters shared by every schedule view.
  const baseClasses = useMemo(() => {
    const q = classSearch.trim().toLowerCase();
    return scopeClasses.filter((c) =>
      (!classBatch || String(c.batch) === String(classBatch))
      && (!classTrainer || String(c.trainer) === classTrainer || String(c.substitute_trainer) === classTrainer)
      && (!q || [c.topic, c.batch_name, c.batch_code, c.trainer_name, c.substitute_trainer_name].some((v) => v && v.toLowerCase().includes(q))));
  }, [scopeClasses, classBatch, classTrainer, classSearch]);

  const scheduleTrainers = useMemo(() => {
    const m = new Map();
    scopeClasses.forEach((c) => {
      if (c.trainer) m.set(String(c.trainer), c.trainer_name);
      if (c.substitute_trainer) m.set(String(c.substitute_trainer), c.substitute_trainer_name);
    });
    return [...m.entries()].sort((a, b) => (a[1] || '').localeCompare(b[1] || ''));
  }, [scopeClasses]);

  const problemRows = useMemo(() => {
    const byId = new Map(baseClasses.map((c) => [c.id, c]));
    return problems.filter((p) => byId.has(p.id)).map((p) => ({ c: byId.get(p.id), reason: p.reason }));
  }, [problems, baseClasses]);
  const byTime = (a, b) => `${a.scheduled_date} ${a.start_time}`.localeCompare(`${b.scheduled_date} ${b.start_time}`);
  const scheduleStats = useMemo(() => {
    const t = todayStr();
    const wkStart = fmt(mondayOf(t));
    const wkEndD = mondayOf(t); wkEndD.setDate(wkEndD.getDate() + 6);
    const wkEnd = fmt(wkEndD);
    const today = baseClasses.filter((c) => c.scheduled_date === t && c.status !== 'CANCELLED');
    return {
      today: today.length,
      todayDone: today.filter((c) => c.status === 'COMPLETED').length,
      week: baseClasses.filter((c) => c.scheduled_date >= wkStart && c.scheduled_date <= wkEnd && c.status !== 'CANCELLED').length,
      attention: baseClasses.filter((c) => isOpenClass(c) && c.scheduled_date < t).length + problemRows.length,
    };
  }, [baseClasses, problemRows]);

  const dayClassesList = useMemo(() => baseClasses.filter((c) => c.scheduled_date === dayDate).sort(byTime), [baseClasses, dayDate]);
  const attentionClasses = useMemo(() => baseClasses.filter((c) => isOpenClass(c) && c.scheduled_date < todayStr()).sort(byTime), [baseClasses]);

  const filteredClasses = useMemo(() => {
    let list = baseClasses;
    const t = todayStr();
    const plus = (n) => { const d = new Date(`${t}T00:00:00`); d.setDate(d.getDate() + n); return fmt(d); };
    if (listRange === 'next7') list = list.filter((c) => c.scheduled_date >= t && c.scheduled_date <= plus(6));
    if (listRange === 'next30') list = list.filter((c) => c.scheduled_date >= t && c.scheduled_date <= plus(29));
    if (listRange === 'past30') list = list.filter((c) => c.scheduled_date < t && c.scheduled_date >= plus(-30));
    if (classFilter === 'upcoming') list = list.filter(isOpenClass);
    if (classFilter === 'completed') list = list.filter((c) => c.status === 'COMPLETED');
    if (classFilter === 'cancelled') list = list.filter((c) => c.status === 'CANCELLED');
    const sorted = [...list].sort((a, b) =>
      `${a.scheduled_date} ${a.start_time}`.localeCompare(`${b.scheduled_date} ${b.start_time}`));
    return classFilter === 'upcoming' ? sorted : sorted.reverse();
  }, [baseClasses, classFilter, listRange]);

  const groupedList = useMemo(() => {
    const groups = [];
    filteredClasses.slice(0, listLimit).forEach((c) => {
      const last = groups[groups.length - 1];
      if (last && last.date === c.scheduled_date) last.items.push(c);
      else groups.push({ date: c.scheduled_date, items: [c] });
    });
    return groups;
  }, [filteredClasses, listLimit]);

  const detailCls = detailId ? allClasses.find((c) => c.id === detailId) : null;
  const shiftDay = (n) => { const d = new Date(`${dayDate}T00:00:00`); d.setDate(d.getDate() + n); setDayDate(fmt(d)); };

  const weekDays = useMemo(() => [...Array(7)].map((_, i) => {
    const d = new Date(weekStart);
    d.setDate(d.getDate() + i);
    return d;
  }), [weekStart]);

  const countOf = (type) => courses.filter((c) => (c.program_type || 'COURSE') === type).length;
  const shownPrograms = PROGRAMS.filter((p) => canManage || p.view === view || countOf(p.type) > 0
    || allBatches.some((b) => (b.program_type || 'COURSE') === p.type));
  const programs = courses.filter((c) => (c.program_type || 'COURSE') === prog.type);
  const activePrograms = programs.filter((c) => c.status !== 'ARCHIVED');
  const batchFormPrograms = programs.filter((c) => c.status !== 'ARCHIVED' || (batchForm && String(c.id) === String(batchForm.course)));

  // Suggested Batch ID for a new batch: <course code>-<next number>, e.g. AKS-PFS-01, AKS-PFS-02.
  // The Director can edit it before saving.
  const suggestBatchId = (courseId) => {
    const code = courses.find((c) => String(c.id) === String(courseId))?.course_code;
    if (!code) return '';
    const prefix = `${code}-`;
    const used = allBatches
      .map((b) => b.batch_id || '')
      .filter((id) => id.toUpperCase().startsWith(prefix.toUpperCase()))
      .map((id) => parseInt(id.slice(prefix.length), 10))
      .filter((n) => !Number.isNaN(n));
    const next = (used.length ? Math.max(...used) : 0) + 1;
    return `${prefix}${String(next).padStart(2, '0')}`;
  };

  const filteredBatches = batchFilter === 'ALL' ? batches : batches.filter((b) => b.status === batchFilter);

  if (!hasAccess) {
    return (
      <div className="bg-white p-10 rounded-2xl border border-slate-200 shadow-sm text-center">
        <Lock className="w-8 h-8 text-slate-400 mx-auto" />
        <h1 className="mt-3 text-base font-bold text-slate-900">LMS & Training</h1>
        <p className="mt-1 text-xs text-slate-500">This section is available to the Director, Admin and Trainers only.</p>
      </div>
    );
  }

  const tabBtn = (id, Icon, text) => (
    <button
      onClick={() => setActiveTab(id)}
      className={`pb-3 text-xs font-bold border-b-2 transition-all flex items-center gap-2 ${
        activeTab === id ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'
      }`}
    >
      <Icon className="w-4 h-4" />
      <span>{text}</span>
    </button>
  );

  const chip = (active, onClick, text) => (
    <button
      onClick={onClick}
      className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
        active ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-600 hover:text-slate-900'
      }`}
    >
      {text}
    </button>
  );

  // Action buttons on each schedule row: Director = Edit / Substitute / Cancel; Trainer = Mark Completed.
  const showActions = canManage || isTrainer;

  // One-line row for the Day / List / Needs-attention tables. Click opens the full class card.
  const classRow = (cls, showDate = false) => {
    const overdue = isOpenClass(cls) && cls.scheduled_date < todayStr();
    const statusCls = cls.status === 'COMPLETED' ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : cls.status === 'CANCELLED' ? 'bg-slate-100 text-slate-500 border-slate-200'
        : overdue ? 'bg-rose-50 text-rose-700 border-rose-200' : 'bg-blue-50 text-blue-700 border-blue-200';
    const statusText = overdue ? 'Not marked' : CLASS_STATUS_LABEL[cls.status];
    return (
      <tr key={cls.id} onClick={() => setDetailId(cls.id)} className="hover:bg-blue-50/40 cursor-pointer align-top">
        {showDate && <td className="px-3 py-2.5 whitespace-nowrap text-slate-600">{new Date(`${cls.scheduled_date}T00:00:00`).toLocaleDateString([], { day: 'numeric', month: 'short', weekday: 'short' })}</td>}
        <td className="px-3 py-2.5 whitespace-nowrap font-mono font-semibold text-slate-700">{ampm(cls.start_time)}–{ampm(cls.end_time)}</td>
        <td className="px-3 py-2.5"><div className="font-semibold text-slate-900">{cls.batch_name}</div><div className="text-[10px] text-slate-500">{cls.course_title}</div><div className="text-[10px] font-mono text-slate-400">{cls.batch_code}{classScope === 'all' && isOtherType(cls) ? ` • ${programByType(cls.program_type).single}` : ''}</div></td>
        <td className="px-3 py-2.5 text-slate-700">{roomOf(cls) || <span className="text-slate-300">—</span>}</td>
        <td className="px-3 py-2.5 text-slate-800">{cls.topic}
          {cls.status === 'COMPLETED' && cls.completion_notes && <div className="text-[10px] text-emerald-700 truncate max-w-[260px]" title={cls.completion_notes}>Topics: {cls.completion_notes}</div>}
        </td>
        <td className="px-3 py-2.5 whitespace-nowrap text-slate-700">{cls.substitute_trainer_name ? <span>{cls.substitute_trainer_name} <span className="text-[10px] text-purple-600">(sub)</span></span> : cls.trainer_name}</td>
        <td className="px-3 py-2.5 whitespace-nowrap"><span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${statusCls}`}>{statusText}</span></td>
        {showActions && (
          <td className="px-3 py-2 whitespace-nowrap text-right" onClick={(e) => e.stopPropagation()}>
            <div className="inline-flex items-center gap-1">
              {isTrainer && isOpenClass(cls) && cls.scheduled_date <= todayStr() && (
                <button onClick={() => setCompleteFor({ cls, present: '', notes: '' })} className="px-2 py-1 rounded-md text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-700 text-white">Mark Completed</button>
              )}
              {canManage && isOpenClass(cls) && (
                <>
                  <button onClick={() => setClassForm({ id: cls.id, batch: String(cls.batch), trainer: String(cls.trainer), topic: cls.topic, scheduled_date: cls.scheduled_date, start_time: cls.start_time?.slice(0, 5), end_time: cls.end_time?.slice(0, 5), classroom: cls.classroom || '' })}
                    className="px-2 py-1 rounded-md text-[11px] font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200">Edit</button>
                  <button onClick={() => setSubstituteFor({ cls, trainer: '', reason: '' })}
                    className="px-2 py-1 rounded-md text-[11px] font-semibold bg-purple-50 hover:bg-purple-100 text-purple-700 border border-purple-200">Substitute</button>
                  <button onClick={() => handleCancelClass(cls)}
                    className="px-2 py-1 rounded-md text-[11px] font-semibold text-rose-600 hover:bg-rose-50 border border-rose-200">Cancel</button>
                </>
              )}
              {!isOpenClass(cls) && <span className="text-[11px] text-slate-400">—</span>}
            </div>
          </td>
        )}
      </tr>
    );
  };

  const classTable = (rows, showDate = false, empty = 'No classes.') => (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
      <table className="w-full text-left text-xs min-w-[960px]">
        <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider">
          <tr>
            {showDate && <th className="px-3 py-2.5">Date</th>}
            <th className="px-3 py-2.5">Time</th><th className="px-3 py-2.5">Class / Batch</th><th className="px-3 py-2.5">Classroom</th><th className="px-3 py-2.5">Topic</th>
            <th className="px-3 py-2.5">Trainer</th><th className="px-3 py-2.5">Status</th>
            {showActions && <th className="px-3 py-2.5 text-right">Actions</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.length ? rows : <tr><td colSpan={(showDate ? 7 : 6) + (showActions ? 1 : 0)} className="px-4 py-10 text-center text-slate-400">{loading ? 'Loading…' : empty}</td></tr>}
        </tbody>
      </table>
    </div>
  );

  const classCard = (cls, compact = false) => {
    // Only the trainer taking the class (or the substitute) marks it completed (owner decision, 26 Nov 2026).
    const canComplete = isTrainer && isOpenClass(cls) && cls.scheduled_date <= todayStr();
    return (
      <div key={cls.id} className={compact
        ? `p-2.5 rounded-lg border text-xs space-y-1 ${cls.status === 'COMPLETED' ? 'bg-emerald-50 border-emerald-200' : cls.status === 'CANCELLED' ? 'bg-slate-100 border-slate-200 opacity-70' : 'bg-blue-50 border-blue-200'}`
        : 'p-4 hover:bg-slate-50/70 transition-all flex flex-col md:flex-row md:items-center justify-between gap-4'}>
        {compact ? (
          <>
            <span className="text-[11px] font-mono font-bold text-slate-700 block">{ampm(cls.start_time)}–{ampm(cls.end_time)}</span>
            {cls.status === 'COMPLETED' && <span className="text-[10px] font-bold text-emerald-700 block" title={cls.completion_notes}>✓ Done</span>}
            {cls.status === 'CANCELLED' && <span className="text-[10px] font-bold text-slate-500 block">Cancelled</span>}
            <span className="text-[11px] font-bold text-blue-800 block leading-tight break-words line-clamp-2" title={`${cls.batch_name} • ${cls.course_title} • ${cls.topic}`}>{cls.batch_name}{classScope === 'all' && isOtherType(cls) ? ` (${programByType(cls.program_type).single})` : ''}</span>
            <span className="text-[10px] text-slate-600 block leading-tight">{cls.substitute_trainer_name ? `${cls.substitute_trainer_name} (sub)` : cls.trainer_name}{roomOf(cls) ? ` • ${roomOf(cls)}` : ''}</span>
          </>
        ) : (
          <>
            <div className="flex items-start gap-4">
              <div className="w-16 h-14 rounded-xl bg-blue-50 border border-blue-200 text-blue-800 flex flex-col items-center justify-center flex-shrink-0">
                <span className="text-[10px] uppercase font-bold text-blue-500">
                  {new Date(`${cls.scheduled_date}T00:00:00`).toLocaleDateString([], { day: 'numeric', month: 'short', year: '2-digit' })}
                </span>
                <span className="text-xs font-mono font-black">{ampm(cls.start_time)}</span>
              </div>
              <div className="space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-bold text-slate-900">{cls.batch_name}</span>
                  <span className="text-[10px] font-mono text-slate-400">{cls.batch_code}</span>
                  {classScope === 'all' && isOtherType(cls) && <Badge variant="cyan">{programByType(cls.program_type).single}</Badge>}
                  <Badge variant={cls.status === 'COMPLETED' ? 'COMPLETED' : cls.status === 'CANCELLED' ? 'CANCELLED' : 'ASSIGNED'}>{CLASS_STATUS_LABEL[cls.status]}</Badge>
                  {cls.substitute_trainer_name && (
                    <span className="text-[10px] bg-purple-100 text-purple-800 px-2 py-0.5 rounded font-semibold border border-purple-200">
                      Substitute: {cls.substitute_trainer_name}
                    </span>
                  )}
                </div>
                <h4 className="text-sm font-semibold text-slate-800">{cls.topic}</h4>
                <p className="text-xs text-slate-500">Class: <strong className="text-slate-700">{cls.course_title}</strong>{roomOf(cls) ? <> • Classroom: <strong className="text-slate-700">{roomOf(cls)}</strong></> : ''}</p>
                <p className="text-xs text-slate-500">
                  Trainer: <strong className="text-slate-700">{cls.trainer_name}</strong> • {ampm(cls.start_time)} - {ampm(cls.end_time)}
                </p>
                {cls.substitution_reason && <p className="text-[11px] text-purple-700">Substitution reason: {cls.substitution_reason}</p>}
                {cls.status === 'COMPLETED' && (
                  <div className="mt-2 p-2.5 rounded-lg bg-emerald-50/60 border border-emerald-200/60 text-xs text-emerald-900 space-y-1">
                    <div><strong>Topics covered:</strong> <span className="whitespace-pre-line">{cls.completion_notes || '—'}</span></div>
                    <div className="text-[11px] text-emerald-700">
                      {cls.students_present_count ?? '—'} students present
                      {cls.completed_by_name ? ` • Marked by ${cls.completed_by_name}` : ''}
                      {cls.completed_at ? ` on ${new Date(cls.completed_at).toLocaleString([], { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true })}` : ''}
                    </div>
                  </div>
                )}
                {cls.status === 'CANCELLED' && cls.completion_notes && (
                  <div className="mt-2 text-xs text-slate-500 italic">{cls.completion_notes}</div>
                )}
              </div>
            </div>
            <div className="flex items-center gap-2 flex-shrink-0 flex-wrap">
              {canComplete && (
                <button onClick={() => setCompleteFor({ cls, present: '', notes: '' })}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-sm">
                  Mark Completed
                </button>
              )}
              {isTrainer && isOpenClass(cls) && cls.scheduled_date > todayStr() && (
                <span className="text-[11px] text-slate-400">Can be completed on {cls.scheduled_date}</span>
              )}
              {!isTrainer && isOpenClass(cls) && cls.scheduled_date <= todayStr() && (
                <span className="text-[11px] text-amber-600">Waiting for the trainer to mark it completed</span>
              )}
              {canManage && isOpenClass(cls) && (
                <>
                  <button onClick={() => setClassForm({ id: cls.id, batch: String(cls.batch), trainer: String(cls.trainer), topic: cls.topic, scheduled_date: cls.scheduled_date, start_time: cls.start_time?.slice(0, 5), end_time: cls.end_time?.slice(0, 5), classroom: cls.classroom || '' })}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200">Edit</button>
                  <button onClick={() => setSubstituteFor({ cls, trainer: '', reason: '' })}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200">Substitute</button>
                  <button onClick={() => handleCancelClass(cls)}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold text-rose-600 hover:bg-rose-50">Cancel</button>
                </>
              )}
              {cls.status === 'COMPLETED' && (
                <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700">
                  <CheckCircle2 className="w-4 h-4" /> Class logged
                </span>
              )}
            </div>
          </>
        )}
      </div>
    );
  };

  // ---------- Actions ----------
  const run = async (fn, after, successMsg) => {
    try {
      await fn();
      if (after) after();
      if (successMsg) ui.toast.success(successMsg);
      loadLmsData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const handleCancelClass = async (cls) => {
    const reason = await ui.prompt({
      title: 'Cancel class',
      message: `"${cls.topic}" on ${cls.scheduled_date}, ${ampm(cls.start_time)}-${ampm(cls.end_time)}`,
      label: 'Reason for cancelling', placeholder: 'e.g. Public holiday', required: true, multiline: true,
      confirmText: 'Cancel Class', cancelText: 'Keep Class', danger: true,
    });
    if (reason === null) return;
    run(() => api.cancelClass(cls.id, reason), null, 'Class cancelled.');
  };

  const handleDeleteCourse = async (c) => {
    if (c.batch_count > 0) {
      await ui.alert({
        title: 'Course is in use',
        message: `"${c.title}" has ${c.batch_count} batch(es). Delete those batches first, or edit the course and mark it "Archived".`,
        tone: 'error',
      });
      return;
    }
    const ok = await ui.confirm({
      title: 'Delete course?',
      message: `"${c.title}" (${c.course_code}) will be permanently deleted. This cannot be undone.`,
      confirmText: 'Delete Course', danger: true,
    });
    if (ok) run(() => api.deleteCourse(c.id), null, 'Course deleted.');
  };

  const handleDeleteBatch = async (b) => {
    const typed = await ui.prompt({
      title: `Delete batch "${b.name}"?`,
      message: `This also permanently removes its ${b.classes_count} class(es) and ${b.students_listed} student(s). This cannot be undone.\n\nTip: for a finished training, edit the batch and set status "Completed (past)" instead.`,
      label: `Type the Batch ID to confirm: ${b.batch_id}`,
      placeholder: b.batch_id, required: true, matchText: b.batch_id,
      confirmText: 'Delete Batch', danger: true,
    });
    if (typed === null) return;
    run(() => api.deleteBatch(b.id, typed), null, 'Batch deleted.');
  };

  const saveCourse = (e) => {
    e.preventDefault();
    const { id, batch_count, ...data } = courseForm;
    data.duration_weeks = parseInt(data.duration_weeks || 0, 10);
    run(() => (id ? api.updateCourse(id, data) : api.createCourse(data)), () => setCourseForm(null), id ? 'Course updated.' : 'Course added.');
  };

  // ---------- Generate Classes from a weekly timetable ----------
  const openGenerate = (b) => setGenFor({
    batch: b,
    days: b.schedule_days ? b.schedule_days.split(',').map(Number) : [0, 1, 2, 3, 4, 5],
    start_time: b.schedule_start ? b.schedule_start.slice(0, 5) : '10:00',
    end_time: b.schedule_end ? b.schedule_end.slice(0, 5) : '12:00',
    trainer: String(b.schedule_trainer || (b.assigned_trainers || [])[0] || ''),
    busy: false, result: null,
  });

  const submitGenerate = async (e) => {
    e.preventDefault();
    if (!genFor.days.length) { ui.toast.error('Please tick at least one class day.'); return; }
    setGenFor({ ...genFor, busy: true });
    try {
      const res = await api.generateClasses(genFor.batch.id, {
        days: genFor.days, start_time: genFor.start_time, end_time: genFor.end_time, trainer_id: parseInt(genFor.trainer, 10),
      });
      setGenFor((g) => ({ ...g, busy: false, result: res }));
      loadLmsData();
    } catch (err) {
      setGenFor((g) => ({ ...g, busy: false }));
      ui.toast.error(err.message);
    }
  };

  const saveBatch = (e) => {
    e.preventDefault();
    const { id, ...f } = batchForm;
    if (!f.assigned_trainers.length) { ui.toast.error('Please assign at least one trainer.'); return; }
    const data = {
      batch_id: f.batch_id, name: f.name, course: parseInt(f.course, 10),
      start_date: f.start_date, end_date: f.end_date,
      // "AUTO" = the server works the status out from the dates; anything else is fixed by hand.
      status: f.status === 'AUTO' ? statusForDates(f.start_date, f.end_date) : f.status,
      status_locked: f.status !== 'AUTO',
      student_count: parseInt(f.student_count || 0, 10),
      assigned_trainers: f.assigned_trainers.map((x) => parseInt(x, 10)),
      class_timing: f.class_timing, class_days: f.class_days, mode: f.mode, venue: f.venue, notes: f.notes,
    };
    if (id) {
      // Shorter dates / removed trainer: the server asks first, then tidies the batch's classes.
      (async () => {
        try {
          await api.updateBatch(id, data);
        } catch (err) {
          if (err.code !== 'batch_change_confirm') { ui.toast.error(err.message); return; }
          const ok = await ui.confirm({ title: 'This change affects classes', message: `${err.message}

Save the batch and update its classes?`, confirmText: 'Save and update classes' });
          if (!ok) return;
          try { await api.updateBatch(id, { ...data, confirm_changes: true }); } catch (e2) { ui.toast.error(e2.message); return; }
        }
        setBatchForm(null);
        ui.toast.success('Batch updated.');
        loadLmsData();
      })();
      return;
    }
    // New batch: offer to create its class timetable straight away.
    (async () => {
      try {
        const created = await api.createBatch(data);
        setBatchForm(null);
        ui.toast.success('Batch added.');
        loadLmsData();
        if (created?.id && created.status !== 'COMPLETED') {
          const ok = await ui.confirm({
            title: 'Create the class timetable?',
            message: 'Choose the class days and time once, and all classes of this batch are created automatically.',
            confirmText: 'Set timetable', cancelText: 'Later',
          });
          if (ok) openGenerate(created);
        }
      } catch (err) {
        ui.toast.error(err.message);
      }
    })();
  };

  const saveClass = (e) => {
    e.preventDefault();
    const { id, ...f } = classForm;
    const data = { ...f, batch: parseInt(f.batch, 10), trainer: parseInt(f.trainer, 10) };
    run(() => (id ? api.updateClass(id, data) : api.createClass(data)), () => setClassForm(null), id ? 'Class updated.' : 'Class scheduled.');
  };

  const saveCompletion = (e) => {
    e.preventDefault();
    run(() => api.completeClass(completeFor.cls.id, completeFor.notes, completeFor.present), () => setCompleteFor(null), 'Class marked completed.');
  };

  const saveSubstitute = (e) => {
    e.preventDefault();
    run(() => api.assignSubstitute(substituteFor.cls.id, substituteFor.trainer, substituteFor.reason), () => setSubstituteFor(null), 'Substitute assigned.');
  };

  const formBatch = classForm ? batches.find((b) => String(b.id) === String(classForm.batch)) : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <GraduationCap className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">LMS & Training <span className="text-slate-400 font-semibold">/</span> {prog.plural}</h1>
            {!canManage && (
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-semibold border border-slate-200">
                {isTrainer ? 'My batches & classes' : 'View only'}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            {canManage
              ? 'Add courses and batches (including past batches), assign trainers, schedule classes and manage students.'
              : isTrainer
                ? 'Your assigned batches and classes. Mark a class completed on or after its date.'
                : 'All courses, batches and classes. Changes are made by the Director.'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canManage && activeTab === 'classes' && (
            <button onClick={() => setClassForm({ batch: classBatch || '', trainer: '', topic: '', scheduled_date: todayStr(), start_time: '10:00', end_time: '12:00', classroom: '' })} className={`${btnPrimary} flex items-center gap-1.5`}>
              <Plus className="w-4 h-4" /> Schedule Class
            </button>
          )}
          {canManage && activeTab === 'batches' && (
            <button onClick={() => setBatchForm({ batch_id: suggestBatchId(activePrograms[0]?.id), autoId: true, name: '', course: activePrograms[0] ? String(activePrograms[0].id) : '', start_date: todayStr(), end_date: todayStr(), status: 'AUTO', student_count: 0, assigned_trainers: [], class_timing: '', class_days: '', mode: 'OFFLINE', venue: '', notes: '' })} className={`${btnPrimary} flex items-center gap-1.5`}>
              <Plus className="w-4 h-4" /> Add Batch
            </button>
          )}
          {canManage && activeTab === 'catalog' && (
            <button onClick={() => setCourseForm({ course_code: '', title: '', program_type: prog.type, duration_text: '', duration_weeks: prog.weeks, delivery_mode: '', description: '', syllabus: '', status: 'ACTIVE' })} className={`${btnPrimary} flex items-center gap-1.5`}>
              <Plus className="w-4 h-4" /> Add {prog.single}
            </button>
          )}
          <button onClick={loadLmsData} className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200" title="Refresh">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Programme type switch: Courses | Internships | Workshops | Orientations | FDPs | Webinars */}
      <div className={`flex flex-wrap bg-slate-100 p-1 rounded-xl border border-slate-200 w-fit max-w-full ${shownPrograms.length > 1 ? '' : 'hidden'}`}>
        {/* Trainers/Admin only see the types that have something (less clutter); the Director sees all to add new ones. */}
        {shownPrograms.length > 1 && shownPrograms.map((p) => [p.view, p.icon, p.plural, countOf(p.type)]).map(([v, Ic, t, n]) => (
          <button key={v} onClick={() => setView(v)}
            className={`px-4 py-2 rounded-lg text-xs font-bold flex items-center gap-2 transition-all ${view === v ? 'bg-white text-blue-700 shadow-sm border border-slate-200' : 'text-slate-500 hover:text-slate-800'}`}>
            <Ic className="w-4 h-4" /> {t} ({n})
          </button>
        ))}
      </div>

      {/* Tabs */}
      <div className="flex border-b border-slate-200 gap-4 overflow-x-auto">
        {tabBtn('catalog', prog.icon, `${prog.single} list (${programs.length})`)}
        {tabBtn('batches', Users, `${prog.single} Batches (${batches.length})`)}
        {tabBtn('classes', Calendar, `Class Schedule (${classes.length})`)}
      </div>

      {/* ---------- Classes ---------- */}
      {activeTab === 'classes' && (
        <div className="space-y-4">
          {/* Summary */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <button onClick={() => { setClassView('day'); setDayDate(todayStr()); }} className="text-left bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm hover:border-blue-300">
              <div className="text-[10px] font-bold uppercase text-slate-500">Today</div>
              <div className="text-xl font-extrabold text-slate-900">{scheduleStats.today} <span className="text-xs font-semibold text-slate-500">classes</span></div>
              <div className="text-[11px] text-emerald-600">{scheduleStats.todayDone} completed</div>
            </button>
            <button onClick={() => setClassView('week')} className="text-left bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm hover:border-blue-300">
              <div className="text-[10px] font-bold uppercase text-slate-500">This week</div>
              <div className="text-xl font-extrabold text-slate-900">{scheduleStats.week} <span className="text-xs font-semibold text-slate-500">classes</span></div>
              <div className="text-[11px] text-slate-500">Mon – Sun</div>
            </button>
            <button onClick={() => setClassView('attention')} className={`text-left p-3.5 rounded-xl border shadow-sm ${scheduleStats.attention ? 'bg-rose-50 border-rose-200 hover:border-rose-400' : 'bg-white border-slate-200 hover:border-blue-300'}`}>
              <div className="text-[10px] font-bold uppercase text-slate-500">Needs attention</div>
              <div className={`text-xl font-extrabold ${scheduleStats.attention ? 'text-rose-600' : 'text-slate-900'}`}>{scheduleStats.attention}</div>
              <div className="text-[11px] text-slate-500">{problemRows.length ? `${problemRows.length} upcoming need a change • ` : ""}Past classes not marked</div>
            </button>
            <button onClick={() => { setClassView('list'); setListRange('next7'); setClassFilter('upcoming'); }} className="text-left bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm hover:border-blue-300">
              <div className="text-[10px] font-bold uppercase text-slate-500">Coming up</div>
              <div className="text-xl font-extrabold text-slate-900">{baseClasses.filter((c) => isOpenClass(c) && c.scheduled_date >= todayStr()).length}</div>
              <div className="text-[11px] text-slate-500">Scheduled from today</div>
            </button>
          </div>

          {/* Views + filters */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-3 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap bg-slate-100 p-1 rounded-xl border border-slate-200">
                {chip(classView === 'day', () => setClassView('day'), 'Day')}
                {chip(classView === 'week', () => setClassView('week'), 'Week')}
                {isLeader && chip(classView === 'month', () => setClassView('month'), 'Month')}
                {chip(classView === 'list', () => setClassView('list'), 'List')}
                {chip(classView === 'attention', () => setClassView('attention'), `Needs attention (${scheduleStats.attention})`)}
              </div>
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 cursor-pointer select-none" title="Also show internships, workshops and other programmes">
                <input type="checkbox" className="w-4 h-4 accent-blue-600" checked={classScope === 'all'}
                  onChange={(e) => { setClassScope(e.target.checked ? 'all' : 'page'); setClassBatch(''); }} />
                Show all programmes
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input value={classSearch} onChange={(e) => setClassSearch(e.target.value)} placeholder="Search topic, batch or trainer…" className="px-3 py-2 text-xs border border-slate-200 rounded-lg w-full sm:w-60" />
              <select value={classBatch} onChange={(e) => setClassBatch(e.target.value)} className="px-3 py-2 text-xs border border-slate-200 rounded-lg">
                <option value="">All batches</option>
                {scopeBatches.map((b) => <option key={b.id} value={b.id}>{batchLabel(b)}</option>)}
              </select>
              {!isTrainer && (
                <select value={classTrainer} onChange={(e) => setClassTrainer(e.target.value)} className="px-3 py-2 text-xs border border-slate-200 rounded-lg">
                  <option value="">All trainers</option>
                  {scheduleTrainers.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                </select>
              )}
              {(classSearch || classBatch || classTrainer) && (
                <button onClick={() => { setClassSearch(''); setClassBatch(''); setClassTrainer(''); }} className="text-xs font-semibold text-blue-600 hover:underline">Clear filters</button>
              )}
            </div>
          </div>

          {/* Day */}
          {classView === 'day' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1">
                  <button onClick={() => shiftDay(-1)} className="p-1.5 rounded-lg hover:bg-slate-100 border border-slate-200 bg-white" title="Previous day"><ChevronLeft className="w-4 h-4" /></button>
                  <button onClick={() => setDayDate(todayStr())} className="px-3 py-1.5 rounded-lg text-xs font-bold border border-slate-200 bg-white hover:bg-slate-100">Today</button>
                  <button onClick={() => shiftDay(1)} className="p-1.5 rounded-lg hover:bg-slate-100 border border-slate-200 bg-white" title="Next day"><ChevronRight className="w-4 h-4" /></button>
                  <input type="date" value={dayDate} onChange={(e) => e.target.value && setDayDate(e.target.value)} className="ml-1 px-2 py-1.5 text-xs border border-slate-200 rounded-lg bg-white" />
                </div>
                <div className="text-sm font-bold text-slate-800">
                  {new Date(`${dayDate}T00:00:00`).toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
                  <span className="ml-2 text-xs font-semibold text-slate-500">{dayClassesList.length} class{dayClassesList.length === 1 ? '' : 'es'}</span>
                </div>
              </div>
              {classTable(dayClassesList.map((c) => classRow(c)), false,
                new Date(`${dayDate}T00:00:00`).getDay() === 0 ? 'Sunday: no classes.' : 'No classes on this day.')}
            </div>
          )}

          {/* Needs attention */}
          {classView === 'attention' && (
            <div className="space-y-2">
              {problemRows.length > 0 && (
                <div className="space-y-2">
                  <p className="text-xs font-bold text-rose-700">Upcoming classes that need a change ({problemRows.length}): give a substitute, move or cancel them.</p>
                  {classTable(problemRows.map(({ c, reason }) => (
                    <React.Fragment key={`p${c.id}`}>
                      {classRow(c, true)}
                      <tr className="bg-rose-50/60"><td colSpan={9} className="px-3 py-1 text-[11px] font-semibold text-rose-700">⚠ {reason}</td></tr>
                    </React.Fragment>
                  )), true, '')}
                </div>
              )}
              <p className="text-xs text-slate-500">Classes whose date has passed but the trainer has not marked them completed (or the Director has not cancelled them). Oldest first.</p>
              {classTable(attentionClasses.map((c) => classRow(c, true)), true, 'Nothing needs attention. All past classes are marked.')}
            </div>
          )}

          {/* List */}
          {classView === 'list' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex flex-wrap bg-slate-100 p-1 rounded-xl border border-slate-200">
                  {chip(listRange === 'next7', () => { setListRange('next7'); setListLimit(50); }, 'Next 7 days')}
                  {chip(listRange === 'next30', () => { setListRange('next30'); setListLimit(50); }, 'Next 30 days')}
                  {chip(listRange === 'past30', () => { setListRange('past30'); setListLimit(50); }, 'Past 30 days')}
                  {chip(listRange === 'all', () => { setListRange('all'); setListLimit(50); }, 'All dates')}
                </div>
                <div className="flex flex-wrap bg-slate-100 p-1 rounded-xl border border-slate-200">
                  {chip(classFilter === 'upcoming', () => setClassFilter('upcoming'), 'Scheduled')}
                  {chip(classFilter === 'completed', () => setClassFilter('completed'), 'Completed')}
                  {chip(classFilter === 'cancelled', () => setClassFilter('cancelled'), 'Cancelled')}
                  {chip(classFilter === 'all', () => setClassFilter('all'), 'All')}
                </div>
                <span className="text-[11px] text-slate-500">{filteredClasses.length} class{filteredClasses.length === 1 ? '' : 'es'}</span>
              </div>
              {groupedList.length === 0 && classTable([], true, 'No classes for these filters.')}
              {groupedList.map((g) => (
                <div key={g.date} className="space-y-1.5">
                  <div className={`text-xs font-bold px-1 ${g.date === todayStr() ? 'text-blue-700' : 'text-slate-600'}`}>
                    {new Date(`${g.date}T00:00:00`).toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'short', year: 'numeric' })}
                    {g.date === todayStr() ? ' • Today' : ''} <span className="font-normal text-slate-400">({g.items.length})</span>
                  </div>
                  {classTable(g.items.map((c) => classRow(c)))}
                </div>
              ))}
              {filteredClasses.length > listLimit && (
                <div className="text-center">
                  <button onClick={() => setListLimit((n) => n + 50)} className="px-4 py-2 rounded-lg text-xs font-bold border border-slate-200 bg-white hover:bg-slate-100">
                    Show more ({filteredClasses.length - listLimit} left)
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Week */}
          {classView === 'week' && (
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 space-y-3">
              <div className="flex items-center justify-between">
                <button onClick={() => { const d = new Date(weekStart); d.setDate(d.getDate() - 7); setWeekStart(d); }} className="p-1.5 rounded-lg hover:bg-slate-100"><ChevronLeft className="w-4 h-4" /></button>
                <div className="text-xs font-bold text-slate-700">
                  Week of {weekStart.toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' })}
                  <button onClick={() => setWeekStart(mondayOf(todayStr()))} className="ml-2 text-blue-600 hover:underline font-semibold">This week</button>
                </div>
                <button onClick={() => { const d = new Date(weekStart); d.setDate(d.getDate() + 7); setWeekStart(d); }} className="p-1.5 rounded-lg hover:bg-slate-100"><ChevronRight className="w-4 h-4" /></button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-7 gap-2">
                {weekDays.map((d) => {
                  const key = fmt(d);
                  const dayClasses = baseClasses.filter((c) => c.scheduled_date === key).sort((a, b) => a.start_time.localeCompare(b.start_time));
                  return (
                    <div key={key} className={`rounded-xl p-2.5 border min-h-[200px] ${key === todayStr() ? 'bg-blue-50/40 border-blue-300' : 'bg-slate-50 border-slate-200/80'}`}>
                      <button onClick={() => { setDayDate(key); setClassView('day'); }} className="w-full font-bold text-xs text-slate-700 pb-2 mb-2 border-b border-slate-200 flex justify-between hover:text-blue-700" title="Open this day">
                        <span>{d.toLocaleDateString([], { weekday: 'short' })}</span>
                        <span className="text-[10px] text-slate-400 font-normal">{d.toLocaleDateString([], { day: 'numeric', month: 'short' })}{dayClasses.length ? ` • ${dayClasses.length}` : ''}</span>
                      </button>
                      <div className="space-y-2">
                        {dayClasses.length ? dayClasses.map((c) => (
                          <div key={c.id} onClick={() => setDetailId(c.id)} className="cursor-pointer">{classCard(c, true)}</div>
                        )) : (
                          <div className="text-center py-6 text-[11px] text-slate-400">{d.getDay() === 0 ? 'Sunday' : 'No classes'}</div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {activeTab === 'classes' && classView === 'month' && isLeader && (
        <MonthView
          monthStart={monthStart} setMonthStart={setMonthStart} mode={monthMode} setMode={setMonthMode}
          allClasses={allClasses} filteredClasses={baseClasses} trainers={trainers} leave={approvedLeave} holidays={holidays}
          openDay={(key) => { setDayDate(key); setClassView('day'); }}
        />
      )}

      {/* Class details (click a row) */}
      <Modal isOpen={!!detailCls} onClose={() => setDetailId(null)} title={detailCls ? `${detailCls.topic}` : ''} maxWidth="max-w-3xl">
        {detailCls && <div className="-m-2">{classCard(detailCls)}</div>}
      </Modal>

      {/* ---------- Batches ---------- */}
      {activeTab === 'batches' && (
        <div className="space-y-4">
          <div className="flex flex-wrap bg-slate-100 p-1 rounded-xl border border-slate-200 w-fit flex-wrap">
            {chip(batchFilter === 'ALL', () => setBatchFilter('ALL'), `All (${batches.length})`)}
            {BATCH_STATUS.map((s) => chip(batchFilter === s.id, () => setBatchFilter(s.id), `${s.label} (${batches.filter((b) => b.status === s.id).length})`))}
          </div>
          {filteredBatches.length === 0 && (
            <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-xs text-slate-500">
              {loading ? 'Loading…' : isTrainer ? 'No batches are assigned to you in this list.' : 'No batches in this list.'}
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {filteredBatches.map((b) => (
              <div key={b.id} className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-blue-600">{b.batch_id}</span>
                    <Badge variant={b.status}>{BATCH_STATUS.find((s) => s.id === b.status)?.label || b.status}</Badge>
                  </div>
                  <h3 className="mt-2 text-base font-bold text-slate-900">{b.name}</h3>
                  <p className="text-xs text-slate-500 mt-1">{b.course_title}</p>
                  <div className="mt-4 pt-4 border-t border-slate-100 space-y-2 text-xs">
                    {[['Students', <strong className="text-slate-900">{b.student_count}</strong>],
                      ['Dates', niceRange(b.start_date, b.end_date)],
                      (b.class_timing || b.class_days) ? ['Timing', [b.class_timing, b.class_days].filter(Boolean).join(' • ')] : null,
                      ['Mode', `${MODES.find((m) => m.id === b.mode)?.label || ''}${b.venue ? ` • ${b.venue}` : ''}`],
                      ['Trainers', <span className="font-semibold text-blue-700">{b.trainers_detail?.map((t) => t.full_name).join(', ') || <span className="text-rose-600">Not assigned</span>}</span>],
                    ].filter(Boolean).map(([k, v]) => (
                      <div key={k} className="flex justify-between gap-4 text-slate-600"><span className="text-slate-400 shrink-0">{k}</span><span className="text-right">{v}</span></div>
                    ))}
                    {b.notes && <p className="text-[11px] text-slate-500 italic line-clamp-2" title={b.notes}>{b.notes}</p>}
                  </div>
                </div>
                <div className="mt-5 pt-3 border-t border-slate-100 space-y-2 text-xs">
                  <div className="grid grid-cols-3 gap-1.5">
                    <button onClick={() => setStudentsFor(b)} className="py-1.5 rounded-lg bg-blue-50 text-blue-700 font-bold hover:bg-blue-100 flex items-center justify-center gap-1">
                      <Users className="w-3.5 h-3.5" /> Students
                    </button>
                    <button onClick={() => { setClassBatch(String(b.id)); setClassFilter('all'); setActiveTab('classes'); }} className="py-1.5 rounded-lg bg-slate-50 text-slate-700 font-semibold hover:bg-slate-100">Classes</button>
                    <button onClick={() => { setClassBatch(String(b.id)); setClassFilter('completed'); setActiveTab('classes'); }} className="py-1.5 rounded-lg bg-emerald-50 text-emerald-700 font-semibold hover:bg-emerald-100" title="Completed classes and the topics covered">Topics</button>
                  </div>
                  {canManage && (
                  <div className="flex items-center justify-end gap-4">
                    {b.status !== 'COMPLETED' && (
                      <button onClick={() => openGenerate(b)} className="text-blue-600 font-semibold hover:underline flex items-center gap-1" title="Create all classes from a weekly timetable">
                        <CalendarPlus className="w-3 h-3" /> Generate
                      </button>
                    )}
                    {canManage && (
                      <button onClick={() => setBatchForm({ id: b.id, batch_id: b.batch_id, name: b.name, course: String(b.course), start_date: b.start_date, end_date: b.end_date, status: (b.status_locked || b.status === 'PAUSED') ? b.status : 'AUTO', student_count: b.student_count, assigned_trainers: (b.assigned_trainers || []).map(String), class_timing: b.class_timing || '', class_days: b.class_days || '', mode: b.mode || 'OFFLINE', venue: b.venue || '', notes: b.notes || '' })}
                        className="text-slate-600 font-semibold hover:underline flex items-center gap-1"><Pencil className="w-3 h-3" /> Edit</button>
                    )}
                    {canManage && (
                      <button onClick={() => handleDeleteBatch(b)} className="text-rose-600 font-semibold hover:underline flex items-center gap-1"><Trash2 className="w-3 h-3" /> Delete</button>
                    )}
                  </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ---------- Courses ---------- */}
      {activeTab === 'catalog' && (
        <div className="space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {programs.length === 0 && (
            <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-xs text-slate-500 md:col-span-2">
              {loading ? 'Loading…' : `No ${prog.plural.toLowerCase()} yet.` + (canManage ? ` Use "Add ${prog.single}" to add one.` : '')}
            </div>
          )}
          {programs.map((c) => (
            <div key={c.id} className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-blue-600 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">{c.course_code}</span>
                    {(c.program_type || 'COURSE') !== 'COURSE' && <Badge variant="cyan">{programByType(c.program_type).single}</Badge>}
                    {c.status === 'ARCHIVED' && <Badge variant="neutral">Archived</Badge>}
                  </div>
                  <h3 className="mt-2 text-lg font-bold text-slate-900">{c.title}</h3>
                </div>
                {courseDuration(c) && (
                  <span className="text-xs font-bold text-slate-500 bg-slate-100 px-2.5 py-1 rounded-lg whitespace-nowrap">{courseDuration(c)}</span>
                )}
              </div>
              {c.delivery_mode && <p className="mt-1 text-[11px] font-semibold text-blue-700">{COURSE_MODES.find((m) => m.id === c.delivery_mode)?.label || c.delivery_mode}</p>}
              {c.description && <p className={`mt-3 text-xs text-slate-600 leading-relaxed ${openCourse === c.id ? '' : 'line-clamp-3'}`}>{c.description}</p>}
              {(c.syllabus || (c.description || '').length > 220) && (
                <button onClick={() => setOpenCourse(openCourse === c.id ? null : c.id)} className="mt-2 text-[11px] font-bold text-blue-600 hover:underline">
                  {openCourse === c.id ? 'Show less' : c.syllabus ? 'Show syllabus & details' : 'Read more'}
                </button>
              )}
              {c.syllabus && openCourse === c.id && (
                <div className="mt-3 p-3 bg-slate-50 rounded-xl border border-slate-200/80">
                  <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-1">Syllabus</h4>
                  <pre className="text-xs font-sans text-slate-700 whitespace-pre-wrap leading-relaxed">{c.syllabus}</pre>
                </div>
              )}
              <div className="mt-4 pt-4 border-t border-slate-100 flex items-center justify-between text-xs">
                <span className="text-slate-500">Batches: <strong>{c.batch_count}</strong></span>
                {canManage && (
                  <div className="flex items-center gap-3">
                    <button onClick={() => setCourseForm({ ...c })} className="text-slate-600 font-semibold hover:underline flex items-center gap-1">
                      <Pencil className="w-3 h-3" /> Edit
                    </button>
                    <button onClick={() => handleDeleteCourse(c)} className="text-rose-600 font-semibold hover:underline flex items-center gap-1">
                      <Trash2 className="w-3 h-3" /> Delete
                    </button>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
        </div>
      )}

      {/* ---------- Course form ---------- */}
      <Modal isOpen={!!courseForm} onClose={() => setCourseForm(null)} title={`${courseForm?.id ? 'Edit' : 'Add'} ${programByType(courseForm?.program_type).single}`}>
        {courseForm && (
          <form onSubmit={saveCourse} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div><label className={label}>Code *</label><input required className={input} value={courseForm.course_code} onChange={(e) => setCourseForm({ ...courseForm, course_code: e.target.value })} placeholder="e.g. AKS-AI_ML" /></div>
              <div><label className={label}>Type *</label>
                <select className={input} value={courseForm.program_type || 'COURSE'} onChange={(e) => setCourseForm({ ...courseForm, program_type: e.target.value })}>
                  {PROGRAMS.map((p) => <option key={p.type} value={p.type}>{p.long || p.single}</option>)}
                </select>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div><label className={label}>Duration (as advertised)</label><input className={input} value={courseForm.duration_text || ''} onChange={(e) => setCourseForm({ ...courseForm, duration_text: e.target.value })} placeholder="e.g. 4–6 Months" /></div>
              <div><label className={label}>Duration in weeks</label><input type="number" min="0" className={input} value={courseForm.duration_weeks} onChange={(e) => setCourseForm({ ...courseForm, duration_weeks: e.target.value })} title="0 = not fixed" /></div>
              <div><label className={label}>Mode</label>
                <select className={input} value={courseForm.delivery_mode || ''} onChange={(e) => setCourseForm({ ...courseForm, delivery_mode: e.target.value })}>
                  <option value="">Select…</option>
                  {COURSE_MODES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
                </select>
              </div>
            </div>
            <div><label className={label}>Name *</label><input required className={input} value={courseForm.title} onChange={(e) => setCourseForm({ ...courseForm, title: e.target.value })} /></div>
            <div><label className={label}>Description</label><textarea rows={2} className={input} value={courseForm.description} onChange={(e) => setCourseForm({ ...courseForm, description: e.target.value })} /></div>
            <div><label className={label}>Syllabus / Modules</label><textarea rows={4} className={input} value={courseForm.syllabus} onChange={(e) => setCourseForm({ ...courseForm, syllabus: e.target.value })} /></div>
            <div><label className={label}>Status</label>
              <select className={input} value={courseForm.status} onChange={(e) => setCourseForm({ ...courseForm, status: e.target.value })}>
                <option value="ACTIVE">Active</option><option value="ARCHIVED">Archived (no longer offered)</option>
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2"><button type="button" onClick={() => setCourseForm(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Save {programByType(courseForm.program_type).single}</button></div>
          </form>
        )}
      </Modal>

      {/* ---------- Batch form ---------- */}
      <Modal isOpen={!!batchForm} onClose={() => setBatchForm(null)} title={batchForm?.id ? 'Edit Batch' : 'Add Batch'}>
        {batchForm && (
          <form onSubmit={saveBatch} className="space-y-3">
            <p className="text-[11px] text-slate-500">The status is set from the dates automatically: before the start date <strong>Upcoming</strong>, during <strong>Ongoing</strong>, after the end date <strong>Completed</strong>. For a training that has already finished, just enter its past dates.</p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div><label className={label}>Batch ID *</label><input required className={input} value={batchForm.batch_id} onChange={(e) => setBatchForm({ ...batchForm, batch_id: e.target.value, autoId: false })} placeholder="e.g. AKS-PFS-01" />
                {!batchForm.id && <p className="text-[10px] text-slate-500 mt-1">Filled in from the {prog.single.toLowerCase()} code. You can edit it.</p>}
              </div>
              <div><label className={label}>Status *</label>
                <select className={input} value={batchForm.status || 'AUTO'} onChange={(e) => setBatchForm({ ...batchForm, status: e.target.value })}>
                  <option value="AUTO">Automatic (from dates): {BATCH_STATUS.find((s) => s.id === statusForDates(batchForm.start_date, batchForm.end_date))?.label}</option>
                  <option value="UPCOMING">Upcoming</option>
                  <option value="ONGOING">Ongoing</option>
                  <option value="COMPLETED">Completed</option>
                  <option value="PAUSED">Paused (on hold)</option>
                </select>
                <p className="text-[10px] text-slate-500 mt-1">{(batchForm.status || 'AUTO') === 'AUTO' ? 'Changes by itself as the dates pass.' : 'Fixed: stays as chosen until you change it.'}</p>
              </div>
            </div>
            <div><label className={label}>Batch Name *</label><input required className={input} value={batchForm.name} onChange={(e) => setBatchForm({ ...batchForm, name: e.target.value })} /></div>
            <div><label className={label}>{prog.single} *</label>
              <select required className={input} value={batchForm.course} onChange={(e) => setBatchForm({
                ...batchForm,
                course: e.target.value,
                // Keep the suggested ID in step with the chosen course until the Director edits it by hand.
                ...(!batchForm.id && batchForm.autoId ? { batch_id: suggestBatchId(e.target.value) } : {}),
              })}>
                <option value="">Select {prog.single === 'Internship' || prog.single === 'Orientation' ? 'an' : 'a'} {prog.single === 'FDP' ? 'FDP' : prog.single.toLowerCase()}…</option>
                {batchFormPrograms.map((c) => <option key={c.id} value={c.id}>{c.title} ({c.course_code}){c.status === 'ARCHIVED' ? ' (archived)' : ''}</option>)}
              </select>
              {activePrograms.length === 0 && !batchForm.id && (
                <p className="text-[11px] text-rose-600 mt-1">{`No active ${prog.plural}. Add one (or set one back to Active) in the ${prog.plural} tab.`}</p>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div><label className={label}>Start Date *</label><input required type="date" className={input} value={batchForm.start_date} onChange={(e) => setBatchForm({ ...batchForm, start_date: e.target.value })} /></div>
              <div><label className={label}>End Date *</label><input required type="date" min={batchForm.start_date} className={input} value={batchForm.end_date} onChange={(e) => setBatchForm({ ...batchForm, end_date: e.target.value })} /></div>
              <div><label className={label}>No. of Students</label><input type="number" min="0" className={input} value={batchForm.student_count} onChange={(e) => setBatchForm({ ...batchForm, student_count: e.target.value })} /></div>
            </div>
            <p className="text-[11px] text-slate-500">If you add a student list for this batch, the number of students is counted from the list automatically.</p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div><label className={label}>Class Timing</label><input className={input} value={batchForm.class_timing} onChange={(e) => setBatchForm({ ...batchForm, class_timing: e.target.value })} placeholder="e.g. 10:00 AM - 1:00 PM" /></div>
              <div><label className={label}>Class Days</label><input className={input} value={batchForm.class_days} onChange={(e) => setBatchForm({ ...batchForm, class_days: e.target.value })} placeholder="e.g. Mon - Fri" /></div>
              <div><label className={label}>Mode</label>
                <select className={input} value={batchForm.mode} onChange={(e) => setBatchForm({ ...batchForm, mode: e.target.value })}>
                  {MODES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
                </select>
              </div>
            </div>
            <div><label className={label}>Venue / Classroom / Online link</label><input className={input} value={batchForm.venue} onChange={(e) => setBatchForm({ ...batchForm, venue: e.target.value })} placeholder="e.g. Kochi office, Room 2" /></div>
            <div><label className={label}>Notes</label><textarea rows={2} className={input} value={batchForm.notes} onChange={(e) => setBatchForm({ ...batchForm, notes: e.target.value })} /></div>
            <div>
              <label className={label}>Assigned Trainers *</label>
              <div className="grid grid-cols-2 gap-2 p-3 border border-slate-200 rounded-lg max-h-40 overflow-y-auto">
                {trainers.length === 0 && <span className="text-xs text-slate-400 col-span-2">No employees with the Trainer role found.</span>}
                {trainers.map((t) => (
                  <label key={t.id} className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                    <input type="checkbox" checked={batchForm.assigned_trainers.includes(String(t.id))}
                      onChange={(e) => setBatchForm({
                        ...batchForm,
                        assigned_trainers: e.target.checked
                          ? [...batchForm.assigned_trainers, String(t.id)]
                          : batchForm.assigned_trainers.filter((x) => x !== String(t.id)),
                      })} />
                    {t.full_name}
                  </label>
                ))}
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2"><button type="button" onClick={() => setBatchForm(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Save Batch</button></div>
          </form>
        )}
      </Modal>

      {/* ---------- Generate Classes ---------- */}
      <Modal isOpen={!!genFor} onClose={() => setGenFor(null)} title={`Generate Classes${genFor ? ` — ${genFor.batch.name} (${genFor.batch.batch_id})` : ''}`}>
        {genFor && !genFor.result && (
          <form onSubmit={submitGenerate} className="space-y-4">
            <p className="text-[11px] text-slate-500 leading-relaxed">
              Choose the weekly timetable once. All classes from <strong>{genFor.batch.start_date > todayStr() ? genFor.batch.start_date : 'today'}</strong> to <strong>{genFor.batch.end_date}</strong> are created as "Session 1, 2, 3…".
              Sundays, days when the trainer is on approved leave and days with a clash are skipped (you will see a list).
              Running it again later replaces only future classes that nobody has changed. Completed, cancelled, edited and substituted classes are kept.
            </p>
            <div>
              <label className={label}>Class days *</label>
              <div className="flex flex-wrap gap-2">
                {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d, i) => {
                  const on = genFor.days.includes(i);
                  return (
                    <button type="button" key={d}
                      onClick={() => setGenFor({ ...genFor, days: on ? genFor.days.filter((x) => x !== i) : [...genFor.days, i].sort() })}
                      className={`px-3 py-1.5 rounded-lg text-xs font-bold border transition-all ${on ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-slate-600 border-slate-200 hover:border-blue-300'}`}>
                      {d}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div><label className={label}>Start time *</label><TimeInput required ariaLabel="Start time" value={genFor.start_time} onChange={(v) => setGenFor({ ...genFor, start_time: v })} /></div>
              <div><label className={label}>End time *</label><TimeInput required ariaLabel="End time" value={genFor.end_time} onChange={(v) => setGenFor({ ...genFor, end_time: v })} /></div>
            </div>
            <div><label className={label}>Trainer *</label>
              <select required className={input} value={genFor.trainer} onChange={(e) => setGenFor({ ...genFor, trainer: e.target.value })}>
                <option value="">Select the trainer…</option>
                {(genFor.batch.trainers_detail || []).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}
              </select>
              <p className="text-[10px] text-slate-500 mt-1">You can change the trainer of any single class later, or assign a substitute.</p>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setGenFor(null)} className={btnGhost}>Cancel</button>
              <button type="submit" disabled={genFor.busy} className={`${btnPrimary} flex items-center gap-1.5`}>
                <CalendarPlus className="w-4 h-4" /> {genFor.busy ? 'Creating…' : 'Generate Classes'}
              </button>
            </div>
          </form>
        )}
        {genFor?.result && (
          <div className="space-y-4">
            <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 font-semibold">{genFor.result.detail}</div>
            {genFor.result.skipped?.length > 0 && (
              <div>
                <h4 className="text-xs font-bold text-slate-700 mb-2">Skipped days. Schedule these by hand if needed:</h4>
                <div className="max-h-60 overflow-y-auto border border-slate-200 rounded-lg divide-y divide-slate-100">
                  {genFor.result.skipped.map((s) => (
                    <div key={s.date} className="p-2 text-[11px] flex gap-3">
                      <span className="font-mono font-bold text-slate-700 whitespace-nowrap">
                        {new Date(`${s.date}T00:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}
                      </span>
                      <span className="text-rose-700">{s.reason}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => { const id = genFor.batch.id; setGenFor(null); setClassBatch(String(id)); setClassFilter('upcoming'); setActiveTab('classes'); }} className={btnGhost}>View classes</button>
              <button type="button" onClick={() => setGenFor(null)} className={btnPrimary}>Done</button>
            </div>
          </div>
        )}
      </Modal>

      {/* ---------- Class form ---------- */}
      <Modal isOpen={!!classForm} onClose={() => setClassForm(null)} title={classForm?.id ? 'Edit Class' : 'Schedule Class'}>
        {classForm && (
          <form onSubmit={saveClass} className="space-y-3">
            <p className="text-[11px] text-slate-500">The system checks automatically that the trainer and the batch are free and that the trainer is not on leave.</p>
            <div><label className={label}>Batch *</label>
              <select required className={input} value={classForm.batch} onChange={(e) => setClassForm({ ...classForm, batch: e.target.value, trainer: '' })}>
                <option value="">Select a batch…</option>
                {batches
                  .filter((b) => isRunningBatch(b) || String(b.id) === String(classForm.batch))
                  .map((b) => <option key={b.id} value={b.id}>{batchLabel(b)} — {b.course_title}</option>)}
              </select>
              {batches.filter(isRunningBatch).length === 0 && (
                <p className="text-[11px] text-rose-600 mt-1">No ongoing or upcoming batches. Add a batch in the Batches tab first.</p>
              )}
              {formBatch && (
                <p className="text-[11px] text-slate-500 mt-1">
                  {formBatch.start_date} to {formBatch.end_date}
                  {formBatch.class_timing ? ` • ${formBatch.class_timing}` : ''}
                  {formBatch.class_days ? ` • ${formBatch.class_days}` : ''}
                  {' • '}{MODES.find((m) => m.id === formBatch.mode)?.label || ''}
                </p>
              )}
            </div>
            <div><label className={label}>Trainer *</label>
              <select required className={input} value={classForm.trainer} onChange={(e) => setClassForm({ ...classForm, trainer: e.target.value })}>
                <option value="">{formBatch ? 'Select a trainer…' : 'Choose a batch first'}</option>
                {(formBatch?.trainers_detail || []).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}
              </select>
              {formBatch && !formBatch.trainers_detail?.length && <p className="text-[11px] text-rose-600 mt-1">This batch has no trainers. Assign one in the Batches tab first.</p>}
            </div>
            <div><label className={label}>Topic *</label><input required className={input} value={classForm.topic} onChange={(e) => setClassForm({ ...classForm, topic: e.target.value })} /></div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div><label className={label}>Date *</label><input required type="date" min={formBatch?.start_date} max={formBatch?.end_date} className={input} value={classForm.scheduled_date} onChange={(e) => setClassForm({ ...classForm, scheduled_date: e.target.value })} /></div>
              <div><label className={label}>Start *</label><TimeInput required ariaLabel="Start time" value={classForm.start_time} onChange={(v) => setClassForm({ ...classForm, start_time: v })} /></div>
              <div><label className={label}>End *</label><TimeInput required ariaLabel="End time" value={classForm.end_time} onChange={(v) => setClassForm({ ...classForm, end_time: v })} /></div>
            </div>
            <div><label className={label}>Classroom</label><input className={input} value={classForm.classroom || ''} onChange={(e) => setClassForm({ ...classForm, classroom: e.target.value })} placeholder={formBatch?.venue ? `Leave blank to use the batch venue: ${formBatch.venue}` : 'e.g. Room 2, Lab 1 or online link'} /></div>
            <div className="flex justify-end gap-2 pt-2"><button type="button" onClick={() => setClassForm(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Save Class</button></div>
          </form>
        )}
      </Modal>

      {/* ---------- Complete class ---------- */}
      <Modal isOpen={!!completeFor} onClose={() => setCompleteFor(null)} title={`Mark Completed: ${completeFor?.cls.topic || ''}`}>
        {completeFor && (
          <form onSubmit={saveCompletion} className="space-y-3">
            <div><label className={label}>Students Present *</label>
              <input required type="number" min="0" max={batches.find((b) => b.id === completeFor.cls.batch)?.student_count || undefined}
                className={input} value={completeFor.present} onChange={(e) => setCompleteFor({ ...completeFor, present: e.target.value })} />
            </div>
            <div><label className={label}>Topics Covered *</label>
              <textarea required rows={4} className={input} value={completeFor.notes} onChange={(e) => setCompleteFor({ ...completeFor, notes: e.target.value })} placeholder="e.g. Pandas groupby and merge; homework: exercise 3" />
              <p className="text-[10px] text-slate-500 mt-1">The Director and Admin can see what you write here.</p>
            </div>
            <div className="flex justify-end gap-2 pt-2"><button type="button" onClick={() => setCompleteFor(null)} className={btnGhost}>Cancel</button><button type="submit" className="px-4 py-2 text-xs font-bold rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white">Save Class Record</button></div>
          </form>
        )}
      </Modal>

      {/* ---------- Substitute ---------- */}
      <Modal isOpen={!!substituteFor} onClose={() => setSubstituteFor(null)} title="Assign Substitute Trainer">
        {substituteFor && (
          <form onSubmit={saveSubstitute} className="space-y-3">
            <p className="text-xs text-slate-500">{substituteFor.cls.topic} — {substituteFor.cls.scheduled_date}, {ampm(substituteFor.cls.start_time)}-{ampm(substituteFor.cls.end_time)} (trainer: {substituteFor.cls.trainer_name})</p>
            <div><label className={label}>Substitute Trainer *</label>
              <select required className={input} value={substituteFor.trainer} onChange={(e) => setSubstituteFor({ ...substituteFor, trainer: e.target.value })}>
                <option value="">Select a trainer…</option>
                {trainers.filter((t) => t.id !== substituteFor.cls.trainer).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}
              </select>
            </div>
            <div><label className={label}>Reason *</label>
              <textarea required rows={3} className={input} value={substituteFor.reason} onChange={(e) => setSubstituteFor({ ...substituteFor, reason: e.target.value })} placeholder="e.g. Trainer on approved leave" />
            </div>
            <div className="flex justify-end gap-2 pt-2"><button type="button" onClick={() => setSubstituteFor(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Confirm Substitute</button></div>
          </form>
        )}
      </Modal>

      {/* ---------- Students ---------- */}
      {studentsFor && (
        <StudentsModal batch={studentsFor} canManage={canManage} onClose={() => { setStudentsFor(null); loadLmsData(); }} />
      )}
    </div>
  );
}

function StudentsModal({ batch, canManage, onClose }) {
  const empty = { name: '', phone: '', email: '', qualification: '', city: '', enrolled_on: batch.start_date || '', status: batch.status === 'COMPLETED' ? 'COMPLETED' : 'ACTIVE', certificate_issued_on: '', notes: '' };
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(null); // null = closed; object = add/edit
  const [message, setMessage] = useState('');
  const [search, setSearch] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      setStudents(listOf(await api.getStudents(batch.id)));
    } catch (err) {
      setMessage(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [batch.id]);

  const save = async (e) => {
    e.preventDefault();
    const { id, ...f } = form;
    const data = { ...f, batch: batch.id, enrolled_on: f.enrolled_on || null, certificate_issued_on: f.certificate_issued_on || null };
    try {
      if (id) await api.updateStudent(id, data); else await api.addStudent(data);
      setForm(null);
      setMessage(id ? 'Student updated.' : 'Student added.');
      load();
    } catch (err) {
      setMessage(err.message);
    }
  };

  const remove = async (st) => {
    const ok = await ui.confirm({
      title: 'Delete student?',
      message: `${st.name} will be permanently removed from this batch.\n\nIf the student left the course, you can instead edit them and set status "Dropped" to keep the record.`,
      confirmText: 'Delete Student', danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteStudent(st.id);
      ui.toast.success('Student deleted.');
      load();
    } catch (err) {
      setMessage(err.message);
    }
  };

  const importFile = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const res = await api.importStudents(batch.id, file);
      setMessage(res.detail);
      load();
    } catch (err) {
      setMessage(err.message);
    }
  };

  const shown = students.filter((st) => !search || `${st.name} ${st.phone} ${st.email} ${st.city} ${st.qualification}`.toLowerCase().includes(search.toLowerCase()));
  const counts = STUDENT_STATUS.map((x) => `${students.filter((st) => st.status === x.id).length} ${x.label.toLowerCase()}`).join(' • ');

  return (
    <Modal isOpen onClose={onClose} title={`Students — ${batch.name} (${batch.batch_id})`} maxWidth="max-w-5xl">
      <div className="space-y-4">
        <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-[11px] text-slate-600 flex flex-wrap gap-x-4 gap-y-1">
          <span><strong>Course:</strong> {batch.course_title}</span>
          <span><strong>Dates:</strong> {niceRange(batch.start_date, batch.end_date)}</span>
          {(batch.class_timing || batch.class_days) && <span><strong>Timing:</strong> {[batch.class_timing, batch.class_days].filter(Boolean).join(' • ')}</span>}
          <span><strong>Mode:</strong> {MODES.find((m) => m.id === batch.mode)?.label}{batch.venue ? ` • ${batch.venue}` : ''}</span>
          <span><strong>Trainers:</strong> {batch.trainers_detail?.map((t) => t.full_name).join(', ') || '—'}</span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <input placeholder="Search students…" className="px-3 py-2 text-xs border border-slate-200 rounded-lg w-full sm:w-64" value={search} onChange={(e) => setSearch(e.target.value)} />
          {canManage && (
            <div className="flex flex-wrap items-center gap-2">
              <button onClick={() => setForm({ ...empty })} className={`${btnPrimary} flex items-center gap-1`}><Plus className="w-3.5 h-3.5" /> Add Student</button>
              <label className="px-3 py-2 rounded-lg bg-white border border-slate-200 text-slate-700 text-xs font-bold cursor-pointer hover:bg-slate-100 flex items-center gap-1">
                <Upload className="w-3.5 h-3.5" /> Import Excel / CSV
                <input type="file" accept=".csv,.xlsx" className="hidden" onChange={importFile} />
              </label>
            </div>
          )}
        </div>
        {canManage && (
          <p className="text-[11px] text-slate-500">Import file: first row = headings <strong>Name</strong>, <strong>Phone</strong>, <strong>Email</strong> (optional: <strong>Qualification</strong>, <strong>City</strong>). Students already in the list are skipped.</p>
        )}

        {form && (
          <form onSubmit={save} className="p-4 rounded-xl border border-blue-200 bg-blue-50/40 space-y-3">
            <div className="text-xs font-bold text-blue-900">{form.id ? `Edit: ${form.name}` : 'New Student'}</div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div><label className={label}>Name *</label><input required className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
              <div><label className={label}>Phone</label><input className={input} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></div>
              <div><label className={label}>Email</label><input type="email" className={input} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
              <div><label className={label}>Qualification / College</label><input className={input} value={form.qualification} onChange={(e) => setForm({ ...form, qualification: e.target.value })} /></div>
              <div><label className={label}>City</label><input className={input} value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} /></div>
              <div><label className={label}>Enrolled On</label><input type="date" className={input} value={form.enrolled_on || ''} onChange={(e) => setForm({ ...form, enrolled_on: e.target.value })} /></div>
              <div><label className={label}>Status</label>
                <select className={input} value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  {STUDENT_STATUS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
                </select>
              </div>
              <div><label className={label}>Certificate Issued On</label><input type="date" className={input} value={form.certificate_issued_on || ''} onChange={(e) => setForm({ ...form, certificate_issued_on: e.target.value })} /></div>
              <div><label className={label}>Notes</label><input className={input} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></div>
            </div>
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setForm(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Save Student</button></div>
          </form>
        )}

        {message && <div className="p-2.5 rounded-lg bg-blue-50 border border-blue-200 text-xs text-blue-800">{message}</div>}

        <div className="border border-slate-200 rounded-xl overflow-x-auto">
          <table className="w-full text-left text-xs min-w-[800px]">
            <thead className="bg-slate-50 text-slate-600 uppercase text-[11px]">
              <tr>
                <th className="px-3 py-2.5">#</th><th className="px-3 py-2.5">Name</th><th className="px-3 py-2.5">Phone</th><th className="px-3 py-2.5">Email</th>
                <th className="px-3 py-2.5">Qualification</th><th className="px-3 py-2.5">City</th><th className="px-3 py-2.5">Enrolled</th>
                <th className="px-3 py-2.5">Status</th><th className="px-3 py-2.5">Certificate</th>{canManage && <th className="px-3 py-2.5" />}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shown.map((st, i) => (
                <tr key={st.id} className={['DROPPED', 'INACTIVE'].includes(st.status) ? 'text-slate-400' : ''}>
                  <td className="px-3 py-2 text-slate-400">{i + 1}</td>
                  <td className="px-3 py-2 font-semibold text-slate-800">{st.name}{st.notes && <span className="block text-[10px] font-normal text-slate-400">{st.notes}</span>}</td>
                  <td className="px-3 py-2">{st.phone || '—'}</td>
                  <td className="px-3 py-2">{st.email || '—'}</td>
                  <td className="px-3 py-2">{st.qualification || '—'}</td>
                  <td className="px-3 py-2">{st.city || '—'}</td>
                  <td className="px-3 py-2">{st.enrolled_on || '—'}</td>
                  <td className="px-3 py-2"><Badge variant={{ ACTIVE: 'ONGOING', INACTIVE: 'PAUSED', COMPLETED: 'COMPLETED' }[st.status] || 'CANCELLED'}>{STUDENT_STATUS.find((x) => x.id === st.status)?.label}</Badge></td>
                  <td className="px-3 py-2">{st.certificate_issued_on || '—'}</td>
                  {canManage && (
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button onClick={() => setForm({ ...empty, ...st, enrolled_on: st.enrolled_on || '', certificate_issued_on: st.certificate_issued_on || '' })} className="p-1 text-slate-500 hover:bg-slate-100 rounded" title="Edit"><Pencil className="w-3.5 h-3.5" /></button>
                      <button onClick={() => remove(st)} className="p-1 text-rose-500 hover:bg-rose-50 rounded" title="Remove"><Trash2 className="w-3.5 h-3.5" /></button>
                    </td>
                  )}
                </tr>
              ))}
              {!shown.length && (
                <tr><td colSpan={10} className="px-4 py-8 text-center text-slate-400">{loading ? 'Loading…' : search ? 'No students match your search.' : 'No students listed for this batch yet.'}</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <p className="text-[11px] text-slate-400">{students.length} student(s): {counts}. Contact details are visible only to the Director, Admin and this batch's trainers.</p>
      </div>
    </Modal>
  );
}


// ---------- Month view (owner, 2 Dec 2026) ----------
// Director/Admin: the whole month at a glance, and which trainer is free on which day,
// so it is easy to see who can take the next batch.
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const t5 = (t) => ampm(t);
const whoTeaches = (c) => String(c.substitute_trainer || c.trainer || '');

function MonthView({ monthStart, setMonthStart, mode, setMode, allClasses, filteredClasses, trainers, leave, holidays = {}, openDay }) {
  const year = monthStart.getFullYear();
  const month = monthStart.getMonth();
  const days = useMemo(() => {
    const n = new Date(year, month + 1, 0).getDate();
    return [...Array(n)].map((_, i) => new Date(year, month, i + 1));
  }, [year, month]);
  const first = fmt(days[0]);
  const last = fmt(days[days.length - 1]);
  const today = todayStr();
  const shift = (n) => setMonthStart(new Date(year, month + n, 1));
  const title = monthStart.toLocaleDateString([], { month: 'long', year: 'numeric' });

  // Availability uses every programme's classes (a trainer busy in an internship is busy).
  const busy = useMemo(() => {
    const m = {};
    allClasses.forEach((c) => {
      if (c.status === 'CANCELLED' || c.scheduled_date < first || c.scheduled_date > last) return;
      const k = `${whoTeaches(c)}|${c.scheduled_date}`;
      (m[k] = m[k] || []).push(c);
    });
    Object.values(m).forEach((l) => l.sort((a, b) => a.start_time.localeCompare(b.start_time)));
    return m;
  }, [allClasses, first, last]);

  const onLeave = useMemo(() => {
    const m = {};
    leave.forEach((r) => {
      if (r.end_date < first || r.start_date > last) return;
      // 23 Dec 2026 gap fix: only the real leave days (no Sundays, holidays or given-back days).
      if (Array.isArray(r.leave_dates)) {
        r.leave_dates.forEach((key) => { m[`${r.employee}|${key}`] = r.half_day ? 'half' : 'full'; });
        return;
      }
      const revoked = new Set(r.revoked_dates || []);
      for (let d = new Date(`${r.start_date}T00:00:00`); fmt(d) <= r.end_date; d.setDate(d.getDate() + 1)) {
        const key = fmt(d);
        if (!revoked.has(key)) m[`${r.employee}|${key}`] = r.half_day ? 'half' : 'full';
      }
    });
    return m;
  }, [leave, first, last]);

  // Trainers: active trainer accounts plus anyone else who teaches classes this month.
  const people = useMemo(() => {
    const m = new Map(trainers.map((t) => [String(t.id), t.full_name]));
    allClasses.forEach((c) => {
      if (c.scheduled_date < first || c.scheduled_date > last) return;
      if (c.trainer && !m.has(String(c.trainer))) m.set(String(c.trainer), c.trainer_name);
      if (c.substitute_trainer && !m.has(String(c.substitute_trainer))) m.set(String(c.substitute_trainer), c.substitute_trainer_name);
    });
    return [...m.entries()].map(([id, name]) => {
      let freeDays = 0, classCount = 0;
      const slots = {};
      days.forEach((d) => {
        const key = fmt(d);
        const n = (busy[`${id}|${key}`] || []).length;
        classCount += n;
        (busy[`${id}|${key}`] || []).forEach((c) => { const s = `${t5(c.start_time)}–${t5(c.end_time)}`; slots[s] = (slots[s] || 0) + 1; });
        if (d.getDay() !== 0 && !holidays[key] && key >= today && !n && onLeave[`${id}|${key}`] !== 'full') freeDays += 1;
      });
      const times = Object.entries(slots).sort((a, b) => a[0].localeCompare(b[0])).map(([s, n]) => ({ s, n }));
      return { id, name: name || 'Trainer', freeDays, classCount, times };
    }).sort((a, b) => b.freeDays - a.freeDays || a.name.localeCompare(b.name));
  }, [trainers, allClasses, busy, onLeave, days, first, last, today]);

  const lead = (days[0].getDay() + 6) % 7; // blanks before the 1st (Monday first)

  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1">
          <button onClick={() => shift(-1)} className="p-1.5 rounded-lg hover:bg-slate-100" title="Previous month"><ChevronLeft className="w-4 h-4" /></button>
          <span className="text-sm font-bold text-slate-800 w-40 text-center">{title}</span>
          <button onClick={() => shift(1)} className="p-1.5 rounded-lg hover:bg-slate-100" title="Next month"><ChevronRight className="w-4 h-4" /></button>
          <button onClick={() => { const d = new Date(); setMonthStart(new Date(d.getFullYear(), d.getMonth(), 1)); }} className="ml-1 text-xs font-semibold text-blue-600 hover:underline">This month</button>
        </div>
        <div className="flex bg-slate-100 p-1 rounded-xl border border-slate-200">
          {[['trainers', 'Trainer availability'], ['calendar', 'Calendar']].map(([id, text]) => (
            <button key={id} onClick={() => setMode(id)} className={`px-3 py-1.5 rounded-lg text-xs font-bold ${mode === id ? 'bg-white text-blue-700 shadow-sm border border-slate-200' : 'text-slate-500 hover:text-slate-800'}`}>{text}</button>
          ))}
        </div>
      </div>

      {mode === 'trainers' && (
        <>
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600">
            <span className="flex items-center gap-1"><span className="w-3.5 h-3.5 rounded bg-emerald-50 border border-emerald-200" /> Free</span>
            <span className="flex items-center gap-1"><span className="w-3.5 h-3.5 rounded bg-blue-600" /> Has classes (number = classes)</span>
            <span className="flex items-center gap-1"><span className="w-3.5 h-3.5 rounded bg-amber-400" /> On leave (½ = half day)</span>
            <span className="flex items-center gap-1"><span className="w-3.5 h-3.5 rounded bg-gradient-to-br from-blue-600 to-amber-400" /> Class on a leave day (needs a substitute)</span>
            <span className="flex items-center gap-1"><span className="w-3.5 h-3.5 rounded bg-slate-200" /> Sunday / holiday / past</span>
            <span className="text-slate-400">Hover a day for times. Counts classes of all programmes.</span>
          </div>
          {people.length === 0 ? (
            <p className="text-center text-xs text-slate-400 py-8">No trainers found.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="text-[10px] border-separate" style={{ borderSpacing: 2 }}>
                <thead>
                  <tr>
                    <th className="sticky left-0 bg-white z-10 text-left px-2 text-xs font-bold text-slate-600 min-w-[140px]">Trainer</th>
                    <th className="px-1 text-[10px] font-bold text-emerald-700" title="Working days from today with no class and no leave">Fully<br />free days</th>
                    {days.map((d) => (
                      <th key={fmt(d)} className={`w-7 text-center font-semibold ${fmt(d) === today ? 'text-blue-700' : d.getDay() === 0 ? 'text-slate-300' : 'text-slate-500'}`}>
                        <div>{'SMTWTFS'[d.getDay()]}</div><div>{d.getDate()}</div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {people.map((p) => (
                    <tr key={p.id}>
                      <td className="sticky left-0 bg-white z-10 px-2 py-1 text-xs font-semibold text-slate-800 whitespace-nowrap">
                        {p.name}<span className="block text-[10px] font-normal text-slate-400">{p.classCount} class{p.classCount === 1 ? '' : 'es'} this month</span>
                      </td>
                      <td className="text-center text-sm font-extrabold text-emerald-700">{p.freeDays}</td>
                      {days.map((d) => {
                        const key = fmt(d);
                        const list = busy[`${p.id}|${key}`] || [];
                        const lv = onLeave[`${p.id}|${key}`];
                        const off = d.getDay() === 0 || !!holidays[key];
                        const past = key < today;
                        let cls = 'bg-emerald-50 border border-emerald-200 text-emerald-700';
                        let text = '';
                        if (lv) { cls = 'bg-amber-400 text-white'; text = lv === 'half' ? '½' : 'L'; }
                        if (list.length) { cls = lv ? 'bg-gradient-to-br from-blue-600 to-amber-400 text-white' : 'bg-blue-600 text-white'; text = String(list.length); }
                        if (off) { cls = 'bg-slate-100 text-slate-300'; text = ''; }
                        else if (past && !list.length && !lv) cls = 'bg-slate-100 text-slate-300';
                        const tip = `${p.name}, ${d.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })}: `
                          + (off ? (holidays[key] ? `Holiday: ${holidays[key]}` : 'Sunday') : [lv ? (lv === 'half' ? 'half-day leave' : 'on leave') : '', ...list.map((c) => `${t5(c.start_time)}-${t5(c.end_time)} ${c.batch_name}${c.substitute_trainer && String(c.substitute_trainer) === p.id ? ' (substitute)' : ''}`)].filter(Boolean).join(' • ') || 'free');
                        return (
                          <td key={key} title={tip} onClick={() => !off && openDay(key)}
                            className={`w-7 h-7 rounded text-center font-bold ${off ? '' : 'cursor-pointer hover:ring-2 hover:ring-blue-300'} ${cls} ${key === today ? 'ring-2 ring-blue-500' : ''}`}>
                            {text}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {people.map((p) => (
              <div key={p.id} className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="text-xs font-bold text-slate-800">{p.name}: class times this month</div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {p.times.length ? p.times.map((t) => (
                    <span key={t.s} className="text-[11px] font-semibold px-2 py-0.5 rounded bg-blue-50 text-blue-800 border border-blue-100">{t.s} <span className="text-blue-400">× {t.n}</span></span>
                  )) : <span className="text-[11px] text-emerald-700 font-semibold">No classes this month: free for a new batch</span>}
                </div>
                {p.times.length > 0 && <p className="mt-1.5 text-[10px] text-slate-500">Other hours of the working day (9:30–5:00) are open for a new batch.</p>}
              </div>
            ))}
          </div>
          <p className="text-[11px] text-slate-500">Trainers with the most free days are listed first. Click a day to open it in the Day view.</p>
        </>
      )}

      {mode === 'calendar' && (
        <div className="overflow-x-auto">
          <div className="grid grid-cols-7 gap-1.5 min-w-[760px]">
            {WEEKDAYS.map((w) => <div key={w} className="text-center text-[11px] font-bold text-slate-500 pb-1">{w}</div>)}
            {[...Array(lead)].map((_, i) => <div key={`b${i}`} />)}
            {days.map((d) => {
              const key = fmt(d);
              const list = filteredClasses.filter((c) => c.scheduled_date === key && c.status !== 'CANCELLED').sort((a, b) => a.start_time.localeCompare(b.start_time));
              return (
                <button key={key} onClick={() => openDay(key)} title="Open this day"
                  className={`text-left rounded-xl border p-1.5 min-h-[96px] align-top hover:border-blue-400 ${key === today ? 'border-blue-400 bg-blue-50/40' : d.getDay() === 0 ? 'bg-slate-50 border-slate-100' : 'bg-white border-slate-200'}`}>
                  <div className="flex justify-between text-[11px] font-bold text-slate-700"><span>{d.getDate()}</span>{list.length > 0 && <span className="text-[10px] text-blue-600">{list.length}</span>}</div>
                  <div className="mt-1 space-y-0.5">
                    {list.slice(0, 3).map((c) => (
                      <div key={c.id} className={`truncate text-[10px] px-1 py-0.5 rounded ${c.status === 'COMPLETED' ? 'bg-emerald-50 text-emerald-700' : 'bg-blue-50 text-blue-800'}`}>
                        {t5(c.start_time)} {(c.substitute_trainer_name || c.trainer_name || '').split(' ')[0]} • {c.batch_code || c.batch_name}
                      </div>
                    ))}
                    {list.length > 3 && <div className="text-[10px] font-semibold text-slate-500 px-1">+{list.length - 3} more</div>}
                    {holidays[key] && <div className="text-[10px] font-semibold text-violet-600 px-1 truncate">🎉 {holidays[key]}</div>}
                    {!list.length && d.getDay() === 0 && <div className="text-[10px] text-slate-300 px-1">Sunday</div>}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
