import React, { useState, useEffect, useMemo } from 'react';
import TimeInput from '../components/TimeInput';
import { niceDate, clockTime } from '../utils/dates';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import { useAuth } from '../context/AuthContext';
import Modal from '../components/Modal';
import {
  Users, Plus, RefreshCw, Pencil, XCircle, CheckCircle2, Circle, ListChecks, ArrowRightCircle, Trash2,
  MapPin, Clock, Video, CalendarDays, FileText, NotebookPen, Search, ExternalLink, ChevronRight,
} from 'lucide-react';

// Meetings (requirement 4.11; owner decision 26 Nov 2026):
// Only the Director creates/edits/cancels meetings, adds notes and action items, and turns actions into tasks.
// Visible to the organiser, participants, Director and Admin. The assignee ticks their action as done.
// 9 Dec 2026 (owner: "meeting page UI/UX standard, good looking"): date-block cards grouped by day,
// participant initials, action progress, sectioned details window, easier form. Same rules and API.

const listOf = (r) => (r && r.results) || r || [];
const input = 'w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white';
const label = 'block text-xs font-bold text-slate-700 mb-1.5';
const toLocalInput = (iso) => { const d = new Date(iso); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const fmtWhen = (iso) => new Date(iso).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true });
const fmtTime = (d) => clockTime(d);
const timeRange = (iso, mins) => { const s = new Date(iso); const e = new Date(s.getTime() + mins * 60000); return `${fmtTime(s)} – ${fmtTime(e)}`; };
const isLink = (t) => /^https?:\/\//i.test((t || '').trim());
const dayKey = (iso) => { const d = new Date(iso); return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`; };
const initials = (name) => (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
const AVATAR = ['bg-blue-100 text-blue-700', 'bg-emerald-100 text-emerald-700', 'bg-amber-100 text-amber-700', 'bg-violet-100 text-violet-700', 'bg-rose-100 text-rose-700', 'bg-cyan-100 text-cyan-700'];
const avatarColor = (name) => AVATAR[[...(name || '')].reduce((a, c) => a + c.charCodeAt(0), 0) % AVATAR.length];

const dayLabel = (iso) => {
  const d = new Date(iso); d.setHours(0, 0, 0, 0);
  const t = new Date(); t.setHours(0, 0, 0, 0);
  const diff = Math.round((d - t) / 86400000);
  const full = d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' });
  if (diff === 0) return { text: 'Today', sub: full, tone: 'text-blue-700' };
  if (diff === 1) return { text: 'Tomorrow', sub: full, tone: 'text-slate-900' };
  if (diff === -1) return { text: 'Yesterday', sub: full, tone: 'text-slate-900' };
  return { text: full, sub: '', tone: 'text-slate-900' };
};

const STATUS = {
  UPCOMING: { text: 'Upcoming', cls: 'bg-blue-50 text-blue-700 ring-blue-200', block: 'bg-blue-600 text-white', bar: 'bg-blue-600' },
  HELD: { text: 'Held', cls: 'bg-emerald-50 text-emerald-700 ring-emerald-200', block: 'bg-emerald-50 text-emerald-700', bar: 'bg-emerald-500' },
  CANCELLED: { text: 'Cancelled', cls: 'bg-slate-100 text-slate-500 ring-slate-200', block: 'bg-slate-100 text-slate-400', bar: 'bg-slate-300' },
};

function Avatar({ name, size = 'w-7 h-7 text-[10px]' }) {
  return <span title={name} className={`${size} ${avatarColor(name)} rounded-full ring-2 ring-white inline-flex items-center justify-center font-bold flex-shrink-0`}>{initials(name)}</span>;
}

function AvatarStack({ people, max = 4 }) {
  const shown = people.slice(0, max);
  return (
    <div className="flex items-center">
      <div className="flex -space-x-2">{shown.map((p) => <Avatar key={p.id} name={p.full_name} />)}</div>
      {people.length > max && <span className="ml-1.5 text-[11px] font-semibold text-slate-500">+{people.length - max}</span>}
    </div>
  );
}

function DateBlock({ iso, status }) {
  const d = new Date(iso);
  return (
    <div className={`w-14 sm:w-16 self-start flex-shrink-0 rounded-xl text-center py-2 ${STATUS[status]?.block || STATUS.UPCOMING.block}`}>
      <div className="text-[10px] font-bold uppercase tracking-wider opacity-80">{d.toLocaleDateString([], { month: 'short' })}</div>
      <div className="text-2xl font-extrabold leading-none my-0.5">{d.getDate()}</div>
      <div className="text-[10px] font-semibold opacity-80">{d.toLocaleDateString([], { weekday: 'short' })}</div>
    </div>
  );
}

function Place({ text, compact }) {
  if (!text) return null;
  if (isLink(text)) {
    return (
      <a href={text.trim()} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}
        className={`inline-flex items-center gap-1 font-semibold text-blue-600 hover:underline ${compact ? '' : 'text-sm'}`}>
        <Video className="w-3.5 h-3.5" /> Online meeting <ExternalLink className="w-3 h-3" />
      </a>
    );
  }
  return <span className="inline-flex items-center gap-1 min-w-0"><MapPin className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" /><span className="truncate">{text}</span></span>;
}

function Section({ icon: Icon, title, right, children }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-slate-100">
        <div className="flex items-center gap-2 text-sm font-bold text-slate-800"><Icon className="w-4 h-4 text-blue-600" /> {title}</div>
        {right}
      </div>
      <div className="p-4">{children}</div>
    </div>
  );
}

export default function Meetings() {
  const { user } = useAuth();
  const isDirector = user?.role === 'director';

  const [when, setWhen] = useState('upcoming');
  const [meetings, setMeetings] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(null);
  const [openId, setOpenId] = useState(null);
  const [notes, setNotes] = useState('');
  const [newAction, setNewAction] = useState({ description: '', assignee: '', due_date: '' });
  const [who, setWho] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      setMeetings(listOf(await api.getMeetings(when)));
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [when]);
  useEffect(() => {
    if (isDirector) api.getEmployees().then((r) => setEmployees(listOf(r).filter((e) => e.employment_status === 'ACTIVE'))).catch(() => {});
  }, []);

  const opened = meetings.find((m) => m.id === openId) || null;
  useEffect(() => { if (opened) setNotes(opened.meeting_notes || ''); }, [openId]);

  // Group by day; past/all lists show newest first as the server sends them.
  const groups = useMemo(() => {
    const out = [];
    meetings.forEach((m) => {
      const k = dayKey(m.date_time);
      const last = out[out.length - 1];
      if (last && last.key === k) last.items.push(m); else out.push({ key: k, iso: m.date_time, items: [m] });
    });
    return out;
  }, [meetings]);

  const openNew = () => {
    const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(10, 0, 0, 0);
    setWho('');
    setForm({ title: '', date_time: toLocalInput(d.toISOString()), duration_minutes: 30, location_or_link: '', agenda: '', participants: [] });
  };
  const openEdit = (m) => { setWho(''); setForm({ id: m.id, title: m.title, date_time: toLocalInput(m.date_time), duration_minutes: m.duration_minutes, location_or_link: m.location_or_link || '', agenda: m.agenda, participants: m.participants.map(String) }); };

  const run = async (fn, okMsg) => {
    try {
      const res = await fn();
      if (okMsg) ui.toast.success(typeof okMsg === 'function' ? okMsg(res) : okMsg);
      await load();
      return true;
    } catch (err) {
      ui.toast.error(err.message);
      return false;
    }
  };

  const save = async (e) => {
    e.preventDefault();
    if (!form.participants.length) { ui.toast.error('Please choose at least one participant.'); return; }
    const data = { ...form, date_time: new Date(form.date_time).toISOString(), duration_minutes: parseInt(form.duration_minutes, 10), participants: form.participants.map((x) => parseInt(x, 10)) };
    delete data.id;
    const ok = await run(() => (form.id ? api.updateMeeting(form.id, data) : api.createMeeting(data)), form.id ? 'Meeting updated.' : 'Meeting created.');
    if (ok) setForm(null);
  };

  const cancelMeeting = async (m) => {
    const reason = await ui.prompt({ title: `Cancel "${m.title}"?`, message: fmtWhen(m.date_time), label: 'Reason', required: true, multiline: true, confirmText: 'Cancel Meeting', cancelText: 'Keep', danger: true });
    if (reason === null) return;
    run(() => api.cancelMeeting(m.id, reason), 'Meeting cancelled.');
  };

  // Permanent delete (owner, 9 Dec 2026): Director or Admin. Tasks already made from its action points stay.
  const canDelete = isDirector || user?.role === 'admin';
  const deleteMeeting = async (m) => {
    const ok = await ui.confirm({ title: `Delete "${m.title}" permanently?`, message: `${fmtWhen(m.date_time)}. The meeting, its notes and action points will be removed for everyone. Tasks already made from it stay. This cannot be undone. To keep the record, use Cancel meeting instead.`, confirmText: 'Delete', danger: true });
    if (!ok) return;
    const done = await run(() => api.deleteMeeting(m.id), 'Meeting deleted.');
    if (done) setOpenId(null);
  };

  const addAction = async (e) => {
    e.preventDefault();
    const ok = await run(() => api.addMeetingAction({ ...newAction, meeting: opened.id }), 'Action added.');
    if (ok) setNewAction({ description: '', assignee: '', due_date: '' });
  };

  const removeAction = async (a) => {
    const ok = await ui.confirm({ title: 'Remove action?', message: a.description, confirmText: 'Remove', danger: true });
    if (ok) run(() => api.removeMeetingAction(a.id), 'Action removed.');
  };

  const toTask = async (a) => {
    const ok = await ui.confirm({ title: 'Create a task from this action?', message: `"${a.description}" will be assigned to ${a.assignee_name}, due ${niceDate(a.due_date)}.`, confirmText: 'Create Task' });
    if (ok) run(() => api.convertActionToTask(a.id), (res) => res.detail);
  };

  const TABS = [['upcoming', 'Upcoming'], ['past', 'Past'], ['cancelled', 'Cancelled'], ['', 'All']];
  const EMPTY = {
    upcoming: 'No meetings coming up.',
    past: 'No past meetings yet.',
    cancelled: 'No cancelled meetings.',
    '': 'No meetings yet.',
  };

  // Form helpers
  const candidates = employees.filter((x) => x.user !== user?.id);
  const shownCandidates = candidates.filter((x) => !who || `${x.full_name} ${x.employee_id || ''}`.toLowerCase().includes(who.toLowerCase()));
  const toggleP = (id) => setForm((f) => ({ ...f, participants: f.participants.includes(id) ? f.participants.filter((p) => p !== id) : [...f.participants, id] }));
  const allSelected = candidates.length > 0 && candidates.every((x) => form?.participants.includes(String(x.id)));

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2"><Users className="w-5 h-5 text-blue-600" /><h1 className="text-xl font-bold text-slate-900">Meetings</h1></div>
          <p className="text-xs text-slate-500 mt-1">{isDirector ? 'Plan meetings, record notes and turn action points into tasks.' : 'Meetings you are invited to, with notes and your action points.'}</p>
        </div>
        <div className="flex items-center gap-2">
          {isDirector && <button onClick={openNew} className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-md flex items-center gap-1.5"><Plus className="w-4 h-4" /> New Meeting</button>}
          <button onClick={load} className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200" title="Refresh"><RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} /></button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex border-b border-slate-200 gap-6 overflow-x-auto">
        {TABS.map(([id, text]) => (
          <button key={id || 'all'} onClick={() => setWhen(id)}
            className={`pb-3 text-sm font-bold border-b-2 whitespace-nowrap ${when === id ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            {text}{when === id && !loading ? <span className="ml-1.5 text-[11px] px-1.5 py-0.5 rounded-full bg-blue-50 text-blue-700">{meetings.length}</span> : null}
          </button>
        ))}
      </div>

      {/* List */}
      {meetings.length === 0 ? (
        <div className="bg-white rounded-2xl border border-dashed border-slate-300 p-12 text-center">
          <div className="w-12 h-12 mx-auto rounded-2xl bg-blue-50 text-blue-600 flex items-center justify-center mb-3"><CalendarDays className="w-6 h-6" /></div>
          <div className="text-sm font-bold text-slate-800">{loading ? 'Loading meetings…' : EMPTY[when]}</div>
          {!loading && isDirector && when === 'upcoming' && (
            <button onClick={openNew} className="mt-4 px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white inline-flex items-center gap-1.5"><Plus className="w-4 h-4" /> Plan a meeting</button>
          )}
        </div>
      ) : (
        <div className="space-y-6">
          {groups.map((g) => {
            const dl = dayLabel(g.iso);
            return (
              <div key={g.key} className="space-y-2.5">
                <div className="flex items-baseline gap-2">
                  <h2 className={`text-sm font-bold ${dl.tone}`}>{dl.text}</h2>
                  {dl.sub && <span className="text-xs text-slate-400">{dl.sub}</span>}
                </div>
                {g.items.map((m) => {
                  const total = m.action_items.length;
                  const done = m.action_items.filter((a) => a.is_completed).length;
                  const st = STATUS[m.status] || STATUS.UPCOMING;
                  return (
                    <div key={m.id} onClick={() => setOpenId(m.id)}
                      className={`group bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-blue-300 transition-all p-4 flex gap-4 cursor-pointer ${m.is_cancelled ? 'opacity-75' : ''}`}>
                      <DateBlock iso={m.date_time} status={m.status} />
                      <div className="flex-1 min-w-0 space-y-2">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <h3 className={`text-base font-bold text-slate-900 ${m.is_cancelled ? 'line-through decoration-slate-400' : ''}`}>{m.title}</h3>
                              <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ring-1 ${st.cls}`}>{st.text}</span>
                            </div>
                            <div className="mt-1 text-xs text-slate-600 flex flex-wrap items-center gap-x-4 gap-y-1">
                              <span className="inline-flex items-center gap-1 font-semibold text-slate-700"><Clock className="w-3.5 h-3.5 text-slate-400" />{timeRange(m.date_time, m.duration_minutes)}</span>
                              <span className="text-slate-400">{m.duration_minutes} min</span>
                              <Place text={m.location_or_link} compact />
                            </div>
                          </div>
                          {isDirector && !m.is_cancelled && (
                            <div className="flex items-center gap-1 flex-shrink-0" onClick={(e) => e.stopPropagation()}>
                              <button onClick={() => openEdit(m)} className="p-2 rounded-lg text-slate-500 hover:text-blue-600 hover:bg-blue-50" title="Edit meeting"><Pencil className="w-4 h-4" /></button>
                              <button onClick={() => cancelMeeting(m)} className="p-2 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50" title="Cancel meeting"><XCircle className="w-4 h-4" /></button>
                            </div>
                          )}
                        </div>

                        {m.agenda && <p className="text-xs text-slate-500 line-clamp-1">{m.agenda}</p>}
                        {m.is_cancelled && m.cancel_reason && <p className="text-xs text-rose-600">Cancelled: {m.cancel_reason}</p>}

                        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                          <div className="flex items-center gap-3">
                            <AvatarStack people={m.participants_detail} />
                            <span className="text-[11px] text-slate-500">{m.participants_detail.length} {m.participants_detail.length === 1 ? 'person' : 'people'} • by {m.organizer_name || '—'}</span>
                          </div>
                          <div className="flex items-center gap-3">
                            {total > 0 ? (
                              <div className="flex items-center gap-2" title={`${done} of ${total} action points done`}>
                                <div className="w-24 h-1.5 rounded-full bg-slate-100 overflow-hidden"><div className={`h-full ${done === total ? 'bg-emerald-500' : 'bg-blue-600'}`} style={{ width: `${(done / total) * 100}%` }} /></div>
                                <span className="text-[11px] font-semibold text-slate-600">{done}/{total} actions</span>
                              </div>
                            ) : (
                              <span className="text-[11px] text-slate-400">No action points</span>
                            )}
                            {m.meeting_notes && <span className="text-[11px] font-semibold text-emerald-700 inline-flex items-center gap-1"><NotebookPen className="w-3.5 h-3.5" /> Notes</span>}
                            <ChevronRight className="w-4 h-4 text-slate-300 group-hover:text-blue-600" />
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}

      {/* New / edit meeting */}
      <Modal isOpen={!!form} onClose={() => setForm(null)} title={form?.id ? 'Edit meeting' : 'New meeting'} maxWidth="max-w-2xl">
        {form && (
          <form onSubmit={save} className="space-y-5">
            <div><label className={label}>Title *</label><input required className={input} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g. Monthly batch review" /></div>

            <div className="space-y-4">
              <div className="sm:w-1/2"><label className={label}>Date & time *</label>
                <div className="flex flex-col gap-1.5">
                  <input required type="date" className={input} value={(form.date_time || '').slice(0, 10)}
                    onChange={(e) => setForm({ ...form, date_time: `${e.target.value}T${(form.date_time || '').slice(11, 16) || '10:00'}` })} />
                  <TimeInput required ariaLabel="Meeting time" value={(form.date_time || '').slice(11, 16)}
                    onChange={(v) => setForm({ ...form, date_time: `${(form.date_time || '').slice(0, 10) || new Date().toLocaleDateString('en-CA')}T${v}` })} />
                </div></div>
              <div>
                <label className={label}>How long? *</label>
                <div className="flex flex-wrap gap-1.5">
                  {[15, 30, 45, 60, 90].map((n) => (
                    <button type="button" key={n} onClick={() => setForm({ ...form, duration_minutes: n })}
                      className={`px-3 py-2 rounded-lg text-xs font-bold border ${Number(form.duration_minutes) === n ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-slate-600 border-slate-200 hover:border-blue-300'}`}>
                      {n < 60 ? `${n} min` : n === 60 ? '1 hr' : '1½ hr'}
                    </button>
                  ))}
                  <input required type="number" min="5" max="600" title="Minutes" className="w-20 px-2 py-2 text-xs border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    value={form.duration_minutes} onChange={(e) => setForm({ ...form, duration_minutes: e.target.value })} />
                </div>
              </div>
            </div>

            <div>
              <label className={label}>Place or online link</label>
              <input className={input} value={form.location_or_link} onChange={(e) => setForm({ ...form, location_or_link: e.target.value })} placeholder="Conference room, or paste a Google Meet / Zoom link" />
              {isLink(form.location_or_link) && <p className="mt-1 text-[11px] text-blue-600 flex items-center gap-1"><Video className="w-3.5 h-3.5" /> People will see a "Join" button.</p>}
            </div>

            <div><label className={label}>Agenda *</label><textarea required rows={3} className={input} value={form.agenda} onChange={(e) => setForm({ ...form, agenda: e.target.value })} placeholder="What will you discuss?" /></div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="text-xs font-bold text-slate-700">Participants * <span className="font-normal text-slate-400">({form.participants.length} chosen)</span></label>
                <button type="button" className="text-[11px] font-bold text-blue-600 hover:underline"
                  onClick={() => setForm({ ...form, participants: allSelected ? [] : candidates.map((x) => String(x.id)) })}>
                  {allSelected ? 'Clear all' : 'Select everyone'}
                </button>
              </div>
              <div className="border border-slate-200 rounded-xl overflow-hidden">
                {candidates.length > 6 && (
                  <div className="relative border-b border-slate-100">
                    <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input className="w-full pl-9 pr-3 py-2 text-sm focus:outline-none" placeholder="Search people…" value={who} onChange={(e) => setWho(e.target.value)} />
                  </div>
                )}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 p-2 max-h-56 overflow-y-auto">
                  {shownCandidates.map((x) => {
                    const on = form.participants.includes(String(x.id));
                    return (
                      <button type="button" key={x.id} onClick={() => toggleP(String(x.id))}
                        className={`flex items-center gap-2.5 p-2 rounded-lg text-left border ${on ? 'bg-blue-50 border-blue-200' : 'border-transparent hover:bg-slate-50'}`}>
                        <Avatar name={x.full_name} size="w-8 h-8 text-[11px]" />
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold text-slate-800 truncate">{x.full_name}</span>
                          <span className="block text-[11px] text-slate-500 truncate">{x.designation_title || x.employee_id || ''}</span>
                        </span>
                        {on ? <CheckCircle2 className="w-5 h-5 text-blue-600 flex-shrink-0" /> : <Circle className="w-5 h-5 text-slate-300 flex-shrink-0" />}
                      </button>
                    );
                  })}
                  {shownCandidates.length === 0 && <p className="col-span-full p-3 text-center text-xs text-slate-400">No one found.</p>}
                </div>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button type="button" onClick={() => setForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="submit" className="px-5 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white">{form.id ? 'Save changes' : 'Create meeting'}</button>
            </div>
          </form>
        )}
      </Modal>

      {/* Meeting details */}
      <Modal isOpen={!!opened} onClose={() => setOpenId(null)} title={opened ? opened.title : ''} maxWidth="max-w-3xl">
        {opened && (() => {
          const st = STATUS[opened.status] || STATUS.UPCOMING;
          const total = opened.action_items.length;
          const done = opened.action_items.filter((a) => a.is_completed).length;
          return (
            <div className="space-y-4">
              {/* Summary */}
              <div className="flex gap-4 p-4 rounded-xl bg-slate-50 border border-slate-200">
                <DateBlock iso={opened.date_time} status={opened.status} />
                <div className="min-w-0 flex-1 space-y-1.5 text-sm">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ring-1 ${st.cls}`}>{st.text}</span>
                    <span className="text-xs text-slate-500">Organised by {opened.organizer_name || '—'}</span>
                  </div>
                  <div className="flex items-center gap-1.5 font-semibold text-slate-800"><Clock className="w-4 h-4 text-slate-400" />{new Date(opened.date_time).toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' })} • {timeRange(opened.date_time, opened.duration_minutes)}</div>
                  {opened.location_or_link && (
                    isLink(opened.location_or_link) ? (
                      <a href={opened.location_or_link.trim()} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold"><Video className="w-4 h-4" /> Join online meeting</a>
                    ) : (
                      <div className="flex items-center gap-1.5 text-slate-700"><MapPin className="w-4 h-4 text-slate-400" />{opened.location_or_link}</div>
                    )
                  )}
                  {opened.is_cancelled && opened.cancel_reason && <div className="text-xs text-rose-600">Cancelled: {opened.cancel_reason}</div>}
                </div>
              </div>

              {/* People */}
              <Section icon={Users} title={`People (${opened.participants_detail.length})`}>
                <div className="flex flex-wrap gap-2">
                  {opened.participants_detail.map((p) => (
                    <span key={p.id} className="inline-flex items-center gap-2 pl-1 pr-3 py-1 rounded-full bg-slate-50 border border-slate-200 text-xs font-semibold text-slate-700">
                      <Avatar name={p.full_name} size="w-6 h-6 text-[9px]" /> {p.full_name}
                    </span>
                  ))}
                  {opened.participants_detail.length === 0 && <span className="text-xs text-slate-400">No participants.</span>}
                </div>
              </Section>

              {/* Agenda */}
              <Section icon={FileText} title="Agenda">
                <p className="whitespace-pre-line text-sm text-slate-700">{opened.agenda}</p>
              </Section>

              {/* Notes */}
              <Section icon={NotebookPen} title="Notes / minutes"
                right={isDirector && !opened.is_cancelled && notes !== (opened.meeting_notes || '') ? <span className="text-[11px] text-amber-600 font-semibold">Not saved</span> : null}>
                {isDirector && !opened.is_cancelled ? (
                  <>
                    <textarea rows={4} className={input} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What was discussed and decided…" />
                    <div className="flex justify-end mt-2">
                      <button disabled={notes === (opened.meeting_notes || '')} onClick={() => run(() => api.updateMeeting(opened.id, { meeting_notes: notes }), 'Notes saved.')}
                        className="px-4 py-2 rounded-lg text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-40">Save notes</button>
                    </div>
                  </>
                ) : (
                  <p className={`whitespace-pre-line text-sm ${opened.meeting_notes ? 'text-slate-700' : 'text-slate-400'}`}>{opened.meeting_notes || 'No notes yet.'}</p>
                )}
              </Section>

              {/* Action points */}
              <Section icon={ListChecks} title="Action points"
                right={total > 0 ? <span className="text-[11px] font-semibold text-slate-500">{done} of {total} done</span> : null}>
                <div className="space-y-2">
                  {total === 0 && <p className="text-sm text-slate-400">No action points yet.</p>}
                  {opened.action_items.map((a) => {
                    const mine = !!user?.employee_id && a.assignee_code === user.employee_id;
                    const canTick = isDirector || mine;
                    const overdue = !a.is_completed && a.due_date && a.due_date < new Date().toISOString().slice(0, 10);
                    return (
                      <div key={a.id} className={`flex items-start gap-3 p-3 rounded-xl border ${a.is_completed ? 'bg-slate-50 border-slate-100' : 'bg-white border-slate-200'}`}>
                        <button disabled={!canTick} title={canTick ? (a.is_completed ? 'Mark as not done' : 'Mark as done') : ''}
                          onClick={() => run(() => api.markMeetingActionDone(a.id, !a.is_completed), a.is_completed ? 'Marked as open.' : 'Marked as done.')}
                          className="mt-0.5 flex-shrink-0 disabled:cursor-default">
                          {a.is_completed ? <CheckCircle2 className="w-5 h-5 text-emerald-500" /> : <Circle className={`w-5 h-5 ${canTick ? 'text-slate-300 hover:text-emerald-500' : 'text-slate-200'}`} />}
                        </button>
                        <div className="min-w-0 flex-1">
                          <div className={`text-sm font-semibold ${a.is_completed ? 'line-through text-slate-400' : 'text-slate-800'}`}>{a.description}</div>
                          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500">
                            <span className="inline-flex items-center gap-1.5"><Avatar name={a.assignee_name} size="w-5 h-5 text-[8px]" />{a.assignee_name}{mine ? ' (you)' : ''}</span>
                            <span className={overdue ? 'text-rose-600 font-semibold' : ''}>Due {niceDate(a.due_date)}{overdue ? ' • overdue' : ''}</span>
                            {a.converted_task_code && <span className="px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 font-semibold">Task {a.converted_task_code}</span>}
                          </div>
                        </div>
                        {isDirector && !a.converted_task_code && (
                          <div className="flex items-center gap-1 flex-shrink-0">
                            <button onClick={() => toTask(a)} className="px-2 py-1 rounded-md text-[11px] font-semibold text-blue-700 hover:bg-blue-50 inline-flex items-center gap-1" title="Create a task from this"><ArrowRightCircle className="w-3.5 h-3.5" /> Make task</button>
                            <button onClick={() => removeAction(a)} className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50" title="Remove"><Trash2 className="w-3.5 h-3.5" /></button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
                {isDirector && !opened.is_cancelled && (
                  <form onSubmit={addAction} className="mt-3 p-3 rounded-xl bg-slate-50 border border-dashed border-slate-300 space-y-2">
                    <input required className={input} placeholder="Add an action point… e.g. Share the batch report" value={newAction.description} onChange={(e) => setNewAction({ ...newAction, description: e.target.value })} />
                    <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_auto] gap-2">
                      <select required className={input} value={newAction.assignee} onChange={(e) => setNewAction({ ...newAction, assignee: e.target.value })}>
                        <option value="">Who will do it?</option>
                        {employees.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
                      </select>
                      <input required type="date" title="Due date" className={input} value={newAction.due_date} onChange={(e) => setNewAction({ ...newAction, due_date: e.target.value })} />
                      <button type="submit" className="px-4 py-2 rounded-lg text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white inline-flex items-center justify-center gap-1"><Plus className="w-4 h-4" /> Add</button>
                    </div>
                  </form>
                )}
              </Section>

              {((isDirector && !opened.is_cancelled) || canDelete) && (
                <div className="flex justify-end flex-wrap gap-2 pt-1">
                  {isDirector && !opened.is_cancelled && <>
                    <button onClick={() => { const m = opened; setOpenId(null); openEdit(m); }} className="px-3 py-2 rounded-lg text-xs font-bold border border-slate-200 text-slate-700 hover:bg-slate-100 inline-flex items-center gap-1.5"><Pencil className="w-3.5 h-3.5" /> Edit meeting</button>
                    <button onClick={() => cancelMeeting(opened)} className="px-3 py-2 rounded-lg text-xs font-bold border border-rose-200 text-rose-600 hover:bg-rose-50 inline-flex items-center gap-1.5"><XCircle className="w-3.5 h-3.5" /> Cancel meeting</button>
                  </>}
                  {canDelete && <button onClick={() => deleteMeeting(opened)} className="px-3 py-2 rounded-lg text-xs font-bold bg-rose-600 hover:bg-rose-700 text-white inline-flex items-center gap-1.5"><Trash2 className="w-3.5 h-3.5" /> Delete</button>}
                </div>
              )}
            </div>
          );
        })()}
      </Modal>
    </div>
  );
}
