import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react';

/*
 * Standard in-app dialogs and notifications (replaces the browser's alert/confirm/prompt,
 * which show "127.0.0.1 says..." and look different on every browser).
 *
 * Use anywhere:   import { ui } from '../components/DialogProvider';
 *   await ui.confirm({ title, message, confirmText, danger })        -> true / false
 *   await ui.prompt({ title, message, label, placeholder, required, multiline, matchText, confirmText, danger })
 *                                                                     -> text, or null if cancelled
 *   await ui.alert({ title, message, tone })                          -> resolves when closed
 *   ui.toast.success(msg) / ui.toast.error(msg) / ui.toast.info(msg)  -> small message, disappears by itself
 */

let handlers = null;

const notReady = () => Promise.resolve(null);
export const ui = {
  confirm: (opts) => (handlers ? handlers.open({ kind: 'confirm', ...normalise(opts) }) : notReady()),
  prompt: (opts) => (handlers ? handlers.open({ kind: 'prompt', ...normalise(opts) }) : notReady()),
  alert: (opts) => (handlers ? handlers.open({ kind: 'alert', ...normalise(opts) }) : notReady()),
  toast: {
    success: (m) => handlers && handlers.toast('success', m),
    error: (m) => handlers && handlers.toast('error', m),
    info: (m) => handlers && handlers.toast('info', m),
  },
};

function normalise(opts) {
  return typeof opts === 'string' ? { message: opts } : opts || {};
}

const TONE = {
  success: { icon: CheckCircle2, box: 'border-emerald-200 bg-emerald-50 text-emerald-900', iconCls: 'text-emerald-600' },
  error: { icon: XCircle, box: 'border-rose-200 bg-rose-50 text-rose-900', iconCls: 'text-rose-600' },
  info: { icon: Info, box: 'border-blue-200 bg-blue-50 text-blue-900', iconCls: 'text-blue-600' },
};

export default function DialogProvider({ children }) {
  const [dialog, setDialog] = useState(null);
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [toasts, setToasts] = useState([]);
  const resolver = useRef(null);
  const inputRef = useRef(null);

  const open = useCallback((d) => new Promise((resolve) => {
    resolver.current = resolve;
    setValue(d.defaultValue || '');
    setError('');
    setDialog(d);
  }), []);

  const toast = useCallback((tone, message) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, tone, message: String(message || '') }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === 'error' ? 6000 : 3500);
  }, []);

  useEffect(() => {
    handlers = { open, toast };
    return () => { handlers = null; };
  }, [open, toast]);

  useEffect(() => {
    if (dialog?.kind === 'prompt') setTimeout(() => inputRef.current?.focus(), 30);
  }, [dialog]);

  const close = (result) => {
    const r = resolver.current;
    resolver.current = null;
    setDialog(null);
    if (r) r(result);
  };

  const cancelResult = () => (dialog?.kind === 'confirm' ? false : dialog?.kind === 'prompt' ? null : undefined);

  const submit = (e) => {
    if (e) e.preventDefault();
    if (dialog.kind === 'confirm') return close(true);
    if (dialog.kind === 'alert') return close(undefined);
    const text = value.trim();
    if (dialog.required && !text) { setError('This field is required.'); return; }
    if (dialog.matchText && text !== dialog.matchText) { setError(`Please type exactly: ${dialog.matchText}`); return; }
    close(text);
  };

  useEffect(() => {
    if (!dialog) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') close(cancelResult()); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const danger = dialog?.danger;
  const Icon = danger ? AlertTriangle : dialog?.tone === 'error' ? XCircle : dialog?.tone === 'success' ? CheckCircle2 : Info;
  const iconBox = danger || dialog?.tone === 'error' ? 'bg-rose-100 text-rose-600' : dialog?.tone === 'success' ? 'bg-emerald-100 text-emerald-600' : 'bg-blue-100 text-blue-600';

  return (
    <>
      {children}

      {dialog && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm"
          onMouseDown={() => close(cancelResult())}>
          <form onSubmit={submit} onMouseDown={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-slate-200 overflow-hidden">
            <div className="p-5 flex gap-4">
              <div className={`w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0 ${iconBox}`}>
                <Icon className="w-5 h-5" />
              </div>
              <div className="flex-1 min-w-0">
                <h3 className="text-sm font-bold text-slate-900">
                  {dialog.title || (dialog.kind === 'confirm' ? 'Please confirm' : dialog.kind === 'prompt' ? 'Details needed' : 'Notice')}
                </h3>
                {dialog.message && <p className="mt-1.5 text-xs text-slate-600 whitespace-pre-line leading-relaxed">{dialog.message}</p>}
                {dialog.kind === 'prompt' && (
                  <div className="mt-3">
                    {dialog.label && <label className="block text-xs font-bold text-slate-700 mb-1">{dialog.label}{dialog.required ? ' *' : ''}</label>}
                    {dialog.multiline ? (
                      <textarea ref={inputRef} rows={3} value={value} placeholder={dialog.placeholder || ''}
                        onChange={(e) => { setValue(e.target.value); setError(''); }}
                        className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500" />
                    ) : (
                      <input ref={inputRef} value={value} placeholder={dialog.placeholder || ''}
                        onChange={(e) => { setValue(e.target.value); setError(''); }}
                        className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500" />
                    )}
                    {error && <p className="mt-1 text-[11px] font-semibold text-rose-600">{error}</p>}
                  </div>
                )}
              </div>
              <button type="button" onClick={() => close(cancelResult())} className="self-start p-1 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="px-5 py-3 bg-slate-50 border-t border-slate-100 flex justify-end gap-2">
              {dialog.kind !== 'alert' && (
                <button type="button" onClick={() => close(cancelResult())}
                  className="px-4 py-2 text-xs font-bold rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100">
                  {dialog.cancelText || 'Cancel'}
                </button>
              )}
              <button type="submit"
                className={`px-4 py-2 text-xs font-bold rounded-lg text-white ${danger ? 'bg-rose-600 hover:bg-rose-700' : 'bg-blue-600 hover:bg-blue-700'}`}>
                {dialog.confirmText || (dialog.kind === 'alert' ? 'OK' : dialog.kind === 'confirm' ? 'Confirm' : 'Submit')}
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="fixed top-4 right-4 z-[110] space-y-2 w-[calc(100%-2rem)] max-w-sm pointer-events-none">
        {toasts.map((t) => {
          const tone = TONE[t.tone] || TONE.info;
          const TIcon = tone.icon;
          return (
            <div key={t.id} className={`pointer-events-auto flex items-start gap-2 p-3 rounded-xl border shadow-lg text-xs font-semibold ${tone.box}`}>
              <TIcon className={`w-4 h-4 flex-shrink-0 ${tone.iconCls}`} />
              <span className="flex-1 whitespace-pre-line">{t.message}</span>
              <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="opacity-60 hover:opacity-100">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </>
  );
}
