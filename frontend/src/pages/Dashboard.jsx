import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { niceDate, niceRange, niceDays, ampm } from '../utils/dates';
import { api } from '../services/api';
import StatCard from '../components/StatCard';
import Badge from '../components/Badge';
import {
  Users, CheckSquare, GraduationCap, Clock, AlertTriangle, FileText, Calendar,
  CheckCircle2, ArrowRight, BookOpen, Send, ClipboardCheck,
} from 'lucide-react';

// Every number on this page comes from live data. Nothing is shown as a made-up example.
const listOf = (r) => (r && r.results) || r || [];
const todayStr = () => new Date().toLocaleDateString('en-CA');
const OPEN_TASK = (t) => !['COMPLETED', 'CANCELLED'].includes(t.status);
const ROLE_LABEL = {
  director: 'Director', admin: 'Admin', manager: 'Manager / Team Lead',
  trainer: 'Trainer', receptionist: 'Receptionist', intern: 'Intern',
};

export default function Dashboard() {
  const { user } = useAuth();
  const role = user?.role || 'intern';
  const isLead = role === 'director' || role === 'admin';
  const isTrainerRole = role === 'trainer';
  const seesClasses = isLead || isTrainerRole;

  const [overview, setOverview] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [classesToday, setClassesToday] = useState([]);
  const [myBatches, setMyBatches] = useState([]);
  const [myAttendance, setMyAttendance] = useState(null);
  const [myReport, setMyReport] = useState(null);
  const [myLeave, setMyLeave] = useState(null);
  const [loading, setLoading] = useState(true);
  const [classProblems, setClassProblems] = useState([]);

  useEffect(() => {
    load();
    // Refresh "My Day" right after punching in/out from the top bar.
    window.addEventListener('attendance-changed', load);
    return () => window.removeEventListener('attendance-changed', load);
  }, []);

  const load = async () => {
    setLoading(true);
    const t = todayStr();
    const safe = (p, fallback) => p.catch(() => fallback);
    try {
      const [ov, tk, cls, bat, att, rep, lv] = await Promise.all([
        isLead ? safe(api.getDashboardOverview(), null) : Promise.resolve(null),
        safe(api.getTasks(), { results: [] }),
        seesClasses ? safe(api.getClasses(`?date=${t}`), { results: [] }) : Promise.resolve({ results: [] }),
        isTrainerRole ? safe(api.getBatches(), { results: [] }) : Promise.resolve({ results: [] }),
        !isLead ? safe(api.getAttendance(`?date=${t}`), { results: [] }) : Promise.resolve({ results: [] }),
        !isLead ? safe(api.getMyTodayReport(), null) : Promise.resolve(null),
        !isLead ? safe(api.getLeaveSummary(), null) : Promise.resolve(null),
      ]);
      setOverview(ov);
      setTasks(listOf(tk));
      setClassesToday(listOf(cls).sort((a, b) => (a.start_time || '').localeCompare(b.start_time || '')));
      setMyBatches(listOf(bat));
      setMyAttendance(listOf(att)[0] || null);
      setMyReport(rep);
      setMyLeave(lv);
      if (isLead) api.getClassProblems().then((r) => setClassProblems(Array.isArray(r) ? r : [])).catch(() => setClassProblems([]));
    } finally {
      setLoading(false);
    }
  };

  // ---------- derived numbers ----------
  const openTasks = tasks.filter(OPEN_TASK);
  const myOpenTasks = openTasks.filter((tk) => tk.my_permissions?.is_assignee);
  const myDoneTasks = tasks.filter((tk) => tk.status === 'COMPLETED' && tk.my_permissions?.is_assignee);
  const awaitingMyReview = tasks.filter((tk) => tk.status === 'SUBMITTED_FOR_REVIEW' && tk.my_permissions?.can_approve);
  const nextDue = [...myOpenTasks].sort((a, b) => (a.due_date || '').localeCompare(b.due_date || ''))[0];
  const overdueMine = myOpenTasks.filter((tk) => tk.due_date && tk.due_date < todayStr()).length;
  const classesDone = classesToday.filter((c) => c.status === 'COMPLETED').length;
  const classesOpen = classesToday.filter((c) => !['COMPLETED', 'CANCELLED'].includes(c.status));
  const nextClass = classesOpen.find((c) => (c.start_time || '') >= new Date().toTimeString().slice(0, 5)) || classesOpen[0];
  const runningBatches = myBatches.filter((b) => b.status === 'ONGOING');
  const myStudents = runningBatches.reduce((sum, b) => sum + (b.student_count || 0), 0);
  const cl = myLeave?.cl || null; // monthly Casual Leave (owner rules, 1 Dec 2026)
  const attText = !myAttendance ? 'Not checked in'
    : myAttendance.status === 'LEAVE' ? 'On leave'
      : myAttendance.check_in_time ? `In at ${ampm(myAttendance.check_in_time)}` : 'Not checked in';
  const reportText = myReport?.report ? 'Submitted' : myReport?.required ? 'Not submitted' : 'Not needed today';

  // ---------- header ----------
  const header = isLead
    ? {
      badge: role === 'director' ? 'Director' : 'Admin',
      title: `Welcome, ${user?.name || ''}`,
      subtitle: 'Today at AgenticX: people, work, training and attendance at a glance.',
      actions: [
        { to: '/tasks', label: 'Tasks', icon: CheckSquare, primary: true },
        { to: '/training?view=courses&tab=classes', label: 'Class Schedule', icon: GraduationCap },
        { to: '/daily-reports', label: 'Daily Reports', icon: FileText },
      ],
    }
    : {
      badge: user?.role_label || ROLE_LABEL[role] || 'Staff',
      title: `Welcome, ${user?.name || ''}`,
      subtitle: isTrainerRole
        ? 'Your classes, batches, tasks and daily report for today.'
        : 'Your tasks, attendance, leave and daily report for today.',
      actions: [
        ...(isTrainerRole ? [{ to: '/training?view=courses&tab=classes', label: 'My Classes', icon: GraduationCap, primary: true }] : []),
        { to: '/tasks', label: 'My Tasks', icon: CheckSquare, primary: !isTrainerRole },
        { to: '/daily-reports', label: 'Daily Report', icon: Send },
      ],
    };

  // ---------- stat cards ----------
  const renderStats = () => {
    if (isLead) {
      const ov = overview || {};
      return (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard title="Active Employees" icon={Users} color="blue"
            value={ov.employees ? `${ov.employees.active} / ${ov.employees.total}` : '—'}
            subtitle="Active / total staff" />
          <StatCard title="Tasks In Progress" icon={CheckSquare} color="indigo"
            value={ov.tasks?.in_progress ?? '—'}
            subtitle={`${ov.tasks?.review_queue ?? 0} waiting for review`}
            badge={ov.tasks?.overdue ? <span className="text-rose-600 font-semibold">{ov.tasks.overdue} overdue</span> : null} />
          <StatCard title="Training" icon={GraduationCap} color="cyan"
            value={ov.training ? `${ov.training.active_batches} batches` : '—'}
            subtitle={`${ov.training?.total_students_enrolled ?? 0} students • ${classesToday.length} classes today`}
            badge={classesToday.length ? <span className="text-emerald-600 font-medium">{classesDone} of {classesToday.length} completed</span> : null} />
          <StatCard title="Attendance Today" icon={Clock} color="emerald"
            value={ov.attendance ? `${ov.attendance.present} present` : '—'}
            subtitle={`${ov.attendance?.late ?? 0} late • ${ov.attendance?.leave ?? 0} on leave`}
            badge={ov.operations?.pending_leave_approvals ? <span className="text-amber-700 font-semibold">{ov.operations.pending_leave_approvals} leave request(s) to approve</span> : null} />
        </div>
      );
    }

    const cards = [];
    if (isTrainerRole) {
      cards.push(
        <StatCard key="cls" title="My Classes Today" icon={GraduationCap} color="cyan"
          value={classesToday.length}
          subtitle={`${classesDone} completed`}
          badge={nextClass ? <span className="text-blue-600 font-medium">Next: {ampm(nextClass.start_time)} • {nextClass.batch_name}</span> : null} />,
        <StatCard key="bat" title="My Batches" icon={BookOpen} color="blue"
          value={runningBatches.length}
          subtitle={`${myStudents} students in ongoing batches`} />,
      );
    }
    cards.push(
      <StatCard key="tasks" title="My Open Tasks" icon={CheckSquare} color="indigo"
        value={myOpenTasks.length}
        subtitle={nextDue ? `Next due ${niceDate(nextDue.due_date)}` : 'Nothing due'}
        badge={overdueMine ? <span className="text-rose-600 font-semibold">{overdueMine} overdue</span> : null} />,
    );
    if (role === 'manager') {
      cards.push(
        <StatCard key="rev" title="Waiting For My Review" icon={ClipboardCheck} color="rose"
          value={awaitingMyReview.length} subtitle="Tasks you created, submitted for review" />,
      );
    } else if (!isTrainerRole) {
      cards.push(
        <StatCard key="done" title="Tasks Completed" icon={CheckCircle2} color="emerald"
          value={myDoneTasks.length} subtitle="Approved tasks assigned to you" />,
      );
    }
    cards.push(
      <StatCard key="today" title="My Day" icon={Clock} color="emerald"
        value={attText}
        subtitle={`Daily report: ${reportText}`} />,
    );
    if (!isTrainerRole) {
      cards.push(
        <StatCard key="leave" title="Casual Leave" icon={Calendar} color="amber"
          value={cl ? `${cl.this_month.remaining} available` : '—'}
          subtitle={cl ? `${cl.this_month.name}${myLeave?.comp?.this_month?.remaining ? ` • ${myLeave.comp.this_month.remaining} comp-off` : ''} • ${cl.year_used} used this year` : 'Open the Leave page'} />,
      );
    }
    return <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">{cards.slice(0, 4)}</div>;
  };

  const shownTasks = (isLead ? openTasks : myOpenTasks).slice()
    .sort((a, b) => (a.due_date || '').localeCompare(b.due_date || '')).slice(0, 5);

  if (isLead) {
    return <LeadDashboard user={user} role={role} ov={overview || {}} tasks={openTasks} classes={classesToday}
      classProblems={classProblems} loading={loading} />;
  }

  return (
    <div className="space-y-6">
      {/* Welcome */}
      <div className="rounded-2xl bg-gradient-to-r from-[#0B132B] via-[#0F172A] to-[#1E3A8A] text-white p-6 shadow-lg border border-blue-900/50">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1.5">
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 uppercase tracking-wider">{header.badge}</span>
              {user?.employee_id && <span className="text-xs text-slate-300">• {user.employee_id}</span>}
            </div>
            <h1 className="text-2xl font-black tracking-tight">{header.title}</h1>
            <p className="mt-1 text-xs text-slate-300">{header.subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {header.actions.map((act) => {
              const Icon = act.icon;
              return (
                <Link key={act.label} to={act.to}
                  className={`px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-2 shadow-sm ${act.primary ? 'bg-blue-600 hover:bg-blue-500 text-white' : 'bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700'}`}>
                  <Icon className="w-4 h-4 text-cyan-400" /><span>{act.label}</span>
                </Link>
              );
            })}
          </div>
        </div>
      </div>

      {/* Alerts */}
      {isLead && overview?.operations?.missing_daily_reports_today > 0 && (
        <div className="bg-amber-50/90 border border-amber-200 rounded-xl p-4 flex items-center justify-between gap-3 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-amber-100 text-amber-700"><AlertTriangle className="w-5 h-5" /></div>
            <div>
              <h4 className="text-xs font-bold text-amber-900">{overview.operations.missing_daily_reports_today} staff haven't submitted today's daily report</h4>
              <p className="text-[11px] text-amber-700">Everyone except the Director and Admin submits a report on working days.</p>
            </div>
          </div>
          <Link to="/daily-reports" className="px-3 py-1.5 rounded-lg text-xs font-bold bg-amber-600 text-white hover:bg-amber-700">View</Link>
        </div>
      )}
      {!isLead && myReport?.required && !myReport?.report && (
        <div className="bg-blue-50/90 border border-blue-200 rounded-xl p-4 flex items-center justify-between gap-3 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-blue-100 text-blue-700"><FileText className="w-5 h-5" /></div>
            <div>
              <h4 className="text-xs font-bold text-blue-900">Today's daily report is not submitted yet</h4>
              <p className="text-[11px] text-blue-700">Please submit it before you leave.</p>
            </div>
          </div>
          <Link to="/daily-reports" className="px-3 py-1.5 rounded-lg text-xs font-bold bg-blue-600 text-white hover:bg-blue-700">Submit Report</Link>
        </div>
      )}

      {renderStats()}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          {/* Tasks */}
          <div className="bg-white rounded-xl border border-slate-200/90 shadow-sm p-5">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div>
                <h3 className="text-sm font-bold text-slate-900">{isLead ? 'Open Tasks' : 'My Open Tasks'}</h3>
                <p className="text-xs text-slate-500">Sorted by due date</p>
              </div>
              <Link to="/tasks" className="text-xs font-semibold text-blue-600 hover:text-blue-700 flex items-center gap-1">All tasks <ArrowRight className="w-3.5 h-3.5" /></Link>
            </div>
            <div className="divide-y divide-slate-100 mt-1">
              {shownTasks.length === 0 && <p className="text-xs text-slate-400 py-6 text-center">{loading ? 'Loading…' : 'No open tasks.'}</p>}
              {shownTasks.map((task) => (
                <div key={task.id} className="py-3 flex items-start justify-between gap-4">
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono text-[11px] font-bold text-slate-500">{task.task_code}</span>
                      <Badge variant={task.status}>{task.status.replace(/_/g, ' ')}</Badge>
                      <Badge variant={task.priority} size="xs">{task.priority}</Badge>
                    </div>
                    <h4 className="text-xs font-bold text-slate-800 truncate">{task.title}</h4>
                    {isLead && task.assignees_detail?.length > 0 && (
                      <p className="text-[11px] text-slate-500">{task.assignees_detail.map((a) => a.full_name).join(', ')}</p>
                    )}
                  </div>
                  <div className="text-right flex-shrink-0 text-xs">
                    <span className="text-[11px] text-slate-400 block">Due</span>
                    <span className={`font-semibold ${task.due_date < todayStr() ? 'text-rose-600' : 'text-slate-700'}`}>{niceDate(task.due_date)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Today's classes */}
          {seesClasses && (
            <div className="bg-white rounded-xl border border-slate-200/90 shadow-sm p-5">
              <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                <div>
                  <h3 className="text-sm font-bold text-slate-900">{isTrainerRole ? 'My Classes Today' : "Today's Classes"}</h3>
                  <p className="text-xs text-slate-500">{classesToday.length} scheduled • {classesDone} completed</p>
                </div>
                <Link to="/training?view=courses&tab=classes" className="text-xs font-semibold text-blue-600 hover:text-blue-700 flex items-center gap-1">Class schedule <ArrowRight className="w-3.5 h-3.5" /></Link>
              </div>
              <div className="space-y-2 mt-3">
                {classesToday.length === 0 && <p className="text-xs text-slate-400 py-4 text-center">{loading ? 'Loading…' : 'No classes today.'}</p>}
                {classesToday.slice(0, 6).map((cls) => (
                  <div key={cls.id} className="p-3 rounded-xl border border-slate-200 bg-slate-50/60 flex items-center justify-between gap-4">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="min-w-[4.5rem] px-1.5 h-10 rounded-lg bg-blue-100 text-blue-700 flex items-center justify-center font-mono text-[11px] font-bold flex-shrink-0 whitespace-nowrap">{ampm(cls.start_time)}</div>
                      <div className="min-w-0">
                        <div className="text-xs font-bold text-slate-800 truncate">{cls.batch_name} <span className="font-normal text-slate-500">• {cls.course_title}</span></div>
                        <p className="text-xs text-slate-600 truncate">{cls.topic}</p>
                        <p className="text-[11px] text-slate-400">{cls.substitute_trainer_name ? `${cls.substitute_trainer_name} (substitute)` : cls.trainer_name}{(cls.classroom || cls.batch_venue) ? ` • Room: ${cls.classroom || cls.batch_venue}` : ''}</p>
                      </div>
                    </div>
                    {cls.status === 'COMPLETED' ? (
                      <span className="flex items-center gap-1 text-emerald-600 text-xs font-semibold flex-shrink-0"><CheckCircle2 className="w-4 h-4" /> Completed</span>
                    ) : cls.status === 'CANCELLED' ? (
                      <span className="text-xs font-semibold text-slate-400 flex-shrink-0">Cancelled</span>
                    ) : (
                      <span className="text-xs font-semibold text-blue-600 bg-blue-50 px-2.5 py-1 rounded-lg border border-blue-200 flex-shrink-0">Scheduled</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right column */}
        <div className="space-y-6">
          <div className="bg-white rounded-xl border border-slate-200/90 shadow-sm p-5">
            <h3 className="text-sm font-bold text-slate-900 mb-3">My Profile</h3>
            <div className="space-y-2 text-xs">
              {[
                ['Name', user?.name], ['Employee ID', user?.employee_id], ['Role', user?.role_label || ROLE_LABEL[role]],
                ['Designation', user?.designation], ['Department', user?.department],
              ].map(([k, v]) => (
                <div key={k} className="flex items-center justify-between gap-3 p-2.5 rounded-lg bg-slate-50 border border-slate-100">
                  <span className="text-slate-500">{k}</span><span className="font-semibold text-slate-800 text-right">{v || '—'}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200/90 shadow-sm p-5">
            <h3 className="text-sm font-bold text-slate-900 mb-3">Quick Links</h3>
            <div className="grid grid-cols-2 gap-2 text-xs">
              {[
                ['/daily-reports', 'Daily Reports', FileText, 'text-blue-600'],
                ['/attendance', 'Attendance', Clock, 'text-cyan-600'],
                ['/leave', 'Leave', Calendar, 'text-purple-600'],
                ['/tasks', 'Tasks', CheckSquare, 'text-emerald-600'],
              ].map(([to, text, Icon, cls]) => (
                <Link key={to} to={to} className="p-3 rounded-lg bg-slate-50 hover:bg-blue-50 border border-slate-200 text-slate-700 hover:text-blue-700 font-semibold flex flex-col items-center gap-1.5">
                  <Icon className={`w-4 h-4 ${cls}`} /><span>{text}</span>
                </Link>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}


// ---------------------------------------------------------------- Director / Admin (owner, 5 Dec 2026: "looks congested")
function greeting() {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

function LeadDashboard({ user, role, ov, tasks, classes, classProblems, loading }) {
  const today = todayStr();
  const isDirector = role === 'director';
  const attention = [
    isDirector && ov.tasks?.review_queue ? { n: ov.tasks.review_queue, text: 'task(s) waiting for your review', to: '/tasks', tone: 'indigo' } : null,
    ov.operations?.pending_leave_approvals ? { n: ov.operations.pending_leave_approvals, text: 'leave request(s) to approve', to: '/leave', tone: 'amber' } : null,
    ov.operations?.missing_daily_reports_today ? { n: ov.operations.missing_daily_reports_today, text: "staff haven't sent today's daily report", to: '/daily-reports', tone: 'amber' } : null,
    classProblems.length ? { n: classProblems.length, text: 'upcoming class(es) need a change (trainer on leave, holiday…)', to: '/training?view=courses&tab=classes', tone: 'rose' } : null,
    ov.tasks?.overdue ? { n: ov.tasks.overdue, text: 'task(s) past the due date', to: '/tasks', tone: 'rose' } : null,
  ].filter(Boolean);
  const tones = { indigo: 'bg-indigo-50 text-indigo-700', amber: 'bg-amber-50 text-amber-700', rose: 'bg-rose-50 text-rose-700' };
  const done = classes.filter((c) => c.status === 'COMPLETED').length;
  const kpis = [
    ['Present today', ov.attendance ? `${ov.attendance.present}` : '—', ov.employees ? `of ${ov.employees.active} staff • ${ov.attendance?.late ?? 0} late` : '', Clock, '/attendance'],
    ['Tasks in progress', ov.tasks?.in_progress ?? '—', `${ov.tasks?.review_queue ?? 0} waiting for review`, CheckSquare, '/tasks'],
    ['Classes today', classes.length, `${done} completed`, GraduationCap, '/training?view=courses&tab=classes'],
    ['Running batches', ov.training?.active_batches ?? '—', `${ov.training?.total_students_enrolled ?? 0} students`, BookOpen, '/training?view=courses&tab=batches'],
  ];
  const card = 'bg-white rounded-2xl border border-slate-200 shadow-sm';
  const sortedTasks = [...tasks].sort((a, b) => (a.due_date || '').localeCompare(b.due_date || '')).slice(0, 6);

  return (
    <div className="space-y-5 max-w-6xl">
      {/* Greeting */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-slate-500">{new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
          <h1 className="text-2xl font-bold text-slate-900">{greeting()}, {(user?.name || '').split(' ')[0]}</h1>
        </div>
        <div className="flex gap-2">
          <Link to="/tasks" className="px-3.5 py-2 rounded-xl text-xs font-bold bg-blue-600 text-white hover:bg-blue-700 flex items-center gap-1.5"><CheckSquare className="w-4 h-4" /> Tasks</Link>
          <Link to="/daily-reports" className="px-3.5 py-2 rounded-xl text-xs font-bold bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 flex items-center gap-1.5"><FileText className="w-4 h-4" /> Daily reports</Link>
        </div>
      </div>

      {/* Needs your attention */}
      <div className={card}>
        <div className="px-5 py-3 border-b border-slate-100 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-amber-500" />
          <h2 className="text-sm font-bold text-slate-900">Needs your attention</h2>
        </div>
        {attention.length === 0 ? (
          <div className="px-5 py-5 flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="w-5 h-5" /> {loading ? 'Checking…' : 'All clear. Nothing is waiting for you.'}</div>
        ) : (
          <ul className="divide-y divide-slate-100">
            {attention.map((a) => (
              <li key={a.text}>
                <Link to={a.to} className="px-5 py-3 flex items-center gap-3 hover:bg-slate-50 group">
                  <span className={`min-w-[2rem] h-8 px-2 rounded-lg flex items-center justify-center text-sm font-extrabold ${tones[a.tone]}`}>{a.n}</span>
                  <span className="text-sm text-slate-700 flex-1">{a.text}</span>
                  <ArrowRight className="w-4 h-4 text-slate-300 group-hover:text-blue-600" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Numbers */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {kpis.map(([label, value, sub, Icon, to]) => (
          <Link key={label} to={to} className={`${card} p-4 hover:border-blue-300`}>
            <div className="flex items-center justify-between"><span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{label}</span><Icon className="w-4 h-4 text-slate-300" /></div>
            <div className="text-2xl font-extrabold text-slate-900 mt-1">{value}</div>
            <div className="text-[11px] text-slate-500">{sub}</div>
          </Link>
        ))}
      </div>

      {/* Today's classes + tasks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className={card}>
          <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">Today's classes <span className="font-normal text-slate-400">({classes.length})</span></h2>
            <Link to="/training?view=courses&tab=classes" className="text-xs font-semibold text-blue-600 hover:underline">Schedule</Link>
          </div>
          {classes.length === 0 ? <p className="px-5 py-6 text-center text-xs text-slate-400">{loading ? 'Loading…' : 'No classes today.'}</p> : (
            <ul className="divide-y divide-slate-100">
              {classes.slice(0, 6).map((c) => (
                <li key={c.id} className="px-5 py-2.5 flex items-center gap-3 text-xs">
                  <span className="font-mono font-bold text-slate-700 w-[4.5rem] shrink-0 whitespace-nowrap">{ampm(c.start_time)}</span>
                  <span className="min-w-0 flex-1"><span className="font-semibold text-slate-900 block truncate">{c.batch_name}</span>
                    <span className="text-slate-500 block truncate">{c.substitute_trainer_name ? `${c.substitute_trainer_name} (sub)` : c.trainer_name}{(c.classroom || c.batch_venue) ? ` • ${c.classroom || c.batch_venue}` : ''}</span></span>
                  {c.status === 'COMPLETED' ? <span className="text-emerald-600 font-semibold shrink-0">✓ Done</span>
                    : c.status === 'CANCELLED' ? <span className="text-slate-400 shrink-0">Cancelled</span>
                      : <span className="text-slate-400 shrink-0">Scheduled</span>}
                </li>
              ))}
            </ul>
          )}
          {classes.length > 6 && <p className="px-5 py-2 text-[11px] text-slate-400 border-t border-slate-100">+{classes.length - 6} more in the schedule</p>}
        </div>

        <div className={card}>
          <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">Open tasks <span className="font-normal text-slate-400">({tasks.length})</span></h2>
            <Link to="/tasks" className="text-xs font-semibold text-blue-600 hover:underline">All tasks</Link>
          </div>
          {sortedTasks.length === 0 ? <p className="px-5 py-6 text-center text-xs text-slate-400">{loading ? 'Loading…' : 'No open tasks.'}</p> : (
            <ul className="divide-y divide-slate-100">
              {sortedTasks.map((t) => (
                <li key={t.id} className="px-5 py-2.5 flex items-center gap-3 text-xs">
                  <span className="min-w-0 flex-1"><span className="font-semibold text-slate-900 block truncate">{t.title}</span>
                    <span className="text-slate-500 block truncate">{t.assignees_detail?.map((a) => a.full_name).join(', ') || 'Unassigned'}</span></span>
                  <Badge variant={t.status} size="xs">{t.status}</Badge>
                  <span className={`w-16 text-right shrink-0 font-semibold ${t.due_date && t.due_date < today ? 'text-rose-600' : 'text-slate-500'}`}>{t.due_date ? niceDate(t.due_date, { weekday: false }) : '—'}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
