import React, { useState, useEffect } from 'react';
import { useAuth } from '../context/AuthContext';
import { niceDate, niceRange, niceDays, clockTime } from '../utils/dates';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import Badge from '../components/Badge';
import Modal from '../components/Modal';
import {
  CheckSquare,
  Plus,
  Filter,
  Search,
  MessageSquare,
  History,
  Send,
  Kanban,
  Table as TableIcon,
  CheckCircle2,
  AlertCircle,
  Clock,
  RotateCcw,
  XCircle,
  Eye,
  Trash2
} from 'lucide-react';

const KANBAN_COLUMNS = [
  { id: 'ASSIGNED', title: 'Assigned', color: 'border-slate-300' },
  { id: 'ACKNOWLEDGED', title: 'Acknowledged', color: 'border-blue-300' },
  { id: 'IN_PROGRESS', title: 'In Progress', color: 'border-blue-500' },
  { id: 'SUBMITTED_FOR_REVIEW', title: 'Waiting for review', color: 'border-indigo-500' },
  { id: 'REWORK_REQUIRED', title: 'Rework Required', color: 'border-rose-400' },
  { id: 'COMPLETED', title: 'Completed', color: 'border-emerald-500' },
];

export default function TaskManager() {
  const { user, isDirector } = useAuth();
  // Only the Director and Managers/Team Leads create tasks. Admin views only.
  const isAdmin = user?.role === 'admin';
  const canCreate = isDirector || isAdmin || user?.role === 'manager'; // gives tasks to others; Admin: to the Director only (10 Dec 2026)
  // Everyone else may keep personal to-dos (owner, 21 Dec 2026).
  const [employees, setEmployees] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [viewMode, setViewMode] = useState('kanban'); // 'kanban' or 'table'
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [selectedTask, setSelectedTask] = useState(null);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);

  // Detail Drawer Actions
  const [newComment, setNewComment] = useState('');
  const [reviewNotes, setReviewNotes] = useState('');

  // Create Task Form
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState('OPERATIONAL');
  const [priority, setPriority] = useState('MEDIUM');
  const [dueDate, setDueDate] = useState(new Date().toLocaleDateString('en-CA'));
  const [assigneeId, setAssigneeId] = useState('');
  // A task for yourself (owner, 21 Dec 2026): personal to-do (private, Mark as done) or needs review.
  const [selfKind, setSelfKind] = useState('personal');
  const [me, setMe] = useState(null);
  const reviewerOfMine = user?.role === 'director' ? 'the Admin' : user?.role === 'manager' ? 'the Director' : '';

  useEffect(() => {
    loadTasks();
  }, []);

  useEffect(() => {
    if (!canCreate) return;
    api.getEmployees().then((res) => {
      const list = res.results || res || [];
      const mine = list.find((e) => e.employee_id && e.employee_id === user?.employee_id) || null;
      setMe(mine);
      // Only people who can receive a task (21 Dec 2026): active, never the Admin; a Manager not the Director.
      const others = list.filter((e) => (!mine || e.id !== mine.id) && e.employment_status === 'ACTIVE' && e.user_role !== 'admin'
        && !(user?.role === 'manager' && e.user_role === 'director'));
      setEmployees(isAdmin ? others.filter((e) => e.user_role === 'director') : others);
    }).catch(() => setEmployees([]));
  }, [canCreate]);

  const loadTasks = async () => {
    try {
      setLoading(true);
      const res = await api.getTasks();
      const list = res.results || res || [];
      setTasks(list);
      if (selectedTask) {
        const updated = list.find(t => t.id === selectedTask.id);
        if (updated) setSelectedTask(updated);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleCreateTask = async (e) => {
    e.preventDefault();
    if (!assigneeId) {
      ui.toast.error('Please choose who the task is assigned to.');
      return;
    }
    try {
      // The server creates the task code and records you as the creator.
      const forMe = assigneeId === 'me';
      const personal = forMe && (selfKind === 'personal' || !reviewerOfMine);
      await api.createTask({
        title,
        description,
        category,
        priority,
        due_date: dueDate,
        assignees: forMe ? (me ? [me.id] : []) : [parseInt(assigneeId)],
        is_personal: personal,
      });
      if (forMe) ui.toast.success(personal ? 'Personal to-do added. Only you can see it.' : `Task added. When you submit it, ${reviewerOfMine} reviews it.`);
      setIsCreateModalOpen(false);
      setTitle('');
      setDescription('');
      loadTasks();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  // Runs a workflow step and shows the server's message if it is not allowed.
  const runStep = async (fn) => {
    try {
      await fn();
      loadTasks();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const handleAcknowledge = (id) => runStep(() => api.acknowledgeTask(id));
  const handleMarkDone = (id) => runStep(() => api.markTaskDone(id));
  const handleStart = (id) => runStep(() => api.startTask(id));
  const handleSubmitReview = async (id) => {
    const notes = await ui.prompt({
      title: 'Submit for review', label: 'Notes for the reviewer (optional)', multiline: true,
      placeholder: 'What was done, where to find it…', confirmText: 'Submit',
    });
    if (notes === null) return;
    runStep(() => api.submitReviewTask(id, notes));
  };
  const handleApprove = async (id) => {
    const feedback = await ui.prompt({
      title: 'Approve task', label: 'Approval remarks (optional)', multiline: true, confirmText: 'Approve & Complete',
    });
    if (feedback === null) return;
    runStep(() => api.approveTask(id, feedback));
  };
  const handleRequestRework = async (id) => {
    const reason = await ui.prompt({
      title: 'Request rework', label: 'What needs to be changed?', required: true, multiline: true, confirmText: 'Send Back',
    });
    if (reason === null) return;
    runStep(() => api.requestReworkTask(id, reason));
  };
  const handleCancelTask = async (id) => {
    const reason = await ui.prompt({
      title: 'Cancel task', message: 'A cancelled task is closed and cannot be continued.',
      label: 'Reason for cancelling', required: true, multiline: true,
      confirmText: 'Cancel Task', cancelText: 'Keep Task', danger: true,
    });
    if (reason === null) return;
    runStep(() => api.cancelTask(id, reason));
  };

  // Permanent delete (owner, 9 Dec 2026). Cancel stays the way to close a task and keep its history.
  const handleDeleteTask = async (t) => {
    const ok = await ui.confirm({
      title: 'Delete task permanently?',
      message: `${t.task_code} "${t.title}" will be removed for everyone, with its comments and history. This cannot be undone. To close it but keep the record, use Cancel Task instead.`,
      confirmText: 'Delete', danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteTask(t.id);
      setSelectedTask(null);
      ui.toast.success('Task deleted.');
      loadTasks();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const handleAddComment = async () => {
    if (!newComment.trim() || !selectedTask) return;
    try {
      await api.addTaskComment(selectedTask.id, newComment);
      setNewComment('');
      loadTasks();
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  const filteredTasks = tasks.filter(t =>
    t.title.toLowerCase().includes(search.toLowerCase()) ||
    t.task_code.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <CheckSquare className="w-5 h-5 text-blue-600" />
            <h1 className="text-xl font-bold text-slate-900">Tasks</h1>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Who is doing what. Click a task to see the details and the next step.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {/* View Toggle */}
          <div className="flex flex-wrap bg-slate-100 p-1 rounded-xl border border-slate-200 text-xs">
            <button
              onClick={() => setViewMode('kanban')}
              className={`px-3 py-1.5 rounded-lg font-bold flex items-center gap-1.5 transition-all ${
                viewMode === 'kanban' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-600'
              }`}
            >
              <Kanban className="w-3.5 h-3.5" />
              <span>Board</span>
            </button>
            <button
              onClick={() => setViewMode('table')}
              className={`px-3 py-1.5 rounded-lg font-bold flex items-center gap-1.5 transition-all ${
                viewMode === 'table' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-600'
              }`}
            >
              <TableIcon className="w-3.5 h-3.5" />
              <span>Table</span>
            </button>
          </div>

          {<button
            onClick={() => { if (!canCreate) setAssigneeId('me'); setIsCreateModalOpen(true); }}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-md shadow-blue-900/30 transition-all flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            <span>{canCreate ? 'Create Task' : 'New to-do'}</span>
          </button>}
        </div>
      </div>

      {/* Search and Filters Bar */}
      <div className="bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm flex items-center justify-between gap-4">
        <div className="relative flex-1 max-w-sm">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search by task title or code (e.g. TSK-1001)..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-500">
          <span>Showing <strong>{filteredTasks.length}</strong> tasks</span>
        </div>
      </div>

      {/* KANBAN BOARD VIEW */}
      {viewMode === 'kanban' && (
        <div className="flex gap-3 overflow-x-auto pb-4 snap-x">
          {KANBAN_COLUMNS.map((col) => {
            const columnTasks = filteredTasks.filter(t => t.status === col.id);
            return (
              <div key={col.id} className="bg-slate-100/70 rounded-2xl p-3 border border-slate-200/80 flex flex-col min-h-[320px] min-w-[220px] flex-1 snap-start">
                {/* Column Header */}
                <div className={`flex items-center justify-between pb-2 mb-3 border-b-2 ${col.color}`}>
                  <span className="text-xs font-bold text-slate-800 uppercase tracking-wider">{col.title}</span>
                  <span className="text-[11px] font-bold px-1.5 py-0.5 rounded-full bg-white text-slate-600 shadow-xs">
                    {columnTasks.length}
                  </span>
                </div>

                {/* Cards */}
                <div className="space-y-3 flex-1 overflow-y-auto">
                  {columnTasks.map((task) => (
                    <div
                      key={task.id}
                      onClick={() => setSelectedTask(task)}
                      className="bg-white p-3.5 rounded-xl border border-slate-200 shadow-xs hover:shadow-md hover:border-blue-400 cursor-pointer transition-all space-y-2 group"
                    >
                      <div className="flex items-center justify-between">
                        <span className="flex items-center gap-1">
                          <span className="font-mono text-[10px] font-bold text-blue-600 bg-blue-50 px-1.5 py-0.5 rounded">
                            {task.task_code}
                          </span>
                          {task.is_personal && <span className="text-[10px] font-bold text-violet-700 bg-violet-50 px-1.5 py-0.5 rounded" title="Only you can see this">Personal</span>}
                        </span>
                        <Badge variant={task.priority} size="xs">{task.priority}</Badge>
                      </div>

                      <h4 className="text-xs font-bold text-slate-900 group-hover:text-blue-600 transition-colors line-clamp-2">
                        {task.title}
                      </h4>

                      <div className="pt-2 border-t border-slate-100 space-y-0.5 text-[11px]">
                        <div className={task.due_date && task.due_date < new Date().toLocaleDateString('en-CA') && task.status !== 'COMPLETED' ? 'font-semibold text-rose-600' : 'text-slate-500'}>Due {niceDate(task.due_date)}</div>
                        <div className="font-semibold text-slate-700 truncate">{task.assignees_detail?.map((a) => a.full_name?.split(' ')[0]).join(', ') || 'Unassigned'}</div>
                      </div>
                    </div>
                  ))}

                  {columnTasks.length === 0 && (
                    <div className="text-center py-8 text-xs text-slate-400">
                      None
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* DATA TABLE VIEW */}
      {viewMode === 'table' && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
                <tr>
                  <th className="px-5 py-3.5 font-bold">Code</th>
                  <th className="px-5 py-3.5 font-bold">Task Title</th>
                  <th className="px-5 py-3.5 font-bold">Category</th>
                  <th className="px-5 py-3.5 font-bold">Priority</th>
                  <th className="px-5 py-3.5 font-bold">Status</th>
                  <th className="px-5 py-3.5 font-bold">Assignee(s)</th>
                  <th className="px-5 py-3.5 font-bold">Due Date</th>
                  <th className="px-5 py-3.5 font-bold text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredTasks.map((task) => (
                  <tr key={task.id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-5 py-3.5 font-mono font-bold text-blue-600">{task.task_code}</td>
                    <td className="px-5 py-3.5 font-semibold text-slate-900 max-w-xs truncate">{task.title}</td>
                    <td className="px-5 py-3.5 text-slate-500">{task.category ? task.category.charAt(0) + task.category.slice(1).toLowerCase().replace(/_/g, ' ') : '—'}</td>
                    <td className="px-5 py-3.5"><Badge variant={task.priority} size="xs">{task.priority}</Badge></td>
                    <td className="px-5 py-3.5"><Badge variant={task.status}>{task.status.replace(/_/g, ' ')}</Badge></td>
                    <td className="px-5 py-3.5 text-slate-700 font-medium">
                      {task.assignees_detail?.map(a => a.full_name).join(', ') || 'None'}
                    </td>
                    <td className="px-5 py-3.5 text-slate-600 font-medium whitespace-nowrap">{niceDate(task.due_date)}</td>
                    <td className="px-5 py-3.5 text-right">
                      <button
                        onClick={() => setSelectedTask(task)}
                        className="px-2.5 py-1 text-xs font-semibold text-blue-600 bg-blue-50 hover:bg-blue-100 rounded-lg transition-colors"
                      >
                        Details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Task Detail Modal & Lifecycle Actions */}
      <Modal
        isOpen={!!selectedTask}
        onClose={() => setSelectedTask(null)}
        title={selectedTask ? `[${selectedTask.task_code}] ${selectedTask.title}` : ''}
        maxWidth="max-w-3xl"
      >
        {selectedTask && (
          <div className="space-y-5">
            {/* Meta details */}
            <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 bg-slate-50 rounded-xl border border-slate-200">
              <div className="flex items-center gap-2">
                <span className="text-xs text-slate-500">Status:</span>
                <Badge variant={selectedTask.status}>{selectedTask.status.replace(/_/g, ' ')}</Badge>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs text-slate-500">Priority:</span>
                <Badge variant={selectedTask.priority}>{selectedTask.priority}</Badge>
              </div>
              {selectedTask.is_personal && <span className="text-[11px] font-bold text-violet-700 bg-violet-50 px-2 py-0.5 rounded">Personal to-do · only you can see it</span>}
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <span>Due: <strong>{niceDate(selectedTask.due_date)}</strong></span>
              </div>
            </div>

            {/* Description */}
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-1">Description</h4>
              <p className="text-xs text-slate-700 leading-relaxed whitespace-pre-line bg-white p-3 rounded-lg border border-slate-100">
                {selectedTask.description}
              </p>
            </div>

            {/* Lifecycle Transition Actions Bar */}
            <div className="p-4 rounded-xl bg-blue-50/60 border border-blue-200">
              <h4 className="text-xs font-bold text-blue-900 mb-2">Workflow Actions</h4>
              <div className="flex flex-wrap gap-2">
                {(() => {
                  // Buttons follow what the server says this person may do with this task.
                  const p = selectedTask.my_permissions || {};
                  const st = selectedTask.status;
                  const btn = 'px-3.5 py-1.5 rounded-lg text-xs font-bold shadow-sm';
                  const items = [];
                  if (selectedTask.is_personal) {
                    // Personal to-do: only "Mark as done" (and delete); no review steps.
                    if (p.can_mark_done && !['COMPLETED', 'CANCELLED'].includes(st)) items.push(
                      <button key="done" onClick={() => handleMarkDone(selectedTask.id)} className={`${btn} bg-emerald-600 hover:bg-emerald-700 text-white`}>Mark as done</button>);
                    if (p.can_delete) items.push(
                      <button key="delete" onClick={() => handleDeleteTask(selectedTask)} className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-white border border-rose-200 text-rose-700 hover:bg-rose-50 inline-flex items-center gap-1"><Trash2 className="w-3.5 h-3.5" /> Delete</button>);
                    return items.length ? items : <span className="text-xs text-slate-500 italic">This to-do is done.</span>;
                  }
                  if (p.is_assignee && st === 'ASSIGNED') items.push(
                    <button key="ack" onClick={() => handleAcknowledge(selectedTask.id)} className={`${btn} bg-blue-600 hover:bg-blue-700 text-white`}>Acknowledge Task</button>);
                  if (p.is_assignee && ['ACKNOWLEDGED', 'REWORK_REQUIRED', 'PENDING'].includes(st)) items.push(
                    <button key="start" onClick={() => handleStart(selectedTask.id)} className={`${btn} bg-blue-600 hover:bg-blue-700 text-white`}>Start Working</button>);
                  if (p.is_assignee && st === 'IN_PROGRESS') items.push(
                    <button key="submit" onClick={() => handleSubmitReview(selectedTask.id)} className={`${btn} bg-indigo-600 hover:bg-indigo-700 text-white`}>Submit for Review</button>);
                  if (p.can_approve && st === 'SUBMITTED_FOR_REVIEW') items.push(
                    <button key="approve" onClick={() => handleApprove(selectedTask.id)} className={`${btn} bg-emerald-600 hover:bg-emerald-700 text-white`}>Approve &amp; Complete</button>,
                    <button key="rework" onClick={() => handleRequestRework(selectedTask.id)} className={`${btn} bg-rose-600 hover:bg-rose-700 text-white`}>Request Rework</button>);
                  if (p.is_assignee && p.reviewed_by && st === 'SUBMITTED_FOR_REVIEW') items.push(
                    <span key="who" className="text-xs text-slate-600 self-center">Waiting for {p.reviewed_by} to review your work.</span>);
                  if (p.can_cancel) items.push(
                    <button key="cancel" onClick={() => handleCancelTask(selectedTask.id)} className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-slate-200 hover:bg-slate-300 text-slate-700">Cancel Task</button>);
                  if (p.can_delete) items.push(
                    <button key="delete" onClick={() => handleDeleteTask(selectedTask)} className="px-3.5 py-1.5 rounded-lg text-xs font-bold bg-white border border-rose-200 text-rose-700 hover:bg-rose-50 inline-flex items-center gap-1"><Trash2 className="w-3.5 h-3.5" /> Delete Task</button>);
                  return items.length ? items : (
                    <span className="text-xs text-slate-500 italic">
                      {['COMPLETED', 'CANCELLED'].includes(st) ? 'This task is closed.' : 'No action for you at this stage (view only).'}
                    </span>
                  );
                })()}
              </div>
            </div>

            {/* Comments Thread */}
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2 flex items-center gap-1.5">
                <MessageSquare className="w-3.5 h-3.5" />
                <span>Discussion & Progress Updates ({selectedTask.comments?.length || 0})</span>
              </h4>

              <div className="space-y-2 max-h-48 overflow-y-auto mb-3">
                {selectedTask.comments?.map((c) => (
                  <div key={c.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                    <div className="flex items-center justify-between font-bold text-slate-800">
                      <span>{c.author_name || c.author_email}</span>
                      <span className="text-[10px] text-slate-400 font-normal">
                        {clockTime(c.created_at)}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-700">{c.comment}</p>
                  </div>
                ))}
              </div>

              {selectedTask.my_permissions?.can_comment && <div className="flex gap-2">
                <input
                  type="text"
                  placeholder="Post progress update or blocker..."
                  value={newComment}
                  onChange={(e) => setNewComment(e.target.value)}
                  className="flex-1 px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
                />
                <button
                  onClick={handleAddComment}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg text-xs font-bold hover:bg-blue-700 flex items-center gap-1"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>Send</span>
                </button>
              </div>}
            </div>
          </div>
        )}
      </Modal>

      {/* Create Task Modal */}
      <Modal
        isOpen={isCreateModalOpen}
        onClose={() => setIsCreateModalOpen(false)}
        title={canCreate ? 'Create New Task' : 'New personal to-do'}
      >
        <form onSubmit={handleCreateTask} className="space-y-4">
          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Task Title *</label>
            <input
              type="text"
              required
              placeholder="e.g. Implement Transformer Attention Evaluation Rubric"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700 mb-1">Detailed Description *</label>
            <textarea
              rows={3}
              required
              placeholder="Detailed instructions, acceptance criteria, or reference links..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Category</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              >
                <option value="OPERATIONAL">Operational</option>
                <option value="TRAINING">Training / LMS</option>
                <option value="ADMINISTRATIVE">Administrative</option>
                <option value="CLIENT">Client / Placement</option>
                <option value="RESEARCH">AI & Research</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Priority</label>
              <select
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              >
                <option value="HIGH">High Priority</option>
                <option value="MEDIUM">Medium Priority</option>
                <option value="LOW">Low Priority</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Due Date</label>
              <input
                type="date"
                required
                min={new Date().toLocaleDateString('en-CA')}
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              />
            </div>

            {canCreate && <div>
              <label className="block text-xs font-bold text-slate-700 mb-1">Primary Assignee</label>
              <select
                value={assigneeId}
                onChange={(e) => setAssigneeId(e.target.value)}
                className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              >
                <option value="">Select a person...</option>
                {me && <option value="me">Myself</option>}
                {employees.map((emp) => (
                  <option key={emp.id} value={emp.id}>
                    {emp.full_name}{emp.designation_title ? ` (${emp.designation_title})` : ''}
                  </option>
                ))}
              </select>
            </div>}
          </div>

          {!canCreate && (
            <p className="text-[11px] text-slate-600 bg-violet-50 border border-violet-100 rounded-lg p-2.5">
              A personal to-do is only for you: nobody else can see it. Close it yourself with "Mark as done".
            </p>
          )}

          {canCreate && assigneeId === 'me' && (
            <div className="space-y-2">
              <p className="text-xs font-bold text-slate-700">A task for yourself</p>
              {[['personal', 'Personal to-do', 'Only you can see it. Close it yourself with "Mark as done". No review.'],
                ...(reviewerOfMine ? [['review', 'Needs review', `When you submit it, ${reviewerOfMine} approves it or sends it back for rework.`]] : [])]
                .map(([k, t, d]) => (
                  <label key={k} className={`flex items-start gap-2.5 p-3 rounded-lg border cursor-pointer ${selfKind === k || !reviewerOfMine ? 'border-blue-400 bg-blue-50/60' : 'border-slate-200 hover:bg-slate-50'}`}>
                    <input type="radio" name="selfKind" className="mt-0.5" checked={selfKind === k || !reviewerOfMine} onChange={() => setSelfKind(k)} />
                    <span><span className="block text-xs font-bold text-slate-800">{t}</span><span className="block text-[11px] text-slate-500">{d}</span></span>
                  </label>
                ))}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setIsCreateModalOpen(false)}
              className="px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100 rounded-lg border border-slate-200"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-2 text-xs font-bold bg-blue-600 hover:bg-blue-700 text-white rounded-lg shadow-sm"
            >
              Assign Task
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

