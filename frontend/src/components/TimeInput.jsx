import React from 'react';

// Owner, 16 Dec 2026: every time in AM/PM. The browser's own time box follows the computer's clock
// setting (sometimes 24-hour), so WorkHub uses this picker instead: hour 1-12, minutes, AM/PM.
// value / onChange use 'HH:MM' (24-hour) so the server and the rest of the code stay the same.
const pad = (n) => String(n).padStart(2, '0');

function split(value) {
  const m = /^(\d{1,2}):(\d{2})/.exec(value || '');
  if (!m) return null;
  const h = Number(m[1]);
  return { h12: ((h + 11) % 12) + 1, min: m[2], pm: h >= 12 };
}

export default function TimeInput({ value, onChange, required = false, allowEmpty = false, step = 5, className = '', ariaLabel = 'Time' }) {
  const cur = split(value);
  const set = (h12, min, pm) => onChange(`${pad((h12 % 12) + (pm ? 12 : 0))}:${min}`);
  const mins = [];
  for (let i = 0; i < 60; i += step) mins.push(pad(i));
  if (cur && !mins.includes(cur.min)) mins.push(cur.min);
  mins.sort();
  const box = 'px-2 py-2 text-xs border border-slate-200 rounded-lg bg-white focus:ring-2 focus:ring-blue-500 min-w-0';
  const empty = !cur;
  const start = (patch) => {
    const base = cur || { h12: 9, min: '00', pm: false };
    const next = { ...base, ...patch };
    set(next.h12, next.min, next.pm);
  };
  return (
    <div className={`flex items-center gap-1 ${className}`} role="group" aria-label={ariaLabel}>
      <select required={required} aria-label={`${ariaLabel} hour`} className={`${box} flex-1`} value={empty ? '' : cur.h12}
        onChange={(e) => (e.target.value === '' ? onChange('') : start({ h12: Number(e.target.value) }))}>
        {(empty || allowEmpty) && <option value="">{allowEmpty ? '--' : 'Hour'}</option>}
        {[12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((h) => <option key={h} value={h}>{h}</option>)}
      </select>
      <span className="text-slate-400 font-bold">:</span>
      <select required={required} aria-label={`${ariaLabel} minutes`} className={`${box} flex-1`} value={empty ? '' : cur.min}
        onChange={(e) => start({ min: e.target.value })}>
        {empty && <option value="">Min</option>}
        {mins.map((m) => <option key={m} value={m}>{m}</option>)}
      </select>
      <select aria-label={`${ariaLabel} AM or PM`} className={`${box} flex-1`} value={empty ? '' : (cur.pm ? 'PM' : 'AM')}
        onChange={(e) => start({ pm: e.target.value === 'PM' })}>
        {empty && <option value="">–</option>}
        <option value="AM">AM</option>
        <option value="PM">PM</option>
      </select>
    </div>
  );
}
