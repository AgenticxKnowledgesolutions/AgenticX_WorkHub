import React, { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  Bell, ListChecks, CalendarDays, BookOpen, Users, FileText, FolderOpen, Clock, AlertTriangle, CheckCheck, X, Info,
} from 'lucide-react';
import { api } from '../services/api';
import { ui } from './DialogProvider';
import { useAuth } from '../context/AuthContext';

// Bell in the top bar (27 Nov 2026).
// "Needs attention" = live reminders worked out by the server (they disappear once done).
// "Notifications"   = things that happened to you (task assigned, leave approved, class changed ...).
// Refreshes every minute, when the page changes and when you come back to the browser tab.

const REFRESH_MS = 60 * 1000;
const SEEN_PREFIX = 'agenticx_seen_alerts_';

const CATEGORY_ICON = {
  TASK: ListChecks, LEAVE: CalendarDays, CLASS: BookOpen, MEETING: Users,
  REPORT: FileText, DOCUMENT: FolderOpen, ATTENDANCE: Clock,
};

const LEVEL = {
  DANGER: { dot: 'bg-rose-500', box: 'bg-rose-50 border-rose-200', icon: 'text-rose-600' },
  WARNING: { dot: 'bg-amber-500', box: 'bg-amber-50 border-amber-200', icon: 'text-amber-600' },
  SUCCESS: { dot: 'bg-emerald-500', box: 'bg-emerald-50 border-emerald-200', icon: 'text-emerald-600' },
  INFO: { dot: 'bg-blue-500', box: 'bg-blue-50 border-blue-200', icon: 'text-blue-600' },
};

function ago(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString([], { day: 'numeric', month: 'short' });
}

export default function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState('attention');
  const [data, setData] = useState({ alerts: [], unread: 0, items: [] });
  const loaded = useRef(false);
  const { user } = useAuth();
  const SEEN_KEY = `${SEEN_PREFIX}${user?.email || 'me'}`;
  const [seenAlerts, setSeenAlerts] = useState(() => {
    try { return JSON.parse(localStorage.getItem(SEEN_KEY) || '[]'); } catch { return []; }
  });
  const lastSeenId = useRef(null);
  const box = useRef(null);
  const navigate = useNavigate();
  const location = useLocation();

  const load = async () => {
    try {
      const res = await api.getNotificationSummary();
      // Pop up a short message for anything new since the last check (not on first load).
      const newestId = res.items[0]?.id || 0;
      if (lastSeenId.current !== null) {
        const fresh = res.items.filter((n) => !n.is_read && n.id > lastSeenId.current);
        if (fresh.length === 1) ui.toast.info(fresh[0].title);
        else if (fresh.length > 1) ui.toast.info(`${fresh.length} new notifications`);
        // Meeting reminders also show as a computer notification when the person allowed it.
        fresh.filter((n) => n.category === 'MEETING' && n.title.startsWith('Meeting in')).forEach((n) => {
          try {
            if ('Notification' in window && Notification.permission === 'granted') {
              const pop = new Notification(n.title, { body: n.message, icon: '/agenticx-logo.png', tag: `n${n.id}` });
              pop.onclick = () => { window.focus(); navigate(n.link || '/meetings'); pop.close(); };
            }
          } catch { /* not supported */ }
        });
      }
      lastSeenId.current = Math.max(lastSeenId.current || 0, newestId);
      setData(res);
      if (!loaded.current) {
        loaded.current = true;
        if (!res.alerts.length && res.unread) setTab('updates');
      }
    } catch { /* offline or logged out: keep the last data */ }
  };

  useEffect(() => {
    load();
    const id = setInterval(load, REFRESH_MS);
    const onFocus = () => load();
    window.addEventListener('focus', onFocus);
    return () => { clearInterval(id); window.removeEventListener('focus', onFocus); };
  }, []);

  // Pages change data (approving leave, submitting a report ...): refresh shortly after moving around.
  useEffect(() => { if (loaded.current) load(); setOpen(false); }, [location.pathname, location.search]);

  // Close when clicking outside or pressing Escape.
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  const go = (link) => { setOpen(false); if (link) navigate(link); };

  const openItem = async (n) => {
    if (!n.is_read) {
      setData((d) => ({ ...d, unread: Math.max(0, d.unread - 1), items: d.items.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)) }));
      api.markNotificationRead(n.id).catch(() => {});
    }
    go(n.link);
  };

  const markAll = async () => {
    try {
      await api.markAllNotificationsRead();
      setData((d) => ({ ...d, unread: 0, items: d.items.map((x) => ({ ...x, is_read: true })) }));
    } catch (err) {
      ui.toast.error(err.message);
    }
  };

  // The red count only shows what you have not seen yet. Opening the bell clears it:
  // updates are marked read on the server, and the reminders shown are remembered on this device
  // (a reminder counts again only if it changes, e.g. "2 tasks overdue" becomes "3 tasks overdue").
  const alertSig = (a) => `${a.key}|${a.title}`;
  const isAlertSeen = (a) => seenAlerts.includes(alertSig(a));
  const urgent = data.alerts.filter((a) => (a.level === 'DANGER' || a.level === 'WARNING') && !isAlertSeen(a)).length;
  const badge = data.unread + urgent;

  const openPanel = () => {
    setOpen(true);
    const sigs = data.alerts.map(alertSig);
    setSeenAlerts(sigs);
    try { localStorage.setItem(SEEN_KEY, JSON.stringify(sigs)); } catch { /* storage blocked */ }
    if (data.unread > 0) {
      // Keep the blue "new" highlight while the panel is open; the badge goes to zero now.
      setData((d) => ({ ...d, unread: 0 }));
      api.markAllNotificationsRead().catch(() => {});
    }
  };

  const tabBtn = (id, text, count) => (
    <button onClick={() => setTab(id)} className={`flex-1 py-2 text-xs font-bold border-b-2 ${tab === id ? 'border-blue-600 text-blue-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
      {text}{count ? <span className={`ml-1.5 px-1.5 py-0.5 rounded-full text-[10px] ${tab === id ? 'bg-blue-100' : 'bg-slate-100'}`}>{count}</span> : null}
    </button>
  );

  return (
    <div className="relative" ref={box}>
      <button
        onClick={() => (open ? setOpen(false) : openPanel())}
        aria-label={`Notifications${badge ? ` (${badge} new)` : ''}`}
        title="Notifications"
        className={`p-2 rounded-lg relative transition-colors ${open ? 'bg-blue-50 text-blue-700' : 'text-slate-500 hover:text-slate-800 hover:bg-slate-100'}`}
      >
        <Bell className="w-4 h-4" />
        {badge > 0 && (
          <span className={`absolute -top-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full text-[9px] font-bold text-white flex items-center justify-center ring-2 ring-white ${urgent ? 'bg-rose-600' : 'bg-blue-600'}`}>
            {badge > 99 ? '99+' : badge}
          </span>
        )}
      </button>

      {open && (
        <div className="fixed left-2 right-2 top-14 sm:absolute sm:left-auto sm:right-0 sm:top-auto sm:mt-2 sm:w-96 bg-white rounded-xl shadow-2xl border border-slate-200 z-50 flex flex-col max-h-[80vh]">
          <div className="px-4 pt-3 flex items-center justify-between">
            <span className="text-sm font-bold text-slate-900">Notifications</span>
            <button onClick={() => setOpen(false)} className="p-1 rounded-md text-slate-400 hover:bg-slate-100" aria-label="Close"><X className="w-4 h-4" /></button>
          </div>
          <div className="flex px-2 border-b border-slate-100">
            {tabBtn('attention', 'Needs attention', data.alerts.length)}
            {tabBtn('updates', 'Updates', data.unread)}
          </div>

          <div className="overflow-y-auto flex-1">
            {tab === 'attention' && (
              data.alerts.length === 0 ? (
                <div className="p-8 text-center">
                  <CheckCheck className="w-8 h-8 text-emerald-500 mx-auto" />
                  <p className="text-xs font-semibold text-slate-700 mt-2">All caught up</p>
                  <p className="text-[11px] text-slate-400">Nothing needs your attention right now.</p>
                </div>
              ) : (
                <div className="p-2 space-y-1.5">
                  {data.alerts.map((a) => {
                    const lv = LEVEL[a.level] || LEVEL.INFO;
                    const Icon = a.level === 'DANGER' || a.level === 'WARNING' ? AlertTriangle : (CATEGORY_ICON[a.category] || Info);
                    return (
                      <button key={a.key} onClick={() => go(a.link)} className={`w-full text-left p-2.5 rounded-lg border flex items-start gap-2.5 hover:brightness-95 ${lv.box}`}>
                        <Icon className={`w-4 h-4 flex-shrink-0 mt-0.5 ${lv.icon}`} />
                        <span className="min-w-0">
                          <span className="block text-xs font-bold text-slate-900">{a.title}</span>
                          {a.message && <span className="block text-[11px] text-slate-600">{a.message}</span>}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )
            )}

            {tab === 'updates' && (
              data.items.length === 0 ? (
                <p className="p-8 text-center text-xs text-slate-400">No notifications yet. You will see task, leave, class, meeting and report updates here.</p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {data.items.map((n) => {
                    const Icon = CATEGORY_ICON[n.category] || Info;
                    const lv = LEVEL[n.level] || LEVEL.INFO;
                    return (
                      <button key={n.id} onClick={() => openItem(n)} className={`w-full text-left px-4 py-3 flex items-start gap-3 hover:bg-slate-50 ${n.is_read ? '' : 'bg-blue-50/40'}`}>
                        <span className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 border ${lv.box}`}><Icon className={`w-4 h-4 ${lv.icon}`} /></span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-start justify-between gap-2">
                            <span className={`text-xs ${n.is_read ? 'font-semibold text-slate-700' : 'font-bold text-slate-900'}`}>{n.title}</span>
                            {!n.is_read && <span className={`w-2 h-2 rounded-full flex-shrink-0 mt-1 ${lv.dot}`} />}
                          </span>
                          {n.message && <span className="block text-[11px] text-slate-600 mt-0.5 line-clamp-2">{n.message}</span>}
                          <span className="block text-[10px] text-slate-400 mt-1">{ago(n.created_at)}{n.actor_name ? ` • ${n.actor_name}` : ''}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              )
            )}
          </div>

          {'Notification' in window && Notification.permission === 'default' && (
            <div className="border-t border-slate-100 p-2">
              <button onClick={() => Notification.requestPermission().then(() => setOpen(false))}
                className="w-full px-3 py-2 rounded-lg text-[11px] font-semibold text-blue-700 bg-blue-50 hover:bg-blue-100">
                Turn on computer alerts for meeting reminders
              </button>
            </div>
          )}
          {tab === 'updates' && data.unread > 0 && (
            <div className="border-t border-slate-100 p-2 flex justify-end">
              <button onClick={markAll} className="px-3 py-1.5 rounded-lg text-[11px] font-bold text-blue-700 hover:bg-blue-50 flex items-center gap-1"><CheckCheck className="w-3.5 h-3.5" /> Mark all as read</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
