// Friendly dates for people (owner, 2 Dec 2026: "anyone easily identify"): '2026-12-10' -> 'Wed, 10 Dec'.
// The year is added only when it is not the current year.
export function niceDate(iso, { weekday = true } = {}) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  const opts = { day: 'numeric', month: 'short' };
  if (weekday) opts.weekday = 'short';
  if (d.getFullYear() !== new Date().getFullYear()) opts.year = 'numeric';
  return d.toLocaleDateString('en-GB', opts);
}

export function niceRange(a, b) {
  if (!b || a === b) return niceDate(a);
  return `${niceDate(a)} – ${niceDate(b)}`;
}

// '5.0' -> '5 days', '0.5' -> '½ day', '1.5' -> '1½ days'
export function niceDays(n) {
  const v = Number(n) || 0;
  const whole = Math.floor(v);
  const half = v - whole >= 0.5;
  const txt = `${whole || (half ? '' : '0')}${half ? '½' : ''}`;
  return `${txt} ${v === 1 || v === 0.5 ? 'day' : 'days'}`;
}

// Owner, 16 Dec 2026: every time in AM/PM. '17:05' or '17:05:00' -> '5:05 PM'. Text that is
// not a time (or already has AM/PM) is returned unchanged.
export function ampm(t) {
  if (!t) return '';
  const m = /^(\d{1,2}):(\d{2})/.exec(String(t));
  if (!m || /[AP]M/i.test(String(t))) return String(t);
  const h = Number(m[1]);
  return `${((h + 11) % 12) + 1}:${m[2]} ${h < 12 ? 'AM' : 'PM'}`;
}

// A Date (or ISO date-time) as '5:05 PM'.
export function clockTime(d) {
  const x = d instanceof Date ? d : new Date(d);
  return Number.isNaN(x.getTime()) ? '' : x.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true });
}
