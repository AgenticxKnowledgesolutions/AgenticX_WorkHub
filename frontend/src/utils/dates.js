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

// Owner, 23 Dec 2026: only the real leave days, no holidays. Days next to each other are joined:
// ['2026-12-21','2026-12-22','2026-12-24'] -> 'Mon, 21 Dec – Tue, 22 Dec, Thu, 24 Dec'.
// Without a list (older data) it falls back to the From – To range.
export function niceDayList(dates, a, b) {
  if (!Array.isArray(dates) || !dates.length) return niceRange(a, b);
  const runs = [];
  dates.forEach((iso) => {
    const last = runs[runs.length - 1];
    const next = last && new Date(`${last[1]}T00:00:00`);
    if (next) next.setDate(next.getDate() + 1);
    const nextIso = next && `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}-${String(next.getDate()).padStart(2, '0')}`;
    if (last && nextIso === iso) last[1] = iso; else runs.push([iso, iso]);
  });
  return runs.map(([x, y]) => niceRange(x, y)).join(', ');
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
