import React, { useState, useEffect } from 'react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { ShieldAlert, RefreshCw, ChevronDown, ChevronRight, Lock, DatabaseBackup, Download } from 'lucide-react';
import Modal from '../components/Modal';
import { ui } from '../components/DialogProvider';
import { ampm } from '../utils/dates';

// Audit log (requirement 4.13): Admin only (owner, 9 Dec 2026), read only.
// Shows who did what, to which record and when. Opening an entry shows only the details that
// matter (plain field names, before -> after); internal/technical fields are left out.

// Internal fields nobody needs to read.
const HIDDEN = new Set(['id', 'stored_name', 'file', 'content_type', 'file_size', 'auto_generated', 'reminder_sent_at',
  'status_locked', 'check_in_accuracy', 'check_out_accuracy', 'check_in_latitude', 'check_in_longitude',
  'check_out_latitude', 'check_out_longitude', 'is_active_employee', 'shift_start', 'shift_end', 'schedule_days',
  'schedule_start', 'schedule_end', 'schedule_trainer_id', 'auto_marked', 'missed_check_out']);
const LABELS = {
  employee_id: 'Employee ID', full_name: 'Name', email: 'Email', phone: 'Phone', role: 'Role', is_active: 'Can log in',
  employment_status: 'Status', date_of_joining: 'Joining date', last_working_day: 'Last working day',
  status: 'Status', start_date: 'From', end_date: 'To', total_days: 'Days', reason: 'Reason', remarks: 'Remarks',
  half_day: 'Half day', lop_dates: 'Loss of Pay dates', comp_dates: 'Comp-off dates', revoked_dates: 'Days given back',
  check_in_time: 'Check-in', check_out_time: 'Check-out', work_hours: 'Hours', correction_notes: 'Correction',
  is_late: 'Late', left_early: 'Left early', early_minutes: 'Minutes early', work_mode: 'Work mode',
  title: 'Title', description: 'Description', due_date: 'Due date', priority: 'Priority', allocated_days: 'Days allowed',
  used_days: 'Days used', date: 'Date', name: 'Name', original_name: 'File name', doc_type: 'Document type',
  is_archived: 'Archived', topics_covered: 'Topics covered', classroom: 'Classroom', venue: 'Venue',
  work_start: 'Work starts', work_end: 'Work ends', blood_group: 'Blood group',
};
const label = (k) => LABELS[k] || (k.endsWith('_id') ? k.slice(0, -3) : k).replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
const isNum = (v) => v === null || v === undefined || v === '' || typeof v === 'number' || /^\d+$/.test(String(v));
// Keep only fields a person would care about. Links to other records (stored as numbers) are left out.
const relevant = (r) => {
  const created = /created$/i.test(r.action);
  return Object.entries(r.changes || {}).filter(([k, val]) => {
    if (HIDDEN.has(k) || /token|password|secret/i.test(k)) return false;
    const [before, after] = Array.isArray(val) ? val : [null, val];
    if (k.endsWith('_id') && k !== 'employee_id' && isNum(before) && isNum(after)) return false;
    if (created && (after === null || after === '' || after === false || (Array.isArray(after) && !after.length))) return false;
    return true;
  });
};

const fmtTime = (t) => new Date(t).toLocaleString([], { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true });
const show = (v) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v));
const actionColour = (a) => /failed|deleted|cancel/i.test(a) ? 'text-rose-700 bg-rose-50 border-rose-200'
  : /created|logged in|password/i.test(a) ? 'text-emerald-700 bg-emerald-50 border-emerald-200'
    : 'text-blue-700 bg-blue-50 border-blue-200';

export default function AuditLog() {
  const { user } = useAuth();
  const allowed = user?.role === 'admin';
  const [rows, setRows] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [options, setOptions] = useState({ modules: [], people: [] });
  const [f, setF] = useState({ module: '', actor: '', search: '', date_from: '', date_to: '' });
  const [open, setOpen] = useState(null);

  const query = (p) => {
    const qs = new URLSearchParams({ page: String(p), page_size: '50' });
    Object.entries(f).forEach(([k, v]) => { if (v) qs.set(k, v); });
    return `?${qs.toString()}`;
  };

  // Loads the first page for the current filters ("Show more" adds older pages).
  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getAuditLogs(query(1));
      setRows(res.results || []);
      setCount(res.count || 0);
      setPage(1);
      setOpen(null);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!allowed) return;
    api.getAuditFilters().then(setOptions).catch(() => {});
  }, []);

  useEffect(() => { if (allowed) load(); }, [f.module, f.actor, f.date_from, f.date_to]);

  const loadMore = async () => {
    setLoading(true);
    try {
      const res = await api.getAuditLogs(query(page + 1));
      setRows((prev) => [...prev, ...(res.results || [])]);
      setPage(page + 1);
    } finally {
      setLoading(false);
    }
  };

  if (!allowed) {
    return (
      <div className="bg-white p-10 rounded-2xl border border-slate-200 shadow-sm text-center">
        <Lock className="w-8 h-8 text-slate-400 mx-auto" />
        <p className="mt-2 text-xs text-slate-500">The audit log is available to the Admin only.</p>
      </div>
    );
  }

  const select = 'px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white';

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">Audit Log</h1>
          </div>
          <p className="text-xs text-slate-500 mt-1">Every login and every change in WorkHub: who did what, and when. Click an entry to see what changed. Entries can't be edited or deleted.</p>
        </div>
        <div className="flex items-center gap-2 self-start">
          <BackupsButton />
          <button onClick={() => load()} className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200" title="Refresh">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      <form onSubmit={(e) => { e.preventDefault(); load(); }} className="bg-white p-3 rounded-xl border border-slate-200 shadow-sm flex flex-wrap items-center gap-2">
        <input value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} placeholder="Search record, action or person… (Enter)" className={`${select} w-full sm:w-64`} />
        <select value={f.module} onChange={(e) => setF({ ...f, module: e.target.value })} className={select}>
          <option value="">All modules</option>
          {options.modules.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <select value={f.actor} onChange={(e) => setF({ ...f, actor: e.target.value })} className={select}>
          <option value="">All people</option>
          {options.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <label className="text-[11px] text-slate-500">From <input type="date" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} className={select} /></label>
        <label className="text-[11px] text-slate-500">To <input type="date" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} className={select} /></label>
        {Object.values(f).some(Boolean) && (
          <button type="button" onClick={() => setF({ module: '', actor: '', search: '', date_from: '', date_to: '' })} className="text-xs font-semibold text-blue-600 hover:underline">Clear</button>
        )}
        <span className="ml-auto text-[11px] text-slate-500">{count} entr{count === 1 ? 'y' : 'ies'}</span>
      </form>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-left text-xs min-w-[720px]">
          <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider">
            <tr>
              <th className="px-3 py-2.5 w-6" /><th className="px-3 py-2.5">When</th><th className="px-3 py-2.5">Who</th>
              <th className="px-3 py-2.5">Action</th><th className="px-3 py-2.5">Module</th><th className="px-3 py-2.5">Record</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 && (
              <tr><td colSpan={6} className="px-4 py-10 text-center text-slate-400">{loading ? 'Loading…' : 'No entries for these filters.'}</td></tr>
            )}
            {rows.map((r) => {
              const changes = relevant(r);
              const expandable = changes.length > 0 || r.details || r.ip_address;
              return (
                <React.Fragment key={r.id}>
                  <tr onClick={() => expandable && setOpen(open === r.id ? null : r.id)} className={expandable ? 'cursor-pointer hover:bg-slate-50' : ''}>
                    <td className="px-3 py-2.5 text-slate-400">{expandable ? (open === r.id ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />) : null}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap text-slate-600">{fmtTime(r.timestamp)}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap font-semibold text-slate-800">{r.actor_name}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap"><span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${actionColour(r.action)}`}>{r.action}</span></td>
                    <td className="px-3 py-2.5 text-slate-600">{r.module}</td>
                    <td className="px-3 py-2.5 text-slate-700 max-w-[280px] truncate" title={r.target_label}>{r.target_label || '—'}</td>
                  </tr>
                  {open === r.id && (
                    <tr className="bg-slate-50/70">
                      <td />
                      <td colSpan={5} className="px-3 py-3">
                        {r.details && <p className="text-slate-600 mb-2">{r.details}</p>}
                        {changes.length > 0 && (
                          <table className="text-[11px]">
                            <thead><tr className="text-slate-400"><th className="pr-6 text-left font-semibold">Detail</th>{/created$/i.test(r.action) ? <th className="text-left font-semibold">Value</th> : <><th className="pr-6 text-left font-semibold">Before</th><th className="text-left font-semibold">After</th></>}</tr></thead>
                            <tbody>
                              {changes.map(([field, val]) => {
                                const [before, after] = Array.isArray(val) ? val : [null, val];
                                return (
                                  <tr key={field}>
                                    <td className="pr-6 py-0.5 font-semibold text-slate-700">{label(field)}</td>
                                    {!/created$/i.test(r.action) && <td className="pr-6 py-0.5 text-rose-700 max-w-[280px] break-words">{show(before)}</td>}
                                    <td className="py-0.5 text-emerald-700 max-w-[280px] break-words">{show(after)}</td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        )}
                        {r.ip_address && <p className="mt-2 text-[10px] text-slate-400">From network address {r.ip_address}</p>}
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.length < count && (
        <div className="text-center">
          <button onClick={loadMore} disabled={loading} className="px-4 py-2 rounded-lg text-xs font-bold border border-slate-200 bg-white hover:bg-slate-100 disabled:opacity-60">
            Show more ({count - rows.length} older)
          </button>
        </div>
      )}
    </div>
  );
}

// Nightly backups (hosting, 10 Dec 2026): the Admin downloads a copy now and then (e.g. monthly) and keeps
// it outside OneDrive. The files are encrypted; restoring needs the same FIELD_ENCRYPTION_KEY.
function BackupsButton() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = () => api.getBackups().then(setData).catch((e) => ui.toast.error(e.message));
  const show = () => { setOpen(true); load(); };
  const makeNow = async () => {
    setBusy(true);
    try { setData({ ...data, ...(await api.makeBackup()) }); ui.toast.success('Backup saved.'); }
    catch (e) { ui.toast.error(e.message); } finally { setBusy(false); }
  };
  const size = (b) => (b == null ? '' : b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
  return (
    <>
      <button onClick={show} className="px-3 py-2 rounded-xl text-xs font-semibold text-slate-700 bg-white hover:bg-slate-50 border border-slate-200 inline-flex items-center gap-1.5">
        <DatabaseBackup className="w-4 h-4 text-blue-600" /> Backups
      </button>
      {open && (
        <Modal isOpen={open} title="Backups" onClose={() => setOpen(false)} maxWidth="max-w-lg">
          <div className="space-y-4 text-sm">
            <p className="text-xs text-slate-500">
              A full copy of all WorkHub data is saved every night{data ? ` and kept for ${data.keep_days} days` : ''}.
              Download one about once a month and keep it safe (not in OneDrive). The files are locked with the
              server's encryption key, so they are useless to anyone without it.
            </p>
            {!data ? <p className="text-xs text-slate-400">Loading…</p> : data.backups.length === 0 ? (
              <p className="text-xs text-slate-500 bg-slate-50 rounded-lg p-3">No backups yet. The first one is made tonight, or press "Back up now".</p>
            ) : (
              <div className="divide-y divide-slate-100 border border-slate-200 rounded-xl max-h-72 overflow-y-auto">
                {data.backups.map((b) => (
                  <div key={b.name} className="flex items-center justify-between gap-3 px-3 py-2">
                    <div>
                      <div className="text-xs font-semibold text-slate-900">{b.date}{/_cleanup_(\d\d)(\d\d)/.test(b.name) && <span className="ml-1.5 font-normal text-amber-700">· before data clean-up at {ampm(b.name.match(/_cleanup_(\d\d)(\d\d)/).slice(1).join(':'))}</span>}</div>
                      <div className="text-[11px] text-slate-400">{size(b.size)}</div>
                    </div>
                    <button onClick={() => api.downloadBackup(b.name).catch((e) => ui.toast.error(e.message))}
                      className="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold text-blue-700 bg-blue-50 hover:bg-blue-100 inline-flex items-center gap-1">
                      <Download className="w-3.5 h-3.5" /> Download
                    </button>
                  </div>
                ))}
              </div>
            )}
            <div className="flex justify-end">
              <button onClick={makeNow} disabled={busy} className="px-3 py-2 rounded-xl text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50">
                {busy ? 'Saving…' : 'Back up now'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
