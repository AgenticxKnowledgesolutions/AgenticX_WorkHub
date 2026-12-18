import React, { useState, useEffect } from 'react';
import { NavLink, Link, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import AgenticXLogo from './AgenticXLogo';
import { PROGRAMS, programByView } from '../utils/programs';
import {
  LayoutDashboard,
  GraduationCap,
  CheckSquare,
  FileText,
  Clock,
  Calendar,
  Users,
  FolderGit2,
  FileSpreadsheet,
  Building2,
  ShieldAlert,
  ExternalLink,
  BookOpen,
  Briefcase,
  ChevronDown,
  Wallet,
  Trash2
} from 'lucide-react';

export default function Sidebar({ open = false, onClose = () => {} }) {
  const { user, isDirector, isAdmin, isManager, isTrainer, isIntern } = useAuth();
  const role = user?.role || 'intern';

  // Role-customized navigation menus
  const getNavItems = () => {
    // Same plain labels for every role; each page itself shows only what that person may see.
    const common = [
      { to: '/tasks', label: 'My Tasks', icon: CheckSquare },
      { to: '/daily-reports', label: 'My Daily Report', icon: FileText },
      { to: '/attendance', label: 'Attendance', icon: Clock },
      { to: '/leave', label: 'Leave', icon: Calendar },
      { to: '/payroll', label: 'My Salary', icon: Wallet },
      { to: '/meetings', label: 'Meetings', icon: Users },
      { to: '/documents', label: 'Documents', icon: FolderGit2 },
    ];

    if (role === 'trainer') {
      return [
        { to: '/', label: 'Dashboard', icon: LayoutDashboard },
        { to: '/training', label: 'My Batches & Classes', icon: GraduationCap },
        ...common,
      ];
    }

    if (role === 'manager') {
      return [
        { to: '/', label: 'Dashboard', icon: LayoutDashboard },
        { to: '/tasks', label: 'Tasks', icon: CheckSquare },
        ...common.slice(1),
        { to: '/reports', label: 'Reports', icon: FileSpreadsheet },
        { to: '/employees', label: 'People', icon: Building2 },
      ];
    }

    if (role === 'intern' || role === 'receptionist') {
      return [
        { to: '/', label: 'Dashboard', icon: LayoutDashboard },
        ...common,
      ];
    }

    // Director and Admin
    return [
      { to: '/', label: 'Dashboard', icon: LayoutDashboard },
      {
        to: '/training', label: 'LMS & Training', icon: GraduationCap,
        children: PROGRAMS.map((p) => ({ view: p.view, label: p.plural, icon: p.icon })),
      },
      { to: '/tasks', label: 'Tasks', icon: CheckSquare },
      { to: '/daily-reports', label: 'Daily Work Reports', icon: FileText },
      { to: '/attendance', label: 'Attendance', icon: Clock },
      { to: '/leave', label: 'Leave', icon: Calendar },
      // Payroll (owner, 3 Dec 2026): only the Admin manages it; the Director sees only their own salary.
      { to: '/payroll', label: role === 'admin' ? 'Payroll' : 'My Salary', icon: Wallet },
      { to: '/meetings', label: 'Meetings', icon: Users },
      { to: '/documents', label: 'Documents', icon: FolderGit2 },
      { to: '/reports', label: 'Reports', icon: FileSpreadsheet },
      { to: '/employees', label: 'People', icon: Building2 },
      // Audit Log: Admin only (owner, 9 Dec 2026).
      ...(role === 'admin' ? [{ to: '/audit', label: 'Audit Log', icon: ShieldAlert }, { to: '/cleanup', label: 'Data clean-up', icon: Trash2 }] : []),
    ];
  };

  const navItems = getNavItems();

  // Sub-menu (e.g. LMS & Training): open automatically while on that page; can be toggled by click.
  const location = useLocation();
  const q = new URLSearchParams(location.search);
  const currentView = programByView(q.get('view'), q.get('tab')).view;
  const [openMenus, setOpenMenus] = useState({});
  useEffect(() => {
    if (location.pathname === '/training') setOpenMenus((m) => ({ ...m, '/training': true }));
  }, [location.pathname]);
  // On phones/tablets, close the slide-out menu after choosing a page.
  useEffect(() => { onClose(); }, [location.pathname, location.search]);

  return (
    <>
    {open && <div className="fixed inset-0 z-40 bg-slate-900/60 lg:hidden" onClick={onClose} aria-hidden="true" />}
    <aside className={`fixed inset-y-0 left-0 w-64 max-w-[85vw] bg-[#0B132B] text-slate-300 flex flex-col z-50 lg:z-40 border-r border-slate-800 shadow-xl select-none transition-transform duration-200 ${open ? 'translate-x-0' : '-translate-x-full'} lg:translate-x-0`}>
      {/* Brand Header */}
      <div className="h-16 px-5 flex items-center border-b border-slate-800/80 bg-[#090F24] flex-shrink-0">
        <AgenticXLogo inverted={true} />
      </div>

      {/* Main Navigation */}
      <div className="flex-1 py-4 px-3 space-y-1 overflow-y-auto">
        <div className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">Menu</div>

        {navItems.map((item) => {
          const Icon = item.icon;
          if (item.children) {
            const onPage = location.pathname === item.to;
            const open = !!openMenus[item.to];
            return (
              <div key={item.to}>
                <button
                  type="button"
                  onClick={() => setOpenMenus((m) => ({ ...m, [item.to]: !open }))}
                  className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-semibold transition-all group ${
                    onPage ? 'text-white bg-slate-800/70' : 'text-slate-400 hover:text-white hover:bg-slate-800/70'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <Icon className="w-4 h-4 transition-transform group-hover:scale-110" />
                    <span>{item.label}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {item.badge && (
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300 border border-blue-500/30">
                        {item.badge}
                      </span>
                    )}
                    <ChevronDown className={`w-3.5 h-3.5 transition-transform ${open ? 'rotate-180' : ''}`} />
                  </div>
                </button>
                {open && (
                  <div className="mt-1 ml-5 pl-3 border-l border-slate-700/70 space-y-1">
                    {item.children.map((c) => {
                      const SubIcon = c.icon;
                      const active = onPage && currentView === c.view;
                      return (
                        <Link
                          key={c.view}
                          to={`${item.to}?view=${c.view}`}
                          className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-[11px] font-semibold transition-all ${
                            active
                              ? 'bg-gradient-to-r from-blue-600 to-blue-700 text-white shadow-md shadow-blue-900/40'
                              : 'text-slate-400 hover:text-white hover:bg-slate-800/70'
                          }`}
                        >
                          <SubIcon className="w-3.5 h-3.5" />
                          <span>{c.label}</span>
                        </Link>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          }
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-semibold transition-all group ${
                  isActive
                    ? 'bg-gradient-to-r from-blue-600 to-blue-700 text-white shadow-md shadow-blue-900/40'
                    : 'text-slate-400 hover:text-white hover:bg-slate-800/70'
                }`
              }
            >
              <div className="flex items-center gap-3">
                <Icon className="w-4 h-4 transition-transform group-hover:scale-110" />
                <span>{item.label}</span>
              </div>
              {item.badge && (
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300 border border-blue-500/30">
                  {item.badge}
                </span>
              )}
            </NavLink>
          );
        })}
      </div>

      {/* Signed-in person */}
      <div className="p-3 border-t border-slate-800/80 bg-[#080E21] flex-shrink-0">
        <div className="flex items-center gap-3 px-2 py-1.5">
          <div className="w-9 h-9 rounded-full bg-gradient-to-tr from-blue-700 to-cyan-500 text-white flex items-center justify-center font-bold text-sm flex-shrink-0">
            {(user?.name || 'A')[0].toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold text-white truncate">{user?.name}</div>
            <div className="text-[11px] text-slate-400 truncate">{user?.designation || user?.role_label || user?.role}</div>
          </div>
          <a href="https://www.agenticx.co.in/" target="_blank" rel="noopener noreferrer" title="AgenticX website"
            className="p-1.5 rounded-md text-slate-500 hover:text-cyan-300 hover:bg-slate-800 transition-colors">
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>
      </div>
    </aside>
    </>
  );
}
