import React, { useState, useEffect, useMemo } from 'react';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import { useAuth } from '../context/AuthContext';
import Modal from '../components/Modal';
import { FolderOpen, FileText, Download, Upload, RefreshCw, Archive, RotateCcw, Pencil, Lock, Plus, Search, Users, CheckCircle2, AlertCircle, ChevronLeft, Image as ImageIcon, FileSpreadsheet, Clock, Trash2 } from 'lucide-react';

// Documents (requirement 4.12; owner decisions 26 Nov 2026):
// Company documents: Director and Admin upload/edit/archive; visibility by access level.
// Employee documents: each employee uploads their own, the Director can upload for anyone;
// visible only to that employee, the Director and the Admin. Files are private; downloads are logged.

const listOf = (r) => (r && r.results) || r || [];
const input = 'w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500';
const label = 'block text-xs font-bold text-slate-700 mb-1';
const ACCESS = [
  { id: 'ALL', label: 'Everyone' },
  { id: 'TRAINER', label: 'Trainers, Managers, Director, Admin' },
  { id: 'MANAGEMENT', label: 'Managers, Director, Admin' },
  { id: 'ADMIN', label: 'Director and Admin only' },
];
const DOC_TYPES = [
  { id: 'CERTIFICATE', label: 'Certificate' },
  { id: 'ID_PROOF', label: 'ID proof' },
  { id: 'EDUCATION', label: 'Degree / education' },
  { id: 'EXPERIENCE', label: 'Experience certificate' },
  { id: 'OFFER_LETTER', label: 'Offer / appointment letter' },
  { id: 'OTHER', label: 'Other' },
];
const ACCEPT = '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.jpg,.jpeg,.png,.txt,.csv';
const fmtSize = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
const fmtDate = (d) => new Date(d).toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' });

export default function Documents() {
  const { user } = useAuth();
  const role = user?.role;
  const seesAll = ['director', 'admin'].includes(role);
  const isDirector = role === 'director';
  const canUploadCompany = seesAll;

  const [tab, setTab] = useState('COMPANY');
  const [docs, setDocs] = useState([]);
  const [categories, setCategories] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [catFilter, setCatFilter] = useState('');
  const [ownerFilter, setOwnerFilter] = useState('');
  const [showArchived, setShowArchived] = useState(false);
  const [form, setForm] = useState(null); // upload / edit
  const [saving, setSaving] = useState(false);

  const load = async () => {
    setLoading(true);
    const qs = new URLSearchParams({ kind: tab, page_size: '5000' });
    const folders = tab === 'EMPLOYEE' && seesAll; // people folders filter on the page
    if (search && !folders) qs.set('search', search);
    if (catFilter && tab === 'COMPANY') qs.set('category', catFilter);
    if (showArchived) qs.set('archived', '1');
    try {
      setDocs(listOf(await api.getDocuments(`?${qs.toString()}`)));
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    api.getDocCategories().then((r) => setCategories(listOf(r))).catch(() => {});
    if (seesAll) api.getDocEmployees().then(setEmployees).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [tab, catFilter, showArchived]);

  const openUpload = () => setForm(tab === 'COMPANY'
    ? { kind: 'COMPANY', title: '', description: '', category: categories[0]?.id || '', access_role: 'ALL', file: null }
    : { kind: 'EMPLOYEE', title: '', description: '', doc_type: 'CERTIFICATE', owner_employee: isDirector ? (ownerFilter || '') : '', file: null });

  const openEdit = (d) => setForm({ id: d.id, kind: d.kind, title: d.title, description: d.description || '', category: d.category || '', access_role: d.access_role, doc_type: d.doc_type || 'OTHER' });

  const addCategory = async () => {
    const name = await ui.prompt({ title: 'New category', label: 'Category name', placeholder: 'e.g. HR Policies', required: true, confirmText: 'Add' });
    if (!name) return;
    try {
      const c = await api.createDocCategory(name);
      setCategories((list) => [...list, c].sort((a, b) => a.name.localeCompare(b.name)));
      setForm((f) => (f ? { ...f, category: c.id } : f));
      ui.toast.success(`Category "${c.name}" added.`);
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      if (form.id) {
        const data = { title: form.title, description: form.description };
        if (form.kind === 'COMPANY') Object.assign(data, { category: form.category, access_role: form.access_role });
        else data.doc_type = form.doc_type;
        await api.updateDocument(form.id, data);
        ui.toast.success('Document updated.');
      } else {
        if (!form.file) { ui.toast.error('Please choose a file.'); setSaving(false); return; }
        if (form.file.size > 10 * 1024 * 1024) { ui.toast.error('The file is larger than 10 MB.'); setSaving(false); return; }
        const fd = new FormData();
        fd.append('kind', form.kind);
        fd.append('title', form.title || form.file.name.replace(/\.[^.]+$/, ''));
        fd.append('description', form.description);
        fd.append('upload', form.file);
        if (form.kind === 'COMPANY') { fd.append('category', form.category); fd.append('access_role', form.access_role); }
        else { fd.append('doc_type', form.doc_type); if (form.owner_employee) fd.append('owner_employee', form.owner_employee); }
        await api.uploadDocument(fd);
        ui.toast.success('Document uploaded.');
      }
      setForm(null);
      load();
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const archive = async (d, yes = true) => {
    if (yes) {
      const ok = await ui.confirm({ title: 'Archive document?', message: `"${d.title}" will be hidden from everyone except the Director and Admin. Nothing is deleted; it can be restored.`, confirmText: 'Archive', danger: true });
      if (!ok) return;
    }
    try {
      await api.archiveDocument(d.id, yes);
      ui.toast.success(yes ? 'Document archived.' : 'Document restored.');
      load();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  // Permanent delete (owner, 9 Dec 2026): removes the record and the stored file. Archive stays the gentle option.
  const remove = async (d) => {
    const ok = await ui.confirm({ title: 'Delete document permanently?', message: `"${d.title}" (${d.original_name}) and its file will be deleted for everyone. This cannot be undone. To keep it but hide it, use Archive instead.`, confirmText: 'Delete', danger: true });
    if (!ok) return;
    try {
      await api.deleteDocument(d.id);
      ui.toast.success('Document deleted.');
      load();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const download = async (d) => {
    try {
      await api.downloadDocument(d.id, d.original_name);
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const canEdit = (d) => (d.kind === 'COMPANY' ? seesAll : (isDirector || d.owner_code === user?.employee_id));
  const canArchive = canEdit;
  const canDelete = (d) => canEdit(d) || user?.role === 'admin';
  const tabBtn = (id, text) => (
    <button onClick={() => { setTab(id); setSearch(''); setOwnerFilter(''); }} className={`pb-3 text-xs font-bold border-b-2 ${tab === id ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{text}</button>
  );
  const canUploadHere = tab === 'COMPANY' ? canUploadCompany : role !== 'admin';

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <FolderOpen className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">Documents</h1>
          </div>
          <p className="text-xs text-slate-500 mt-1">PDF, Word, Excel, PowerPoint, JPG/PNG, TXT/CSV up to 10 MB. Files are private: only people allowed can download them.</p>
        </div>
        <div className="flex items-center gap-2">
          {canUploadHere && (
            <button onClick={openUpload} className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-md flex items-center gap-1.5">
              <Upload className="w-4 h-4" /> Upload
            </button>
          )}
          <button onClick={load} className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200" title="Refresh">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      <div className="flex border-b border-slate-200 gap-5">
        {tabBtn('COMPANY', 'Company Documents')}
        {tabBtn('EMPLOYEE', seesAll ? 'Employee Documents' : 'My Documents')}
      </div>

      {tab === 'EMPLOYEE' && seesAll ? (
        <EmployeeFolders docs={docs} employees={employees} loading={loading} selected={ownerFilter} onSelect={setOwnerFilter}
          isDirector={isDirector} showArchived={showArchived} setShowArchived={setShowArchived}
          onUpload={openUpload} onDownload={download} onEdit={openEdit} onArchive={archive} canEdit={canEdit} onDelete={remove} canDelete={canDelete} />
      ) : (<>
      <form onSubmit={(e) => { e.preventDefault(); load(); }} className="bg-white p-3 rounded-xl border border-slate-200 shadow-sm flex flex-wrap items-center gap-2">
        <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search title or file name… (Enter)" className="px-3 py-2 text-xs border border-slate-200 rounded-lg w-full sm:w-64" />
        {tab === 'COMPANY' && (
          <select value={catFilter} onChange={(e) => setCatFilter(e.target.value)} className="px-3 py-2 text-xs border border-slate-200 rounded-lg">
            <option value="">All categories</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
        {tab === 'EMPLOYEE' && seesAll && (
          <select value={ownerFilter} onChange={(e) => setOwnerFilter(e.target.value)} className="px-3 py-2 text-xs border border-slate-200 rounded-lg">
            <option value="">All employees</option>
            {employees.map((e2) => <option key={e2.id} value={e2.id}>{e2.full_name} ({e2.employee_id})</option>)}
          </select>
        )}
        {seesAll && (
          <label className="flex items-center gap-1.5 text-xs text-slate-600 cursor-pointer">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Show archived
          </label>
        )}
      </form>

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-left text-xs min-w-[820px]">
          <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] tracking-wider">
            <tr>
              <th className="px-3 py-2.5">Document</th>
              <th className="px-3 py-2.5">{tab === 'COMPANY' ? 'Category' : 'Employee'}</th>
              <th className="px-3 py-2.5">{tab === 'COMPANY' ? 'Who can see' : 'Type'}</th>
              <th className="px-3 py-2.5">Uploaded</th>
              <th className="px-3 py-2.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {docs.length === 0 && (
              <tr><td colSpan={5} className="px-4 py-10 text-center text-slate-400">
                {loading ? 'Loading…' : tab === 'COMPANY' ? 'No company documents yet.' : seesAll ? 'No employee documents yet.' : 'You have not uploaded any documents yet.'}
              </td></tr>
            )}
            {docs.map((d) => (
              <tr key={d.id} className={d.is_archived ? 'bg-slate-50 text-slate-400' : ''}>
                <td className="px-3 py-2.5">
                  <div className="flex items-start gap-2">
                    <FileText className="w-4 h-4 text-blue-500 flex-shrink-0 mt-0.5" />
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-900">{d.title}{d.is_archived && <span className="ml-2 text-[10px] font-bold text-amber-700">ARCHIVED</span>}</div>
                      <div className="text-[11px] text-slate-500 truncate max-w-[320px]">{d.original_name} • {fmtSize(d.file_size)}</div>
                      {d.description && <div className="text-[11px] text-slate-500">{d.description}</div>}
                    </div>
                  </div>
                </td>
                <td className="px-3 py-2.5 text-slate-700">{tab === 'COMPANY' ? (d.category_name || '—') : `${d.owner_name || '—'}${d.owner_code ? ` (${d.owner_code})` : ''}`}</td>
                <td className="px-3 py-2.5 text-slate-600">
                  {tab === 'COMPANY' ? (
                    <span className="inline-flex items-center gap-1">{d.access_role === 'ADMIN' && <Lock className="w-3 h-3" />}{d.access_label}</span>
                  ) : d.doc_type_label}
                </td>
                <td className="px-3 py-2.5 text-slate-600 whitespace-nowrap">{fmtDate(d.created_at)}<div className="text-[10px] text-slate-400">{d.uploaded_by_name}</div></td>
                <td className="px-3 py-2.5 text-right whitespace-nowrap">
                  <div className="inline-flex items-center gap-1">
                    <button onClick={() => download(d)} className="px-2 py-1 rounded-md text-[11px] font-semibold bg-blue-600 hover:bg-blue-700 text-white inline-flex items-center gap-1"><Download className="w-3 h-3" /> Download</button>
                    {canEdit(d) && !d.is_archived && (
                      <button onClick={() => openEdit(d)} className="px-2 py-1 rounded-md text-[11px] font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200 inline-flex items-center gap-1"><Pencil className="w-3 h-3" /> Edit</button>
                    )}
                    {canArchive(d) && !d.is_archived && (
                      <button onClick={() => archive(d)} className="px-2 py-1 rounded-md text-[11px] font-semibold text-rose-600 hover:bg-rose-50 border border-rose-200 inline-flex items-center gap-1"><Archive className="w-3 h-3" /> Archive</button>
                    )}
                    {d.is_archived && seesAll && (
                      <button onClick={() => archive(d, false)} className="px-2 py-1 rounded-md text-[11px] font-semibold text-emerald-700 hover:bg-emerald-50 border border-emerald-200 inline-flex items-center gap-1"><RotateCcw className="w-3 h-3" /> Restore</button>
                    )}
                    {canDelete(d) && (
                      <button onClick={() => remove(d)} title="Delete permanently" className="p-1.5 rounded-md text-slate-400 hover:text-rose-700 hover:bg-rose-50 border border-transparent hover:border-rose-200"><Trash2 className="w-3.5 h-3.5" /></button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </>)}

      <Modal isOpen={!!form} onClose={() => setForm(null)} title={form?.id ? 'Edit Document' : form?.kind === 'COMPANY' ? 'Upload Company Document' : 'Upload Employee Document'}>
        {form && (
          <form onSubmit={save} className="space-y-3">
            {!form.id && (
              <div>
                <label className={label}>File *</label>
                <input type="file" accept={ACCEPT} required onChange={(e) => setForm({ ...form, file: e.target.files?.[0] || null })}
                  className="block w-full text-xs text-slate-600 file:mr-3 file:px-3 file:py-2 file:rounded-lg file:border-0 file:bg-blue-50 file:text-blue-700 file:font-bold" />
                <p className="text-[10px] text-slate-500 mt-1">PDF, Word, Excel, PowerPoint, JPG/PNG, TXT/CSV. Max 10 MB.</p>
              </div>
            )}
            <div><label className={label}>Title *</label><input className={input} required={!!form.id} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder={form.id ? '' : 'Defaults to the file name'} /></div>
            {form.kind === 'COMPANY' ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div><label className={label}>Category *</label>
                  <select required className={input} value={form.category} onChange={(e) => (e.target.value === '__new' ? addCategory() : setForm({ ...form, category: e.target.value }))}>
                    <option value="">Select…</option>
                    {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                    <option value="__new">+ Add new category…</option>
                  </select>
                </div>
                <div><label className={label}>Who can see it *</label>
                  <select className={input} value={form.access_role} onChange={(e) => setForm({ ...form, access_role: e.target.value })}>
                    {ACCESS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
                  </select>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {isDirector && !form.id && (
                  <div><label className={label}>Employee *</label>
                    <select required className={input} value={form.owner_employee} onChange={(e) => setForm({ ...form, owner_employee: e.target.value })}>
                      <option value="">Select…</option>
                      {employees.filter((x) => x.employment_status === 'ACTIVE').map((x) => <option key={x.id} value={x.id}>{x.full_name} ({x.employee_id})</option>)}
                    </select>
                  </div>
                )}
                <div><label className={label}>Type *</label>
                  <select className={input} value={form.doc_type} onChange={(e) => setForm({ ...form, doc_type: e.target.value })}>
                    {DOC_TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                  </select>
                </div>
              </div>
            )}
            <div><label className={label}>Description</label><textarea rows={2} className={input} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            {form.kind === 'EMPLOYEE' && <p className="text-[11px] text-slate-500">Employee documents are private: only this employee, the Director and the Admin can see them.</p>}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="submit" disabled={saving} className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-60 inline-flex items-center gap-1">
                {form.id ? <Pencil className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />} {saving ? 'Saving…' : form.id ? 'Save' : 'Upload'}
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

// ---------- Employee documents as people folders (owner, 9 Dec 2026: "50+ employees looks congested") ----------
const KEY_TYPES = [
  { id: 'ID_PROOF', label: 'ID proof' },
  { id: 'EDUCATION', label: 'Degree' },
  { id: 'EXPERIENCE', label: 'Experience' },
  { id: 'OFFER_LETTER', label: 'Offer letter' },
];
const TYPE_LABEL = Object.fromEntries(DOC_TYPES.map((t) => [t.id, t.label]));
const initials = (name) => (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
const AVATAR = ['bg-blue-100 text-blue-700', 'bg-emerald-100 text-emerald-700', 'bg-amber-100 text-amber-700', 'bg-violet-100 text-violet-700', 'bg-rose-100 text-rose-700', 'bg-cyan-100 text-cyan-700'];
const avatarColor = (name) => AVATAR[[...(name || '')].reduce((a, c) => a + c.charCodeAt(0), 0) % AVATAR.length];

function FileIcon({ name }) {
  const ext = (name || '').split('.').pop().toLowerCase();
  if (['jpg', 'jpeg', 'png'].includes(ext)) return <span className="w-9 h-9 rounded-lg bg-violet-50 text-violet-600 flex items-center justify-center flex-shrink-0"><ImageIcon className="w-4 h-4" /></span>;
  if (['xls', 'xlsx', 'csv'].includes(ext)) return <span className="w-9 h-9 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center flex-shrink-0"><FileSpreadsheet className="w-4 h-4" /></span>;
  if (ext === 'pdf') return <span className="w-9 h-9 rounded-lg bg-rose-50 text-rose-600 flex items-center justify-center flex-shrink-0 text-[9px] font-extrabold">PDF</span>;
  return <span className="w-9 h-9 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center flex-shrink-0"><FileText className="w-4 h-4" /></span>;
}

function EmployeeFolders({ docs, employees, loading, selected, onSelect, isDirector, showArchived, setShowArchived, onUpload, onDownload, onEdit, onArchive, canEdit, onDelete, canDelete }) {
  const [q, setQ] = useState('');
  const [show, setShow] = useState('all'); // all | has | none | noid
  const [former, setFormer] = useState(false);

  const byOwner = useMemo(() => {
    const m = {};
    docs.forEach((d) => { if (d.owner_employee) (m[d.owner_employee] = m[d.owner_employee] || []).push(d); });
    return m;
  }, [docs]);
  const live = (d) => !d.is_archived;
  const has = (id, type) => (byOwner[id] || []).some((d) => live(d) && d.doc_type === type);

  const people = employees.filter((e) => former || e.employment_status === 'ACTIVE' || (byOwner[e.id] || []).length);
  const shown = people.filter((e) => {
    const n = (byOwner[e.id] || []).filter(live).length;
    if (show === 'has' && !n) return false;
    if (show === 'none' && n) return false;
    if (show === 'noid' && has(e.id, 'ID_PROOF')) return false;
    if (!q) return true;
    const t = q.toLowerCase();
    return `${e.full_name} ${e.employee_id} ${e.designation_title || ''} ${e.department_name || ''}`.toLowerCase().includes(t)
      || (byOwner[e.id] || []).some((d) => `${d.title} ${d.original_name}`.toLowerCase().includes(t));
  });

  const total = docs.filter(live).length;
  const withDocs = people.filter((e) => (byOwner[e.id] || []).some(live)).length;
  const noId = people.filter((e) => !has(e.id, 'ID_PROOF')).length;
  const person = employees.find((e) => String(e.id) === String(selected)) || null;
  const mine = person ? (byOwner[person.id] || []) : [];
  const recent = [...docs].filter(live).sort((a, b) => (b.created_at || '').localeCompare(a.created_at || '')).slice(0, 12);

  const chip = (id, text, n) => (
    <button key={id} onClick={() => setShow(id)} className={`px-2.5 py-1 rounded-full text-[11px] font-bold border ${show === id ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-slate-600 border-slate-200 hover:border-blue-300'}`}>
      {text}{n !== undefined ? ` ${n}` : ''}
    </button>
  );

  const Row = ({ d, showOwner }) => (
    <div className={`flex items-center gap-3 p-3 rounded-xl border ${d.is_archived ? 'bg-slate-50 border-slate-100 opacity-70' : 'bg-white border-slate-200 hover:border-blue-200'}`}>
      <FileIcon name={d.original_name} />
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold text-slate-900 truncate">{d.title}{d.is_archived && <span className="ml-2 text-[10px] font-bold text-amber-700">ARCHIVED</span>}</div>
        <div className="text-[11px] text-slate-500 truncate">
          {showOwner ? <><button className="font-semibold text-blue-600 hover:underline" onClick={() => onSelect(String(d.owner_employee))}>{d.owner_name}</button> • {TYPE_LABEL[d.doc_type] || d.doc_type_label} • </> : null}
          {d.original_name} • {fmtSize(d.file_size)} • {fmtDate(d.created_at)}{d.uploaded_by_name ? ` by ${d.uploaded_by_name}` : ''}
        </div>
        {d.description && !showOwner && <div className="text-[11px] text-slate-500 mt-0.5">{d.description}</div>}
      </div>
      <div className="flex items-center gap-1 flex-shrink-0">
        <button onClick={() => onDownload(d)} title="Download" className="p-2 rounded-lg text-blue-600 hover:bg-blue-50"><Download className="w-4 h-4" /></button>
        {canEdit(d) && !d.is_archived && <button onClick={() => onEdit(d)} title="Edit" className="p-2 rounded-lg text-slate-500 hover:bg-slate-100"><Pencil className="w-4 h-4" /></button>}
        {canEdit(d) && !d.is_archived && <button onClick={() => onArchive(d)} title="Archive" className="p-2 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50"><Archive className="w-4 h-4" /></button>}
        {d.is_archived && <button onClick={() => onArchive(d, false)} title="Restore" className="p-2 rounded-lg text-emerald-600 hover:bg-emerald-50"><RotateCcw className="w-4 h-4" /></button>}
        {canDelete(d) && <button onClick={() => onDelete(d)} title="Delete permanently" className="p-2 rounded-lg text-slate-400 hover:text-rose-700 hover:bg-rose-50"><Trash2 className="w-4 h-4" /></button>}
      </div>
    </div>
  );

  // group the person's files by type, key types first
  const order = [...KEY_TYPES.map((t) => t.id), 'CERTIFICATE', 'OTHER'];
  const groups = order.map((t) => ({ type: t, items: mine.filter((d) => d.doc_type === t) }))
    .concat([{ type: '_rest', items: mine.filter((d) => !order.includes(d.doc_type)) }])
    .filter((g) => g.items.length);

  return (
    <div className="space-y-4">
      {/* Numbers */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {[
          ['People', people.length, Users, 'text-blue-600 bg-blue-50', 'all'],
          ['With documents', withDocs, CheckCircle2, 'text-emerald-600 bg-emerald-50', 'has'],
          ['No documents yet', people.length - withDocs, FolderOpen, 'text-slate-500 bg-slate-100', 'none'],
          ['ID proof missing', noId, AlertCircle, 'text-amber-600 bg-amber-50', 'noid'],
        ].map(([t, n, Icon, cls, f]) => (
          <button key={t} onClick={() => { setShow(f); onSelect(''); }} className={`bg-white rounded-xl border p-3 flex items-center gap-3 text-left hover:border-blue-300 ${show === f ? 'border-blue-400 ring-1 ring-blue-200' : 'border-slate-200'}`}>
            <span className={`w-9 h-9 rounded-lg flex items-center justify-center ${cls}`}><Icon className="w-4 h-4" /></span>
            <span><span className="block text-lg font-extrabold text-slate-900 leading-tight">{n}</span><span className="block text-[11px] text-slate-500">{t}</span></span>
          </button>
        ))}
      </div>

      <div className="flex flex-col lg:flex-row gap-4 items-start">
        {/* People list */}
        <div className={`w-full lg:w-80 flex-shrink-0 bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden ${person ? 'hidden lg:block' : ''}`}>
          <div className="p-3 border-b border-slate-100 space-y-2">
            <div className="relative">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, ID, job or file…" className="w-full pl-9 pr-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
            <div className="flex flex-wrap gap-1.5">
              {chip('all', 'All')}{chip('has', 'Has files')}{chip('none', 'No files')}{chip('noid', 'No ID proof')}
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              <label className="flex items-center gap-1.5 text-[11px] text-slate-500 cursor-pointer"><input type="checkbox" checked={former} onChange={(e) => setFormer(e.target.checked)} /> Show former staff</label>
              <label className="flex items-center gap-1.5 text-[11px] text-slate-500 cursor-pointer"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Show archived files</label>
            </div>
          </div>
          <div className="max-h-[65vh] overflow-y-auto divide-y divide-slate-50">
            {shown.length === 0 && <p className="p-6 text-center text-xs text-slate-400">{loading ? 'Loading…' : 'No one matches.'}</p>}
            {shown.map((e) => {
              const n = (byOwner[e.id] || []).filter(live).length;
              const on = String(e.id) === String(selected);
              return (
                <button key={e.id} onClick={() => onSelect(String(e.id))}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 text-left ${on ? 'bg-blue-50' : 'hover:bg-slate-50'}`}>
                  <span className={`w-9 h-9 rounded-full ${avatarColor(e.full_name)} flex items-center justify-center text-[11px] font-bold flex-shrink-0`}>{initials(e.full_name)}</span>
                  <span className="min-w-0 flex-1">
                    <span className={`block text-sm font-semibold truncate ${on ? 'text-blue-700' : 'text-slate-800'}`}>{e.full_name}{e.employment_status !== 'ACTIVE' && <span className="ml-1 text-[10px] font-normal text-slate-400">(former)</span>}</span>
                    <span className="block text-[11px] text-slate-500 truncate">{e.employee_id}{e.designation_title ? ` • ${e.designation_title}` : ''}</span>
                  </span>
                  <span className={`min-w-[1.75rem] text-center text-[11px] font-bold px-1.5 py-0.5 rounded-full ${n ? 'bg-blue-100 text-blue-700' : 'bg-slate-100 text-slate-400'}`}>{n}</span>
                </button>
              );
            })}
          </div>
          <div className="px-3 py-2 border-t border-slate-100 text-[11px] text-slate-400">{shown.length} of {people.length} people</div>
        </div>

        {/* Folder */}
        <div className={`flex-1 min-w-0 w-full ${person ? '' : 'hidden lg:block'}`}>
          {!person ? (
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm">
              <div className="px-4 py-3 border-b border-slate-100 flex items-center gap-2 text-sm font-bold text-slate-800"><Clock className="w-4 h-4 text-blue-600" /> Recently uploaded</div>
              <div className="p-3 space-y-2">
                {recent.length === 0 && <p className="p-6 text-center text-xs text-slate-400">{loading ? 'Loading…' : 'No employee documents yet.'}</p>}
                {recent.map((d) => <Row key={d.id} d={d} showOwner />)}
              </div>
              <p className="px-4 pb-4 text-[11px] text-slate-400">Pick a person on the left to see their folder.</p>
            </div>
          ) : (
            <div className="bg-white rounded-2xl border border-slate-200 shadow-sm">
              <div className="p-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <button onClick={() => onSelect('')} className="lg:hidden p-1.5 -ml-1 rounded-lg text-slate-500 hover:bg-slate-100" title="Back to people"><ChevronLeft className="w-5 h-5" /></button>
                  <span className={`w-11 h-11 rounded-full ${avatarColor(person.full_name)} flex items-center justify-center text-sm font-bold flex-shrink-0`}>{initials(person.full_name)}</span>
                  <div className="min-w-0">
                    <div className="text-base font-bold text-slate-900 truncate">{person.full_name}</div>
                    <div className="text-xs text-slate-500 truncate">{person.employee_id}{person.designation_title ? ` • ${person.designation_title}` : ''}{person.department_name ? ` • ${person.department_name}` : ''}</div>
                  </div>
                </div>
                {isDirector && person.employment_status === 'ACTIVE' && (
                  <button onClick={onUpload} className="px-3 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white inline-flex items-center gap-1.5 self-start sm:self-auto"><Upload className="w-4 h-4" /> Upload for {person.full_name.split(' ')[0]}</button>
                )}
              </div>

              {/* Checklist of key documents */}
              <div className="px-4 py-3 border-b border-slate-100 flex flex-wrap gap-2">
                {KEY_TYPES.map((t) => {
                  const ok = has(person.id, t.id);
                  return (
                    <span key={t.id} className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold border ${ok ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-white text-slate-400 border-dashed border-slate-300'}`}>
                      {ok ? <CheckCircle2 className="w-3.5 h-3.5" /> : <AlertCircle className="w-3.5 h-3.5" />} {t.label}{ok ? '' : ' missing'}
                    </span>
                  );
                })}
              </div>

              <div className="p-4 space-y-4">
                {groups.length === 0 && (
                  <div className="py-10 text-center">
                    <FolderOpen className="w-10 h-10 mx-auto text-slate-300" />
                    <p className="mt-2 text-sm font-semibold text-slate-600">No documents for {person.full_name} yet.</p>
                  </div>
                )}
                {groups.map((g) => (
                  <div key={g.type}>
                    <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500 mb-2">{g.type === '_rest' ? 'Other' : TYPE_LABEL[g.type]} <span className="text-slate-400">({g.items.length})</span></div>
                    <div className="space-y-2">{g.items.map((d) => <Row key={d.id} d={d} />)}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
