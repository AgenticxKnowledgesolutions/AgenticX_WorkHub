import React, { useState, useEffect } from 'react';
import { ampm } from '../utils/dates';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { ui } from './DialogProvider';
import Modal from './Modal';
import NotificationBell from './NotificationBell';
import {
  Clock,
  UserCheck,

  LogOut,
  Calendar,
  ShieldCheck,
  KeyRound,
  Menu,
  Eye,
  EyeOff
} from 'lucide-react';

export default function Navbar({ onOpenCheckInModal, onOpenMenu }) {
  const { user, logout, replaceToken } = useAuth();
  const [pwForm, setPwForm] = useState(null); // { current, next, confirm }
  const [pwSaving, setPwSaving] = useState(false);
  const [showPw, setShowPw] = useState(false);
  // 5 wrong current passwords -> 10 minutes' pause with the time left (owner, 21 Dec 2026).
  const [pwLockUntil, setPwLockUntil] = useState(0);
  const [pwNow, setPwNow] = useState(Date.now());
  const pwLeft = Math.max(0, Math.ceil((pwLockUntil - pwNow) / 1000));
  useEffect(() => {
    if (!pwLockUntil) return undefined;
    const t = setInterval(() => { setPwNow(Date.now()); if (Date.now() >= pwLockUntil) setPwLockUntil(0); }, 1000);
    return () => clearInterval(t);
  }, [pwLockUntil]);
  const pwMmss = `${Math.floor(pwLeft / 60)}:${String(pwLeft % 60).padStart(2, '0')}`;

  const savePassword = async (e) => {
    e.preventDefault();
    if (pwForm.next.length < 8) { ui.toast.error('Use at least 8 characters for the new password.'); return; }
    if (pwForm.next !== pwForm.confirm) { ui.toast.error('The two new passwords do not match.'); return; }
    setPwSaving(true);
    try {
      const res = await api.changePassword(pwForm.current, pwForm.next);
      if (res.token) replaceToken(res.token);
      setPwForm(null);
      ui.toast.success('Password changed. Other devices have been logged out.');
    } catch (err) {
      if (err.retryAfter) { setPwLockUntil(Date.now() + err.retryAfter * 1000); setPwNow(Date.now()); }
      else ui.toast.error(err.message);
    } finally {
      setPwSaving(false);
    }
  };
  const [currentTime, setCurrentTime] = useState(new Date());
  // Real attendance status for the Punch pill (was always "Checked In" before 27 Nov 2026).
  const [punch, setPunch] = useState(null); // today's record or null
  const loadPunch = () => api.getAttendanceToday().then((r) => setPunch(r.record)).catch(() => {});
  useEffect(() => {
    loadPunch();
    const id = setInterval(loadPunch, 5 * 60 * 1000);
    window.addEventListener('attendance-changed', loadPunch);
    return () => { clearInterval(id); window.removeEventListener('attendance-changed', loadPunch); };
  }, []);
  const checkedIn = !!punch?.check_in_time;
  const checkedOut = !!punch?.check_out_time;

  useEffect(() => {
    const timer = setInterval(() => setCurrentTime(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const formattedTime = currentTime.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true });
  const formattedDate = currentTime.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });


  return (
    <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-md border-b border-slate-200 px-3 sm:px-6 h-14 sm:h-16 flex items-center transition-all duration-200">
      <div className="w-full flex items-center justify-between gap-2 sm:gap-4">
        {/* Left: menu button (phones/tablets), date/time, check-in */}
        <div className="flex items-center gap-2 sm:gap-4 min-w-0">
          <button onClick={onOpenMenu} className="xl:hidden p-2 -ml-1 rounded-lg text-slate-600 hover:bg-slate-100" title="Menu" aria-label="Open menu">
            <Menu className="w-5 h-5" />
          </button>
          <div className="hidden xl:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-100 text-slate-700 text-xs font-medium border border-slate-200/80 whitespace-nowrap">
            <Calendar className="w-3.5 h-3.5 text-blue-600" />
            <span>{formattedDate}</span>
            <span className="text-slate-300">|</span>
            <Clock className="w-3.5 h-3.5 text-cyan-600" />
            <span className="font-mono font-semibold">{formattedTime}</span>
          </div>

          {/* Quick Check-in pill */}
          <button
            onClick={onOpenCheckInModal}
            title="Check in / check out"
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all whitespace-nowrap flex-shrink-0 ${
              checkedOut ? 'bg-slate-50 text-slate-600 border-slate-300 hover:bg-slate-100'
                : checkedIn ? 'bg-emerald-50 text-emerald-700 border-emerald-300 hover:bg-emerald-100'
                  : 'bg-amber-50 text-amber-700 border-amber-300 hover:bg-amber-100'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${checkedOut ? 'bg-slate-400' : checkedIn ? 'bg-emerald-500' : 'bg-amber-500 animate-pulse'}`} />
            <span className="hidden sm:inline">
              {checkedOut ? `Checked out ${ampm(punch.check_out_time)}`
                : checkedIn ? `Checked in ${ampm(punch.check_in_time)}${punch.status === 'WFH' ? ' (WFH)' : ''}`
                  : 'Not checked in'}
            </span>
            <span className="sm:hidden">{checkedIn ? (checkedOut ? 'Out' : 'In') : 'Punch'}</span>
          </button>
        </div>

        {/* Right: Authenticated Role Badge (Read-Only), Notifications & Profile */}
        <div className="flex items-center gap-1.5 sm:gap-3">
          {/* Authenticated Secure Role Badge (Read-only, non-switchable) */}
          <div className="hidden xl:flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-blue-50 text-blue-800 border border-blue-200 shadow-xs whitespace-nowrap">
            <ShieldCheck className="w-3.5 h-3.5 text-blue-600" />
            <span className="capitalize">{user?.role}</span>
          </div>

          {/* Notifications */}
          <NotificationBell />

          {/* User Profile Chip */}
          <div className="flex items-center gap-1 sm:gap-2.5 pl-1.5 sm:pl-2 border-l border-slate-200">
            <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-blue-700 via-blue-600 to-cyan-500 text-white flex items-center justify-center font-bold text-xs shadow-sm">
              {user?.name ? user.name[0] : 'A'}
            </div>
            <div className="hidden md:flex flex-col text-left min-w-0 max-w-[180px]">
              <span className="text-xs font-bold text-slate-900 leading-tight truncate">{user?.name}</span>
              <span className="text-[10px] text-slate-500 leading-tight truncate">{user?.designation}</span>
            </div>
            <button
              onClick={() => { setShowPw(false); setPwForm({ current: '', next: '', confirm: '' }); }}
              title="Change Password"
              className="p-1.5 rounded-lg text-slate-400 hover:text-blue-600 hover:bg-blue-50 transition-colors ml-1"
            >
              <KeyRound className="w-4 h-4" />
            </button>
            <button
              onClick={logout}
              title="Sign Out"
              className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors ml-1"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      <Modal isOpen={!!pwForm} onClose={() => setPwForm(null)} title="Change Password" maxWidth="max-w-md">
        {pwForm && (
          <form onSubmit={savePassword} className="space-y-3">
            {[['current', 'Current password', 'current-password'], ['next', 'New password (at least 8 characters)', 'new-password'], ['confirm', 'Confirm new password', 'new-password']].map(([k, lbl, ac]) => (
              <div key={k}>
                <label className="block text-xs font-bold text-slate-700 mb-1">{lbl}</label>
                <div className="relative">
                  <input required type={showPw ? 'text' : 'password'} autoComplete={ac} value={pwForm[k]} onChange={(e) => setPwForm({ ...pwForm, [k]: e.target.value })}
                    className="w-full pl-3 pr-10 py-2.5 text-sm text-slate-900 bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500" />
                  <button type="button" onClick={() => setShowPw((v) => !v)} title={showPw ? 'Hide passwords' : 'Show passwords'}
                    className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-slate-700">
                    {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            ))}
            <p className="text-[11px] text-slate-500">Avoid common words, your name, or only numbers.</p>
            {pwLeft > 0 && (
              <div role="alert" className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-800">
                <span className="font-bold">Too many wrong current passwords.</span> Try again in{' '}
                <span className="font-mono font-bold text-amber-900">{pwMmss}</span>, or sign out and use "Forgot password?".
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setPwForm(null)} className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">Cancel</button>
              <button type="submit" disabled={pwSaving || pwLeft > 0} className="px-4 py-2 text-xs font-bold rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-60">{pwLeft > 0 ? `Try again in ${pwMmss}` : pwSaving ? 'Saving…' : 'Change Password'}</button>
            </div>
          </form>
        )}
      </Modal>
    </header>
  );
}
