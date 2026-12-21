import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import logoImg from '../assets/agenticx-logo.png';
import { Lock, Mail, ArrowRight, ShieldCheck, Eye, EyeOff, ArrowLeft, MailCheck, Timer } from 'lucide-react';

// Sign-in page: original dark design (owner preference, 27 Nov 2026), brand shown as "AgenticX WorkHub".
export default function Login({ onBack }) {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(() => {
    const notice = sessionStorage.getItem('agenticx_login_notice');
    if (notice) sessionStorage.removeItem('agenticx_login_notice');
    return notice;
  });

  // Login lock (owner, 21 Dec 2026): after 5 wrong passwords the email waits 10 minutes; show the time left.
  const [lock, setLock] = useState(null);          // { email, until (ms) }
  const [now, setNow] = useState(Date.now());
  const lockLeft = lock && lock.email === email.trim().toLowerCase() ? Math.max(0, Math.ceil((lock.until - now) / 1000)) : 0;
  useEffect(() => {
    if (!lock) return undefined;
    const t = setInterval(() => {
      setNow(Date.now());
      if (Date.now() >= lock.until) { setLock(null); setError(null); }
    }, 1000);
    return () => clearInterval(t);
  }, [lock]);
  const mmss = (sec) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;

  // "Forgot password?" (owner, 9 Dec 2026): emails a one-time link to set a new password.
  const [forgot, setForgot] = useState(() => new URLSearchParams(window.location.search).has('forgot'));
  const [sent, setSent] = useState('');
  const sendReset = async (e) => {
    e.preventDefault();
    if (!email.trim()) { setError('Please enter your login email.'); return; }
    try {
      setLoading(true);
      setError(null);
      setSent((await api.forgotPassword(email.trim())).detail);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };
  const backToLogin = () => { setForgot(false); setSent(''); setError(null); };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!email || !password) {
      setError('Please enter both your email and password.');
      return;
    }
    try {
      setLoading(true);
      setError(null);
      await login(email, password);
    } catch (err) {
      if (err.retryAfter) {
        setLock({ email: email.trim().toLowerCase(), until: Date.now() + err.retryAfter * 1000 });
        setNow(Date.now());
        setError(null);
        return;
      }
      setError(err.message || 'Sign-in failed. Please check your email and password.');
    } finally {
      setLoading(false);
    }
  };

  const inputCls = 'w-full pl-9 py-2.5 text-sm sm:text-xs bg-slate-900 border border-slate-700 text-white rounded-xl focus:ring-2 focus:ring-blue-500 focus:outline-none placeholder-slate-500';

  return (
    <div className="min-h-screen bg-[#070D1E] flex flex-col justify-center py-10 px-4 sm:px-6 lg:px-8 relative overflow-hidden select-none">
      {/* Background glow */}
      <div className="absolute top-0 left-1/4 w-96 h-96 bg-blue-600/10 rounded-full blur-3xl pointer-events-none"></div>
      <div className="absolute bottom-0 right-1/4 w-96 h-96 bg-cyan-600/10 rounded-full blur-3xl pointer-events-none"></div>

      <div className="mx-auto w-full max-w-md relative z-10 text-center">
        <div className="inline-flex flex-col items-center">
          <div className="relative p-2 rounded-2xl bg-[#090F24] border border-cyan-500/30 shadow-lg shadow-cyan-950/40 overflow-hidden">
            <div className="absolute inset-0 bg-gradient-to-tr from-cyan-500/10 to-blue-600/10 blur-md pointer-events-none"></div>
            <img src={logoImg} alt="AgenticX" className="w-24 h-24 object-contain rounded-xl relative z-10" />
          </div>
          <h1 className="mt-4 text-2xl font-bold tracking-tight text-white">
            AgenticX <span className="text-cyan-400">WorkHub</span>
          </h1>
        </div>
        <p className="text-xs text-slate-400 max-w-xs mx-auto mt-2 px-2">
          Employee, Task & Training Management
        </p>
      </div>

      <div className="mt-8 mx-auto w-full max-w-md relative z-10">
        <div className="bg-[#0F172A] py-7 px-5 shadow-2xl rounded-2xl sm:px-10 border border-slate-800">
          {error && (
            <div role="alert" className="mb-4 p-3 rounded-xl bg-rose-950/60 border border-rose-800 text-rose-300 text-xs font-semibold flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-rose-500 flex-shrink-0"></span>
              <span>{error}</span>
            </div>
          )}

          {lockLeft > 0 && !forgot && (
            <div role="alert" className="mb-4 p-3 rounded-xl bg-amber-950/50 border border-amber-800 text-amber-200 text-xs flex items-start gap-2.5">
              <Timer className="w-4 h-4 mt-0.5 flex-shrink-0 text-amber-400" />
              <div>
                <p className="font-bold">Too many wrong attempts</p>
                <p className="mt-0.5 text-amber-200/80">For your safety this login is paused. Try again in{' '}
                  <span className="font-mono font-bold text-white text-sm">{mmss(lockLeft)}</span>, or use "Forgot password?" below.</p>
              </div>
            </div>
          )}

          {forgot ? (
            sent ? (
              <div className="space-y-4">
                <div className="p-3 rounded-xl bg-emerald-950/50 border border-emerald-800 text-emerald-300 text-xs flex gap-2">
                  <MailCheck className="w-4 h-4 flex-shrink-0 mt-0.5" /><span>{sent}</span>
                </div>
                <button type="button" onClick={backToLogin} className="w-full py-2.5 px-4 rounded-xl text-xs font-bold text-white bg-slate-800 hover:bg-slate-700 flex items-center justify-center gap-2">
                  <ArrowLeft className="w-4 h-4" /> Back to sign in
                </button>
              </div>
            ) : (
              <form className="space-y-4" onSubmit={sendReset} noValidate>
                <div>
                  <h2 className="text-sm font-bold text-white">Forgot your password?</h2>
                  <p className="text-[11px] text-slate-400 mt-1">Enter your login email. We'll email you a link to set a new password.</p>
                </div>
                <div>
                  <label htmlFor="reset-email" className="block text-xs font-bold text-slate-300 mb-1">Email Address</label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input id="reset-email" type="email" autoComplete="username" required value={email} autoFocus
                      onChange={(e) => setEmail(e.target.value)} className={`${inputCls} pr-3`} placeholder="e.g. name@agenticx.co.in" />
                  </div>
                </div>
                <button type="submit" disabled={loading}
                  className="w-full py-2.5 px-4 rounded-xl text-xs font-bold text-white bg-gradient-to-r from-blue-600 via-blue-500 to-cyan-500 hover:from-blue-500 hover:to-cyan-400 shadow-lg shadow-blue-900/50 transition-all flex items-center justify-center gap-2 disabled:opacity-70">
                  <span>{loading ? 'Sending…' : 'Send me a link'}</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
                <button type="button" onClick={backToLogin} className="w-full text-[11px] text-slate-400 hover:text-white flex items-center justify-center gap-1">
                  <ArrowLeft className="w-3 h-3" /> Back to sign in
                </button>
              </form>
            )
          ) : (
          <form className="space-y-4" onSubmit={handleSubmit} noValidate>
            <div>
              <label htmlFor="email" className="block text-xs font-bold text-slate-300 mb-1">Email Address</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input id="email" type="email" autoComplete="username" required value={email}
                  onChange={(e) => setEmail(e.target.value)} className={`${inputCls} pr-3`} placeholder="e.g. name@agenticx.co.in" />
              </div>
            </div>

            <div>
              <label htmlFor="password" className="block text-xs font-bold text-slate-300 mb-1">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input id="password" type={showPw ? 'text' : 'password'} autoComplete="current-password" required value={password}
                  onChange={(e) => setPassword(e.target.value)} className={`${inputCls} pr-10`} placeholder="••••••••••••" />
                <button type="button" onClick={() => setShowPw(!showPw)} aria-label={showPw ? 'Hide password' : 'Show password'}
                  className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-md text-slate-500 hover:text-slate-200">
                  {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <button type="submit" disabled={loading || lockLeft > 0}
              className="w-full py-2.5 px-4 rounded-xl text-xs font-bold text-white bg-gradient-to-r from-blue-600 via-blue-500 to-cyan-500 hover:from-blue-500 hover:to-cyan-400 shadow-lg shadow-blue-900/50 transition-all flex items-center justify-center gap-2 disabled:opacity-70">
              <span>{lockLeft > 0 ? `Try again in ${mmss(lockLeft)}` : loading ? 'Signing in…' : 'Sign In to WorkHub'}</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>
          )}

          <div className="mt-6 pt-4 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
            <span className="flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-cyan-400" />
              <span>Secure sign-in</span>
            </span>
            {!forgot && (
              <button type="button" onClick={() => { setForgot(true); setError(null); }} className="text-cyan-400 hover:text-cyan-300 font-semibold">
                Forgot password?
              </button>
            )}
          </div>
        </div>

        {onBack && (
          <button type="button" onClick={onBack} className="mt-4 mx-auto flex items-center gap-1 text-[11px] text-slate-400 hover:text-white">
            <ArrowLeft className="w-3 h-3" /> About WorkHub
          </button>
        )}
        <p className="mt-4 text-center text-xs text-slate-500">
          © {new Date().getFullYear()} AgenticX Knowledge Solutions LLP • Kollam, Kerala
        </p>
      </div>
    </div>
  );
}
