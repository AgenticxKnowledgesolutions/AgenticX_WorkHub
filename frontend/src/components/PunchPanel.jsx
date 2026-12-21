import React, { useEffect, useState } from 'react';
import { ampm } from '../utils/dates';
import { Building2, Home, LogIn, LogOut, Loader2, MapPin, CheckCircle2, AlertTriangle, ShieldCheck } from 'lucide-react';
import { api } from '../services/api';
import { ui } from './DialogProvider';
import { getDeviceLocation } from '../utils/location';

// Punch in / out for the logged-in person (27 Nov 2026: trusted attendance).
// "In office" needs the device location to be inside the office area (checked by the server).
// "Work from home" is allowed anywhere; the location is still saved for the record.
// Used in the top-bar Punch window and on the Attendance page. Tells the rest of the app
// about changes with the 'attendance-changed' browser event.

const t5 = (t) => ampm(t);

export default function PunchPanel({ onDone }) {
  const [info, setInfo] = useState(null);
  const [mode, setMode] = useState('OFFICE');
  const [busy, setBusy] = useState('');
  const [problem, setProblem] = useState(null); // { text, code }

  const load = async () => {
    try { setInfo(await api.getAttendanceToday()); } catch (err) { setProblem({ text: err.message }); }
  };
  useEffect(() => { load(); }, []);

  const rec = info?.record;
  const checkedIn = !!rec?.check_in_time;
  const checkedOut = !!rec?.check_out_time;
  const onLeave = rec?.status === 'LEAVE' && !checkedIn;
  const needsLocation = mode === 'OFFICE' && info?.office_check_required;

  const done = (msg) => {
    ui.toast.success(msg);
    window.dispatchEvent(new Event('attendance-changed'));
    load();
    if (onDone) onDone();
  };

  const checkIn = async (revokeLeave = false) => {
    setProblem(null);
    let loc = null;
    try {
      setBusy('Finding your location…');
      loc = await getDeviceLocation();
    } catch (err) {
      if (needsLocation) { setProblem({ text: err.message, code: 'location' }); setBusy(''); return; }
      loc = null; // WFH (or no office set): location is optional
    }
    try {
      setBusy('Checking in…');
      const res = await api.checkIn({ is_wfh: mode === 'WFH', ...(loc || {}), ...(revokeLeave ? { revoke_leave: true } : {}) });
      done(`Checked in at ${t5(res.check_in_time)}${res.status === 'WFH' ? ' (Work from home)' : res.check_in_verified ? ' at the office' : ''}${res.is_late ? ' • late' : ''}.`);
    } catch (err) {
      setProblem({ text: err.message, code: err.code });
    } finally {
      setBusy('');
    }
  };

  const checkOut = async () => {
    const ok = await ui.confirm({ title: 'Check out now?', message: 'Your working hours for today will be calculated from your check-in time.', confirmText: 'Check Out' });
    if (!ok) return;
    setProblem(null);
    let loc = null;
    try { setBusy('Finding your location…'); loc = await getDeviceLocation({ timeout: 8000 }); } catch { loc = null; }
    try {
      setBusy('Checking out…');
      const res = await api.checkOut(loc || {});
      done(`Checked out. ${res.total_hours} hours today.`);
    } catch (err) {
      setProblem({ text: err.message, code: err.code });
    } finally {
      setBusy('');
    }
  };

  if (!info) {
    return <div className="p-6 text-center text-xs text-slate-400">{problem ? problem.text : 'Loading…'}</div>;
  }

  // Owner, 18 Dec 2026: work from home needs a request made before the day starts (30 min before the
  // start time). Staff without a waiting/approved request for today can't pick it here.
  const w = info.wfh || {};
  const wfhAllowed = w.free || w.request_status === 'PENDING' || w.request_status === 'APPROVED';
  const wfhSub = w.free ? 'Remote work · Online, from anywhere'
    : w.request_status === 'APPROVED' ? 'Your work from home for today is approved'
    : w.request_status === 'PENDING' ? 'Your request for today is waiting for approval'
    : w.request_status === 'REJECTED' ? 'Your request for today was not approved'
    : w.can_apply_today ? `No request for today. Apply on the Leave page by ${t5(w.apply_by)}`
    : 'No work-from-home request for today';

  const option = (id, Icon, title, sub, disabled = false) => (
    <button type="button" disabled={disabled} onClick={() => { setMode(id); setProblem(null); }}
      className={`flex-1 text-left p-3 rounded-xl border-2 transition-all disabled:opacity-60 disabled:cursor-not-allowed ${mode === id ? 'border-blue-600 bg-blue-50' : 'border-slate-200 hover:border-slate-300 bg-white'}`}>
      <span className="flex items-center gap-2 text-sm font-bold text-slate-900"><Icon className={`w-4 h-4 ${mode === id ? 'text-blue-600' : 'text-slate-400'}`} /> {title}</span>
      <span className="block text-[11px] text-slate-500 mt-0.5">{sub}</span>
    </button>
  );

  return (
    <div className="space-y-4">
      {/* Today's status */}
      {checkedIn ? (
        <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900 space-y-1">
          <div className="flex items-center gap-2 font-bold"><CheckCircle2 className="w-4 h-4 text-emerald-600" />
            Checked in at {t5(rec.check_in_time)}{rec.is_late ? ` (late by ${rec.late_minutes} min)` : ''}
            {checkedOut && ` • out at ${t5(rec.check_out_time)} (${rec.total_hours} h)`}
          </div>
          <div className="flex items-center gap-1.5 text-emerald-800">
            {rec.status === 'WFH'
              ? <><Home className="w-3.5 h-3.5" /> Work from home</>
              : rec.check_in_verified
                ? <><ShieldCheck className="w-3.5 h-3.5" /> At {rec.check_in_office_name || 'the office'} (location confirmed)</>
                : <><Building2 className="w-3.5 h-3.5" /> Office</>}
          </div>
        </div>
      ) : onLeave ? (
        <div className="space-y-3">
          <div className="p-3 rounded-xl bg-violet-50 border border-violet-200 text-xs text-violet-900">
            You are on approved leave today. If you have come to work anyway, check in below: <strong>today's leave will be
            cancelled and returned to your leave balance</strong>, and the Director will be told.
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            {option('OFFICE', Building2, 'In office', info.office_check_required ? 'Your location must be inside the office' : 'Working from the office today')}
            {option('WFH', Home, 'Work from home', wfhSub, !wfhAllowed)}
          </div>
        </div>
      ) : (
        <>
          <div className="flex flex-col sm:flex-row gap-2">
            {option('OFFICE', Building2, 'In office', info.office_check_required ? 'Your location must be inside the office' : 'Working from the office today')}
            {option('WFH', Home, 'Work from home', wfhSub, !wfhAllowed)}
          </div>
          {needsLocation && (
            <p className="text-[11px] text-slate-500 flex items-start gap-1.5"><MapPin className="w-3.5 h-3.5 flex-shrink-0 mt-px text-blue-600" />
              Your browser will ask to share your location. Allow it so we can confirm you are at the office
              {info.offices?.length === 1 ? ` (within ${info.offices[0].radius_m} m)` : ''}. Location is used only for attendance.
            </p>
          )}
        </>
      )}

      {problem && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 space-y-2">
          <div className="flex items-start gap-2"><AlertTriangle className="w-4 h-4 flex-shrink-0 text-rose-600" /><span>{problem.text}</span></div>
          {!checkedIn && problem.code === 'wfh_not_requested' && w.can_apply_today && (
            <a href="/leave?tab=wfh" className="block text-[11px] font-bold text-indigo-700 hover:underline">Go to Leave → Work from home to apply</a>
          )}
          {!checkedIn && mode === 'OFFICE' && (problem.code === 'outside_office' || problem.code === 'location' || problem.code === 'location_inaccurate' || problem.code === 'location_required') && wfhAllowed && (
            <button type="button" onClick={() => { setMode('WFH'); setProblem(null); }} className="text-[11px] font-bold text-blue-700 hover:underline">Working from home today? Switch to Work from home</button>
          )}
        </div>
      )}

      <div className="flex justify-end gap-2">
        {!checkedIn && onLeave && (
          <button type="button" onClick={async () => {
            const ok = await ui.confirm({ title: 'Came to work on a leave day?', message: "Today's approved leave will be cancelled and 1 day returned to your leave balance.", confirmText: 'Yes, check me in' });
            if (ok) checkIn(true);
          }} disabled={!!busy}
            className="px-5 py-2.5 rounded-xl text-xs font-bold bg-violet-600 hover:bg-violet-700 text-white shadow-sm disabled:opacity-70 flex items-center gap-2">
            {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogIn className="w-4 h-4" />}
            {busy || 'I came to work: Check In'}
          </button>
        )}
        {!checkedIn && !onLeave && (
          <button type="button" onClick={() => checkIn()} disabled={!!busy}
            className="px-5 py-2.5 rounded-xl text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white shadow-sm disabled:opacity-70 flex items-center gap-2">
            {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogIn className="w-4 h-4" />}
            {busy || (mode === 'WFH' ? 'Check In (Work from home)' : 'Check In at Office')}
          </button>
        )}
        {checkedIn && !checkedOut && (
          <button type="button" onClick={checkOut} disabled={!!busy}
            className="px-5 py-2.5 rounded-xl text-xs font-bold bg-slate-800 hover:bg-slate-900 text-white disabled:opacity-70 flex items-center gap-2">
            {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <LogOut className="w-4 h-4" />}
            {busy || 'Check Out'}
          </button>
        )}
      </div>
    </div>
  );
}
