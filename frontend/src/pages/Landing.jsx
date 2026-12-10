import React from 'react';
import AgenticXLogo from '../components/AgenticXLogo';
import { ArrowRight, MapPin, CalendarDays, CheckSquare, GraduationCap } from 'lucide-react';

// Employee portal welcome page, shown before signing in (owner, 9 Dec 2026: "simple one page is enough").

const HIGHLIGHTS = [
  { icon: MapPin, label: 'Attendance' },
  { icon: CalendarDays, label: 'Leave & WFH' },
  { icon: CheckSquare, label: 'Tasks & reports' },
  { icon: GraduationCap, label: 'Training' },
];

export default function Landing({ onSignIn, onForgot }) {
  return (
    <div className="min-h-screen flex flex-col bg-[#0A1128] text-white font-sans relative overflow-hidden">
      <div className="absolute -top-40 right-0 w-[32rem] h-[32rem] bg-blue-600/20 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-0 -left-20 w-80 h-80 bg-cyan-500/10 rounded-full blur-3xl pointer-events-none" />

      <header className="relative max-w-5xl w-full mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
        <AgenticXLogo inverted size="small" />
        <button onClick={onSignIn} className="px-4 py-2 rounded-lg text-sm font-semibold bg-white/10 hover:bg-white/20 border border-white/15 transition-colors">
          Sign in
        </button>
      </header>

      <main className="relative flex-1 flex items-center">
        <div className="max-w-5xl w-full mx-auto px-4 sm:px-6 py-12">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">Employee Portal</p>
          <h1 className="mt-4 text-3xl sm:text-5xl font-bold tracking-tight leading-tight max-w-2xl">
            Welcome to AgenticX WorkHub
          </h1>
          <p className="mt-5 text-base text-slate-300 max-w-xl leading-relaxed">
            The internal workspace of AgenticX Knowledge Solutions LLP for attendance, leave, tasks,
            daily reports and training.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-4">
            <button onClick={onSignIn} className="inline-flex items-center gap-2 px-6 py-3 rounded-lg text-sm font-semibold bg-blue-600 hover:bg-blue-700 shadow-lg shadow-blue-900/40 transition-colors">
              Sign in to WorkHub <ArrowRight className="w-4 h-4" />
            </button>
            <button onClick={onForgot || onSignIn} className="text-sm text-slate-300 hover:text-white">
              Forgot password?
            </button>
          </div>

          <ul className="mt-10 flex flex-wrap gap-2">
            {HIGHLIGHTS.map(({ icon: Icon, label }) => (
              <li key={label} className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs text-slate-200 bg-white/5 border border-white/10">
                <Icon className="w-3.5 h-3.5 text-cyan-300" /> {label}
              </li>
            ))}
          </ul>

          <p className="mt-10 text-sm text-slate-400 max-w-xl leading-relaxed">
            <span className="text-slate-200 font-semibold">New employee?</span> Use the link in your
            "Welcome to AgenticX WorkHub" email to set your password, then sign in with your registered email.
            For help, contact the office administration.
          </p>
        </div>
      </main>

      <footer className="relative border-t border-white/10">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 py-4 flex flex-col sm:flex-row justify-between gap-1 text-xs text-slate-500">
          <span>© {new Date().getFullYear()} AgenticX Knowledge Solutions LLP · Kollam, Kerala</span>
          <span>For authorised use by AgenticX staff only.</span>
        </div>
      </footer>
    </div>
  );
}
