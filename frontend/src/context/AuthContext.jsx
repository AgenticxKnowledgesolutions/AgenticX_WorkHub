import React, { createContext, useContext, useEffect, useState } from 'react';
import { endSession } from '../services/api';

const AuthContext = createContext(null);

// The signed-in person as the pages use it (built from the login reply or /auth/me).
const toUserData = (u) => ({
  ...u,
  name: `${u.first_name || ''} ${u.last_name || ''}`.trim() || u.email,
  employee_id: u.employee_profile?.employee_id || '',
  designation: u.employee_profile?.designation || '',
  department: u.employee_profile?.department || '',
});

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem('agenticx_user');
    if (saved) {
      try { return JSON.parse(saved); } catch (e) { /* ignore */ }
    }
    return null;
  });

  const [token, setToken] = useState(() => localStorage.getItem('agenticx_token') || null);

  // On opening the app, confirm the saved login still works; if not, go back to the login screen.
  useEffect(() => {
    const saved = localStorage.getItem('agenticx_token');
    if (!saved) return;
    fetch('/api/v1/auth/me/', { headers: { Authorization: `Token ${saved}` } })
      .then(async (res) => {
        if (res.status === 401 || res.status === 403) {
          setUser(null);
          setToken(null);
          endSession('Your session has ended. Please log in again.');
          return;
        }
        // 18 Dec 2026: refresh the saved details, so a role change shows in the menu at once.
        if (res.ok) {
          const me = await res.json().catch(() => null);
          if (me && me.id) {
            const fresh = toUserData(me);
            setUser(fresh);
            localStorage.setItem('agenticx_user', JSON.stringify(fresh));
          }
        }
      })
      .catch(() => { /* server unreachable: keep the session */ });
  }, []);

  const login = async (email, password) => {
    const resp = await fetch('/api/v1/auth/login/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: email.trim().toLowerCase(), password }),
    });

    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      const e = new Error(err.detail || 'Invalid email or password');
      e.retryAfter = err.retry_after || 0;   // seconds left on a login lock (owner, 21 Dec 2026)
      throw e;
    }

    const data = await resp.json();
    const userData = toUserData(data.user);

    setUser(userData);
    setToken(data.token);
    localStorage.setItem('agenticx_user', JSON.stringify(userData));
    localStorage.setItem('agenticx_token', data.token);
    return userData;
  };

  const logout = () => {
    setUser(null);
    setToken(null);
    localStorage.removeItem('agenticx_user');
    localStorage.removeItem('agenticx_token');
  };

  const replaceToken = (newToken) => {
    setToken(newToken);
    localStorage.setItem('agenticx_token', newToken);
  };

  const isDirector = user?.role === 'director';
  const isAdmin = user?.role === 'admin' || isDirector;
  const isManager = user?.role === 'manager' || isAdmin;
  const isTrainer = user?.role === 'trainer';
  const isIntern = user?.role === 'intern';

  return (
    <AuthContext.Provider value={{
      user,
      token,
      login,
      logout,
      replaceToken,
      isDirector,
      isAdmin,
      isManager,
      isTrainer,
      isIntern,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
