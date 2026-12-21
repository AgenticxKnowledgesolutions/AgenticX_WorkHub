import React, { useState } from 'react';
import AgenticXLogo from '../components/AgenticXLogo';
import { api } from '../services/api';
import { Lock, CheckCircle2, AlertTriangle, Eye, EyeOff } from 'lucide-react';

// Opened from the "set your password" link in the welcome email: /set-password?uid=...&token=...
export default function SetPassword() {
  const params = new URLSearchParams(window.location.search);
  const uid = params.get('uid') || '';
  const token = params.get('token') || '';
  const [password, setPassword] = useState('');
  const [show, setShow] = useState({ pw: false, confirm: false });   // eye icon (owner, 21 Dec 2026)
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null);
  const [loading, setLoading] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8) { setError('Use at least 8 characters.'); return; }
    if (password !== confirm) { setError('The two passwords do not match.'); return; }
    try {
      setLoading(true);
      const res = await api.setPassword(uid, token, password);
      setDone(res.email || '');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const goToLogin = () => { window.location.href = '/'; };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-xl p-8 space-y-6">
        <AgenticXLogo />
        {!uid || !token ? (
          <div className="space-y-3 text-center">
            <AlertTriangle className="w-8 h-8 text-amber-500 mx-auto" />
            <p className="text-sm font-bold text-slate-900">This link is incomplete.</p>
            <p className="text-xs text-slate-500">Please open the full link from your email, or use "Forgot password?" on the sign-in page to get a new one.</p>
            <button onClick={goToLogin} className="text-xs font-bold text-blue-600 hover:underline">Go to login</button>
          </div>
        ) : done !== null ? (
          <div className="space-y-3 text-center">
            <CheckCircle2 className="w-10 h-10 text-emerald-500 mx-auto" />
            <p className="text-sm font-bold text-slate-900">Your password is set.</p>
            <p className="text-xs text-slate-500">Log in with {done || 'your email'} and your new password.</p>
            <button onClick={goToLogin} className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold">Go to Login</button>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <div>
              <h1 className="text-lg font-bold text-slate-900">Set your password</h1>
              <p className="text-xs text-slate-500 mt-1">Choose a password for your AgenticX WorkHub account. Use at least 8 characters; avoid common words or only numbers.</p>
            </div>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input type={show.pw ? 'text' : 'password'} autoComplete="new-password" placeholder="New password" value={password} onChange={(e) => setPassword(e.target.value)}
                className="w-full pl-9 pr-10 py-2.5 text-sm border border-slate-200 rounded-xl focus:ring-2 focus:ring-blue-500" />
              <button type="button" onClick={() => setShow((s) => ({ ...s, pw: !s.pw }))} aria-label={show.pw ? 'Hide password' : 'Show password'}
                title={show.pw ? 'Hide password' : 'Show password'} className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100">
                {show.pw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input type={show.confirm ? 'text' : 'password'} autoComplete="new-password" placeholder="Confirm new password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
                className="w-full pl-9 pr-10 py-2.5 text-sm border border-slate-200 rounded-xl focus:ring-2 focus:ring-blue-500" />
              <button type="button" onClick={() => setShow((s) => ({ ...s, confirm: !s.confirm }))} aria-label={show.confirm ? 'Hide password' : 'Show password'}
                title={show.confirm ? 'Hide password' : 'Show password'} className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100">
                {show.confirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            {error && <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700">{error}</div>}
            <button type="submit" disabled={loading} className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold disabled:opacity-60">
              {loading ? 'Saving…' : 'Set Password'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
