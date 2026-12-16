import React, { useState, useEffect, useMemo, useRef } from 'react';
import { ampm, clockTime } from '../utils/dates';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import {
  FileText, Send, AlertTriangle, CheckCircle2, RefreshCw, MessageSquare, Pencil, ChevronDown, ChevronLeft,
  ChevronRight, Clock, ListChecks, BookOpen, Search, Sparkles, Plus, Info, CalendarDays, Trash2, Users, UserX,
} from 'lucide-react';

// Daily work reports (owner decision, 26 Nov 2026):
// Director: all reports + missing list, reviews with a comment. Admin: same, view only.
// Everyone else: submits their own report for today (editable the same day until reviewed) and sees only their own.
// 27 Nov 2026 redesign: guided form with "Today at a glance" helpers, auto-saved draft, monthly record,
// compact history and a compact Director list with search.

const listOf = (r) => (r && r.results) || r || [];
const fmt = (d) => d.toLocaleDateString('en-CA');
const todayStr = () => fmt(new Date());
const fmtDate = (d) => new Date(`${d}T00:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
const fmtShort = (d) => new Date(`${d}T00:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
const fmtTime = (t) => clockTime(t);
const shiftDate = (d, n) => { const x = new Date(`${d}T00:00:00`); x.setDate(x.getDate() + n); return fmt(x); };

const input = 'w-full px-3 py-2.5 text-sm border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white';

// Report sections, in the order shown on the form and in the report.
const SECTIONS = [
  { key: 'completed_work', title: 'Work completed today', hint: 'One item per line. Mention task codes where you can.', placeholder: '• Finished …\n• Completed task TSK-… \n• Prepared …', rows: 5, required: true },
  { key: 'classes_conducted', title: 'Classes conducted', hint: 'Batch, topic and time of each class.', placeholder: '• 10:00-12:00  Batch A - Python basics', rows: 3, trainerOnly: true },
  { key: 'in_progress_work', title: 'In progress', hint: 'Work started but not finished, with rough progress.', placeholder: '• Course notes for module 3 (about 60%)', rows: 3 },
  { key: 'pending_work', title: 'Pending / waiting', hint: 'Not started yet, or waiting on someone.', placeholder: '• Waiting for … from …', rows: 3 },
  { key: 'blockers', title: 'Problems / help needed', hint: 'Anything stopping you. The Director sees this first.', placeholder: 'Leave empty if none', rows: 2, alert: true },
  { key: 'tomorrow_plan', title: 'Plan for tomorrow', hint: 'Your main goals for the next working day.', placeholder: '• …', rows: 3 },
];
const EMPTY = Object.fromEntries(SECTIONS.map((s) => [s.key, '']));

const statusPill = (r) => (r?.reviewed_at
  ? <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 whitespace-nowrap"><span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />Reviewed</span>
  : <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 border border-amber-200 whitespace-nowrap"><span className="w-1.5 h-1.5 rounded-full bg-amber-500" />Awaiting review</span>);

// Read-only report body (owner, 10 Dec 2026: "standard and good looking"): one row per filled section with
// an icon and the label on the left; several lines show as a bulleted list; problems in a red box.
const SECTION_LOOK = {
  completed_work: { icon: CheckCircle2, tint: 'text-emerald-600 bg-emerald-50' },
  classes_conducted: { icon: BookOpen, tint: 'text-violet-600 bg-violet-50' },
  in_progress_work: { icon: Clock, tint: 'text-blue-600 bg-blue-50' },
  pending_work: { icon: ListChecks, tint: 'text-amber-600 bg-amber-50' },
  tomorrow_plan: { icon: CalendarDays, tint: 'text-sky-600 bg-sky-50' },
  blockers: { icon: AlertTriangle, tint: 'text-rose-600 bg-rose-50' },
};
const LABELS = { completed_work: 'Work completed', classes_conducted: 'Classes taken', in_progress_work: 'In progress',
  pending_work: 'Pending / waiting', tomorrow_plan: 'Plan for tomorrow', blockers: 'Problems / help needed' };

function Lines({ text }) {
  const lines = (text || '').split('\n').map((l) => l.replace(/^\s*[•\-*]\s*/, '').trim()).filter(Boolean);
  if (lines.length <= 1) return <p className="text-sm text-slate-800 leading-relaxed">{lines[0]}</p>;
  return (
    <ul className="space-y-1">
      {lines.map((l, i) => <li key={i} className="text-sm text-slate-800 leading-relaxed flex gap-2"><span className="mt-2 w-1.5 h-1.5 rounded-full bg-slate-300 flex-shrink-0" />{l}</li>)}
    </ul>
  );
}

function ReportBody({ r }) {
  const filled = SECTIONS.filter((s) => (r[s.key] || '').trim());
  return (
    <div>
      <dl className="divide-y divide-slate-100">
        {filled.map((s) => {
          const look = SECTION_LOOK[s.key];
          const Icon = look.icon;
          return (
            <div key={s.key} className={`py-3.5 first:pt-0 last:pb-0 grid grid-cols-1 sm:grid-cols-[190px_1fr] gap-1.5 sm:gap-4 ${s.alert ? 'sm:items-start' : ''}`}>
              <dt className="flex items-center gap-2 self-start">
                <span className={`w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 ${look.tint}`}><Icon className="w-3.5 h-3.5" /></span>
                <span className={`text-xs font-semibold ${s.alert ? 'text-rose-700' : 'text-slate-600'}`}>{LABELS[s.key]}</span>
              </dt>
              <dd className={s.alert ? 'p-3 rounded-lg bg-rose-50 border border-rose-200' : 'sm:pt-1'}><Lines text={r[s.key]} /></dd>
            </div>
          );
        })}
      </dl>
      {r.reviewed_at && (
        <div className="mt-4 p-3.5 rounded-xl bg-emerald-50/70 border border-emerald-200 flex gap-3">
          <span className="w-8 h-8 rounded-full bg-emerald-600 text-white text-[11px] font-bold flex items-center justify-center flex-shrink-0">{(r.reviewed_by_name || 'R').split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase()}</span>
          <div className="min-w-0">
            <div className="text-xs font-bold text-emerald-900">{r.reviewed_by_name || 'Reviewer'} <span className="font-normal text-emerald-700">reviewed this · {new Date(r.reviewed_at).toLocaleString([], { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true })}</span></div>
            <p className="text-sm text-emerald-900 mt-0.5">{r.review_comment || 'Reviewed, no comment.'}</p>
          </div>
        </div>
      )}
    </div>
  );
}

const initials = (name) => (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');

// One row in a list of reports (a divided list inside one card); click to open the full report.
function ReportRow({ r, showEmployee, canReview, onReview, onDelete, open, onToggle }) {
  const preview = (r.completed_work || '').split('\n')[0].replace(/^[•\-*]\s*/, '');
  return (
    <div className={open ? 'bg-slate-50/60' : ''}>
      <button type="button" onClick={onToggle} className="w-full text-left px-5 py-3.5 flex items-center gap-3 hover:bg-slate-50">
        {showEmployee
          ? <span className="w-9 h-9 rounded-full bg-blue-100 text-blue-700 text-xs font-bold flex items-center justify-center flex-shrink-0">{initials(r.employee_name)}</span>
          : <span className="w-9 h-9 rounded-lg bg-slate-100 text-slate-700 flex flex-col items-center justify-center flex-shrink-0 leading-none"><span className="text-[13px] font-bold">{new Date(`${r.report_date}T00:00:00`).getDate()}</span><span className="text-[9px] uppercase text-slate-500">{new Date(`${r.report_date}T00:00:00`).toLocaleDateString([], { weekday: 'short' })}</span></span>}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm font-semibold text-slate-900">{showEmployee ? r.employee_name : fmtDate(r.report_date)}</span>
            {showEmployee && r.employee_role === 'director' && <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200">Director</span>}
            {r.blockers && <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200 inline-flex items-center gap-1"><AlertTriangle className="w-3 h-3" /> Needs help</span>}
            {r.review_comment && <span title="The reviewer left a comment" className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200 inline-flex items-center gap-1"><MessageSquare className="w-3 h-3" /> Comment</span>}
          </div>
          <div className="text-[11px] text-slate-500 truncate">
            {showEmployee ? [r.designation_title, `Sent ${fmtTime(r.submitted_at)}`].filter(Boolean).join(' • ') : `Sent ${fmtTime(r.submitted_at)}`}
            {!open && preview ? ` • ${preview}` : ''}
          </div>
        </div>
        <span className="hidden sm:inline">{statusPill(r)}</span>
        <span title={r.reviewed_at ? 'Reviewed' : 'Awaiting review'} className={`sm:hidden w-2.5 h-2.5 rounded-full flex-shrink-0 ${r.reviewed_at ? 'bg-emerald-500' : 'bg-amber-400'}`} />
        <ChevronDown className={`w-4 h-4 text-slate-400 flex-shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="px-5 pb-5 sm:pl-[68px]">
          <div className="bg-white rounded-xl border border-slate-200 p-4"><ReportBody r={r} /></div>
          {((canReview && !r.reviewed_at) || onDelete) && (
            <div className="flex justify-end gap-2 mt-3">
              {onDelete && (
                <button onClick={() => onDelete(r)} className="px-3 py-2 rounded-lg text-xs font-bold border border-slate-200 bg-white text-slate-600 hover:text-rose-700 hover:border-rose-200 hover:bg-rose-50 inline-flex items-center gap-1.5">
                  <Trash2 className="w-3.5 h-3.5" /> Delete
                </button>
              )}
              {canReview && !r.reviewed_at && (
                <button onClick={() => onReview(r)} className="px-4 py-2 rounded-lg text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Mark reviewed
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// A white card with a header row (title on the left, tools on the right).
function Card({ title, sub, tools, children }) {
  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm">
      {(title || tools) && (
        <div className="px-5 py-3.5 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            {title && <div className="text-sm font-bold text-slate-900">{title}</div>}
            {sub && <div className="text-[11px] text-slate-500">{sub}</div>}
          </div>
          {tools}
        </div>
      )}
      {children}
    </div>
  );
}

const Empty = ({ children, tone = 'text-slate-500', icon: Icon }) => (
  <div className="px-5 py-12 flex flex-col items-center text-center gap-2">
    {Icon && <span className="w-11 h-11 rounded-full bg-slate-100 text-slate-400 flex items-center justify-center"><Icon className="w-5 h-5" /></span>}
    <p className={`text-xs ${tone}`}>{children}</p>
  </div>
);

// A summary number with an icon (Team reports).
function StatTile({ icon: Icon, tint, label, value, valueCls = '', note, onClick }) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag type={onClick ? 'button' : undefined} onClick={onClick || undefined}
      className={`text-left bg-white rounded-2xl border border-slate-200 shadow-sm p-4 flex items-start gap-3 ${onClick ? 'hover:border-blue-300 hover:shadow transition' : ''}`}>
      <span className={`w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 ${tint}`}><Icon className="w-5 h-5" /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-[11px] font-semibold uppercase tracking-wide text-slate-400">{label}</span>
        <span className={`block text-2xl font-extrabold leading-tight text-slate-900 ${valueCls}`}>{value}</span>
        {note && <span className={`mt-0.5 flex text-[11px] ${onClick ? 'text-blue-600 font-semibold' : 'text-slate-500'}`}>{note}</span>}
      </span>
    </Tag>
  );
}

// Owner, 10 Dec 2026 ("team reports, my report page ui ux make standard"): one page header and one row of
// tabs for every role, no tabs inside tabs. The Director reviews staff reports and sends their own (reviewed
// by the Admin); the Admin reviews only the Director's.
export default function DailyReports() {
  const { user, isDirector, isTrainer } = useAuth();
  const isAdmin = user?.role === 'admin';
  const tabs = isAdmin
    ? [['team', 'Team reports'], ['missing', 'Missing reports']]
    : isDirector
      ? [['team', 'Team reports'], ['missing', 'Missing reports']]   // owner, 16 Dec 2026: the Director no longer sends a report
      : [['mine', "Today's report"], ['history', 'My past reports']];
  const valid = tabs.map(([id]) => id);
  const [tab, setTab] = useState(() => { const t = new URLSearchParams(window.location.search).get('tab'); return valid.includes(t) ? t : valid[0]; });
  const pick = (t) => {
    setTab(t);
    const u = new URL(window.location.href);
    if (t === valid[0]) u.searchParams.delete('tab'); else u.searchParams.set('tab', t);
    window.history.replaceState(null, '', u);
  };
  const reviewable = (r) => (isDirector
    ? !['director', 'admin'].includes(r.employee_role) && r.employee_id_code !== user?.employee_id
    : isAdmin && r.employee_role === 'director');
  const subtitle = isAdmin
    ? 'Staff send a report on working days and the Director reviews them. The Director and Admin do not send one.'
    : isDirector
      ? 'Review your team’s reports. The Director and Admin do not need to send one.'
      : 'Send a short report of your work every working day, before you finish.';

  return (
    <div className="space-y-5">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm px-5 pt-5">
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center flex-shrink-0"><FileText className="w-5 h-5" /></span>
          <div className="min-w-0">
            <h1 className="text-xl font-bold text-slate-900">Daily Work Reports</h1>
            <p className="text-xs text-slate-500 mt-0.5">{subtitle}</p>
          </div>
        </div>
        <div className="flex gap-6 mt-4 overflow-x-auto -mb-px [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          {tabs.map(([id, text]) => (
            <button key={id} onClick={() => pick(id)} className={`pb-3 text-xs sm:text-sm font-semibold border-b-2 whitespace-nowrap ${tab === id ? 'border-blue-600 text-blue-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{text}</button>
          ))}
        </div>
      </div>

      {(tab === 'team' || tab === 'missing') && <TeamView section={tab} adminMode={isAdmin} canReview={reviewable} ownCode={isDirector ? user?.employee_id : null} onShowMissing={() => pick('missing')} onShowTeam={() => pick('team')} />}
      {(tab === 'mine' || tab === 'history') && <MyView section={tab} isTrainer={isTrainer} user={user} onShowHistory={() => pick('history')} />}
    </div>
  );
}

// ---------------- Team reports (Director / Admin) ----------------
function TeamView({ section, adminMode, canReview, ownCode, onShowMissing, onShowTeam }) {
  const [day, setDay] = useState(todayStr());
  const [reports, setReports] = useState([]);
  const [missing, setMissing] = useState(null);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('all'); // all | unreviewed | help
  const [q, setQ] = useState('');
  const [openIds, setOpenIds] = useState({});
  const [mq, setMq] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const [rep, miss] = await Promise.all([
        api.getDailyReports(`?date=${day}`).catch(() => ({ results: [] })),
        api.getMissingReports(day).catch(() => null),
      ]);
      // The Director's own report lives under "My report", not in the team list.
      setReports(listOf(rep).filter((r) => !ownCode || r.employee_id_code !== ownCode));
      setMissing(miss);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); setOpenIds({}); }, [day]);

  const review = async (r) => {
    const comment = await ui.prompt({
      title: `Review ${r.employee_name}'s report`, message: fmtDate(r.report_date),
      label: 'Comment for the employee (optional)', multiline: true, placeholder: 'e.g. Good progress. Please finish the lab tomorrow.',
      confirmText: 'Mark reviewed',
    });
    if (comment === null) return;
    try {
      await api.reviewDailyReport(r.id, comment);
      ui.toast.success('Marked as reviewed.');
      load();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  // Permanent delete (owner, 9 Dec 2026): Director and Admin.
  const remove = async (r) => {
    const ok = await ui.confirm({
      title: `Delete ${r.employee_name}'s report?`,
      message: `${fmtDate(r.report_date)}. The report will be removed for good and the person will show as "missing" for that day. This cannot be undone.`,
      confirmText: 'Delete', danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteDailyReport(r.id);
      ui.toast.success('Report deleted.');
      load();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const toReview = reports.filter((r) => !r.reviewed_at && canReview(r)).length;
  const needHelp = reports.filter((r) => (r.blockers || '').trim()).length;
  const shown = reports
    .filter((r) => (filter === 'unreviewed' ? !r.reviewed_at && canReview(r) : filter === 'help' ? (r.blockers || '').trim() : true))
    .filter((r) => !q || [r.employee_name, r.employee_id_code, r.designation_title].some((v) => v && v.toLowerCase().includes(q.toLowerCase())));
  const isToday = day === todayStr();
  // Admin (owner, 10 Dec 2026: "team reports page Admin view also make standard"): the Admin reviews only the
  // Director's report, so it gets its own card on top; staff reports below are view only.
  const dirReports = reports.filter((r) => r.employee_role === 'director');
  const staffShown = shown.filter((r) => r.employee_role !== 'director');
  const staffCount = reports.length - dirReports.length;
  const dirMissing = (missing?.missing_employees || []).filter((e) => /director/i.test(e.role || ''));
  const missingList = missing?.missing_employees || [];
  const shownMissing = missingList.filter((e) => !mq || [e.full_name, e.employee_id, e.designation].some((v) => v && v.toLowerCase().includes(mq.toLowerCase())));
  const mList = adminMode ? missingList.filter((e) => !/director/i.test(e.role || '')) : missingList;
  const mShown = adminMode ? shownMissing.filter((e) => !/director/i.test(e.role || '')) : shownMissing;
  const pct = missing && missing.total_required ? Math.round((missing.submitted_count / missing.total_required) * 100) : 0;
  const chip = (id, text) => (
    <button onClick={() => setFilter(id)} className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold whitespace-nowrap ${filter === id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>{text}</button>
  );

  return (
    <div className="space-y-4">
      {/* Date navigator (owner, 10 Dec 2026: "team reports page standard and good looking") */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <div className="flex items-center bg-white border border-slate-200 rounded-xl shadow-sm min-w-0">
            <button onClick={() => setDay(shiftDate(day, -1))} className="p-2.5 text-slate-500 hover:text-slate-900 hover:bg-slate-50 rounded-l-xl" title="Previous day"><ChevronLeft className="w-4 h-4" /></button>
            <label className="relative px-3 py-2 border-x border-slate-200 flex items-center gap-2 cursor-pointer hover:bg-slate-50" title="Pick a date">
              <CalendarDays className="w-4 h-4 text-blue-600" />
              <span className="text-sm font-semibold text-slate-900 whitespace-nowrap">{fmtDate(day)}</span>
              {isToday && <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-50 text-blue-700">Today</span>}
              <input type="date" value={day} max={todayStr()} onChange={(e) => setDay(e.target.value || todayStr())}
                onClick={(e) => e.currentTarget.showPicker?.()} className="absolute inset-0 opacity-0 cursor-pointer" />
            </label>
            <button onClick={() => setDay(shiftDate(day, 1))} disabled={isToday} className="p-2.5 text-slate-500 hover:text-slate-900 hover:bg-slate-50 rounded-r-xl disabled:opacity-30 disabled:hover:bg-transparent" title="Next day"><ChevronRight className="w-4 h-4" /></button>
          </div>
          {!isToday && <button onClick={() => setDay(todayStr())} className="hidden sm:block px-3 py-2 rounded-xl text-xs font-semibold bg-white border border-slate-200 shadow-sm hover:bg-slate-50">Go to today</button>}
        </div>
        <button onClick={load} title="Refresh" className="flex-shrink-0 p-2.5 sm:px-3 sm:py-2 rounded-xl text-xs font-semibold text-slate-600 bg-white border border-slate-200 shadow-sm hover:bg-slate-50 inline-flex items-center gap-1.5">
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>

      {missing && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <StatTile icon={Users} tint="bg-slate-100 text-slate-600" label="Must send" value={missing.total_required} note={missing.is_sunday ? 'Weekly off' : isToday ? 'people today' : 'people that day'} />
          <StatTile icon={CheckCircle2} tint="bg-emerald-50 text-emerald-600" label="Sent" value={missing.submitted_count} valueCls="text-emerald-600"
            note={missing.total_required ? (
              <span className="flex items-center gap-2 w-full"><span className="flex-1 h-1.5 rounded-full bg-slate-100 overflow-hidden"><span className="block h-full bg-emerald-500 rounded-full" style={{ width: `${pct}%` }} /></span>{pct}%</span>
            ) : '—'} />
          <StatTile icon={UserX} tint="bg-rose-50 text-rose-600" label="Missing" value={missing.missing_count} valueCls={missing.missing_count ? 'text-rose-600' : ''}
            note={missing.missing_count ? 'View who →' : 'Nobody missing'} onClick={missing.missing_count ? onShowMissing : null} />
          <StatTile icon={Clock} tint="bg-amber-50 text-amber-600" label={adminMode ? 'For you to review' : 'To review'} value={toReview} valueCls={toReview ? 'text-amber-600' : ''}
            note={adminMode ? (toReview ? "Director's report" : 'Nothing waiting') : toReview ? 'Show them →' : 'All reviewed'} onClick={!adminMode && toReview ? () => { setFilter('unreviewed'); onShowTeam?.(); } : null} />
        </div>
      )}

      {section === 'team' && adminMode && (
        <>
          {dirReports.length > 0 && <Card title="Director's report" sub={dirReports.length ? (dirReports.some((r) => !r.reviewed_at) ? 'Waiting for your review' : 'Reviewed') : dirMissing.length ? 'Not sent yet' : 'No report needed'}>
            {dirReports.length ? (
              <div className="divide-y divide-slate-100">
                {dirReports.map((r) => (
                  <ReportRow key={r.id} r={r} showEmployee canReview={canReview(r)} onReview={review} onDelete={remove}
                    open={openIds[r.id] ?? true} onToggle={() => setOpenIds({ ...openIds, [r.id]: !(openIds[r.id] ?? true) })} />
                ))}
              </div>
            ) : dirMissing.length ? (
              <Empty icon={UserX} tone="text-amber-700">{dirMissing.map((e) => e.full_name).join(', ')} {isToday ? "hasn't sent today's report yet. You'll get an alert when it comes in." : "didn't send a report that day."}</Empty>
            ) : (
              <Empty icon={Info}>{loading ? 'Loading…' : 'No report was needed from the Director that day (weekly off, holiday or leave).'}</Empty>
            )}
          </Card>}

          <Card title={<span className="flex items-center gap-2">Staff reports <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-100 text-slate-500">View only</span></span>}
            sub={`${staffCount} sent · the Director reviews these`}
            tools={staffCount > 0 && (
              <div className="flex flex-col sm:flex-row sm:items-center gap-2">
                <div className="flex bg-slate-100 p-1 rounded-xl overflow-x-auto">
                  {chip('all', `All (${staffCount})`)}
                  {chip('help', `Needs help (${reports.filter((r) => r.employee_role !== 'director' && (r.blockers || '').trim()).length})`)}
                </div>
                <div className="relative sm:w-52">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or ID" className="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg" />
                </div>
              </div>
            )}>
            {staffShown.length === 0 ? (
              <Empty icon={FileText}>{loading ? 'Loading…' : staffCount ? 'No reports match this filter.' : 'No staff reports sent for this day yet.'}</Empty>
            ) : (
              <div className="divide-y divide-slate-100">
                {staffShown.map((r) => (
                  <ReportRow key={r.id} r={r} showEmployee canReview={false} onReview={review} onDelete={remove}
                    open={!!openIds[r.id]} onToggle={() => setOpenIds({ ...openIds, [r.id]: !openIds[r.id] })} />
                ))}
              </div>
            )}
          </Card>
        </>
      )}

      {section === 'team' && !adminMode && (
        <Card title={`Reports for ${fmtDate(day)}`} sub={`${reports.length} sent`}
          tools={(
            <div className="flex flex-col sm:flex-row sm:items-center gap-2">
              <div className="flex bg-slate-100 p-1 rounded-xl overflow-x-auto">
                {chip('all', `All (${reports.length})`)}
                {chip('unreviewed', `To review (${toReview})`)}
                {chip('help', `Needs help (${needHelp})`)}
              </div>
              <div className="relative sm:w-52">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or ID" className="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg" />
              </div>
            </div>
          )}>
          {shown.length === 0 ? (
            <Empty icon={FileText}>{loading ? 'Loading…' : reports.length ? 'No reports match this filter.' : 'No reports sent for this day yet.'}</Empty>
          ) : (
            <div className="divide-y divide-slate-100">
              {shown.map((r) => (
                <ReportRow key={r.id} r={r} showEmployee canReview={canReview(r)} onReview={review} onDelete={remove}
                  open={!!openIds[r.id]} onToggle={() => setOpenIds({ ...openIds, [r.id]: !openIds[r.id] })} />
              ))}
            </div>
          )}
        </Card>
      )}

      {section === 'missing' && adminMode && (dirMissing.length > 0 || dirReports.length > 0) && (
        // Owner, 10 Dec 2026: "missing reports page Admin view also make standard". The Admin follows up only
        // the Director; staff are followed up by the Director (shown below, view only).
        <Card title="Director" sub={`Report for ${fmtDate(day)}`}>
          {loading && !missing ? <Empty>Loading…</Empty> : dirMissing.length ? (
            dirMissing.map((e) => (
              <div key={e.id} className="px-5 py-4 flex items-center gap-3">
                <span className="w-10 h-10 rounded-full bg-rose-50 text-rose-700 text-xs font-bold flex items-center justify-center flex-shrink-0">{initials(e.full_name)}</span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold text-slate-900 truncate">{e.full_name}</div>
                  <div className="text-[11px] text-slate-500">{isToday ? "Hasn't sent today's report yet. You'll get an alert when it comes in." : "Didn't send a report that day."}</div>
                </div>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-full bg-rose-50 text-rose-700 border border-rose-200 whitespace-nowrap"><span className="w-1.5 h-1.5 rounded-full bg-rose-500" />Not sent</span>
              </div>
            ))
          ) : dirReports.length ? (
            dirReports.map((r) => (
              <div key={r.id} className="px-5 py-4 flex items-center gap-3">
                <span className="w-10 h-10 rounded-full bg-emerald-50 text-emerald-700 flex items-center justify-center flex-shrink-0"><CheckCircle2 className="w-5 h-5" /></span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold text-slate-900 truncate">{r.employee_name}</div>
                  <div className="text-[11px] text-slate-500">Sent at {fmtTime(r.submitted_at)}{r.reviewed_at ? ' · reviewed' : ' · waiting for your review'}</div>
                </div>
                <button type="button" onClick={onShowTeam} className="text-[11px] font-semibold text-blue-600 hover:underline whitespace-nowrap">Open report →</button>
              </div>
            ))
          ) : (
            <Empty icon={Info}>No report was needed from the Director that day (weekly off, holiday or leave).</Empty>
          )}
        </Card>
      )}

      {section === 'missing' && (
        // Owner, 10 Dec 2026: "missing reports page also make standard and good looking".
        <Card title={adminMode ? <span className="flex items-center gap-2">Staff not sent <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-100 text-slate-500">View only</span></span> : `Not sent for ${fmtDate(day)}`}
          sub={missing ? (missing.total_required ? (adminMode ? `${mList.length} staff haven't sent their report · the Director follows these up` : `${missing.missing_count} of ${missing.total_required} people haven't sent their report`) : 'No reports were needed') : ''}
          tools={mList.length > 5 && (
            <div className="relative sm:w-52">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input value={mq} onChange={(e) => setMq(e.target.value)} placeholder="Search name or ID" className="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg" />
            </div>
          )}>
          {loading && !missing ? (
            <Empty>Loading…</Empty>
          ) : !missing?.total_required ? (
            <Empty icon={CalendarDays}>{missing?.is_sunday ? 'Sunday is the weekly off, so no reports were needed.' : 'No reports were needed on this day (holiday, or nobody was due).'}</Empty>
          ) : mList.length === 0 ? (
            <div className="px-5 py-12 flex flex-col items-center text-center gap-2">
              <span className="w-12 h-12 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center"><CheckCircle2 className="w-6 h-6" /></span>
              <p className="text-sm font-semibold text-emerald-700">{adminMode ? 'All staff have sent their report' : 'Everyone has sent their report'}</p>
              {!adminMode && <p className="text-xs text-slate-500">{missing.submitted_count} of {missing.total_required} reports sent for {fmtDate(day)}.</p>}
            </div>
          ) : (
            <>
              <div className="hidden md:grid grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1.2fr)_110px] gap-4 px-5 py-2.5 bg-slate-50/80 border-b border-slate-100 text-[10px] font-bold uppercase tracking-wide text-slate-400">
                <span>Person</span><span>Job title</span><span>Department</span><span className="text-right">Status</span>
              </div>
              <div className="divide-y divide-slate-100">
                {mShown.map((e) => (
                  <div key={e.id} className="px-5 py-3.5 grid grid-cols-[1fr_auto] md:grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1.2fr)_110px] gap-x-4 gap-y-1 items-center hover:bg-slate-50/60">
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="w-9 h-9 rounded-full bg-rose-50 text-rose-700 text-xs font-bold flex items-center justify-center flex-shrink-0">{initials(e.full_name)}</span>
                      <div className="min-w-0">
                        <div className="text-sm font-semibold text-slate-900 truncate">{e.full_name}</div>
                        <div className="text-[11px] text-slate-500 flex items-center gap-1.5 flex-wrap">
                          <span className="font-mono text-blue-600">{e.employee_id}</span>
                          {e.role && <span className="px-1.5 py-px rounded bg-slate-100 text-slate-600 font-semibold">{e.role}</span>}
                          <span className="md:hidden truncate">{[e.designation, e.department].filter(Boolean).join(' • ')}</span>
                        </div>
                      </div>
                    </div>
                    <span className="hidden md:block text-xs text-slate-600 truncate">{e.designation || '—'}</span>
                    <span className="hidden md:block text-xs text-slate-600 truncate">{e.department || '—'}</span>
                    <span className="justify-self-end inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-1 rounded-full bg-rose-50 text-rose-700 border border-rose-200 whitespace-nowrap"><span className="w-1.5 h-1.5 rounded-full bg-rose-500" />Not sent</span>
                  </div>
                ))}
                {mShown.length === 0 && <Empty icon={Search}>Nobody matches “{mq}”.</Empty>}
              </div>
              <div className="px-5 py-3 border-t border-slate-100 bg-slate-50/60 rounded-b-2xl text-[11px] text-slate-500 flex items-center gap-1.5">
                <Info className="w-3.5 h-3.5 flex-shrink-0" /> {isToday ? 'They can still send today’s report until the end of the day. A reminder appears in their bell.' : 'Reports can only be sent on the same day, so these stay missing.'}
              </div>
            </>
          )}
        </Card>
      )}
    </div>
  );
}

// ---------------- Everyone else: own report ----------------
function MyView({ section, isTrainer, user, onShowHistory }) {
  const tab = section === 'history' ? 'history' : 'today';
  const [todayInfo, setTodayInfo] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState([]);
  const [saving, setSaving] = useState(false);
  const [draftSavedAt, setDraftSavedAt] = useState(null);
  const [month, setMonth] = useState('');
  const [hFilter, setHFilter] = useState('all');
  const [openIds, setOpenIds] = useState({});
  const loaded = useRef(false);

  const today = todayInfo?.date || todayStr();
  const draftKey = `agenticx_report_draft_${user?.employee_id || user?.email || 'me'}_${today}`;
  const sections = SECTIONS.filter((s) => !s.trainerOnly || isTrainer);
  const ctx = todayInfo?.context;

  const readDraft = (key) => { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch { return null; } };
  const clearDraft = () => { try { localStorage.removeItem(draftKey); } catch { /* storage blocked */ } };

  const load = async () => {
    try {
      const [t, h] = await Promise.all([api.getMyTodayReport(), api.getDailyReports('?mine=1').catch(() => ({ results: [] }))]);
      setTodayInfo(t);
      setHistory(listOf(h));
      const key = `agenticx_report_draft_${user?.employee_id || user?.email || 'me'}_${t.date}`;
      if (t.report) {
        setForm({ ...EMPTY, ...Object.fromEntries(Object.keys(EMPTY).map((k) => [k, t.report[k] || ''])) });
        setEditing(false);
      } else {
        const draft = readDraft(key);
        setForm(draft ? { ...EMPTY, ...draft } : EMPTY);
        setEditing(true);
      }
      loaded.current = true;
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  useEffect(() => { load(); }, []);

  // Auto-save the unsent report in this browser, so a refresh or closed tab doesn't lose it.
  useEffect(() => {
    if (!loaded.current || !editing || todayInfo?.report) return undefined;
    const id = setTimeout(() => {
      try {
        if (Object.values(form).some((v) => v.trim())) { localStorage.setItem(draftKey, JSON.stringify(form)); setDraftSavedAt(new Date()); }
      } catch { /* storage blocked: the form still works */ }
    }, 800);
    return () => clearTimeout(id);
  }, [form]);

  const save = async (e) => {
    e.preventDefault();
    if (!form.completed_work.trim() && !form.classes_conducted.trim()) { ui.toast.error('Please write the work you completed today.'); return; }
    if (!form.completed_work.trim()) form.completed_work = 'Classes taken (see below).';
    setSaving(true);
    try {
      if (todayInfo?.report) {
        await api.updateDailyReport(todayInfo.report.id, form);
        ui.toast.success("Today's report updated.");
      } else {
        await api.submitDailyReport(form);
        ui.toast.success("Today's report submitted.");
      }
      clearDraft();
      setDraftSavedAt(null);
      load();
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const addLine = (key, line) => {
    setEditing(true);
    setForm((f) => {
      if ((f[key] || '').includes(line)) return f;
      return { ...f, [key]: f[key].trim() ? `${f[key].trimEnd()}\n${line}` : line };
    });
  };

  const taskLine = (t) => `• ${t.code} ${t.title}`;
  const classLine = (c) => `• ${c.time}  ${c.batch} (${c.course}) - ${c.topic}${c.substitute ? ' [substitute]' : ''}`;

  // Fills the form from today's tasks and classes, without overwriting anything already typed.
  const fillFromToday = () => {
    if (!ctx) return;
    const done = ctx.tasks_completed_today.map(taskLine);
    const inProg = ctx.tasks_open.filter((t) => t.status === 'In Progress').map((t) => `${taskLine(t)} (due ${t.due_date})`);
    const classes = ctx.classes_today.map(classLine);
    let added = 0;
    const merge = (cur, lines) => {
      const fresh = lines.filter((l) => !cur.includes(l));
      added += fresh.length;
      return fresh.length ? (cur.trim() ? `${cur.trimEnd()}\n${fresh.join('\n')}` : fresh.join('\n')) : cur;
    };
    setForm({
      ...form,
      completed_work: merge(form.completed_work, done),
      in_progress_work: merge(form.in_progress_work, inProg),
      classes_conducted: isTrainer ? merge(form.classes_conducted, classes) : form.classes_conducted,
    });
    if (added) ui.toast.success('Added your tasks and classes for today. Please check and complete the report.');
    else ui.toast.info('Nothing new to add from today.');
  };

  const report = todayInfo?.report;
  const isSunday = new Date(`${today}T00:00:00`).getDay() === 0;
  const filledCount = sections.filter((s) => form[s.key].trim()).length;

  const months = useMemo(() => [...new Set(history.map((r) => r.report_date.slice(0, 7)))], [history]);
  const shownHistory = history
    .filter((r) => !month || r.report_date.startsWith(month))
    .filter((r) => (hFilter === 'reviewed' ? r.reviewed_at : hFilter === 'pending' ? !r.reviewed_at : true));
  const m = ctx?.month;

  const statusBox = report
    ? (report.reviewed_at
      ? { cls: 'bg-emerald-50 border-emerald-200 text-emerald-800', icon: CheckCircle2, title: 'Reviewed', text: `Sent at ${fmtTime(report.submitted_at)} and reviewed${report.reviewed_by_name ? ` by ${report.reviewed_by_name}` : ''}.` }
      : { cls: 'bg-blue-50 border-blue-200 text-blue-800', icon: CheckCircle2, title: 'Sent', text: `Sent at ${fmtTime(report.submitted_at)}. You can edit it today until it is reviewed.` })
    : todayInfo && !todayInfo.required
      ? { cls: 'bg-slate-50 border-slate-200 text-slate-700', icon: Info, title: 'Not needed today', text: isSunday ? 'Sunday is the weekly off. You can still send one.' : 'No report is needed from you today (for example, approved leave). You can still send one.' }
      : { cls: 'bg-amber-50 border-amber-200 text-amber-800', icon: AlertTriangle, title: 'Not sent yet', text: 'Please send it before you finish work today.' };

  return (
    <div className="space-y-5">
      {tab === 'today' && (
        // Owner, 10 Dec 2026: "daily report submit page ui ux correct it standard one" -> one standard form,
        // labelled sections, one Submit button (replaces the 4-step version).
        // 10 Dec 2026 ("today's report page also make standard and good looking"): form on the left,
        // a small side column with the status, today's facts and this month's record.
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_300px] gap-5 items-start">
          <div className="min-w-0">
          {report && !editing ? (
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
              <div className={`h-1 ${report.reviewed_at ? 'bg-emerald-500' : 'bg-blue-500'}`} />
              <div className="flex items-start justify-between gap-3 flex-wrap px-6 py-4 border-b border-slate-100">
                <div className="flex items-center gap-3">
                  <span className={`w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0 ${report.reviewed_at ? 'bg-emerald-50 text-emerald-600' : 'bg-blue-50 text-blue-600'}`}><CheckCircle2 className="w-5 h-5" /></span>
                  <div>
                    <div className="text-base font-bold text-slate-900">{report.report_date === todayStr() ? "Today's report" : 'Report'} sent</div>
                    <div className="text-xs text-slate-500 flex items-center gap-1.5 flex-wrap">
                      <CalendarDays className="w-3.5 h-3.5" /> {fmtDate(report.report_date)}
                      <span className="text-slate-300">•</span>
                      <Clock className="w-3.5 h-3.5" /> Sent at {fmtTime(report.submitted_at)}
                    </div>
                  </div>
                </div>
                {statusPill(report)}
              </div>
              <div className="px-6 py-5"><ReportBody r={report} /></div>
              <div className="flex items-center justify-between gap-3 flex-wrap px-6 py-3.5 border-t border-slate-100 bg-slate-50/70">
                <span className="text-[11px] text-slate-500 flex items-center gap-1.5 flex-wrap">
                  <Info className="w-3.5 h-3.5" /> {report.reviewed_at ? 'Reviewed reports can no longer be changed.' : 'You can change it today until it is reviewed.'}
                </span>
                {!report.reviewed_at && <button onClick={() => setEditing(true)} className="px-4 py-2 rounded-lg text-xs font-bold border border-slate-200 bg-white text-slate-700 hover:bg-slate-100 hover:border-slate-300 flex items-center gap-1.5 shadow-sm"><Pencil className="w-3.5 h-3.5" /> Edit report</button>}
              </div>
            </div>
          ) : (
            <form onSubmit={save} className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
              <div className={`h-1 ${report ? 'bg-blue-500' : 'bg-amber-400'}`} />
              <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between gap-3 flex-wrap">
                <div>
                  <div className="text-sm font-bold text-slate-900">{report ? 'Edit report' : 'New report'} for {fmtDate(today)}</div>
                  <div className="text-[11px] text-slate-500">Fields marked <span className="text-rose-600 font-bold">*</span> are required. Write one item per line.</div>
                </div>
                {ctx && (ctx.tasks_completed_today.length > 0 || (isTrainer && ctx.classes_today.length > 0) || ctx.tasks_open.some((t) => t.status === 'In Progress')) && (
                  <button type="button" onClick={fillFromToday} className="px-3 py-1.5 rounded-lg text-xs font-bold text-blue-700 bg-blue-50 border border-blue-200 hover:bg-blue-100 flex items-center gap-1.5"><Sparkles className="w-3.5 h-3.5" /> Fill from my tasks</button>
                )}
              </div>

              <div className="px-6 py-5 space-y-6">
                <Field label="Work completed today" required hint="What you finished or worked on today.">
                  <textarea autoFocus rows={5} className={input} placeholder={'• Finished the poster for the workshop\n• Prepared notes for module 3'}
                    value={form.completed_work} onChange={(e) => setForm({ ...form, completed_work: e.target.value })} />
                  <QuickAdd label="Add:" items={(ctx?.tasks_completed_today || []).map((t) => ({ key: t.code, text: `${t.code} ${t.title}`, line: taskLine(t), field: 'completed_work' }))}
                    have={form.completed_work} onAdd={(l, f) => addLine(f, l)} />
                </Field>

                {isTrainer && (
                  <Field label="Classes taken" hint="Batch, topic and time of each class.">
                    <textarea rows={3} className={input} placeholder="• 10:00-12:00  Batch A - Python basics"
                      value={form.classes_conducted} onChange={(e) => setForm({ ...form, classes_conducted: e.target.value })} />
                    <QuickAdd label="Add:" items={(ctx?.classes_today || []).map((c) => ({ key: `${c.time}${c.batch}`, text: `${c.time} ${c.batch}`, line: classLine(c), field: 'classes_conducted' }))}
                      have={form.classes_conducted} onAdd={(l, f) => addLine(f, l)} />
                  </Field>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <Field label="Work in progress" hint="Started but not finished.">
                    <textarea rows={3} className={input} placeholder="• Course notes (about 60%)" value={form.in_progress_work} onChange={(e) => setForm({ ...form, in_progress_work: e.target.value })} />
                    <QuickAdd items={(ctx?.tasks_open || []).filter((t) => t.status === 'In Progress').map((t) => ({ key: t.code, text: `${t.code} ${t.title}`, line: taskLine(t), field: 'in_progress_work' }))}
                      have={form.in_progress_work} onAdd={(l, f) => addLine(f, l)} />
                  </Field>
                  <Field label="Pending / waiting" hint="Not started, or waiting on someone.">
                    <textarea rows={3} className={input} placeholder="• Waiting for … from …" value={form.pending_work} onChange={(e) => setForm({ ...form, pending_work: e.target.value })} />
                    <QuickAdd items={(ctx?.tasks_open || []).filter((t) => t.status !== 'In Progress').map((t) => ({ key: t.code, text: `${t.code} ${t.title}`, line: `${taskLine(t)} - ${t.status.toLowerCase()}`, field: 'pending_work' }))}
                      have={form.pending_work} onAdd={(l, f) => addLine(f, l)} />
                  </Field>
                </div>

                <Field label="Plan for tomorrow" hint="Your main goals for the next working day.">
                  <textarea rows={3} className={input} placeholder="• Finish module 3 notes" value={form.tomorrow_plan} onChange={(e) => setForm({ ...form, tomorrow_plan: e.target.value })} />
                </Field>

                <Field label="Problems or help needed" hint="Leave empty if everything is fine. Your reviewer sees this first." alert={!!form.blockers.trim()}>
                  <textarea rows={2} className={`${input} ${form.blockers.trim() ? 'border-rose-300 bg-rose-50/40' : ''}`} placeholder="Nothing to report"
                    value={form.blockers} onChange={(e) => setForm({ ...form, blockers: e.target.value })} />
                </Field>
              </div>

              <div className="px-6 py-4 border-t border-slate-100 bg-slate-50/60 rounded-b-2xl flex items-center justify-between gap-3 flex-wrap">
                <span className="text-[11px] text-slate-400 flex items-center gap-1">
                  {!report && <><Clock className="w-3.5 h-3.5" /> {draftSavedAt ? `Draft saved at ${clockTime(draftSavedAt)}` : 'Your draft is saved as you type.'}</>}
                </span>
                <div className="flex items-center gap-2 ml-auto">
                  {report && <button type="button" onClick={() => { setEditing(false); load(); }} className="px-4 py-2.5 rounded-xl text-xs font-bold border border-slate-200 bg-white text-slate-600 hover:bg-slate-100">Cancel</button>}
                  <button type="submit" disabled={saving} className="px-6 py-2.5 rounded-xl text-sm font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-sm disabled:opacity-60 flex items-center gap-2">
                    <Send className="w-4 h-4" /> {saving ? 'Sending…' : report ? 'Save changes' : 'Submit report'}
                  </button>
                </div>
              </div>
            </form>
          )}

          </div>

          <aside className="space-y-4 lg:sticky lg:top-20">
            {/* Status */}
            <div className={`rounded-2xl border p-4 flex items-start gap-3 ${statusBox.cls}`}>
              <span className="w-10 h-10 rounded-full bg-white/80 flex items-center justify-center flex-shrink-0"><statusBox.icon className="w-5 h-5" /></span>
              <div className="min-w-0">
                <div className="text-sm font-bold">{statusBox.title}</div>
                <div className="text-[11px] mt-0.5 opacity-90 leading-relaxed">{statusBox.text}</div>
              </div>
            </div>

            {/* Today */}
            {ctx && (
              <div className="bg-white rounded-2xl border border-slate-200 shadow-sm">
                <div className="px-4 py-3 border-b border-slate-100 text-xs font-bold text-slate-900">Today, {fmtShort(today)}</div>
                <dl className="px-4 py-2 divide-y divide-slate-100 text-xs">
                  {[
                    [Clock, 'Checked in', ctx.attendance.check_in ? `${ampm(ctx.attendance.check_in)}${ctx.attendance.check_out ? ` – ${ampm(ctx.attendance.check_out)}` : ''}` : 'Not yet', !ctx.attendance.check_in],
                    [CheckCircle2, 'Tasks finished today', ctx.tasks_completed_today.length],
                    [ListChecks, 'Open tasks', ctx.tasks_open.length],
                    ...(isTrainer ? [[BookOpen, 'Classes today', ctx.classes_today.length]] : []),
                  ].map(([Icon, label, value, warn]) => (
                    <div key={label} className="py-2.5 flex items-center justify-between gap-3">
                      <dt className="flex items-center gap-2 text-slate-500"><Icon className="w-3.5 h-3.5 text-slate-400" /> {label}</dt>
                      <dd className={`font-semibold ${warn ? 'text-amber-600' : 'text-slate-900'}`}>{value}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            )}

            {/* This month */}
            {m && (
              <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4">
                <div className="flex items-baseline justify-between">
                  <span className="text-xs font-bold text-slate-900">This month</span>
                  <span className="text-xs text-slate-500"><span className="text-base font-extrabold text-slate-900">{m.submitted_days}</span> / {m.required_days} sent</span>
                </div>
                <div className="mt-2 h-2 rounded-full bg-slate-100 overflow-hidden">
                  <div className="h-full bg-emerald-500 rounded-full" style={{ width: `${m.required_days ? Math.round((m.submitted_days / m.required_days) * 100) : 0}%` }} />
                </div>
                {m.missed_dates.length > 0 ? (
                  <div className="mt-3">
                    <div className="text-[11px] font-semibold text-rose-700">{m.missed_dates.length} missed</div>
                    <div className="mt-1 flex flex-wrap gap-1">{m.missed_dates.map((d) => <span key={d} className="text-[10px] px-1.5 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-700">{fmtShort(d)}</span>)}</div>
                  </div>
                ) : <div className="mt-2 text-[11px] text-emerald-700">No reports missed. Well done.</div>}
                <button type="button" onClick={onShowHistory} className="mt-3 text-[11px] font-semibold text-blue-600 hover:underline">See my past reports →</button>
              </div>
            )}
          </aside>
        </div>
      )}

      {tab === 'history' && (
        // Owner, 10 Dec 2026: "my past reports page also make standard and good looking".
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <StatTile icon={CheckCircle2} tint="bg-emerald-50 text-emerald-600" label="Sent this month"
              value={m ? <>{m.submitted_days}<span className="text-sm font-semibold text-slate-400"> / {m.required_days}</span></> : '—'}
              note={m && m.required_days ? (
                <span className="flex items-center gap-2 w-full"><span className="flex-1 h-1.5 rounded-full bg-slate-100 overflow-hidden"><span className="block h-full bg-emerald-500 rounded-full" style={{ width: `${Math.round((m.submitted_days / m.required_days) * 100)}%` }} /></span>{Math.round((m.submitted_days / m.required_days) * 100)}%</span>
              ) : 'working days so far'} />
            <StatTile icon={UserX} tint="bg-rose-50 text-rose-600" label="Missed this month" value={m ? m.missed_dates.length : '—'}
              valueCls={m && m.missed_dates.length ? 'text-rose-600' : ''} note={m && m.missed_dates.length ? 'See the dates below' : 'None missed'} />
            <StatTile icon={MessageSquare} tint="bg-blue-50 text-blue-600" label="Reviewed" value={history.filter((r) => r.reviewed_at).length}
              note={`${history.filter((r) => r.review_comment).length} with a comment`} />
            <StatTile icon={Clock} tint="bg-amber-50 text-amber-600" label="Awaiting review" value={history.filter((r) => !r.reviewed_at).length}
              valueCls={history.some((r) => !r.reviewed_at) ? 'text-amber-600' : ''} note={`of ${history.length} sent in all`} />
          </div>

          <Card title="My past reports" sub={`${shownHistory.length} of ${history.length} report${history.length === 1 ? '' : 's'}`}
            tools={(
              <div className="flex flex-col sm:flex-row sm:items-center gap-2">
                <div className="flex bg-slate-100 p-1 rounded-xl overflow-x-auto">
                  {[['all', 'All'], ['pending', 'Awaiting review'], ['reviewed', 'Reviewed']].map(([id, text]) => (
                    <button key={id} onClick={() => setHFilter(id)} className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold whitespace-nowrap ${hFilter === id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>{text}</button>
                  ))}
                </div>
                <select value={month} onChange={(e) => setMonth(e.target.value)} className="px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white sm:w-44">
                  <option value="">All months</option>
                  {months.map((mo) => <option key={mo} value={mo}>{new Date(`${mo}-01T00:00:00`).toLocaleDateString([], { month: 'long', year: 'numeric' })}</option>)}
                </select>
              </div>
            )}>
            {m && m.missed_dates.length > 0 && (
              <div className="px-5 py-3 border-b border-slate-100 bg-rose-50/50 flex items-start gap-2.5">
                <span className="w-7 h-7 rounded-lg bg-white border border-rose-200 text-rose-600 flex items-center justify-center flex-shrink-0"><CalendarDays className="w-3.5 h-3.5" /></span>
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-rose-800">Missed this month</div>
                  <div className="mt-1 flex flex-wrap gap-1.5">{m.missed_dates.map((d) => <span key={d} className="text-[11px] px-2 py-0.5 rounded-full bg-white border border-rose-200 text-rose-700">{fmtShort(d)}</span>)}</div>
                  <div className="mt-1 text-[11px] text-slate-500">A report can only be sent on the same day.</div>
                </div>
              </div>
            )}
            {shownHistory.length === 0 ? (
              <Empty icon={FileText}>{history.length ? 'No reports match this filter.' : 'No reports yet. Your sent reports will appear here.'}</Empty>
            ) : (
              <div>
                {[...new Set(shownHistory.map((r) => r.report_date.slice(0, 7)))].map((mo) => {
                  const rows = shownHistory.filter((r) => r.report_date.startsWith(mo));
                  return (
                    <div key={mo}>
                      <div className="px-5 py-2 bg-slate-50/80 border-y border-slate-100 first:border-t-0 flex items-center justify-between text-[11px]">
                        <span className="font-bold uppercase tracking-wide text-slate-500">{new Date(`${mo}-01T00:00:00`).toLocaleDateString([], { month: 'long', year: 'numeric' })}</span>
                        <span className="text-slate-400">{rows.length} report{rows.length === 1 ? '' : 's'}</span>
                      </div>
                      <div className="divide-y divide-slate-100">
                        {rows.map((r) => (
                          <ReportRow key={r.id} r={r} open={!!openIds[r.id]} onToggle={() => setOpenIds({ ...openIds, [r.id]: !openIds[r.id] })} />
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

// A short list in the "Today at a glance" panel; each item can be added to the report with one click.
function GlanceList({ icon: Icon, title, items, empty, onAdd }) {
  return (
    <div>
      <div className="text-xs font-bold text-slate-800 flex items-center gap-1.5 mb-1.5"><Icon className="w-4 h-4 text-blue-600" /> {title} <span className="text-slate-400 font-normal">({items.length})</span></div>
      {items.length === 0 ? <p className="text-[11px] text-slate-400 ml-5">{empty}</p> : (
        <ul className="space-y-1">
          {items.slice(0, 8).map((it) => (
            <li key={it.key} className="flex items-start justify-between gap-2 p-2 rounded-lg bg-slate-50 border border-slate-100">
              <div className="min-w-0 text-[11px]">
                <div className="font-semibold text-slate-800 truncate">{it.main}</div>
                {it.sub && <div className="text-slate-500 truncate">{it.sub}</div>}
              </div>
              {onAdd && (
                <button type="button" onClick={() => onAdd(it.field, it.line)} title="Add to report" className="p-1 rounded-md text-blue-600 hover:bg-blue-100 flex-shrink-0"><Plus className="w-3.5 h-3.5" /></button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}


// One labelled section of the report form.
function Field({ label, required, hint, alert, children }) {
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 mb-1.5">
        <label className={`text-sm font-semibold ${alert ? 'text-rose-700' : 'text-slate-800'}`}>{label}{required && <span className="text-rose-600"> *</span>}</label>
        {!required && <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Optional</span>}
      </div>
      {hint && <p className="text-[11px] text-slate-500 -mt-1 mb-1.5">{hint}</p>}
      {children}
    </div>
  );
}

// One-click chips under a field: today's tasks / classes that are not in the text yet.
function QuickAdd({ label, items, have, onAdd }) {
  const left = (items || []).filter((it) => !(have || '').includes(it.line));
  if (!left.length) return null;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
      {label && <span className="text-[11px] text-slate-400">{label}</span>}
      {left.slice(0, 6).map((it) => (
        <button key={it.key} type="button" onClick={() => onAdd(it.line, it.field)} title="Add to the report"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-50 text-blue-700 border border-blue-200 hover:bg-blue-100 max-w-[220px]">
          <Plus className="w-3 h-3 shrink-0" /><span className="truncate">{it.text}</span>
        </button>
      ))}
    </div>
  );
}
