import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import { useAuth } from '../context/AuthContext';
import { Trash2, AlertTriangle, Lock, UserX, Database, RefreshCw, Search } from 'lucide-react';

// Data clean-up for TESTING (owner, 9 Dec 2026). Admin only; switched off on the live server.
// Every delete makes a database backup first and needs "DELETE" typed to confirm.

const card = 'bg-white rounded-2xl border border-slate-200 shadow-sm';

export default function DataCleanup() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [picked, setPicked] = useState([]);
  const [person, setPerson] = useState('');
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);

  const load = () => api.getCleanup().then(setData).catch((e) => ui.toast.error(e.message));
  useEffect(() => { if (user?.role === 'admin') load(); }, []);

  const people = useMemo(() => (data?.people || []).filter((p) => !q || `${p.name} ${p.employee_id} ${p.email}`.toLowerCase().includes(q.toLowerCase())), [data, q]);

  if (user?.role !== 'admin') {
    return (
      <div className={`${card} p-10 text-center`}>
        <Lock className="w-8 h-8 text-slate-400 mx-auto" />
        <p className="mt-2 text-xs text-slate-500">Data clean-up is available to the Admin only.</p>
      </div>
    );
  }
  if (!data) return <p className="text-xs text-slate-400">Loading…</p>;

  const confirmDelete = (title, message) => ui.prompt({
    title, message: `${message}\n\nA backup of the database is saved first. Type DELETE to confirm.`,
    label: 'Type DELETE', placeholder: 'DELETE', required: true, matchText: 'DELETE', confirmText: 'Delete', danger: true,
  });

  const done = (res) => {
    ui.toast.success(res.backup ? `${res.detail || 'Deleted.'} Backup saved: ${res.backup}` : (res.detail || 'Deleted.'));
    setPicked([]);
    setPerson('');
    load();
  };

  const deletePerson = async () => {
    const p = data.people.find((x) => String(x.id) === String(person));
    if (!p) return;
    if (!(await confirmDelete(`Delete ${p.name}?`, `${p.name} (${p.employee_id}, ${p.role}) and everything that belongs to them will be removed: login, attendance, leave, reports, documents, salary records, and the classes they were the trainer of.`))) return;
    setBusy(true);
    try { done(await api.cleanupPerson(p.id)); } catch (e) { ui.toast.error(e.message); } finally { setBusy(false); }
  };

  const deleteCategories = async () => {
    const labels = data.categories.filter((c) => picked.includes(c.key)).map((c) => c.label);
    if (!(await confirmDelete('Delete this data?', `This removes, for everyone:\n• ${labels.join('\n• ')}`))) return;
    setBusy(true);
    try { done(await api.cleanupCategories(picked)); } catch (e) { ui.toast.error(e.message); } finally { setBusy(false); }
  };

  const toggle = (k) => setPicked((v) => (v.includes(k) ? v.filter((x) => x !== k) : [...v, k]));

  return (
    <div className="space-y-5 max-w-5xl">
      <div className={`${card} p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3`}>
        <div>
          <div className="flex items-center gap-2">
            <Trash2 className="w-5 h-5 text-rose-600" />
            <h1 className="text-xl font-bold text-slate-900">Data clean-up</h1>
          </div>
          <p className="text-xs text-slate-500 mt-1">Remove test data. Deleting is permanent: only the backup can bring it back.</p>
        </div>
        <button onClick={load} className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200 self-start" title="Refresh">
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>

      {!data.enabled ? (
        <div className={`${card} p-6 flex gap-3`}>
          <Lock className="w-5 h-5 text-slate-400 flex-shrink-0" />
          <div className="text-sm text-slate-600 space-y-1">
            <p>Data clean-up is <b>switched off</b> on this server, to protect real data.</p>
            <p className="text-xs text-slate-500">To use it while testing: on Render, open the WorkHub service &gt; Environment, add <b>ALLOW_DATA_CLEANUP</b> = <b>True</b> and save (the site restarts). Remove it again before real use starts.</p>
          </div>
        </div>
      ) : (
        <>
          <div className="rounded-2xl bg-amber-50 border border-amber-200 p-4 flex gap-3 text-sm text-amber-900">
            <AlertTriangle className="w-5 h-5 text-amber-600 flex-shrink-0" />
            <div>
              <b>For testing only.</b> Use this before real use starts. Each delete saves a copy of the database first
              (file name shown afterwards). Your own Admin account, the course list, holidays, the office location and
              leave types are never removed here.
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-5 gap-5">
            {/* One person */}
            <section className={`${card} p-5 lg:col-span-2 space-y-3 self-start`}>
              <div className="flex items-center gap-2"><UserX className="w-4 h-4 text-rose-600" /><h2 className="text-sm font-bold text-slate-900">Delete one person</h2></div>
              <p className="text-xs text-slate-500">Removes the person, their login and all their records. Use it for someone added by mistake.</p>
              {data.people.length === 0 ? (
                <p className="text-xs text-slate-400">No other people yet.</p>
              ) : (
                <>
                  {data.people.length > 6 && (
                    <div className="relative">
                      <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, ID or email" className="w-full pl-8 pr-3 py-2 text-xs border border-slate-200 rounded-lg" />
                    </div>
                  )}
                  <select value={person} onChange={(e) => setPerson(e.target.value)} className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white">
                    <option value="">Choose a person…</option>
                    {people.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.employee_id} · {p.role}</option>)}
                  </select>
                  <button disabled={!person || busy} onClick={deletePerson} className="w-full px-4 py-2 rounded-lg text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 disabled:opacity-50 flex items-center justify-center gap-1.5">
                    <Trash2 className="w-3.5 h-3.5" /> Delete this person
                  </button>
                </>
              )}
            </section>

            {/* Whole kinds of data */}
            <section className={`${card} p-5 lg:col-span-3 space-y-3`}>
              <div className="flex items-center gap-2"><Database className="w-4 h-4 text-rose-600" /><h2 className="text-sm font-bold text-slate-900">Clear whole kinds of data</h2></div>
              <p className="text-xs text-slate-500">Tick what to remove for everyone.</p>
              <ul className="divide-y divide-slate-100 border border-slate-200 rounded-xl">
                {data.categories.map((c) => {
                  const n = data.counts[c.key] || 0;
                  return (
                    <li key={c.key}>
                      <label className={`flex items-start gap-3 px-3 py-2.5 cursor-pointer hover:bg-slate-50 ${picked.includes(c.key) ? 'bg-rose-50/60' : ''}`}>
                        <input type="checkbox" checked={picked.includes(c.key)} onChange={() => toggle(c.key)} className="mt-0.5 accent-rose-600" />
                        <span className="flex-1 min-w-0">
                          <span className="flex items-center justify-between gap-2">
                            <span className="text-sm font-semibold text-slate-800">{c.label}</span>
                            <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${n ? 'bg-slate-100 text-slate-700' : 'text-slate-300'}`}>{n}</span>
                          </span>
                          <span className="block text-[11px] text-slate-500">{c.help}</span>
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button type="button" onClick={() => setPicked(picked.length === data.categories.length ? [] : data.categories.map((c) => c.key))} className="text-xs font-semibold text-blue-600 hover:underline">
                  {picked.length === data.categories.length ? 'Clear selection' : 'Select everything'}
                </button>
                <button disabled={!picked.length || busy} onClick={deleteCategories} className="px-4 py-2 rounded-lg text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 disabled:opacity-50 flex items-center gap-1.5">
                  <Trash2 className="w-3.5 h-3.5" /> Delete selected ({picked.length})
                </button>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
