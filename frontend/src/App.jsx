import React, { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import Sidebar from './components/Sidebar';
import Navbar from './components/Navbar';
import Modal from './components/Modal';
import PunchPanel from './components/PunchPanel';

// Pages
import Dashboard from './pages/Dashboard';
import LmsTraining from './pages/LmsTraining';
import TaskManager from './pages/TaskManager';
import DailyReports from './pages/DailyReports';
import Attendance from './pages/Attendance';
import LeavePortal from './pages/LeavePortal';
import Meetings from './pages/Meetings';
import Documents from './pages/Documents';
import Reports from './pages/Reports';
import Employees from './pages/Employees';
import AuditLog from './pages/AuditLog';
import DataCleanup from './pages/DataCleanup';
import Payroll from './pages/Payroll';
import Login from './pages/Login';
import Landing from './pages/Landing';
import SetPassword from './pages/SetPassword';

function AppLayout() {
  const { user } = useAuth();
  // Logged out: welcome page first, sign-in page at /login (owner, 9 Dec 2026). A "you were signed out"
  // notice goes straight to the sign-in page so it is not missed.
  const [path, setPath] = useState(window.location.pathname);
  const go = (to) => { window.history.pushState({}, '', to); setPath(window.location.pathname); };
  React.useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);
  const [isQuickCheckInOpen, setIsQuickCheckInOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false); // side menu on phones/tablets

  // The link in the welcome email opens this page, logged in or not.
  if (window.location.pathname === '/set-password') {
    return <SetPassword />;
  }

  if (!user) {
    if (path === '/login' || sessionStorage.getItem('agenticx_login_notice')) {
      return <Login onBack={() => go('/')} />;
    }
    return <Landing onSignIn={() => go('/login')} onForgot={() => go('/login?forgot=1')} />;
  }

  return (
    <div className="min-h-screen bg-slate-50 font-sans">
      <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
      <div className="lg:pl-64 flex flex-col min-h-screen min-w-0">
        <Navbar onOpenCheckInModal={() => setIsQuickCheckInOpen(true)} onOpenMenu={() => setMenuOpen(true)} />
        <main className="flex-1 p-3 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto min-w-0">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/training" element={<LmsTraining />} />
            <Route path="/tasks" element={<TaskManager />} />
            <Route path="/daily-reports" element={<DailyReports />} />
            <Route path="/attendance" element={<Attendance />} />
            <Route path="/leave" element={<LeavePortal />} />
            <Route path="/meetings" element={<Meetings />} />
            <Route path="/documents" element={<Documents />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/employees" element={<Employees />} />
            <Route path="/audit" element={<AuditLog />} />
            <Route path="/cleanup" element={<DataCleanup />} />
            <Route path="/payroll" element={<Payroll />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>

      {/* Punch window (top-bar button) */}
      <Modal isOpen={isQuickCheckInOpen} onClose={() => setIsQuickCheckInOpen(false)} title="Attendance">
        <PunchPanel onDone={() => setTimeout(() => setIsQuickCheckInOpen(false), 600)} />
      </Modal>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppLayout />
      </AuthProvider>
    </BrowserRouter>
  );
}

