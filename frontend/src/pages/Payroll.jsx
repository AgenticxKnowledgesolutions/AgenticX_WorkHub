// Payroll (owner, 3 Dec 2026).
// Admin: monthly pay, salaries, salary advances. Everyone else (Director included): only their own salary.
// One day's pay = monthly salary / 30. Loss of Pay days come from Leave. An advance is taken from the next salary.
import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { niceDate } from '../utils/dates';
import { api } from '../services/api';
import { ui } from '../components/DialogProvider';
import Modal from '../components/Modal';
import { Wallet, ChevronLeft, ChevronRight, Download, Printer, Plus, CheckCircle2, AlertTriangle, RefreshCw, Landmark, Lock, Eye, EyeOff,
  CreditCard, BadgeCheck, ShieldCheck, HeartPulse, CalendarDays, UserRound, Pencil, LayoutDashboard, FileText, Banknote } from 'lucide-react';

const rupees = (v) => (v === null || v === undefined || v === '' ? '—'
  : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`);
const days = (v) => { const n = Number(v) || 0; return `${n % 1 ? n.toFixed(1) : n} day${n === 1 ? '' : 's'}`; };
const monthKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
const monthName = (key) => new Date(`${key}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
const thisMonth = () => monthKey(new Date());
const card = 'bg-white rounded-2xl border border-slate-200 shadow-sm';
const btn = 'px-4 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-1.5';
const btnPrimary = `${btn} bg-blue-600 hover:bg-blue-700 text-white shadow-sm`;
const btnGhost = `${btn} bg-white border border-slate-200 text-slate-700 hover:bg-slate-50`;
const input = 'w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500';
const label = 'block text-xs font-bold text-slate-700 mb-1';

export default function Payroll() {
  const { user } = useAuth();
  const isPayrollAdmin = user?.role === 'admin';
  const [params, setParams] = useSearchParams();
  const tabs = isPayrollAdmin ? ['month', 'salaries', 'advances', 'mine'] : ['mine'];
  const tab = tabs.includes(params.get('tab')) ? params.get('tab') : tabs[0];
  const [summary, setSummary] = useState(null);
  const loadSummary = () => { if (isPayrollAdmin) api.getPayrollAdminSummary().then(setSummary).catch(() => {}); };
  useEffect(loadSummary, [isPayrollAdmin]);

  return (
    <div className="space-y-6">
      <div className={`${card} p-5`}>
        <div className="flex items-center gap-2">
          <Wallet className="w-5 h-5 text-blue-600" />
          <h1 className="text-xl font-bold text-slate-900">{isPayrollAdmin ? 'Payroll' : 'My Salary'}</h1>
        </div>
        <p className="text-xs text-slate-500 mt-1">
          {isPayrollAdmin
            ? 'Monthly pay, salaries and salary advances. One day\'s pay = monthly salary ÷ 30. Loss of Pay days come from Leave automatically.'
            : 'Your monthly salary, Loss of Pay and salary advances.'}
        </p>
      </div>

      {isPayrollAdmin && (
        <div className="flex border-b border-slate-200 gap-5 overflow-x-auto">
          {[['month', 'Monthly pay'], ['salaries', `Salaries${summary?.no_salary ? ` (${summary.no_salary} not set)` : ''}`],
            ['advances', `Advances${summary?.advances_waiting ? ` (${summary.advances_waiting} waiting)` : ''}`], ['mine', 'My salary']].map(([id, text]) => (
            <button key={id} onClick={() => setParams({ tab: id })}
              className={`pb-3 text-xs font-bold border-b-2 whitespace-nowrap ${tab === id ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{text}</button>
          ))}
        </div>
      )}

      {tab === 'month' && <MonthlyPay onChange={loadSummary} goSalaries={() => setParams({ tab: 'salaries' })} />}
      {tab === 'salaries' && <Salaries onChange={loadSummary} />}
      {tab === 'advances' && <Advances summary={summary} onChange={loadSummary} />}
      {tab === 'mine' && <MySalary />}
    </div>
  );
}

// ---------------------------------------------------------------- Admin: monthly pay
function MonthlyPay({ onChange, goSalaries }) {
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [slip, setSlip] = useState(null);
  const load = () => api.getPayrollMonth(month).then(setData).catch((e) => ui.toast.error(e.message));
  useEffect(() => { setData(null); load(); }, [month]);
  const shift = (n) => { const d = new Date(`${month}-01T00:00:00`); d.setMonth(d.getMonth() + n); setMonth(monthKey(d)); };
  const act = async (fn, msg) => {
    setBusy(true);
    try { setData(await fn()); if (msg) ui.toast.success(msg); onChange(); } catch (e) { ui.toast.error(e.message); } finally { setBusy(false); }
  };
  const run = data?.run;
  const t = data?.totals;
  const status = !run ? 'none' : run.status;
  const future = month > thisMonth();

  const finalize = async () => {
    const early = !data.month_over;
    if (!(await ui.confirm({
      title: `Finalise ${monthName(month)}?`,
      message: `${early ? 'This month has not ended yet: Loss of Pay after today will not be counted.\n\n' : ''}Salaries are locked, advances are taken back, and each person can see their salary details.`,
      confirmText: 'Finalise',
    }))) return;
    act(() => api.finalizePayroll(month), 'Payroll finalised.');
  };
  const reopen = async () => {
    const reason = await ui.prompt({ title: `Reopen ${monthName(month)}?`, message: 'Advance recoveries are given back and the month can be changed again.', label: 'Reason', required: true, confirmText: 'Reopen', danger: true });
    if (reason) act(() => api.reopenPayroll(month, reason), 'Reopened.');
  };

  return (
    <div className="space-y-4">
      <div className={`${card} p-4 flex flex-wrap items-center justify-between gap-3`}>
        <div className="flex items-center gap-1">
          <button onClick={() => shift(-1)} className="p-1.5 rounded-lg hover:bg-slate-100" title="Previous month"><ChevronLeft className="w-4 h-4" /></button>
          <span className="text-sm font-bold text-slate-800 w-36 text-center">{monthName(month)}</span>
          <button onClick={() => shift(1)} disabled={month >= thisMonth()} className="p-1.5 rounded-lg hover:bg-slate-100 disabled:opacity-30" title="Next month"><ChevronRight className="w-4 h-4" /></button>
          <span className={`ml-2 text-[11px] font-bold px-2 py-0.5 rounded ${status === 'FINALIZED' ? 'bg-emerald-50 text-emerald-700' : status === 'DRAFT' ? 'bg-amber-50 text-amber-700' : 'bg-slate-100 text-slate-500'}`}>
            {status === 'FINALIZED' ? 'Finalised' : status === 'DRAFT' ? 'Draft (not final)' : 'Not prepared'}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {status === 'none' && !future && <button disabled={busy} onClick={() => act(() => api.preparePayroll(month), 'Payroll prepared.')} className={btnPrimary}><Plus className="w-4 h-4" /> Prepare payroll</button>}
          {status === 'DRAFT' && <button disabled={busy} onClick={load} className={btnGhost}><RefreshCw className="w-4 h-4" /> Recalculate</button>}
          {status === 'DRAFT' && <button disabled={busy} onClick={finalize} className={btnPrimary}><CheckCircle2 className="w-4 h-4" /> Finalise</button>}
          {status === 'FINALIZED' && t && t.paid < t.people && <button disabled={busy} onClick={() => act(() => api.markSalariesPaid(month, true), 'Marked as paid.')} className={btnPrimary}><CheckCircle2 className="w-4 h-4" /> Mark all paid</button>}
          {status === 'FINALIZED' && <button disabled={busy} onClick={reopen} className={btnGhost}>Reopen</button>}
          {run && <button onClick={() => api.downloadPayrollCSV(month).catch((e) => ui.toast.error(e.message))} className={btnGhost}><Download className="w-4 h-4" /> Excel</button>}
        </div>
      </div>

      {data?.no_salary?.length > 0 && (
        <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800 flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-1.5"><AlertTriangle className="w-4 h-4" /> No salary set for: <strong>{data.no_salary.map((e) => e.employee_name).join(', ')}</strong>. They are left out of this month.</span>
          <button onClick={goSalaries} className="font-bold underline">Set salaries</button>
        </div>
      )}

      {!data ? <p className="text-xs text-slate-400">Loading…</p> : !run ? (
        <div className={`${card} p-10 text-center text-xs text-slate-500`}>
          {future ? 'This month has not started yet.' : <>Payroll for {monthName(month)} is not prepared yet. Press <strong>Prepare payroll</strong>: WorkHub fills in everyone's salary and Loss of Pay from Leave. You can check it before finalising.</>}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {[['People', t.people, `Consolidated pay ${rupees(t.consolidated)}`], ['Gross pay', rupees(t.gross), 'incl. overtime, bonus, etc.'],
              ['Deductions', rupees(t.deductions), `LOP ${rupees(t.lop_amount)} • Advance ${rupees(t.advance)}`],
              ['Net to pay', rupees(t.net), status === 'FINALIZED' ? `${t.paid} of ${t.people} paid` : 'Draft']].map(([k, v, sub]) => (
              <div key={k} className={`${card} p-4`}>
                <div className="text-[10px] font-bold uppercase text-slate-500">{k}</div>
                <div className="text-xl font-extrabold text-slate-900 mt-1">{v}</div>
                {sub && <div className="text-[11px] text-slate-500 mt-0.5">{sub}</div>}
              </div>
            ))}
          </div>

          <div className={`${card} overflow-x-auto`}>
            <table className="w-full text-left text-xs min-w-[760px]">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
                <tr><th className="px-4 py-3">Employee</th><th className="px-4 py-3 text-right">Consolidated pay</th><th className="px-4 py-3 text-right">Gross pay</th>
                  <th className="px-4 py-3 text-right">Loss of Pay</th><th className="px-4 py-3 text-right">Deductions</th><th className="px-4 py-3 text-right">Net pay</th><th className="px-4 py-3 text-right">Status</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.payslips.map((p) => (
                  <tr key={p.id} onClick={() => setSlip(p)} className="hover:bg-slate-50 cursor-pointer">
                    <td className="px-4 py-3"><div className="font-bold text-slate-900">{p.employee_name}</div><div className="text-[10px] text-slate-400">{p.employee_id_code} • {p.designation}</div></td>
                    <td className="px-4 py-3 text-right font-medium">{rupees(p.consolidated_pay)}</td>
                    <td className="px-4 py-3 text-right">{rupees(p.gross_pay)}{Number(p.gross_pay) > Number(p.monthly_salary) && <div className="text-[10px] text-emerald-700">+{rupees(Number(p.gross_pay) - Number(p.monthly_salary))} extras</div>}</td>
                    <td className="px-4 py-3 text-right">{Number(p.lop_amount) ? <><span className="font-semibold text-rose-600">−{rupees(p.lop_amount)}</span><div className="text-[10px] text-slate-400">{days(Number(p.lop_days) + Number(p.not_joined_days) + Number(p.after_leaving_days || 0))}</div></> : <span className="text-slate-300">—</span>}</td>
                    <td className="px-4 py-3 text-right" title={[p.adjustment_note, p.arrears_note && `Earlier months: ${p.arrears_note}`].filter(Boolean).join(' | ')}>
                      <span className="font-semibold text-rose-600">−{rupees(Number(p.total_deductions) - Number(p.lop_amount))}</span>
                      {Number(p.advance_deduction) > 0 && <div className="text-[10px] text-amber-700">incl. advance {rupees(p.advance_deduction)}</div>}
                    </td>
                    <td className="px-4 py-3 text-right text-sm font-extrabold text-slate-900">{rupees(p.net_pay)}</td>
                    <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                      {status === 'DRAFT' ? <button onClick={() => setSlip(p)} className="text-[11px] font-semibold text-blue-600 hover:underline">Adjust</button>
                        : p.is_paid ? <button onClick={() => act(() => api.markSalariesPaid(month, false, [p.id]))} className="text-[11px] font-bold text-emerald-700" title="Click to undo">Paid {p.paid_on ? niceDate(p.paid_on, { weekday: false }) : ''}</button>
                          : <button onClick={() => act(() => api.markSalariesPaid(month, true, [p.id]), 'Marked as paid.')} className="text-[11px] font-semibold text-blue-600 hover:underline">Mark paid</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-[11px] text-slate-500">Click a row to see or print the salary slip.{status === 'DRAFT' ? ' Click Adjust to add overtime, bonus, commission or holiday pay. While it is a draft, Loss of Pay and advances update by themselves.' : ''}</p>
        </>
      )}

      <Modal isOpen={!!slip} onClose={() => setSlip(null)} title={slip ? `${slip.employee_name}: ${monthName(month)}` : ''}>
        {slip && <PayslipView slip={slip} editable={status === 'DRAFT'} onSaved={() => { setSlip(null); load(); }} />}
      </Modal>
    </div>
  );
}

// ---------------------------------------------------------------- payslip (view / adjust / print)
// Layout (owner, 4 Dec 2026): Employee details | Gross pay (earnings) | Deductions | Net pay.
const GENDER = { FEMALE: 'Female', MALE: 'Male', OTHER: 'Other' };

function slipParts(slip, showRate) {
  const n = (v) => Number(v || 0);
  const leftDays = n(slip.after_leaving_days);
  const unpaid = n(slip.lop_days) + n(slip.not_joined_days) + leftDays;
  const arrears = n(slip.arrears_amount);
  const earnings = [
    ['Basic pay', slip.basic], ['HRA', slip.hra], ['Conveyance', slip.conveyance], ['Other allowances', slip.other_allowance],
    n(slip.overtime_amount) ? [`Overtime (${n(slip.overtime_hours)} h × ${rupees(slip.overtime_rate)})`, slip.overtime_amount] : null,
    n(slip.bonus) ? ['Bonus', slip.bonus] : null,
    n(slip.commission) ? ['Commission', slip.commission] : null,
    n(slip.holiday_pay) ? ['Holiday pay', slip.holiday_pay] : null,
    n(slip.other_addition) ? [`Other${slip.adjustment_note ? ` (${slip.adjustment_note})` : ''}`, slip.other_addition] : null,
    arrears > 0 ? ['Correction for an earlier month', arrears] : null,
  ].filter((r) => r && (n(r[1]) || ['Basic pay'].includes(r[0])));
  const deductions = [
    unpaid ? [`Loss of Pay: ${days(slip.lop_days)}${n(slip.not_joined_days) ? ` + ${days(slip.not_joined_days)} before joining` : ''}${leftDays ? ` + ${days(leftDays)} after leaving` : ''}${showRate ? ` × ${rupees(slip.per_day)}` : ''}`, slip.lop_amount] : null,
    ['Provident Fund (PF)', slip.pf], ['ESI', slip.esi], ['Professional tax', slip.professional_tax], ['Income tax (TDS)', slip.tds],
    ['Health insurance', slip.health_insurance], ['Other fixed deduction', slip.fixed_other_deduction],
    n(slip.other_deduction) ? [`Other${slip.adjustment_note ? ` (${slip.adjustment_note})` : ''}`, slip.other_deduction] : null,
    arrears < 0 ? ['Correction for an earlier month', -arrears] : null,
    n(slip.advance_deduction) ? ['Salary advance taken back', slip.advance_deduction] : null,
  ].filter((r) => r && n(r[1]));
  return { earnings, deductions };
}

function PayslipView({ slip, editable = false, onSaved, showRate = true }) {
  const [ex, setEx] = useState({
    overtime_hours: String(Number(slip.overtime_hours) || ''), overtime_rate: String(Number(slip.overtime_rate) || ''),
    bonus: String(Number(slip.bonus) || ''), commission: String(Number(slip.commission) || ''), holiday_pay: String(Number(slip.holiday_pay) || ''),
    other_addition: String(Number(slip.other_addition) || ''), other_deduction: String(Number(slip.other_deduction) || ''), adjustment_note: slip.adjustment_note || '',
  });
  const m = slip.master || {};
  const { earnings, deductions } = slipParts(slip, showRate);
  const monthLabel = new Date(`${slip.month}T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
  const details = [
    ['Employee ID', m.employee_id], ['Name', m.name], ['Job title', m.job_title], ['Department', m.department],
    ['Join date', m.join_date ? niceDate(m.join_date, { weekday: false }) : ''], ['Leave date', m.leave_date ? niceDate(m.leave_date, { weekday: false }) : ''],
    ['Date of birth', m.date_of_birth ? niceDate(m.date_of_birth, { weekday: false }) : ''], ['Gender', m.gender],
    ['PAN', m.pan], ['PF UAN', m.uan], ['ESI no.', m.esi_number],
    ['Bank', [m.bank_name, m.bank_account].filter(Boolean).join(' • ')], ['IFSC', m.ifsc],
  ].filter(([, v]) => v);
  const netRows = [['Net pay', rupees(slip.net_pay)], ['Payment date', slip.paid_on ? niceDate(slip.paid_on, { weekday: false }) : 'Not paid yet'],
    ['Payment type', slip.payment_type || 'Bank transfer'], ['Hours worked', `${Number(slip.hours_worked) || 0} h`]];

  const save = async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(Object.entries(ex).map(([k, v]) => [k, k === 'adjustment_note' ? v : (v || '0')]));
    try { await api.adjustPayslip(slip.id, body); ui.toast.success('Saved.'); onSaved(); } catch (err) { ui.toast.error(err.message); }
  };
  const print = () => {
    const w = window.open('', '_blank', 'width=820,height=900');
    if (!w) return;
    const esc = (s) => String(s ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    const rows = (list) => list.map(([k, v]) => `<tr><td>${esc(k)}</td><td class="r">${esc(rupees(v))}</td></tr>`).join('');
    w.document.write(`<html><head><title>Salary slip ${esc(m.name)} ${esc(monthLabel)}</title><style>
      body{font-family:Arial,sans-serif;color:#0f172a;padding:28px;font-size:12px}h1{font-size:18px;margin:0}h2{font-size:13px;color:#475569;font-weight:normal;margin:4px 0 16px}
      .grid{display:grid;grid-template-columns:1fr 1fr;gap:6px 24px;margin-bottom:16px}.grid div span{color:#64748b}
      .cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}table{width:100%;border-collapse:collapse}th{text-align:left;background:#0f172a;color:#fff;padding:6px 8px;font-size:12px}
      td{padding:6px 8px;border-bottom:1px solid #e2e8f0}td.r{text-align:right}tr.t td{font-weight:bold;border-top:2px solid #0f172a}
      .net{margin-top:16px;padding:12px;border:2px solid #0f172a;display:flex;justify-content:space-between;font-size:14px}.net b{font-size:18px}
      .foot{font-size:10px;color:#64748b;margin-top:18px}</style></head><body>
      <h1>AgenticX Knowledge Solutions LLP</h1><h2>Salary slip for ${esc(monthLabel)}</h2>
      <div class="grid">${details.map(([k, v]) => `<div><span>${esc(k)}:</span> <b>${esc(v)}</b></div>`).join('')}</div>
      <div class="cols"><table><tr><th>Gross pay</th><th class="r"></th></tr>${rows(earnings)}<tr class="t"><td>Gross pay</td><td class="r">${esc(rupees(slip.gross_pay))}</td></tr></table>
      <table><tr><th>Deductions</th><th class="r"></th></tr>${rows(deductions)}<tr class="t"><td>Total deductions</td><td class="r">${esc(rupees(slip.total_deductions))}</td></tr></table></div>
      <div class="net"><span>Net pay</span><b>${esc(rupees(slip.net_pay))}</b></div>
      <p>Payment date: ${esc(netRows[1][1])} • Payment type: ${esc(netRows[2][1])} • Consolidated (fixed) pay: ${esc(rupees(slip.consolidated_pay))}</p>
      ${slip.lop_dates?.length ? `<p class="foot">Loss of Pay dates: ${esc(slip.lop_dates.join(', '))}</p>` : ''}
      <p class="foot">This is a computer-generated salary slip.</p></body></html>`);
    w.document.close(); w.focus(); w.print();
  };
  const amountTable = (title, list, totalLabel, total, color) => (
    <div className="rounded-xl border border-slate-200 overflow-hidden">
      <div className="px-3 py-2 bg-slate-800 text-white text-[11px] font-bold uppercase tracking-wider">{title}</div>
      <table className="w-full text-xs"><tbody className="divide-y divide-slate-100">
        {list.length === 0 && <tr><td className="px-3 py-2 text-slate-400">None</td></tr>}
        {list.map(([k, v]) => <tr key={k}><td className="px-3 py-1.5 text-slate-600">{k}</td><td className={`px-3 py-1.5 text-right font-semibold ${color}`}>{rupees(v)}</td></tr>)}
        <tr className="bg-slate-50"><td className="px-3 py-2 font-bold">{totalLabel}</td><td className="px-3 py-2 text-right font-extrabold">{rupees(total)}</td></tr>
      </tbody></table>
    </div>
  );
  return (
    <div className="space-y-4">
      {details.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1 text-xs p-3 rounded-xl bg-slate-50 border border-slate-200">
          {details.map(([k, v]) => <div key={k}><span className="text-slate-500">{k}:</span> <span className="font-semibold text-slate-800">{v}</span></div>)}
        </div>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {amountTable('Gross pay', earnings, 'Gross pay', slip.gross_pay, 'text-slate-900')}
        {amountTable('Deductions', deductions, 'Total deductions', slip.total_deductions, 'text-rose-600')}
      </div>
      <div className="p-3 rounded-xl border-2 border-slate-800 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
        {netRows.map(([k, v], i) => <div key={k}><div className="text-[10px] font-bold uppercase text-slate-500">{k}</div><div className={i === 0 ? 'text-lg font-extrabold text-slate-900' : 'font-semibold text-slate-800'}>{v}</div></div>)}
      </div>
      <p className="text-[11px] text-slate-500">Consolidated (fixed) pay: <strong>{rupees(slip.consolidated_pay)}</strong> <span className="text-slate-400">(earnings {rupees(slip.monthly_salary)} − fixed deductions)</span>{slip.lop_dates?.length > 0 ? ` • Loss of Pay dates: ${slip.lop_dates.map((d) => niceDate(d.slice(0, 10)) + (d.length > 10 ? ` ${d.slice(11)}` : '')).join(', ')}` : ''}</p>
      {editable ? (
        <form onSubmit={save} className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-3">
          <p className="text-xs font-bold text-slate-700">This month's extras (optional)</p>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {[['overtime_hours', 'Overtime hours'], ['overtime_rate', 'Rate per hour (₹)'], ['bonus', 'Bonus (₹)'], ['commission', 'Commission (₹)'],
              ['holiday_pay', 'Holiday pay (₹)'], ['other_addition', 'Other addition (₹)'], ['other_deduction', 'Other deduction (₹)']].map(([k, l]) => (
              <div key={k}><label className={label}>{l}</label><input type="number" min="0" step="any" className={input} value={ex[k]} onChange={(e) => setEx({ ...ex, [k]: e.target.value })} /></div>
            ))}
          </div>
          <div><label className={label}>Note (needed for other addition / deduction; shown on the slip)</label><input className={input} value={ex.adjustment_note} onChange={(e) => setEx({ ...ex, adjustment_note: e.target.value })} placeholder="e.g. Festival allowance" /></div>
          <div className="flex justify-end"><button type="submit" className={btnPrimary}>Save</button></div>
        </form>
      ) : (
        <div className="flex justify-end"><button onClick={print} className={btnGhost}><Printer className="w-4 h-4" /> Print / save as PDF</button></div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- shared bits for salary / pay details forms
// Owner, 4 Dec 2026: "salary structure, payment details: make UI/UX better".
function MoneyRow({ label: text, value, onChange, required = false, hint }) {
  return (
    <label className="flex items-center justify-between gap-3 py-1.5">
      <span className="text-xs text-slate-700">{text}{required && <span className="text-rose-500"> *</span>}{hint && <span className="block text-[10px] text-slate-400">{hint}</span>}</span>
      <span className="relative w-32 shrink-0">
        <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-xs text-slate-400">₹</span>
        <input type="number" min="0" step="any" required={required} value={value} onChange={(e) => onChange(e.target.value)} placeholder="0"
          className="w-full pl-6 pr-2 py-1.5 text-xs text-right border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500" />
      </span>
    </label>
  );
}

const PAY_GROUPS = [
  ['Personal', [['date_of_birth', 'Date of birth', 'date'], ['gender', 'Gender', 'gender']]],
  ['Tax, PF & ESI', [['pan', 'PAN', 'upper', 'ABCDE1234F', 10], ['uan', 'PF UAN'], ['esi_number', 'ESI number']]],
  ['Bank & payment', [['bank_name', 'Bank name', 'text', 'e.g. SBI, Kollam'], ['bank_account', 'Account number', 'text'],
    ['ifsc', 'IFSC', 'upper', 'SBIN0001234', 11], ['payment_type', 'Payment type', 'paytype']]],
];
const PAY_TYPES = { BANK: 'Bank transfer', UPI: 'UPI', CHEQUE: 'Cheque', CASH: 'Cash' };

function PayDetailsFields({ value, onChange }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      {PAY_GROUPS.map(([title, fields]) => (
        <div key={title} className="rounded-xl border border-slate-200 p-3 space-y-2.5">
          <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">{title}</p>
          {fields.map(([k, text, kind = 'text', ph = '', max]) => (
            <div key={k}><label className={label}>{text}</label>
              {kind === 'gender' ? (
                <select className={input} value={value[k] || ''} onChange={(e) => set(k, e.target.value)}><option value="">—</option>{Object.entries(GENDER).map(([g, l]) => <option key={g} value={g}>{l}</option>)}</select>
              ) : kind === 'paytype' ? (
                <select className={input} value={value[k] || 'BANK'} onChange={(e) => set(k, e.target.value)}>{Object.entries(PAY_TYPES).map(([g, l]) => <option key={g} value={g}>{l}</option>)}</select>
              ) : (
                <input type={kind === 'date' ? 'date' : 'text'} className={input} placeholder={ph} maxLength={max} value={value[k] || ''}
                  onChange={(e) => set(k, kind === 'upper' ? e.target.value.toUpperCase() : e.target.value)} />
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

function PayDetailsView({ d }) {
  const show = (k, kind) => {
    const v = d?.[k];
    if (!v) return <span className="text-slate-300">Not given</span>;
    if (kind === 'date') return niceDate(v, { weekday: false });
    if (kind === 'gender') return GENDER[v] || v;
    if (kind === 'paytype') return PAY_TYPES[v] || v;
    return v;
  };
  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      {PAY_GROUPS.map(([title, fields]) => (
        <div key={title} className="rounded-xl border border-slate-200 p-3">
          <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">{title}</p>
          <dl className="divide-y divide-slate-100 text-xs">
            {fields.map(([k, text, kind]) => (
              <div key={k} className="flex justify-between gap-3 py-1.5"><dt className="text-slate-500">{text}</dt><dd className="font-semibold text-slate-800 text-right break-all">{show(k, kind)}</dd></div>
            ))}
          </dl>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Admin: salaries
const EARN = [['basic', 'Basic pay *'], ['hra', 'HRA'], ['conveyance', 'Conveyance'], ['other_allowance', 'Other allowances']];
const DEDUCT = [['pf', 'Provident Fund (PF)'], ['esi', 'ESI'], ['professional_tax', 'Professional tax'], ['tds', 'Income tax (TDS)'],
  ['health_insurance', 'Health insurance'], ['fixed_other_deduction', 'Other deduction']];

function Salaries({ onChange }) {
  const [rows, setRows] = useState(null);
  const [form, setForm] = useState(null);
  const [pay, setPay] = useState(null);
  const [history, setHistory] = useState([]);
  const [tab, setTab] = useState('salary');
  const [filter, setFilter] = useState('all'); // all | nosalary | nobank
  const [q, setQ] = useState('');
  const load = () => api.getSalaryOverview().then(setRows).catch((e) => ui.toast.error(e.message));
  useEffect(() => { load(); }, []);
  const num = (v) => (Number(v) ? String(Number(v)) : '');
  const open = async (r, startTab = 'salary') => {
    const c = r.current || {};
    setForm({ employee: r.employee, name: r.employee_name, code: r.employee_id_code, designation: r.designation,
      effective_from: `${thisMonth()}-01`, note: '', ...Object.fromEntries([...EARN, ...DEDUCT].map(([k]) => [k, num(c[k])])) });
    setTab(startTab); setHistory([]); setPay(null);
    try { setHistory(await api.getSalaryHistory(r.employee)); } catch { /* ignore */ }
    try { const p = await api.getPayDetails(r.employee); setPay({ payment_type: 'BANK', gender: '', ...p, employee: r.employee }); } catch { setPay({ employee: r.employee, payment_type: 'BANK' }); }
  };
  const earnTotal = form ? EARN.reduce((s, [k]) => s + (Number(form[k]) || 0), 0) : 0;
  const fixedDed = form ? DEDUCT.reduce((s, [k]) => s + (Number(form[k]) || 0), 0) : 0;
  const save = async (e) => {
    e.preventDefault();
    const body = { employee: form.employee, effective_from: form.effective_from, note: form.note,
      ...Object.fromEntries([...EARN, ...DEDUCT].map(([k]) => [k, form[k] || '0'])) };
    try { await api.setSalary(body); ui.toast.success('Salary saved.'); setForm(null); load(); onChange(); } catch (err) { ui.toast.error(err.message); }
  };
  const savePay = async (e) => {
    e.preventDefault();
    const { employee, date_of_birth, gender, pan, uan, esi_number, bank_name, bank_account, ifsc, payment_type } = pay;
    try { await api.savePayDetails({ employee, date_of_birth: date_of_birth || null, gender: gender || '', pan, uan, esi_number, bank_name, bank_account, ifsc, payment_type }); ui.toast.success('Pay details saved.'); load(); } catch (err) { ui.toast.error(err.message); }
  };
  const remove = async (h) => {
    if (!(await ui.confirm({ title: 'Remove this salary entry?', message: `${rupees(h.monthly_salary)} from ${niceDate(h.effective_from)}`, confirmText: 'Remove', danger: true }))) return;
    try { await api.deleteSalary(h.id); setHistory(history.filter((x) => x.id !== h.id)); load(); onChange(); } catch (err) { ui.toast.error(err.message); }
  };
  if (!rows) return <p className="text-xs text-slate-400">Loading…</p>;

  const counts = { all: rows.length, nosalary: rows.filter((r) => !r.current).length, nobank: rows.filter((r) => !r.has_pay_details).length };
  const totalConsolidated = rows.reduce((s, r) => s + (r.current ? Number(r.current.consolidated_pay) : 0), 0);
  const shown = rows.filter((r) => (filter === 'all' || (filter === 'nosalary' ? !r.current : !r.has_pay_details))
    && (!q.trim() || `${r.employee_name} ${r.employee_id_code} ${r.designation}`.toLowerCase().includes(q.trim().toLowerCase())));
  const chip = (ok, yes, no) => (
    <span className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full ${ok ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}`}>
      {ok ? <CheckCircle2 className="w-3 h-3" /> : <AlertTriangle className="w-3 h-3" />}{ok ? yes : no}
    </span>
  );

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className={`${card} p-4`}><div className="text-[10px] font-bold uppercase text-slate-500">Salaries set</div>
          <div className="text-xl font-extrabold text-slate-900 mt-1">{rows.length - counts.nosalary} <span className="text-sm font-semibold text-slate-400">of {rows.length}</span></div></div>
        <div className={`${card} p-4`}><div className="text-[10px] font-bold uppercase text-slate-500">Bank details given</div>
          <div className="text-xl font-extrabold text-slate-900 mt-1">{rows.length - counts.nobank} <span className="text-sm font-semibold text-slate-400">of {rows.length}</span></div></div>
        <div className={`${card} p-4`}><div className="text-[10px] font-bold uppercase text-slate-500">Monthly consolidated pay</div>
          <div className="text-xl font-extrabold text-blue-700 mt-1">{rupees(totalConsolidated)}</div></div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1 bg-slate-100 p-1 rounded-lg border border-slate-200">
          {[['all', 'Everyone'], ['nosalary', 'Salary not set'], ['nobank', 'Bank details missing']].map(([id, t]) => (
            <button key={id} onClick={() => setFilter(id)} className={`px-3 py-1 rounded-md text-[11px] font-bold ${filter === id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>{t} ({counts[id]})</button>
          ))}
        </div>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or ID…" className="px-3 py-2 text-xs border border-slate-200 rounded-lg w-full sm:w-56" />
      </div>

      <div className={`${card} overflow-x-auto`}>
        <table className="w-full text-left text-xs min-w-[760px]">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase tracking-wider text-[10px]">
            <tr><th className="px-4 py-3">Employee</th><th className="px-4 py-3">Status</th><th className="px-4 py-3 text-right">Earnings</th>
              <th className="px-4 py-3 text-right">Deductions</th><th className="px-4 py-3 text-right">Consolidated pay</th><th className="px-4 py-3 text-right"> </th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {shown.length === 0 && <tr><td colSpan={6} className="px-4 py-8 text-center text-slate-400">Nobody here.</td></tr>}
            {shown.map((r) => {
              const c = r.current;
              const ded = c ? DEDUCT.reduce((s, [k]) => s + (Number(c[k]) || 0), 0) : 0;
              return (
                <tr key={r.employee} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-blue-600 text-white flex items-center justify-center text-xs font-bold shrink-0">{(r.employee_name || '?')[0]}</div>
                      <div><div className="font-bold text-slate-900">{r.employee_name}</div><div className="text-[10px] text-slate-400">{r.employee_id_code} • {r.designation || '—'} • joined {niceDate(r.date_of_joining, { weekday: false })}</div></div>
                    </div>
                  </td>
                  <td className="px-4 py-3 space-y-1">
                    <div>{chip(!!c, 'Salary set', 'Salary not set')}</div>
                    <div>{chip(r.has_pay_details, r.pay_details?.updated_by_self ? 'Bank details (by employee)' : 'Bank details', 'Bank details missing')}</div>
                  </td>
                  <td className="px-4 py-3 text-right text-slate-700">{c ? rupees(r.monthly_salary) : <span className="text-slate-300">—</span>}</td>
                  <td className="px-4 py-3 text-right">{c ? <span className="text-rose-600">{ded ? `−${rupees(ded)}` : rupees(0)}</span> : <span className="text-slate-300">—</span>}</td>
                  <td className="px-4 py-3 text-right">{c ? <><div className="text-sm font-extrabold text-slate-900">{rupees(c.consolidated_pay)}</div><div className="text-[10px] text-slate-400">from {niceDate(r.effective_from, { weekday: false })}</div></> : <span className="text-slate-300">—</span>}
                    {r.upcoming && <div className="text-[10px] font-semibold text-blue-600">Changes from {niceDate(r.upcoming.effective_from, { weekday: false })}</div>}</td>
                  <td className="px-4 py-3 text-right whitespace-nowrap">
                    <button onClick={() => open(r)} className={c ? 'px-3 py-1.5 rounded-lg text-[11px] font-bold border border-slate-200 text-slate-700 hover:bg-slate-50' : 'px-3 py-1.5 rounded-lg text-[11px] font-bold bg-blue-600 text-white hover:bg-blue-700'}>{c ? 'Edit' : 'Set salary'}</button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-[11px] text-slate-500">Consolidated pay = earnings (Basic + HRA + Conveyance + Other allowances) − fixed deductions. A change applies from the month you choose; earlier months keep the old salary.</p>

      <Modal isOpen={!!form} onClose={() => setForm(null)} title={form ? `${form.name} • ${form.code}` : ''} maxWidth="max-w-4xl">
        {form && (
          <div className="space-y-4">
            <div className="flex gap-1 bg-slate-100 p-1 rounded-xl border border-slate-200 w-fit">
              {[['salary', 'Salary structure'], ['pay', 'Bank & ID details'], ['history', `History (${history.length})`]].map(([id, t]) => (
                <button key={id} onClick={() => setTab(id)} className={`px-3 py-1.5 rounded-lg text-xs font-bold ${tab === id ? 'bg-white text-blue-700 shadow-sm border border-slate-200' : 'text-slate-500 hover:text-slate-800'}`}>{t}</button>
              ))}
            </div>

            {tab === 'salary' && (
              <form onSubmit={save} className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="rounded-xl border border-emerald-200 overflow-hidden">
                    <div className="px-4 py-2 bg-emerald-50 text-[11px] font-bold uppercase tracking-wider text-emerald-800">Earnings</div>
                    <div className="px-4 py-2 divide-y divide-slate-100">
                      {EARN.map(([k, l]) => <MoneyRow key={k} label={l.replace(' *', '')} required={k === 'basic'} value={form[k]} onChange={(v) => setForm({ ...form, [k]: v })} />)}
                    </div>
                    <div className="px-4 py-2.5 bg-slate-50 border-t border-slate-200 flex justify-between text-xs font-bold"><span>Total earnings</span><span>{rupees(earnTotal)}</span></div>
                  </div>
                  <div className="rounded-xl border border-rose-200 overflow-hidden">
                    <div className="px-4 py-2 bg-rose-50 text-[11px] font-bold uppercase tracking-wider text-rose-800">Fixed monthly deductions</div>
                    <div className="px-4 py-2 divide-y divide-slate-100">
                      {DEDUCT.map(([k, l]) => (
                        <MoneyRow key={k} label={l} value={form[k]} onChange={(v) => setForm({ ...form, [k]: v })}
                          hint={k === 'pf' ? <button type="button" onClick={() => setForm({ ...form, pf: String(Math.round((Number(form.basic) || 0) * 0.12)) })} className="text-blue-600 hover:underline">Use 12% of Basic</button>
                            : k === 'esi' ? <button type="button" onClick={() => setForm({ ...form, esi: earnTotal <= 21000 ? String(Math.ceil(earnTotal * 0.0075)) : '0' })} className="text-blue-600 hover:underline">Use 0.75% (up to ₹21,000)</button> : null} />
                      ))}
                    </div>
                    <div className="px-4 py-2.5 bg-slate-50 border-t border-slate-200 flex justify-between text-xs font-bold"><span>Total deductions</span><span className="text-rose-600">−{rupees(fixedDed)}</span></div>
                  </div>
                </div>

                <div className="rounded-xl bg-gradient-to-r from-blue-700 to-blue-900 text-white p-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs text-blue-100">{rupees(earnTotal)} earnings − {rupees(fixedDed)} deductions</div>
                  <div className="text-right"><div className="text-[10px] font-bold uppercase tracking-wider text-blue-200">Consolidated pay</div><div className="text-2xl font-extrabold">{rupees(earnTotal - fixedDed)}</div></div>
                </div>
                <p className="text-[11px] text-slate-500">One day's pay for Loss of Pay: {rupees((earnTotal / 30).toFixed(2))} (total earnings ÷ 30).</p>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div><label className={label}>Applies from month *</label><input required type="month" className={input} value={form.effective_from.slice(0, 7)} onChange={(e) => setForm({ ...form, effective_from: `${e.target.value}-01` })} /></div>
                  <div><label className={label}>Note (optional)</label><input className={input} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="e.g. Yearly increment" /></div>
                </div>
                <div className="flex justify-end gap-2"><button type="button" onClick={() => setForm(null)} className={btnGhost}>Close</button><button type="submit" className={btnPrimary}>Save salary</button></div>
              </form>
            )}

            {tab === 'pay' && pay && (
              <form onSubmit={savePay} className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-500">Private: only the Admin and the person see these. Employees can fill them in on My Salary.</span>
                  {pay.updated_by_name && <span className="font-semibold text-blue-700">Last updated by {pay.updated_by_self ? `${pay.updated_by_name} (the employee)` : pay.updated_by_name}{pay.updated_at ? `, ${niceDate(pay.updated_at.slice(0, 10), { weekday: false })}` : ''}</span>}
                </div>
                <PayDetailsFields value={pay} onChange={setPay} />
                <div className="flex justify-end gap-2"><button type="button" onClick={() => setForm(null)} className={btnGhost}>Close</button><button type="submit" className={btnPrimary}>Save details</button></div>
              </form>
            )}

            {tab === 'history' && (
              history.length === 0 ? <p className="text-xs text-slate-400 py-4">No salary saved yet.</p> : (
                <div className="rounded-xl border border-slate-200 overflow-hidden">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-50 text-[10px] uppercase tracking-wider text-slate-500"><tr><th className="px-3 py-2 text-left">From</th><th className="px-3 py-2 text-right">Earnings</th><th className="px-3 py-2 text-right">Deductions</th><th className="px-3 py-2 text-right">Consolidated</th><th className="px-3 py-2 text-left">Note</th><th className="px-3 py-2" /></tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {history.map((h) => (
                        <tr key={h.id}>
                          <td className="px-3 py-2 font-semibold">{niceDate(h.effective_from, { weekday: false })}</td>
                          <td className="px-3 py-2 text-right">{rupees(h.monthly_salary)}</td>
                          <td className="px-3 py-2 text-right text-rose-600">−{rupees(h.fixed_deductions)}</td>
                          <td className="px-3 py-2 text-right font-bold">{rupees(h.consolidated_pay)}</td>
                          <td className="px-3 py-2 text-slate-500">{h.note || '—'}</td>
                          <td className="px-3 py-2 text-right"><button onClick={() => remove(h)} className="text-[11px] text-rose-600 hover:underline">Remove</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}

// ---------------------------------------------------------------- Admin: advances
function Advances({ summary, onChange }) {
  const [rows, setRows] = useState(null);
  const [filter, setFilter] = useState('PENDING');
  const load = () => api.getAdvances().then((r) => setRows(Array.isArray(r) ? r : r.results || [])).catch((e) => ui.toast.error(e.message));
  useEffect(() => { load(); }, []);
  useEffect(() => { if (rows && filter === 'PENDING' && !rows.some((r) => r.status === 'PENDING')) setFilter('OUT'); }, [rows]);
  const review = (a, approve) => reviewAdvance(a, approve, () => { load(); onChange(); });
  if (!rows) return <p className="text-xs text-slate-400">Loading…</p>;
  const counts = { PENDING: rows.filter((r) => r.status === 'PENDING').length, OUT: rows.filter((r) => Number(r.remaining) > 0).length, all: rows.length };
  const shown = rows.filter((r) => filter === 'all' || (filter === 'OUT' ? Number(r.remaining) > 0 : r.status === filter));
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className={`${card} p-4`}><div className="text-[10px] font-bold uppercase text-slate-500">Waiting for approval</div><div className="text-xl font-extrabold text-slate-900 mt-1">{counts.PENDING}</div></div>
        <div className={`${card} p-4`}><div className="text-[10px] font-bold uppercase text-slate-500">Still to be taken back</div><div className="text-xl font-extrabold text-amber-700 mt-1">{rupees(summary?.advances_outstanding ?? 0)}</div><div className="text-[11px] text-slate-500">from {summary?.advances_outstanding_people ?? 0} people</div></div>
        <div className={`${card} p-4`}><div className="text-[10px] font-bold uppercase text-slate-500">Rule</div><div className="text-xs text-slate-600 mt-1">An approved advance is taken back fully from the next salary. If that salary is not enough, the rest comes from the month after.</div></div>
      </div>
      <div className="flex flex-wrap gap-1 bg-slate-100 p-1 rounded-lg border border-slate-200 w-fit">
        {[['PENDING', 'Waiting'], ['OUT', 'Still to take back'], ['all', 'All']].map(([id, t]) => (
          <button key={id} onClick={() => setFilter(id)} className={`px-3 py-1 rounded-md text-[11px] font-bold ${filter === id ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>{t} ({counts[id]})</button>
        ))}
      </div>
      <AdvanceTable rows={shown} admin onReview={review} />
    </div>
  );
}

// Approve / reject one advance. More than a month's salary needs a second confirmation (3 Dec 2026).
async function reviewAdvance(a, approve, after) {
  const note = await ui.prompt({
    title: `${approve ? 'Approve' : 'Reject'} advance: ${a.employee_name}`,
    message: `${rupees(a.amount)}\nReason: ${a.reason}${approve ? '\n\nIt will be taken back from their next salary.' : ''}`,
    label: approve ? 'Note (optional)' : 'Reason for rejecting', required: !approve, confirmText: approve ? 'Approve' : 'Reject', danger: !approve,
  });
  if (note === null) return;
  try {
    if (!approve) await api.rejectAdvance(a.id, note);
    else {
      try { await api.approveAdvance(a.id, note); } catch (err) {
        if (err.code !== 'advance_over_salary') throw err;
        const ok = await ui.confirm({ title: 'More than one month\'s salary', message: `${err.message}\n\nApprove anyway?`, confirmText: 'Approve anyway' });
        if (!ok) return;
        await api.approveAdvance(a.id, note, true);
      }
    }
    ui.toast.success(approve ? 'Approved.' : 'Rejected.');
    after();
  } catch (err) { ui.toast.error(err.message); }
}

function AdvanceTable({ rows, admin = false, onReview, onCancel }) {
  const statusStyle = { PENDING: 'bg-amber-50 text-amber-700', APPROVED: 'bg-blue-50 text-blue-700', RECOVERED: 'bg-emerald-50 text-emerald-700', REJECTED: 'bg-rose-50 text-rose-700', CANCELLED: 'bg-slate-100 text-slate-500' };
  return (
    <div className={`${card} overflow-x-auto`}>
      <table className="w-full text-left text-xs min-w-[680px]">
        <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase tracking-wider text-[11px]">
          <tr>{admin && <th className="px-4 py-3">Employee</th>}<th className="px-4 py-3">Requested</th><th className="px-4 py-3 text-right">Amount</th><th className="px-4 py-3">Status</th>
            <th className="px-4 py-3">Taken from</th><th className="px-4 py-3 text-right">Remaining</th><th className="px-4 py-3 text-right">Action</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.length === 0 && <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">Nothing here.</td></tr>}
          {rows.map((a) => (
            <tr key={a.id}>
              {admin && <td className="px-4 py-3"><div className="font-bold text-slate-900">{a.employee_name}</div><div className="text-[10px] text-slate-400">{a.employee_id_code}</div></td>}
              <td className="px-4 py-3 text-slate-600"><div className="whitespace-nowrap">{niceDate(a.created_at)}</div><div className="text-[10px] text-slate-400 max-w-[220px] truncate" title={a.reason}>{a.reason}</div></td>
              <td className="px-4 py-3 text-right font-bold text-slate-900">{rupees(a.amount)}</td>
              <td className="px-4 py-3"><span className={`text-[10px] font-bold px-2 py-0.5 rounded ${statusStyle[a.status] || ''}`}>{a.status_label}</span>
                {a.review_note && <div className="text-[10px] text-slate-400 mt-0.5 max-w-[180px] truncate" title={a.review_note}>{a.review_note}</div>}</td>
              <td className="px-4 py-3 text-slate-600">{a.recoveries?.length ? a.recoveries.map((r) => `${monthName(r.month.slice(0, 7))}: ${rupees(r.amount)}`).join(', ')
                : a.recover_from ? `${monthName(a.recover_from.slice(0, 7))} salary` : '—'}</td>
              <td className="px-4 py-3 text-right font-bold">{Number(a.remaining) > 0 ? <span className="text-amber-700">{rupees(a.remaining)}</span> : <span className="text-slate-300">—</span>}</td>
              <td className="px-4 py-3 text-right whitespace-nowrap">
                {admin && a.status === 'PENDING' && <>
                  <button onClick={() => onReview(a, true)} className="text-[11px] font-bold text-emerald-700 hover:underline mr-3">Approve</button>
                  <button onClick={() => onReview(a, false)} className="text-[11px] font-bold text-rose-600 hover:underline">Reject</button></>}
                {!admin && a.status === 'PENDING' && <button onClick={() => onCancel(a)} className="text-[11px] font-semibold text-rose-600 hover:underline">Cancel</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------- everyone: my salary
function MySalary() {
  // Owner, 4 Dec 2026: "employee payroll looks congested" -> four simple tabs instead of one long page.
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [slip, setSlip] = useState(null);
  const [form, setForm] = useState(null);
  const [view, setView] = useState('overview'); // overview | slips | advances | details
  const load = () => {
    api.getMySalary().then(setData).catch((e) => ui.toast.error(e.message));
  };
  useEffect(() => { load(); }, []);
  const ask = async (e) => {
    e.preventDefault();
    try { await api.requestAdvance(form); ui.toast.success(user?.role === 'admin' ? 'Advance recorded (no approval needed).' : 'Request sent to the Admin.'); setForm(null); load(); } catch (err) { ui.toast.error(err.message); }
  };
  const cancel = async (a) => {
    if (!(await ui.confirm({ title: 'Cancel this request?', message: rupees(a.amount), confirmText: 'Cancel request', danger: true }))) return;
    try { await api.cancelAdvance(a.id); load(); } catch (err) { ui.toast.error(err.message); }
  };
  if (!data) return <p className="text-xs text-slate-400">Loading…</p>;

  const lopNow = Number(data.this_month_lop) || 0;
  const last = data.payslips[0];
  const st = data.structure;
  const pd = data.pay_details || {};
  const detailsMissing = !pd.bank_account && !pd.pan;
  const openAdvances = data.advances.filter((a) => a.status === 'PENDING' || Number(a.remaining) > 0).length;
  const tabs = [['overview', 'Overview', LayoutDashboard], ['slips', `Salary slips (${data.payslips.length})`, FileText],
    ['advances', `Advances${openAdvances ? ` (${openAdvances})` : ''}`, Banknote], ['details', 'Payment details', Landmark]];
  const earn = st ? EARN.map(([k, l]) => [l.replace(' *', ''), st[k]]).filter(([, v]) => Number(v)) : [];
  const ded = st ? DEDUCT.map(([k, l]) => [l, st[k]]).filter(([, v]) => Number(v)) : [];
  const line = (k, v, cls = '') => <div key={k} className="flex justify-between py-1"><span className="text-slate-600">{k}</span><span className={`font-semibold ${cls}`}>{v}</span></div>;

  return (
    <div className="space-y-5">
      <div className="flex gap-1 bg-slate-100 p-1 rounded-xl border border-slate-200 w-fit max-w-full overflow-x-auto">
        {tabs.map(([id, t, Icon]) => (
          <button key={id} onClick={() => setView(id)}
            className={`px-4 py-2 rounded-lg text-xs font-bold whitespace-nowrap flex items-center gap-1.5 ${view === id ? 'bg-white text-blue-700 shadow-sm border border-slate-200' : 'text-slate-500 hover:text-slate-800'}`}>
            <Icon className="w-3.5 h-3.5" />{t}
            {id === 'details' && detailsMissing && <span className="w-2 h-2 rounded-full bg-amber-500" title="Details missing" />}
          </button>
        ))}
      </div>

      {view === 'overview' && (
        <div className="space-y-4">
          {detailsMissing && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800 flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold">Add your bank account and PAN so your salary can be paid.</span>
              <button onClick={() => setView('details')} className="font-bold underline">Add payment details</button>
            </div>
          )}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-1 rounded-2xl p-5 text-white bg-gradient-to-br from-blue-700 to-blue-900 shadow-sm">
              <div className="text-[11px] font-bold uppercase tracking-wider text-blue-200">Consolidated pay</div>
              <div className="text-3xl font-extrabold mt-1">{data.consolidated_pay != null ? rupees(data.consolidated_pay) : 'Not set yet'}</div>
              <div className="text-[11px] text-blue-100 mt-1">Your fixed monthly pay after allowances and deductions</div>
              {st && <div className="mt-3 pt-3 border-t border-blue-500/50 text-[11px] text-blue-100">Earnings {rupees(st.monthly_salary)} − deductions {rupees(st.fixed_deductions)}</div>}
            </div>
            <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className={`${card} p-4`}>
                <div className="text-[10px] font-bold uppercase text-slate-500">Loss of Pay this month</div>
                <div className={`text-xl font-extrabold mt-1 ${lopNow ? 'text-rose-600' : 'text-slate-900'}`}>{days(lopNow)}</div>
                <div className="text-[11px] text-slate-500">{lopNow > 0 && data.per_day ? `about −${rupees((lopNow * Number(data.per_day)).toFixed(0))}` : 'No pay cut so far'}</div>
                {data.this_month_lop_dates?.length > 0 && (
                  <div className="mt-1.5 text-[11px] text-rose-700 font-semibold">
                    {data.this_month_lop_dates.map((x) => niceDate(x.slice(0, 10)) + (x.length > 10 ? ` ${x.slice(11)}` : '')).join(', ')}
                  </div>
                )}
              </div>
              <div className={`${card} p-4`}>
                <div className="text-[10px] font-bold uppercase text-slate-500">Advance to repay</div>
                <div className={`text-xl font-extrabold mt-1 ${Number(data.advance_remaining) ? 'text-amber-700' : 'text-slate-900'}`}>{rupees(data.advance_remaining)}</div>
                <div className="text-[11px] text-slate-500">{Number(data.advance_remaining) ? 'taken from your next salary' : 'Nothing to repay'}</div>
              </div>
              <button onClick={() => (last ? setSlip(last) : setView('slips'))} className={`${card} p-4 text-left hover:border-blue-300 flex flex-col justify-start`}>
                <div className="text-[10px] font-bold uppercase text-slate-500">Last salary</div>
                <div className="text-xl font-extrabold text-slate-900 mt-1">{last ? rupees(last.net_pay) : '—'}</div>
                <div className="text-[11px] text-slate-500">{last ? `${monthName(last.month.slice(0, 7))} • ${last.is_paid ? 'Paid' : 'Not paid yet'}` : 'No salary slip yet'}</div>
              </button>
            </div>
          </div>

          {st && <SalaryStructureCard st={st} consolidated={data.consolidated_pay} />}
        </div>
      )}

      {view === 'slips' && (
        <div className="space-y-2">
          {data.payslips.length === 0 ? (
            <div className={`${card} p-10 text-center text-xs text-slate-400`}>No salary slips yet. They appear here when the Admin finalises a month.</div>
          ) : data.payslips.map((p) => (
            <button key={p.id} onClick={() => setSlip(p)} className={`${card} w-full p-4 text-left hover:border-blue-300 flex flex-wrap items-center justify-between gap-3`}>
              <div>
                <div className="text-sm font-bold text-slate-900">{monthName(p.month.slice(0, 7))}</div>
                <div className="text-[11px] text-slate-500">Gross {rupees(p.gross_pay)} • Deductions {rupees(p.total_deductions)}{Number(p.lop_days) ? ` • ${days(p.lop_days)} Loss of Pay` : ''}</div>
              </div>
              <div className="text-right">
                <div className="text-lg font-extrabold text-slate-900">{rupees(p.net_pay)}</div>
                <div className={`text-[11px] font-bold ${p.is_paid ? 'text-emerald-700' : 'text-slate-400'}`}>{p.is_paid ? `Paid${p.paid_on ? ` ${niceDate(p.paid_on, { weekday: false })}` : ''}` : 'Not paid yet'}</div>
              </div>
            </button>
          ))}
          {data.payslips.length > 0 && <p className="text-[11px] text-slate-500">Click a month to see the full salary slip and print it.</p>}
        </div>
      )}

      {view === 'advances' && (
        <div className="space-y-3">
          <div className={`${card} p-4 flex flex-wrap items-center justify-between gap-3`}>
            <div>
              <div className="text-[10px] font-bold uppercase text-slate-500">Advance to repay</div>
              <div className={`text-xl font-extrabold ${Number(data.advance_remaining) ? 'text-amber-700' : 'text-slate-900'}`}>{rupees(data.advance_remaining)}</div>
              <div className="text-[11px] text-slate-500">An approved advance is taken back from your next salary.</div>
            </div>
            <button onClick={() => setForm({ amount: '', reason: '' })} className={btnPrimary}><Plus className="w-4 h-4" /> Request advance</button>
          </div>
          <AdvanceTable rows={data.advances} onCancel={cancel} />
        </div>
      )}

      {view === 'details' && <MyPayDetails initial={data.pay_details} onSaved={load} />}


      <Modal isOpen={!!slip} onClose={() => setSlip(null)} title={slip ? `Salary slip: ${monthName(slip.month.slice(0, 7))}` : ''} maxWidth="max-w-3xl">
        {slip && <PayslipView slip={slip} showRate={false} />}
      </Modal>
      <Modal isOpen={!!form} onClose={() => setForm(null)} title="Request a salary advance">
        {form && (
          <form onSubmit={ask} className="space-y-3">
            <p className="text-[11px] text-slate-500">The Admin approves it. The full amount is then taken back from your next salary.</p>
            <div><label className={label}>Amount (₹) *</label><input required type="number" min="1" step="1" className={input} value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></div>
            <div><label className={label}>Reason *</label><textarea required rows={3} className={input} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></div>
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setForm(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Send request</button></div>
          </form>
        )}
      </Modal>
    </div>
  );
}

// ---------------------------------------------------------------- everyone: my payment details
// Owner, 4 Dec 2026: the employee gives their own bank / ID details; the Admin sees them in Payroll > Salaries.
function MyPayDetails({ initial, onSaved }) {
  // Owner, 5 Dec 2026: "payment details box looks like a normal one, make it a good one".
  const [form, setForm] = useState(null);
  const [showAcct, setShowAcct] = useState(false);
  const d = initial || {};
  const save = async (e) => {
    e.preventDefault();
    const { date_of_birth, gender, pan, uan, esi_number, bank_name, bank_account, ifsc, payment_type } = form;
    try {
      await api.saveMyPayDetails({ date_of_birth: date_of_birth || null, gender: gender || '', pan, uan, esi_number, bank_name, bank_account, ifsc, payment_type });
      ui.toast.success('Saved. The Admin has been told.');
      setForm(null); onSaved();
    } catch (err) { ui.toast.error(err.message); }
  };
  const edit = () => setForm({ payment_type: 'BANK', gender: '', ...d });

  // How complete the details are (bank account, IFSC and PAN matter most for paying the salary).
  const items = [['bank_name', 'Bank name'], ['bank_account', 'Account number'], ['ifsc', 'IFSC'], ['pan', 'PAN'],
    ['date_of_birth', 'Date of birth'], ['gender', 'Gender'], ['uan', 'PF UAN'], ['esi_number', 'ESI number']];
  const done = items.filter(([k]) => d[k]).length;
  const pct = Math.round((done / items.length) * 100);
  const essentialMissing = [['bank_account', 'account number'], ['ifsc', 'IFSC'], ['pan', 'PAN']].filter(([k]) => !d[k]).map(([, l]) => l);
  const acct = d.bank_account || '';
  const masked = acct ? (showAcct ? acct.replace(/(.{4})/g, '$1 ').trim() : `•••• •••• ${acct.slice(-4)}`) : '';

  const Field = ({ icon: Icon, text, value, mono = false }) => (
    <div className="flex items-center gap-3 py-2.5">
      <div className="w-8 h-8 rounded-lg bg-slate-100 text-slate-500 flex items-center justify-center shrink-0"><Icon className="w-4 h-4" /></div>
      <div className="min-w-0 flex-1">
        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">{text}</div>
        {value ? <div className={`text-sm font-semibold text-slate-900 truncate ${mono ? 'font-mono tracking-wide' : ''}`}>{value}</div>
          : <button onClick={edit} className="text-xs font-semibold text-amber-600 hover:underline">+ Add</button>}
      </div>
    </div>
  );

  return (
    <div className="space-y-4">
      {/* Header + completeness */}
      <div className={`${card} p-5 flex flex-wrap items-center justify-between gap-4`}>
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center"><Landmark className="w-5 h-5" /></div>
          <div>
            <h3 className="text-sm font-bold text-slate-900">My payment details</h3>
            <p className="text-[11px] text-slate-500 flex items-center gap-1"><Lock className="w-3 h-3" /> Private: only you and the Admin can see these.</p>
          </div>
        </div>
        <div className="flex items-center gap-4">
          <div className="w-40">
            <div className="flex justify-between text-[11px] font-semibold"><span className="text-slate-500">Details added</span><span className={pct === 100 ? 'text-emerald-600' : 'text-slate-700'}>{done} of {items.length}</span></div>
            <div className="mt-1 h-2 rounded-full bg-slate-100 overflow-hidden"><div className={`h-full rounded-full ${pct === 100 ? 'bg-emerald-500' : pct >= 50 ? 'bg-blue-500' : 'bg-amber-500'}`} style={{ width: `${pct}%` }} /></div>
          </div>
          <button onClick={edit} className={essentialMissing.length ? btnPrimary : btnGhost}><Pencil className="w-3.5 h-3.5" /> {done ? 'Edit details' : 'Add details'}</button>
        </div>
      </div>

      {essentialMissing.length > 0 && (
        <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800 flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-1.5"><AlertTriangle className="w-4 h-4" /> Please add your <strong>{essentialMissing.join(', ')}</strong> so the Admin can pay your salary.</span>
          <button onClick={edit} className="font-bold underline">Add now</button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        {/* Bank card */}
        <div className="lg:col-span-3">
          {acct || d.bank_name ? (
            <div className="relative overflow-hidden rounded-2xl p-6 text-white shadow-lg bg-gradient-to-br from-[#0F172A] via-[#1E3A8A] to-[#2563EB] min-h-[200px] flex flex-col justify-between">
              <div className="absolute -right-10 -top-10 w-40 h-40 rounded-full bg-white/10" />
              <div className="absolute -right-4 bottom-0 w-28 h-28 rounded-full bg-cyan-400/10" />
              <div className="relative flex items-start justify-between gap-3">
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-[0.2em] text-blue-200">Salary account</div>
                  <div className="text-lg font-bold mt-0.5">{d.bank_name || 'Bank not added'}</div>
                </div>
                <span className="text-[10px] font-bold px-2.5 py-1 rounded-full bg-white/15 border border-white/20">{d.payment_type_label || PAY_TYPES[d.payment_type] || 'Bank transfer'}</span>
              </div>
              <div className="relative">
                <div className="text-[10px] uppercase tracking-wider text-blue-200">Account number</div>
                <div className="flex items-center gap-3">
                  <span className="text-xl sm:text-2xl font-mono tracking-widest">{masked || '—'}</span>
                  {acct && <button onClick={() => setShowAcct(!showAcct)} className="p-1.5 rounded-lg bg-white/10 hover:bg-white/20" title={showAcct ? 'Hide' : 'Show full number'}>{showAcct ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}</button>}
                </div>
              </div>
              <div className="relative flex items-end justify-between gap-3">
                <div><div className="text-[10px] uppercase tracking-wider text-blue-200">IFSC</div><div className="font-mono font-semibold tracking-wide">{d.ifsc || '—'}</div></div>
                <div className="text-right"><div className="text-[10px] uppercase tracking-wider text-blue-200">Account holder</div><div className="font-semibold">{d.employee_name || ''}</div></div>
              </div>
            </div>
          ) : (
            <button onClick={edit} className="w-full min-h-[200px] rounded-2xl border-2 border-dashed border-slate-300 bg-white hover:border-blue-400 hover:bg-blue-50/40 flex flex-col items-center justify-center gap-2 text-slate-500">
              <CreditCard className="w-8 h-8 text-slate-400" />
              <span className="text-sm font-bold text-slate-700">Add your salary bank account</span>
              <span className="text-[11px]">Bank name, account number and IFSC</span>
            </button>
          )}
        </div>

        {/* ID & personal */}
        <div className="lg:col-span-2 space-y-4">
          <div className={`${card} px-4 py-2`}>
            <p className="pt-2 text-[10px] font-bold uppercase tracking-wider text-slate-500">Tax, PF & ESI</p>
            <div className="divide-y divide-slate-100">
              <Field icon={BadgeCheck} text="PAN" value={d.pan} mono />
              <Field icon={ShieldCheck} text="PF UAN" value={d.uan} mono />
              <Field icon={HeartPulse} text="ESI number" value={d.esi_number} mono />
            </div>
          </div>
          <div className={`${card} px-4 py-2`}>
            <p className="pt-2 text-[10px] font-bold uppercase tracking-wider text-slate-500">Personal</p>
            <div className="divide-y divide-slate-100">
              <Field icon={CalendarDays} text="Date of birth" value={d.date_of_birth ? niceDate(d.date_of_birth, { weekday: false }) : ''} />
              <Field icon={UserRound} text="Gender" value={d.gender_label || GENDER[d.gender]} />
            </div>
          </div>
        </div>
      </div>

      {d.updated_at && <p className="text-[11px] text-slate-400 flex items-center gap-1"><CheckCircle2 className="w-3.5 h-3.5" /> Last updated {niceDate(d.updated_at.slice(0, 10), { weekday: false })}{d.updated_by_name ? ` by ${d.updated_by_self ? 'you' : d.updated_by_name}` : ''}. The Admin is told whenever you change these.</p>}

      <Modal isOpen={!!form} onClose={() => setForm(null)} title="My payment details" maxWidth="max-w-4xl">
        {form && (
          <form onSubmit={save} className="space-y-4">
            <PayDetailsFields value={form} onChange={setForm} />
            <p className="text-[11px] text-slate-500">Check the account number and IFSC carefully. The Admin is notified when you save.</p>
            <div className="flex justify-end gap-2"><button type="button" onClick={() => setForm(null)} className={btnGhost}>Cancel</button><button type="submit" className={btnPrimary}>Save</button></div>
          </form>
        )}
      </Modal>
    </div>
  );
}


// ---------------------------------------------------------------- everyone: salary structure (owner, 5 Dec 2026)
const EARN_COLORS = ['bg-blue-600', 'bg-cyan-500', 'bg-indigo-400', 'bg-sky-300'];
const DED_ICONS = { pf: ShieldCheck, esi: HeartPulse, professional_tax: Landmark, tds: FileText, health_insurance: HeartPulse, fixed_other_deduction: Banknote };

function SalaryStructureCard({ st, consolidated }) {
  const total = Number(st.monthly_salary) || 0;
  const earnings = EARN.map(([k, l], i) => ({ k, l: l.replace(' *', ''), v: Number(st[k]) || 0, c: EARN_COLORS[i] })).filter((e) => e.v);
  const deductions = DEDUCT.map(([k, l]) => ({ k, l, v: Number(st[k]) || 0, Icon: DED_ICONS[k] || Banknote })).filter((e) => e.v);
  const dedTotal = deductions.reduce((s, d) => s + d.v, 0);
  const pct = (v) => (total ? Math.round((v / total) * 1000) / 10 : 0);
  return (
    <div className={`${card} p-5 space-y-5`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center"><Wallet className="w-5 h-5" /></div>
          <div><h3 className="text-sm font-bold text-slate-900">My salary structure</h3>
            <p className="text-[11px] text-slate-500">How your fixed monthly pay is made up{st.effective_from ? `, from ${niceDate(st.effective_from, { weekday: false })}` : ''}.</p></div>
        </div>
      </div>

      {/* Earnings − Deductions = Consolidated pay */}
      <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_1fr_auto_1fr] items-center gap-2 sm:gap-3">
        <div className="rounded-xl bg-emerald-50 border border-emerald-100 p-3 text-center"><div className="text-[10px] font-bold uppercase tracking-wider text-emerald-700">Total earnings</div><div className="text-lg font-extrabold text-emerald-800">{rupees(total)}</div></div>
        <div className="hidden sm:block text-xl font-bold text-slate-300 text-center">−</div>
        <div className="rounded-xl bg-rose-50 border border-rose-100 p-3 text-center"><div className="text-[10px] font-bold uppercase tracking-wider text-rose-700">Deductions</div><div className="text-lg font-extrabold text-rose-700">{rupees(dedTotal)}</div></div>
        <div className="hidden sm:block text-xl font-bold text-slate-300 text-center">=</div>
        <div className="rounded-xl bg-gradient-to-br from-blue-700 to-blue-900 p-3 text-center text-white"><div className="text-[10px] font-bold uppercase tracking-wider text-blue-200">Consolidated pay</div><div className="text-lg font-extrabold">{rupees(consolidated)}</div></div>
      </div>

      {/* Make-up bar */}
      {total > 0 && (
        <div>
          <div className="flex h-3 rounded-full overflow-hidden bg-slate-100">
            {earnings.map((e) => <div key={e.k} className={e.c} style={{ width: `${pct(e.v)}%` }} title={`${e.l}: ${rupees(e.v)} (${pct(e.v)}%)`} />)}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-600">
            {earnings.map((e) => <span key={e.k} className="flex items-center gap-1.5"><span className={`w-2.5 h-2.5 rounded-sm ${e.c}`} />{e.l} {pct(e.v)}%</span>)}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-4 py-2 bg-emerald-50 border-b border-emerald-100 text-[11px] font-bold uppercase tracking-wider text-emerald-800">Earnings</div>
          <ul className="divide-y divide-slate-100">
            {earnings.map((e) => (
              <li key={e.k} className="px-4 py-2.5 flex items-center justify-between gap-3 text-xs">
                <span className="flex items-center gap-2 text-slate-700"><span className={`w-2.5 h-2.5 rounded-sm ${e.c}`} />{e.l}</span>
                <span className="flex items-center gap-3"><span className="text-[10px] text-slate-400">{pct(e.v)}%</span><span className="font-semibold text-slate-900 w-20 text-right">{rupees(e.v)}</span></span>
              </li>
            ))}
          </ul>
          <div className="px-4 py-2.5 bg-slate-50 border-t border-slate-200 flex justify-between text-xs font-bold"><span>Total earnings</span><span>{rupees(total)}</span></div>
        </div>
        <div className="rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-4 py-2 bg-rose-50 border-b border-rose-100 text-[11px] font-bold uppercase tracking-wider text-rose-800">Fixed deductions</div>
          {deductions.length === 0 ? <p className="px-4 py-6 text-center text-xs text-slate-400">No fixed deductions</p> : (
            <ul className="divide-y divide-slate-100">
              {deductions.map(({ k, l, v, Icon }) => (
                <li key={k} className="px-4 py-2.5 flex items-center justify-between gap-3 text-xs">
                  <span className="flex items-center gap-2 text-slate-700"><Icon className="w-3.5 h-3.5 text-rose-400" />{l}</span>
                  <span className="font-semibold text-rose-600">−{rupees(v)}</span>
                </li>
              ))}
            </ul>
          )}
          <div className="px-4 py-2.5 bg-slate-50 border-t border-slate-200 flex justify-between text-xs font-bold"><span>Total deductions</span><span className="text-rose-600">−{rupees(dedTotal)}</span></div>
        </div>
      </div>

      <p className="text-[11px] text-slate-400 flex items-start gap-1.5"><AlertTriangle className="w-3.5 h-3.5 mt-px shrink-0" />Each month, Loss of Pay, overtime, bonus and salary advances can change the amount you actually receive. See Salary slips for each month.</p>
    </div>
  );
}
