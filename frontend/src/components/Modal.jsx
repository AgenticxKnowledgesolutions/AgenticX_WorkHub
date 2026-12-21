import React, { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';

export default function Modal({ isOpen, onClose, title, children, maxWidth = 'max-w-2xl' }) {
  const ref = useRef(null);
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key !== 'Escape' || !isOpen) return;
      // A window opened on top of another (e.g. "Edit list" over the employee form): Escape closes only the top one.
      const open = document.querySelectorAll('[data-modal]');
      if (open.length && open[open.length - 1] !== ref.current) return;
      onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  // Rendered directly on <body> so headers/blur effects can't clip or squash the window.
  return createPortal((
    <div ref={ref} data-modal className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-slate-900/60 backdrop-blur-sm animate-fadeIn">
      <div
        className={`relative w-full ${maxWidth} bg-white rounded-t-2xl sm:rounded-2xl shadow-2xl border border-slate-200 overflow-hidden transform transition-all flex flex-col max-h-[92vh] sm:max-h-[90vh]`}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-4 sm:px-6 py-3 sm:py-4 border-b border-slate-100 flex items-center justify-between gap-3 bg-slate-50/70">
          <h3 className="text-base sm:text-lg font-bold text-slate-900 min-w-0 truncate">{title}</h3>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-200/60 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-4 sm:p-6 overflow-y-auto space-y-4">
          {children}
        </div>
      </div>
    </div>
  ), document.body);
}

