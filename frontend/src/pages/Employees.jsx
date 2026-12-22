import React, { useState, useEffect } from 'react';
import TimeInput from '../components/TimeInput';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import { useAuth } from '../context/AuthContext';
import Modal from '../components/Modal';
import { Building2, Search, Plus, Mail, RefreshCw, Pencil, Send, Eye, Link2, Copy, Upload, Download, Phone, CalendarDays, Clock, UserRound, HeartPulse, Droplet, Trash2 } from 'lucide-react';
import { niceDate, ampm } from '../utils/dates';

// Access (owner decision, 21 Nov 2026): Director adds/edits; Admin views all details;
// others see a basic directory. Every add/edit emails the employee about their login.

const ROLES = [
  { id: 'director', label: 'Director' },
  { id: 'admin', label: 'Admin' },
  { id: 'manager', label: 'Manager / Team Lead' },
  { id: 'trainer', label: 'Trainer' },
  { id: 'receptionist', label: 'Receptionist' },
  { id: 'intern', label: 'Intern' },
];
const STATUSES = [
  { id: 'ACTIVE', label: 'Active', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  { id: 'INACTIVE', label: 'Inactive', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  { id: 'RESIGNED', label: 'Resigned', cls: 'bg-slate-100 text-slate-500 border-slate-200' },
];
const input = 'w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500';
const label = 'block text-xs font-bold text-slate-700 mb-1';
const listOf = (r) => (r && r.results) || r || [];
const today = () => new Date().toLocaleDateString('en-CA');
const ID_PREFIX = 'AKSKL';

// Same rule as the server: the emergency contact must not be the employee's own name or phone number.
const plainName = (t) => (t || '').replace(/\(.*?\)/g, '').replace(/[\s.]+/g, ' ').trim().toLowerCase();
const lastDigits = (t) => { const d = (t || '').replace(/\D/g, ''); return d.length >= 9 ? d.slice(-10) : ''; };
const ownEmergency = (f) => ({
  name: !!plainName(f.emergency_contact_name) && plainName(f.emergency_contact_name) === plainName(f.full_name),
  phone: !!lastDigits(f.emergency_contact_phone) && lastDigits(f.emergency_contact_phone) === lastDigits(f.phone),
});
// Split "AKSKL02006" into the editable number "02006"; other (old) IDs stay as full text.
const idNumber = (id) => (id && id.toUpperCase().startsWith(ID_PREFIX) ? id.slice(ID_PREFIX.length) : null);

function StatusPill({ status }) {
  const s = STATUSES.find((x) => x.id === status);
  if (!s) return null;
  return <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${s.cls}`}>{s.label}</span>;
}

// '09:30:00' -> '9:30 AM'
const fmtTime = (t) => ampm(t);

export default function Employees() {
  const { user, isDirector } = useAuth();
  const isAdmin = user?.role === 'admin';
  // 9 Dec 2026 (owner): the Admin adds the Director; the Director adds everyone else (never the Admin).
  const canEdit = isDirector || isAdmin;
  const canEditEmp = (emp) => (isDirector ? emp.user_role !== 'admin'
    : isAdmin ? true : false);
  // 9 Dec 2026 (owner): Intern is no longer offered; someone who already is an Intern keeps it until changed.
  const roleChoices = (f) => ROLES.filter((r) => (f?.id && f.email === user?.email) ? r.id === f.role
    : r.id !== 'admin' && (r.id !== 'intern' || (f?.id && f._originalRole === 'intern')));
  const seesAll = ['director', 'admin'].includes(user?.role);
  // 17 Dec 2026 (owner): delete staff for good. Never yourself or an Admin.
  const canDeleteEmp = (emp) => canEditEmp(emp) && emp.user !== user?.id && emp.user_role !== 'admin';
  const deleteEmp = async (emp) => {
    let check;
    try { check = await api.employeeDeleteCheck(emp.id); } catch (err) { ui.toast.error(err.message); return; }
    if (!check.can_delete) {
      await ui.alert({
        title: `${emp.full_name} can't be deleted`,
        message: `${emp.full_name} has ${check.blocks.join(' and ')}. Deleting would erase that history.\n\nInstead, press Edit and set the status to Resigned (or Inactive). Their login stops at once and the history is kept.`,
      });
      return;
    }
    const also = check.warnings.length ? `\n\nAlso:\n• ${check.warnings.join('\n• ')}` : '';
    const typed = await ui.prompt({
      title: `Delete ${emp.full_name}?`,
      message: `This removes ${emp.full_name} and their login for good, with all their records: attendance, leave, daily reports, salary details and their documents. It cannot be undone.${also}\n\nTo keep their history, Edit them and set the status to Resigned instead.\n\nType their Employee ID (${emp.employee_id}) to confirm.`,
      matchText: emp.employee_id, required: true, danger: true, confirmText: 'Delete for good',
    });
    if (typed == null) return;
    try {
      await api.deleteEmployee(emp.id, typed);
      ui.toast.success(`${emp.full_name} was deleted.`);
      setViewing(null);
      loadOrgData();
    } catch (err) { ui.toast.error(err.message); }
  };

  const [employees, setEmployees] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [designations, setDesignations] = useState([]);
  const [customRoles, setCustomRoles] = useState([]);   // 18 Dec 2026: roles added on the form
  const [newRole, setNewRole] = useState(null);         // { name, base_role } while adding one
  const [rolesOpen, setRolesOpen] = useState(false);    // "Manage roles" window
  const [search, setSearch] = useState('');
  const [selectedDept, setSelectedDept] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ACTIVE');
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(null);      // add/edit
  const [viewing, setViewing] = useState(null); // details
  const [saving, setSaving] = useState(false);
  const [linkInfo, setLinkInfo] = useState(null); // { name, email, link, detail }

  // While real email is not set up, the Director copies the set-password link and sends it by hand.
  const showLoginLink = async (emp, quiet = false) => {
    try {
      const res = await api.getEmployeeLoginLink(emp.id);
      setLinkInfo({ name: emp.full_name, ...res });
    } catch (err) {
      // Once real email is set up the server refuses hand-made links: email the link instead.
      if (/email is set up/i.test(err.message || '')) { if (!quiet) resendInvite(emp); return; }
      if (!quiet) ui.toast.error(err.message);
    }
  };

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(linkInfo.link);
      ui.toast.success('Link copied. Send it only to ' + linkInfo.name + '.');
    } catch {
      ui.toast.info('Select the link and copy it (Ctrl+C).');
    }
  };

  useEffect(() => { loadOrgData(); }, []);
  useEffect(() => { if (!form) setNewRole(null); }, [form]);

  const loadOrgData = async () => {
    try {
      setLoading(true);
      const [empRes, deptRes, desRes, crRes] = await Promise.all([
        api.getEmployees().catch(() => ({ results: [] })),
        api.getDepartments().catch(() => ({ results: [] })),
        api.getDesignations().catch(() => ({ results: [] })),
        seesAll ? api.getCustomRoles().catch(() => ({ results: [] })) : Promise.resolve({ results: [] }),
      ]);
      setCustomRoles(listOf(crRes));
      setEmployees(listOf(empRes));
      setDepartments(listOf(deptRes));
      setDesignations(listOf(desRes));
    } finally {
      setLoading(false);
    }
  };

  const openAdd = async () => {
    let nextId = '';
    try { nextId = (await api.getNextEmployeeId()).employee_id; } catch { /* server fills it in */ }
    setForm({
      employee_id: idNumber(nextId) ?? '', _prefixed: true, full_name: '', email: '', phone: '', role: '', date_of_joining: today(),
      department: '', designation: '', reporting_manager: '', employment_status: 'ACTIVE',
      emergency_contact_name: '', emergency_contact_phone: '', blood_group: '', skills: '', bio: '',
      work_start: '09:30', work_end: '17:00', _files: [],
    });
  };

  const openEdit = (emp) => setForm({
    id: emp.id, employee_id: idNumber(emp.employee_id) ?? emp.employee_id, _prefixed: idNumber(emp.employee_id) !== null, full_name: emp.full_name, email: emp.email, phone: emp.phone || '',
    role: emp.custom_role && customRoles.some((c) => c.id === emp.custom_role && c.base_role === emp.user_role) ? `c${emp.custom_role}` : (emp.user_role || ''), date_of_joining: emp.date_of_joining, department: emp.department || '',
    designation: emp.designation || '', reporting_manager: emp.reporting_manager || '',
    employment_status: emp.employment_status, last_working_day: emp.last_working_day || '', emergency_contact_name: emp.emergency_contact_name || '', emergency_contact_phone: emp.emergency_contact_phone || '', blood_group: emp.blood_group || '', work_start: (emp.work_start || '09:30').slice(0, 5), work_end: (emp.work_end || '17:00').slice(0, 5), _files: [],
    skills: emp.skills || '', bio: emp.bio || '', _originalEmail: emp.email, _originalRole: emp.user_role || '', _originalStatus: emp.employment_status,
  });

  const save = async (e) => {
    e.preventDefault();
    const { id, _originalEmail, _originalStatus, _prefixed, _files, ...f } = form;
    if (!f.emergency_contact_name.trim() || !f.emergency_contact_phone.trim()) { ui.toast.error('Emergency contact name and number are required.'); return; }
    const own = ownEmergency(f);
    if (own.name || own.phone) { ui.toast.error(`The emergency contact can't be the employee themselves: their own ${own.name && own.phone ? 'name and number were' : own.name ? 'name was' : 'number was'} entered.`); return; }
    if (!f.work_start || !f.work_end || f.work_end <= f.work_start) { ui.toast.error('Working hours: the Out time must be after the In time.'); return; }
    if (_prefixed) {
      const num = (f.employee_id || '').trim();
      if (num && !/^\d{1,5}$/.test(num)) { ui.toast.error('Employee ID: type only the number after AKSKL (up to 5 digits).'); return; }
      f.employee_id = num ? `${ID_PREFIX}${num.padStart(5, '0')}` : '';
    }
    if (id && f.employment_status !== 'ACTIVE' && _originalStatus === 'ACTIVE') {
      const ok = await ui.confirm({
        title: `Mark ${f.full_name} as ${STATUSES.find((s) => s.id === f.employment_status)?.label}?`,
        message: 'Their login will stop working immediately and they will be logged out. The record is kept, nothing is deleted.\n\nRemember to reassign their open tasks, classes and batches.',
        confirmText: 'Yes, block login', danger: true,
      });
      if (!ok) return;
    }
    // A role added on the form ("c<id>") works like its base role.
    const cr = /^c\d+$/.test(f.role || '') ? customRoles.find((c) => `c${c.id}` === f.role) : null;
    const data = {
      ...f,
      role: cr ? cr.base_role : f.role, custom_role: cr ? cr.id : null,
      department: f.department || null, designation: f.designation || null,
      reporting_manager: f.reporting_manager || null,
      last_working_day: f.last_working_day || null,
    };
    setSaving(true);
    try {
      const res = id ? await api.updateEmployee(id, data) : await api.createEmployee(data);
      const failed = await uploadEmployeeFiles(res.id, _files || []);
      if (failed.length) ui.toast.error(`Saved, but ${failed.length} file(s) could not be uploaded: ${failed.join('; ')}`);
      else if ((_files || []).length) ui.toast.success(`${_files.length} document(s) uploaded.`);
      setForm(null);
      if (res.email_warning) ui.toast.error(res.email_warning);
      else if (!id) {
        ui.toast.success(`${res.full_name} added (${res.employee_id}).`);
        showLoginLink(res, true); // until email is set up, show the link to pass on
      }
      else if (f.email !== _originalEmail) ui.toast.success(`Saved. A new login email was sent to ${res.email}.`);
      else ui.toast.success(f.employment_status === 'ACTIVE' ? 'Saved. The employee was emailed about the change.' : 'Saved. Login blocked.');
      loadOrgData();
    } catch (err) {
      ui.toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  // "+ Add new role…" (owner, 18 Dec 2026): a name + which existing role it works like.
  const addRole = async () => {
    const name = (newRole?.name || '').trim();
    if (!name || !newRole?.base_role) { ui.toast.error('Type the role name and choose what it works like.'); return; }
    try {
      const r = await api.createCustomRole({ name, base_role: newRole.base_role });
      setCustomRoles((list) => [...list, r].sort((a, b) => a.name.localeCompare(b.name)));
      setForm((f) => ({ ...f, role: `c${r.id}` }));
      setNewRole(null);
      ui.toast.success(`Role "${r.name}" added. It works like ${r.base_role_label}.`);
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  // "+ Add new…" in the Designation / Department lists (Director).
  const addDesignation = async () => {
    const title = await ui.prompt({
      title: 'New designation',
      message: 'The job title shown for this person, e.g. "Python Trainer", "AI/ML Trainer", "Front Office Executive". The Role still decides what they can do in WorkHub.',
      label: 'Designation', placeholder: 'e.g. Python Full Stack Trainer', required: true, confirmText: 'Add Designation',
    });
    if (!title) return;
    try {
      const d = await api.createDesignation({ title, department: form.department || null });
      setDesignations((list) => [...list, d].sort((a, b) => a.title.localeCompare(b.title)));
      setForm((f) => ({ ...f, designation: d.id }));
      ui.toast.success(`Designation "${d.title}" added.`);
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const addDepartment = async () => {
    const name = await ui.prompt({
      title: 'New department', label: 'Department name', placeholder: 'e.g. Front Office', required: true, confirmText: 'Add Department',
    });
    if (!name) return;
    try {
      const d = await api.createDepartment({ name });
      setDepartments((list) => [...list, d].sort((a, b) => a.name.localeCompare(b.name)));
      setForm((f) => ({ ...f, department: d.id, designation: '' }));
      ui.toast.success(`Department "${d.name}" added.`);
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const resendInvite = async (emp) => {
    const ok = await ui.confirm({
      title: 'Send login email?',
      message: `${emp.full_name} will get a new "set your password" link at ${emp.email}. Any earlier link stops working once they set a password.`,
      confirmText: 'Send Email',
    });
    if (!ok) return;
    try {
      const res = await api.sendEmployeeInvite(emp.id);
      ui.toast.success(res.detail);
      loadOrgData();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const filtered = employees.filter((emp) => {
    const q = search.toLowerCase();
    const matchSearch = !q || [emp.full_name, emp.employee_id, emp.email, emp.skills].some((v) => v?.toLowerCase().includes(q));
    const matchDept = selectedDept === 'ALL' || emp.department_name === selectedDept;
    const matchStatus = !seesAll || statusFilter === 'ALL' || emp.employment_status === statusFilter;
    return matchSearch && matchDept && matchStatus;
  });

  const filteredDesignations = form?.department
    ? designations.filter((d) => !d.department || String(d.department) === String(form.department))
    : designations;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <Building2 className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">People & Directory</h1>
            {!canEdit && seesAll && <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-semibold border border-slate-200">View only</span>}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            {isAdmin
              ? 'You can add and edit employees of every role. Each new employee gets an email to set their own password.'
              : canEdit
              ? 'Add and edit employees. Each new employee gets an email to set their own password.'
              : seesAll ? 'All employee details. Changes are made by the Director.' : 'AgenticX team directory.'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canEdit && (
            <button onClick={() => setRolesOpen(true)} className="px-3 py-2 rounded-xl text-xs font-semibold text-slate-700 bg-white hover:bg-slate-50 border border-slate-200" title="Edit or delete added roles, departments and designations">
              Manage lists
            </button>
          )}
          {canEdit && (
            <button onClick={openAdd} className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-md shadow-blue-900/30 flex items-center gap-1.5">
              <Plus className="w-4 h-4" /> Add Employee
            </button>
          )}
          <button onClick={loadOrgData} className="p-2 rounded-xl text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200" title="Refresh">
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-sm">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input type="text" placeholder="Search by name, ID, email or skill…" value={search} onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500" />
        </div>
        <div className="flex items-center gap-2">
          {seesAll && (
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-slate-50 font-medium">
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
              <option value="RESIGNED">Resigned</option>
              <option value="ALL">All statuses</option>
            </select>
          )}
          <select value={selectedDept} onChange={(e) => setSelectedDept(e.target.value)} className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-slate-50 font-medium">
            <option value="ALL">All Departments</option>
            {departments.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
          </select>
        </div>
      </div>

      {/* Cards */}
      {filtered.length === 0 && (
        <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-xs text-slate-500">{loading ? 'Loading…' : 'No employees match.'}</div>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {filtered.map((emp) => (
          <div key={emp.id} className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm hover:shadow-md transition-all flex flex-col gap-4">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-11 h-11 rounded-xl bg-gradient-to-tr from-blue-700 via-blue-600 to-cyan-500 text-white flex items-center justify-center font-bold text-sm shadow-sm flex-shrink-0">
                  {emp.full_name?.[0] || '?'}
                </div>
                <div className="min-w-0">
                  <h3 className="text-sm font-bold text-slate-900 truncate">{emp.full_name}</h3>
                  <p className="text-[11px] font-mono text-blue-600 font-semibold">{emp.employee_id}</p>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                {emp.role_label && <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200">{emp.role_label}</span>}
                <StatusPill status={emp.employment_status} />
              </div>
            </div>

            <div className="space-y-1.5 text-xs text-slate-600 pt-2 border-t border-slate-100">
              <div className="flex justify-between gap-2"><span className="text-slate-400">Designation:</span><strong className="text-slate-800 text-right">{emp.designation_title || '—'}</strong></div>
              <div className="flex justify-between gap-2"><span className="text-slate-400">Department:</span><span className="text-slate-700 font-medium text-right">{emp.department_name || '—'}</span></div>
              {seesAll && <div className="flex justify-between gap-2"><span className="text-slate-400">Reporting to:</span><span className="text-slate-700 text-right">{emp.reporting_manager_name || '—'}</span></div>}
              {seesAll && emp.phone && <div className="flex justify-between gap-2"><span className="text-slate-400">Phone:</span><span className="text-slate-700">{emp.phone}</span></div>}
              {seesAll && emp.login_status && (
                <div className="flex justify-between gap-2"><span className="text-slate-400">Login:</span>
                  <span className={`text-right font-semibold ${emp.login_status === 'Active' ? 'text-emerald-600' : emp.login_status === 'Blocked' ? 'text-rose-600' : 'text-amber-600'}`}>{emp.login_status}</span>
                </div>
              )}
            </div>

            <div className="mt-auto pt-3 border-t border-slate-100 flex items-center justify-between gap-2 text-xs text-slate-500">
              <span className="flex items-center gap-1 min-w-0"><Mail className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" /><span className="truncate">{emp.email}</span></span>
              <div className="flex items-center gap-3 flex-shrink-0">
                {seesAll && !(isDirector && emp.user_role === 'admin') && <button onClick={() => setViewing(emp)} className="text-slate-600 font-semibold hover:underline flex items-center gap-1"><Eye className="w-3 h-3" /> Details</button>}
                {canEditEmp(emp) && <button onClick={() => openEdit(emp)} className="text-blue-600 font-semibold hover:underline flex items-center gap-1"><Pencil className="w-3 h-3" /> Edit</button>}
                {canEditEmp(emp) && emp.employment_status === 'ACTIVE' && emp.login_status !== 'Active' && emp.user !== user?.id && (
                  <button onClick={() => showLoginLink(emp)} className="text-amber-600 font-semibold hover:underline flex items-center gap-1" title="Get the set-password link to send by WhatsApp etc."><Link2 className="w-3 h-3" /> Login link</button>
                )}
                {canDeleteEmp(emp) && <button onClick={() => deleteEmp(emp)} className="text-rose-600 font-semibold hover:underline flex items-center gap-1" title="Delete this person for good"><Trash2 className="w-3 h-3" /> Delete</button>}
              </div>
            </div>
            {canEditEmp(emp) && emp.employment_status === 'ACTIVE' && emp.login_status === 'Active' && emp.user !== user?.id && (
              <button onClick={() => showLoginLink(emp)} className="-mt-2 text-[11px] text-slate-400 hover:text-amber-600 text-left">Forgot password? Get a new set-password link</button>
            )}
          </div>
        ))}
      </div>

      {/* Login link (Director, while email is not set up) */}
      <Modal isOpen={!!linkInfo} onClose={() => setLinkInfo(null)} title={linkInfo ? `Login link for ${linkInfo.name}` : ''} maxWidth="max-w-lg">
        {linkInfo && (
          <div className="space-y-3 text-xs">
            <p className="text-slate-600">Email sending is not set up yet, so send this link to <strong>{linkInfo.name}</strong> yourself (for example on WhatsApp). They open it, choose a password, then log in with <strong>{linkInfo.email}</strong>.</p>
            <div className="flex gap-2">
              <input readOnly value={linkInfo.link} onFocus={(e) => e.target.select()} className="flex-1 px-3 py-2 text-[11px] font-mono border border-slate-200 rounded-lg bg-slate-50" />
              <button onClick={copyLink} className="px-3 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-bold flex items-center gap-1"><Copy className="w-3.5 h-3.5" /> Copy</button>
            </div>
            <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-2">{linkInfo.detail} Anyone with this link can set the password, so don't share it in groups.</p>
            <div className="flex justify-end"><button onClick={() => setLinkInfo(null)} className="px-4 py-2 font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Done</button></div>
          </div>
        )}
      </Modal>

      {/* Details (Director/Admin): profile view (owner, 9 Dec 2026: "details pop up box better, standard way") */}
      <Modal isOpen={!!viewing} onClose={() => setViewing(null)} title="Employee details" maxWidth="max-w-3xl">
        {viewing && (
          <EmployeeProfile
            emp={viewing}
            showDocs={seesAll || viewing.email === user?.email}
            canEdit={canEditEmp(viewing)}
            canLink={canEditEmp(viewing) && viewing.employment_status === 'ACTIVE' && viewing.user !== user?.id}
            onEdit={() => { const v = viewing; setViewing(null); openEdit(v); }}
            onLink={() => showLoginLink(viewing)}
          />
        )}
      </Modal>

      {/* Add / Edit (Director) */}

      <Modal isOpen={!!form} onClose={() => setForm(null)} title={form?.id ? `Edit ${form.full_name}` : 'Add Employee'} maxWidth="max-w-3xl">
        {form && (
          <form onSubmit={save} className="space-y-4">
            <p className="text-[11px] text-slate-500 p-2.5 rounded-lg bg-blue-50 border border-blue-100">
              {form.id
                ? 'Saving emails the employee a short note about what changed. Changing the login email sends a new set-password link to the new address.'
                : 'Saving creates the login and emails the employee a link to set their own password (valid 3 days). No password is shared.'}
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-2"><label className={label}>Full Name *</label><input required className={input} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></div>
              <div><label className={label}>Employee ID</label>
                {form._prefixed ? (
                  <div className="flex">
                    <span className="px-3 py-2 text-xs font-bold font-mono text-slate-600 bg-slate-100 border border-r-0 border-slate-200 rounded-l-lg select-none">{ID_PREFIX}</span>
                    <input className="w-full px-3 py-2 text-xs font-mono border border-slate-200 rounded-r-lg focus:ring-2 focus:ring-blue-500"
                      inputMode="numeric" maxLength={5} value={form.employee_id}
                      onChange={(e) => setForm({ ...form, employee_id: e.target.value.replace(/\D/g, '') })}
                      placeholder="02006" title="Filled in automatically with the next number; you can change it" />
                  </div>
                ) : (
                  <input className={input} value={form.employee_id} onChange={(e) => setForm({ ...form, employee_id: e.target.value })} />
                )}
              </div>
              <div className="sm:col-span-2"><label className={label}>Login Email *</label><input required type="email" className={input} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="name@example.com" /></div>
              <div><label className={label}>Phone</label><input className={input} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+91 94960 00000" /></div>
              <div><label className={label}>Role *<button type="button" onClick={() => setRolesOpen('roles')} className="float-right text-[11px] font-semibold text-blue-600 hover:underline">Edit list</button></label>
                <select required className={input} value={form.role} disabled={form.id && form.email === user?.email}
                  onChange={(e) => (e.target.value === '__new' ? setNewRole({ name: '', base_role: '' }) : setForm({ ...form, role: e.target.value }))}>
                  <option value="">Select…</option>
                  {roleChoices(form).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                  {!(form.id && form.email === user?.email) && customRoles.filter((c) => c.is_active || form.role === `c${c.id}`).length > 0 && (
                    <optgroup label="Added roles">
                      {customRoles.filter((c) => c.is_active || form.role === `c${c.id}`).map((c) => <option key={c.id} value={`c${c.id}`}>{c.name} (works like {c.base_role_label}){c.is_active ? '' : ' (hidden)'}</option>)}
                    </optgroup>
                  )}
                  {!(form.id && form.email === user?.email) && <option value="__new">+ Add new role…</option>}
                </select>
                {newRole && (
                  <div className="mt-2 p-2.5 rounded-lg border border-blue-200 bg-blue-50 space-y-2">
                    <p className="text-[11px] text-slate-600">The new role gets the same access as the role it works like.</p>
                    <input autoFocus className={input} placeholder="Role name, e.g. Accountant" value={newRole.name}
                      onChange={(e) => setNewRole({ ...newRole, name: e.target.value })} />
                    <select className={input} value={newRole.base_role} onChange={(e) => setNewRole({ ...newRole, base_role: e.target.value })}>
                      <option value="">Works like…</option>
                      {ROLES.filter((r) => ['manager', 'trainer', 'receptionist'].includes(r.id)).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                    </select>
                    <div className="flex justify-end gap-2">
                      <button type="button" onClick={() => setNewRole(null)} className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 bg-white border border-slate-200">Cancel</button>
                      <button type="button" onClick={addRole} className="px-3 py-1.5 rounded-lg text-xs font-bold text-white bg-blue-600 hover:bg-blue-700">Add role</button>
                    </div>
                  </div>
                )}
              </div>
              <div><label className={label}>Joining Date *</label><input required type="date" className={input} value={form.date_of_joining} onChange={(e) => setForm({ ...form, date_of_joining: e.target.value })} /></div>
              <div><label className={label}>Status</label>
                <select className={input} value={form.employment_status} onChange={(e) => setForm({ ...form, employment_status: e.target.value })} disabled={form.id && form.email === user?.email}>
                  {STATUSES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </div>
              {form.id && (form.employment_status !== 'ACTIVE' || form.last_working_day) && (
                <div><label className={label}>Last working day</label>
                  <input type="date" className={input} value={form.last_working_day || ''} onChange={(e) => setForm({ ...form, last_working_day: e.target.value })} />
                  <p className="text-[10px] text-slate-500 mt-1">Salary is paid up to this day. Left empty, today is used.</p>
                </div>
              )}
              <div><label className={label}>Department<button type="button" onClick={() => setRolesOpen('departments')} className="float-right text-[11px] font-semibold text-blue-600 hover:underline">Edit list</button></label>
                <select className={input} value={form.department} onChange={(e) => {
                  if (e.target.value === '__new') return addDepartment();
                  const dep = e.target.value;
                  const des = designations.find((d) => String(d.id) === String(form.designation));
                  // A designation of another department is cleared when the department changes (21 Dec 2026).
                  const fits = !des || !des.department || !dep || String(des.department) === String(dep);
                  setForm({ ...form, department: dep, designation: fits ? form.designation : '' });
                }}>
                  <option value="">—</option>
                  {departments.filter((d) => d.is_active !== false || String(d.id) === String(form.department)).map((d) => <option key={d.id} value={d.id}>{d.name}{d.is_active === false ? ' (hidden)' : ''}</option>)}
                  <option value="__new">+ Add new department…</option>
                </select>
              </div>
              <div><label className={label}>Designation<button type="button" onClick={() => setRolesOpen('designations')} className="float-right text-[11px] font-semibold text-blue-600 hover:underline">Edit list</button></label>
                <select className={input} value={form.designation} onChange={(e) => (e.target.value === '__new' ? addDesignation() : setForm({ ...form, designation: e.target.value }))}>
                  <option value="">—</option>
                  {filteredDesignations.filter((d) => d.is_active !== false || String(d.id) === String(form.designation)).map((d) => <option key={d.id} value={d.id}>{d.title}{d.is_active === false ? ' (hidden)' : ''}</option>)}
                  <option value="__new">+ Add new designation…</option>
                </select>
                <p className="text-[10px] text-slate-400 mt-0.5">Job title, e.g. Python Trainer. Role decides access.</p>
              </div>
              <div><label className={label}>Reporting Manager</label>
                <select className={input} value={form.reporting_manager} onChange={(e) => setForm({ ...form, reporting_manager: e.target.value })}>
                  <option value="">—</option>
                  {employees.filter((x) => x.id !== form.id && (x.employment_status === 'ACTIVE' || String(x.id) === String(form.reporting_manager))).map((x) => <option key={x.id} value={x.id}>{x.full_name}{x.employment_status !== 'ACTIVE' ? ' (no longer active)' : ''}</option>)}
                </select>
              </div>
              <div className="sm:col-span-2 min-w-0"><label className={label}>Working hours *</label>
                <div className="flex flex-col sm:flex-row sm:items-center gap-2 max-w-lg">
                  <TimeInput required ariaLabel="In time" className="min-w-0 flex-1" value={form.work_start} onChange={(v) => setForm({ ...form, work_start: v })} />
                  <span className="text-xs text-slate-400">to</span>
                  <TimeInput required ariaLabel="Out time" className="min-w-0 flex-1" value={form.work_end} onChange={(v) => setForm({ ...form, work_end: v })} />
                </div>
                <p className="text-[10px] text-slate-400 mt-0.5">In and out time. Late and leaving early are checked against these.</p>
              </div>
              <div><label className={label}>Blood Group</label>
                <select className={input} value={form.blood_group} onChange={(e) => setForm({ ...form, blood_group: e.target.value })}>
                  <option value="">Not specified</option>
                  {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
              </div>
              <div><label className={label}>Emergency Contact Name *</label><input required className={`${input} ${ownEmergency(form).name ? 'border-red-400 bg-red-50' : ''}`} value={form.emergency_contact_name} onChange={(e) => setForm({ ...form, emergency_contact_name: e.target.value })} placeholder="e.g. Rahul (Brother)" />
                {ownEmergency(form).name && <p className="mt-1 text-xs text-red-600">⚠ This is the employee's own name. Give someone else (e.g. a family member).</p>}</div>
              <div><label className={label}>Emergency Contact Number *</label><input required type="tel" className={`${input} ${ownEmergency(form).phone ? 'border-red-400 bg-red-50' : ''}`} value={form.emergency_contact_phone} onChange={(e) => setForm({ ...form, emergency_contact_phone: e.target.value })} placeholder="e.g. 9847012345" />
                {ownEmergency(form).phone && <p className="mt-1 text-xs text-red-600">⚠ This is the employee's own phone number. Give a different person's number.</p>}</div>
              <div className="sm:col-span-3"><label className={label}>Skills</label><input className={input} value={form.skills} onChange={(e) => setForm({ ...form, skills: e.target.value })} placeholder="Comma separated, e.g. Python, Excel" /></div>
              <div className="sm:col-span-3"><label className={label}>Bio / Notes</label><textarea rows={2} className={input} value={form.bio} onChange={(e) => setForm({ ...form, bio: e.target.value })} /></div>
            </div>
            <div className="p-3 rounded-xl border border-slate-200 bg-slate-50/60 space-y-3">
              <div>
                <div className="text-xs font-bold text-slate-800">Degree & experience documents</div>
                <p className="text-[11px] text-slate-500">PDF, Word or photo (JPG/PNG), up to 10 MB each. Stored privately: only this employee, the Director and the Admin can open them.</p>
              </div>
              {form.id && <QualificationDocs employeeId={form.id} compact />}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {[['EDUCATION', 'Degree / education certificate'], ['EXPERIENCE', 'Experience certificate']].map(([type, text]) => (
                  <label key={type} className="flex items-center gap-2 p-2.5 rounded-lg border border-dashed border-slate-300 bg-white hover:border-blue-400 cursor-pointer text-xs text-slate-700">
                    <Upload className="w-4 h-4 text-blue-600 flex-shrink-0" />
                    <span className="font-semibold">Add {text.toLowerCase()}</span>
                    <input type="file" multiple accept={DOC_ACCEPT} className="hidden" onChange={(e) => {
                      const picked = [...e.target.files].map((file) => ({ file, type }));
                      e.target.value = '';
                      const big = picked.filter((p) => p.file.size > 10 * 1024 * 1024);
                      if (big.length) ui.toast.error(`Too large (max 10 MB): ${big.map((b) => b.file.name).join(', ')}`);
                      setForm((f) => ({ ...f, _files: [...(f._files || []), ...picked.filter((p) => p.file.size <= 10 * 1024 * 1024)] }));
                    }} />
                  </label>
                ))}
              </div>
              {(form._files || []).length > 0 && (
                <ul className="space-y-1">
                  {form._files.map((p, i) => (
                    <li key={`${p.file.name}-${i}`} className="flex items-center justify-between gap-2 text-[11px] bg-white border border-slate-200 rounded-lg px-2.5 py-1.5">
                      <span className="truncate"><span className="font-semibold text-slate-700">{p.type === 'EDUCATION' ? 'Degree' : 'Experience'}:</span> {p.file.name}</span>
                      <button type="button" onClick={() => setForm((f) => ({ ...f, _files: f._files.filter((_, j) => j !== i) }))} className="text-rose-600 hover:underline flex-shrink-0">Remove</button>
                    </li>
                  ))}
                  <li className="text-[10px] text-slate-400">These upload when you press the save button below.</li>
                </ul>
              )}
            </div>
            {form.id && form.email === user?.email && <p className="text-[11px] text-slate-500">You can't change your own role or status.</p>}
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
              <button type="button" onClick={() => setForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="submit" disabled={saving} className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-60">
                {saving ? 'Saving…' : form.id ? 'Save & Notify' : 'Add & Send Login Email'}
              </button>
            </div>
          </form>
        )}
      </Modal>

      <Modal isOpen={rolesOpen} onClose={() => setRolesOpen(false)} title="Manage lists" maxWidth="max-w-2xl">
        {rolesOpen && (
          <ManageLists roles={customRoles} departments={departments} designations={designations} employees={employees}
            onChanged={loadOrgData} startTab={typeof rolesOpen === 'string' ? rolesOpen : 'roles'} />
        )}
      </Modal>
    </div>
  );
}

// ---- Degree / experience documents (28 Nov 2026) ----
// Stored with the Documents module as private employee documents (doc type EDUCATION / EXPERIENCE).
const DOC_ACCEPT = '.pdf,.doc,.docx,.jpg,.jpeg,.png';

async function uploadEmployeeFiles(employeeId, files) {
  const failed = [];
  for (const { file, type } of files) {
    const fd = new FormData();
    fd.append('kind', 'EMPLOYEE');
    fd.append('owner_employee', employeeId);
    fd.append('doc_type', type);
    fd.append('title', `${type === 'EDUCATION' ? 'Degree' : 'Experience'} - ${file.name.replace(/\.[^.]+$/, '')}`);
    fd.append('upload', file);
    try { await api.uploadDocument(fd); } catch (err) { failed.push(`${file.name} (${err.message})`); }
  }
  return failed;
}

// ---------------------------------------------------------------- profile (details window)
const LOGIN_STYLE = {
  Active: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Blocked: 'bg-rose-50 text-rose-700 border-rose-200',
};

// '2026-11-21' -> '2 years 3 months' / '3 months' / '12 days'
function tenure(iso) {
  if (!iso) return '';
  const from = new Date(`${iso}T00:00:00`);
  const now = new Date();
  if (from > now) return 'Starts soon';
  let months = (now.getFullYear() - from.getFullYear()) * 12 + now.getMonth() - from.getMonth();
  if (now.getDate() < from.getDate()) months -= 1;
  if (months < 1) {
    const days = Math.max(0, Math.floor((now - from) / 86400000));
    return days === 0 ? 'Joined today' : `${days} day${days === 1 ? '' : 's'}`;
  }
  const y = Math.floor(months / 12), m = months % 12;
  return [y && `${y} year${y > 1 ? 's' : ''}`, m && `${m} month${m > 1 ? 's' : ''}`].filter(Boolean).join(' ');
}

function InfoRow({ icon: Icon, label, children }) {
  return (
    <div className="flex items-start gap-3 py-2.5">
      <div className="w-8 h-8 rounded-lg bg-slate-100 text-slate-500 flex items-center justify-center flex-shrink-0"><Icon className="w-4 h-4" /></div>
      <div className="min-w-0">
        <div className="text-[11px] text-slate-500">{label}</div>
        <div className="text-sm font-semibold text-slate-800 break-words">{children || <span className="text-slate-300 font-normal">Not added</span>}</div>
      </div>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <section className="rounded-xl border border-slate-200 px-4 py-2">
      <h4 className="pt-2 text-[11px] font-bold uppercase tracking-wider text-slate-400">{title}</h4>
      <div className="divide-y divide-slate-100">{children}</div>
    </section>
  );
}

function EmployeeProfile({ emp, showDocs, canEdit, canLink, onEdit, onLink }) {
  const initials = (emp.full_name || '?').split(' ').filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
  const skills = (emp.skills || '').split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
  const hours = emp.work_start && emp.work_end ? `${fmtTime(emp.work_start)} – ${fmtTime(emp.work_end)}` : '';
  const loginCls = LOGIN_STYLE[emp.login_status] || 'bg-amber-50 text-amber-700 border-amber-200';
  const loginText = emp.login_status === 'Invite sent (password not set)' ? 'Password not set yet' : emp.login_status;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="rounded-2xl bg-gradient-to-r from-[#0A1128] via-[#1E3A8A] to-[#0F172A] p-5 text-white">
        <div className="flex flex-col sm:flex-row sm:items-center gap-4">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-blue-500 to-cyan-400 flex items-center justify-center text-xl font-extrabold shadow-lg flex-shrink-0">{initials}</div>
          <div className="min-w-0 flex-1">
            <h3 className="text-lg font-extrabold leading-tight break-words">{emp.full_name}</h3>
            <p className="text-sm text-blue-100/90">{[emp.designation_title, emp.department_name].filter(Boolean).join(' · ') || 'No job title yet'}</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] font-mono font-bold px-2 py-0.5 rounded-md bg-white/10 border border-white/15">{emp.employee_id}</span>
              {emp.role_label && <span className="text-[11px] font-bold px-2 py-0.5 rounded-md bg-cyan-400/15 text-cyan-200 border border-cyan-300/20">{emp.role_label}</span>}
              <StatusPill status={emp.employment_status} />
              {emp.login_status && <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${loginCls}`}>Login: {loginText}</span>}
            </div>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <a href={`mailto:${emp.email}`} className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 border border-white/15 max-w-full">
            <Mail className="w-3.5 h-3.5 flex-shrink-0" /><span className="truncate">{emp.email}</span>
          </a>
          {emp.phone && (
            <a href={`tel:${emp.phone}`} className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 border border-white/15">
              <Phone className="w-3.5 h-3.5" />{emp.phone}
            </a>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Section title="Work">
          <InfoRow icon={CalendarDays} label="Joined">
            {emp.date_of_joining && <>{niceDate(emp.date_of_joining, { weekday: false })}{tenure(emp.date_of_joining) && <span className="ml-1.5 text-xs font-normal text-slate-500">({tenure(emp.date_of_joining)})</span>}</>}
          </InfoRow>
          <InfoRow icon={Clock} label="Working hours">{hours}</InfoRow>
          <InfoRow icon={UserRound} label="Reports to">{emp.reporting_manager_name}</InfoRow>
          {emp.employment_status !== 'ACTIVE' && <InfoRow icon={CalendarDays} label="Last working day">{emp.last_working_day && niceDate(emp.last_working_day, { weekday: false })}</InfoRow>}
        </Section>
        <Section title="Personal & emergency">
          <InfoRow icon={HeartPulse} label="Emergency contact">
            {(emp.emergency_contact_name || emp.emergency_contact_phone) && (
              <span>{emp.emergency_contact_name}{emp.emergency_contact_phone && <a href={`tel:${emp.emergency_contact_phone}`} className="block text-blue-600 hover:underline">{emp.emergency_contact_phone}</a>}</span>
            )}
          </InfoRow>
          <InfoRow icon={Droplet} label="Blood group">{emp.blood_group}</InfoRow>
          <InfoRow icon={Phone} label="Phone">{emp.phone}</InfoRow>
        </Section>
      </div>

      {(skills.length > 0 || emp.bio) && (
        <section className="rounded-xl border border-slate-200 p-4 space-y-3">
          {skills.length > 0 && (
            <div>
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">Skills</h4>
              <div className="flex flex-wrap gap-1.5">{skills.map((k) => <span key={k} className="text-xs font-semibold px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 border border-blue-100">{k}</span>)}</div>
            </div>
          )}
          {emp.bio && (
            <div>
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-1">About / notes</h4>
              <p className="text-sm text-slate-700 whitespace-pre-line">{emp.bio}</p>
            </div>
          )}
        </section>
      )}

      {showDocs && (
        <section className="rounded-xl border border-slate-200 p-4">
          <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-2">Degree & experience documents</h4>
          <QualificationDocs employeeId={emp.id} compact />
        </section>
      )}

      {(canEdit || canLink) && (
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-1">
          {canLink && (
            <button onClick={onLink} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 flex items-center justify-center gap-1.5">
              <Link2 className="w-3.5 h-3.5" /> {emp.login_status === 'Active' ? 'Send new password link' : 'Send login link'}
            </button>
          )}
          {canEdit && (
            <button onClick={onEdit} className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white flex items-center justify-center gap-1.5">
              <Pencil className="w-3.5 h-3.5" /> Edit details
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function QualificationDocs({ employeeId, compact = false }) {
  const [docs, setDocs] = useState(null);
  useEffect(() => {
    let alive = true;
    api.getDocuments(`?kind=EMPLOYEE&owner=${employeeId}`)
      .then((r) => { if (alive) setDocs((r.results || r || []).filter((d) => ['EDUCATION', 'EXPERIENCE'].includes(d.doc_type) && !d.is_archived)); })
      .catch(() => alive && setDocs([]));
    return () => { alive = false; };
  }, [employeeId]);

  const open = async (d) => {
    try { await api.downloadDocument(d.id, d.original_name); } catch (err) { ui.toast.error(err.message); }
  };

  if (docs === null) return <p className="text-[11px] text-slate-400">Loading documents…</p>;
  return (
    <div>
      {!compact && <div className="text-slate-400 mb-1">Degree & experience documents</div>}
      {docs.length === 0 ? <p className="text-[11px] text-slate-400">{compact ? 'No degree or experience documents uploaded yet.' : '—'}</p> : (
        <ul className="space-y-1">
          {docs.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-2 text-[11px] bg-white border border-slate-200 rounded-lg px-2.5 py-1.5">
              <span className="truncate"><span className="font-semibold text-slate-700">{d.doc_type === 'EDUCATION' ? 'Degree' : 'Experience'}:</span> {d.original_name}</span>
              <button type="button" onClick={() => open(d)} className="text-blue-600 font-semibold hover:underline flex-shrink-0 flex items-center gap-1"><Download className="w-3 h-3" /> Open</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// "Manage lists" (owner, 18 + 21 Dec 2026): added roles, departments and designations can be renamed,
// hidden from the lists or deleted. The server deletes only when nobody (current or former staff) has it.
const BASE_ROLES = [['manager', 'Manager / Team Lead'], ['trainer', 'Trainer'], ['receptionist', 'Receptionist']];
const inputCls = 'w-full px-3 py-2 text-xs border border-slate-200 rounded-lg';

function ManageLists({ roles, departments, designations, employees, onChanged, startTab = 'roles' }) {
  const [tab, setTab] = useState(startTab);
  const users = (key, id) => employees.filter((e) => String(e[key]) === String(id));
  const tabs = [['roles', 'Roles', roles.length + BUILT_IN.length], ['departments', 'Departments', departments.length], ['designations', 'Designations', designations.length]];
  const kinds = {
    roles: { items: roles, what: 'role', key: 'custom_role', label: (r) => r.name, field: 'name',
      update: api.updateCustomRole, remove: api.deleteCustomRole,
      note: 'Roles you add can be renamed, hidden or deleted. Each gives people the same access as the role it works like. Hidden roles are not offered for new people; people who have one keep it.' },
    departments: { items: departments, what: 'department', key: 'department', label: (d) => d.name, field: 'name',
      update: api.updateDepartment, remove: api.deleteDepartment,
      note: 'Hidden departments are not offered for new people; people in them keep it. A department can be deleted only when nobody is in it.' },
    designations: { items: designations, what: 'designation', key: 'designation', label: (d) => d.title, field: 'title',
      update: api.updateDesignation, remove: api.deleteDesignation,
      note: 'Designation = job title. Hidden ones are not offered for new people. A designation can be deleted only when nobody has it.' },
  };
  const k = kinds[tab];
  return (
    <div className="space-y-3">
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto">
        {tabs.map(([id, label, n]) => (
          <button key={id} type="button" onClick={() => setTab(id)}
            className={`px-3 py-2 text-xs font-bold border-b-2 -mb-px whitespace-nowrap ${tab === id ? 'border-blue-600 text-blue-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            {label} <span className="font-normal text-slate-400">({n})</span>
          </button>
        ))}
      </div>
      <p className="text-[11px] text-slate-500">{k.note}</p>
      {tab === 'roles' && <AddRoleBox onChanged={onChanged} />}
      {tab === 'roles' && k.items.length > 0 && <p className="text-[11px] font-bold text-slate-700 uppercase tracking-wide pt-1">Roles you added</p>}
      {k.items.length === 0 && tab !== 'roles' && <p className="text-xs text-slate-400 text-center py-6">Nothing added yet.</p>}
      {k.items.map((item) => (
        <ListRow key={`${tab}-${item.id}`} kind={k} tab={tab} item={item} departments={departments} designations={designations}
          people={users(k.key, item.id)} onChanged={onChanged} />
      ))}
      {tab === 'roles' && (
        <div className="space-y-2 pt-1">
          <p className="text-[11px] font-bold text-slate-700 uppercase tracking-wide">Built-in roles</p>
          <p className="text-[11px] text-slate-500">These decide what people can see and do in WorkHub, so they can't be renamed or deleted. To use a different name (e.g. "Counsellor"), add a role above that works like one of them.</p>
          {BUILT_IN.map((r) => {
            const n = employees.filter((e) => e.user_role === r.id && e.employment_status === 'ACTIVE' && !roles.some((c) => c.id === e.custom_role && c.base_role === r.id)).length;
            return (
              <div key={r.id} className="px-3 py-2.5 rounded-xl border border-slate-200 bg-slate-50 flex items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-slate-800">{r.label}</span>
                <span className="text-[11px] text-slate-500 whitespace-nowrap">{r.id === 'admin' ? '' : `${n} active person(s) · `}🔒 Built-in</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// Built-in roles shown (read only) in Manage lists. Intern is no longer offered (9 Dec 2026).
const BUILT_IN = [
  { id: 'director', label: 'Director' }, { id: 'admin', label: 'Admin' }, { id: 'manager', label: 'Manager / Team Lead' },
  { id: 'trainer', label: 'Trainer' }, { id: 'receptionist', label: 'Receptionist' },
];

function AddRoleBox({ onChanged }) {
  const [name, setName] = useState('');
  const [base, setBase] = useState('');
  const [busy, setBusy] = useState(false);
  const add = async () => {
    if (!name.trim() || !base) { ui.toast.error('Type the role name and choose what it works like.'); return; }
    setBusy(true);
    try {
      const r = await api.createCustomRole({ name: name.trim(), base_role: base });
      ui.toast.success(`Role "${r.name}" added.`);
      setName(''); setBase('');
      onChanged();
    } catch (err) { ui.toast.error(err.message); } finally { setBusy(false); }
  };
  return (
    <div className="p-3 rounded-xl border border-blue-200 bg-blue-50/50 space-y-2">
      <p className="text-[11px] font-bold text-blue-800">Add a new role</p>
      <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-2 items-center">
        <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} placeholder="Role name, e.g. Counsellor" aria-label="New role name" />
        <select className={inputCls} value={base} onChange={(e) => setBase(e.target.value)} aria-label="Works like">
          <option value="">Works like…</option>
          {BASE_ROLES.map(([id, label]) => <option key={id} value={id}>Works like {label}</option>)}
        </select>
        <button type="button" disabled={busy} onClick={add} className="px-3 py-2 rounded-lg text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-40 flex items-center gap-1"><Plus className="w-3.5 h-3.5" /> Add</button>
      </div>
    </div>
  );
}

function ListRow({ kind, tab, item, departments, designations, people, onChanged }) {
  const [name, setName] = useState(kind.label(item));
  const [base, setBase] = useState(item.base_role || '');
  const [dept, setDept] = useState(item.department ? String(item.department) : '');
  const [busy, setBusy] = useState(false);
  const active = item.is_active !== false;
  const current = people.filter((e) => e.employment_status === 'ACTIVE').length;
  const changed = name.trim() !== kind.label(item)
    || (tab === 'roles' && base !== item.base_role)
    || (tab === 'designations' && dept !== (item.department ? String(item.department) : ''));

  const run = async (fn, msg) => {
    setBusy(true);
    try { await fn(); ui.toast.success(msg); onChanged(); } catch (err) { ui.toast.error(err.message); } finally { setBusy(false); }
  };
  const save = async () => {
    if (!name.trim()) { ui.toast.error(`Type the ${kind.what} name.`); return; }
    const body = {};
    if (name.trim() !== kind.label(item)) body[kind.field] = name.trim();
    if (tab === 'designations' && dept !== (item.department ? String(item.department) : '')) body.department = dept || null;
    if (tab === 'roles' && base !== item.base_role) {
      const label = BASE_ROLES.find(([id]) => id === base)?.[1];
      const ok = await ui.confirm({
        title: `Change "${item.name}" to work like ${label}?`,
        message: `${current} active person(s) with this role will get the access of ${label} at once (menus and what they can do).`,
        confirmText: 'Yes, change it',
      });
      if (!ok) return;
      body.base_role = base;
    }
    run(() => kind.update(item.id, body), 'Saved.');
  };
  const toggle = () => run(() => kind.update(item.id, { is_active: !active }),
    active ? `"${kind.label(item)}" is hidden from the list.` : `"${kind.label(item)}" is shown again.`);
  const remove = async () => {
    if (people.length) {
      ui.alert({ title: `Can't delete "${kind.label(item)}"`,
        message: `${people.length} ${people.length === 1 ? 'person has' : 'people have'} this ${kind.what} (${people.slice(0, 5).map((e) => e.full_name).join(', ')}${people.length > 5 ? ', …' : ''}). Change them to another ${kind.what} first, or use "Hide from list" to keep their history.` });
      return;
    }
    const linked = tab === 'departments' ? designations.filter((g) => String(g.department) === String(item.id)).map((g) => g.title) : [];
    const ok = await ui.confirm({ title: `Delete "${kind.label(item)}"?`,
      message: `Nobody has this ${kind.what}. It will be removed from the list for good.`
        + (linked.length ? `\n\nThese designations belong to it and will become "Any department": ${linked.join(', ')}.` : ''),
      confirmText: 'Delete', danger: true });
    if (ok) run(() => kind.remove(item.id), `"${kind.label(item)}" deleted.`);
  };

  const cols = tab === 'departments' ? 'sm:grid-cols-[1fr_auto]' : 'sm:grid-cols-[1fr_1fr_auto]';
  return (
    <div className={`p-3 rounded-xl border ${active ? 'border-slate-200' : 'border-dashed border-slate-300 bg-slate-50'} space-y-2`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
        <span>{current} active person(s){people.length > current ? ` · ${people.length - current} former` : ''}{active ? '' : ' · Hidden'}</span>
        <span className="flex items-center gap-3">
          <button type="button" disabled={busy} onClick={toggle} className="font-semibold text-slate-600 hover:underline">{active ? 'Hide from list' : 'Show again'}</button>
          <button type="button" disabled={busy} onClick={remove} className="font-semibold text-rose-600 hover:underline flex items-center gap-1"><Trash2 className="w-3 h-3" /> Delete</button>
        </span>
      </div>
      <div className={`grid grid-cols-1 ${cols} gap-2 items-center`}>
        <input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} aria-label={`${kind.what} name`} />
        {tab === 'roles' && (
          <select className={inputCls} value={base} onChange={(e) => setBase(e.target.value)} aria-label="Works like">
            {BASE_ROLES.map(([id, label]) => <option key={id} value={id}>Works like {label}</option>)}
          </select>
        )}
        {tab === 'designations' && (
          <select className={inputCls} value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department">
            <option value="">Any department</option>
            {departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        )}
        <button type="button" disabled={!changed || busy} onClick={save} className="px-3 py-2 rounded-lg text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-40">Save</button>
      </div>
    </div>
  );
}
