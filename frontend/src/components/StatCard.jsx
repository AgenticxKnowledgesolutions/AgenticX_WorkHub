import React from 'react';

export default function StatCard({
  title,
  value,
  subtitle,
  icon: Icon,
  color = 'blue',
  onClick,
  badge
}) {
  const colorMap = {
    blue: {
      bg: 'bg-blue-50 text-blue-600 border-blue-100',
      bar: 'bg-blue-600',
      glow: 'hover:border-blue-300',
    },
    cyan: {
      bg: 'bg-cyan-50 text-cyan-600 border-cyan-100',
      bar: 'bg-cyan-500',
      glow: 'hover:border-cyan-300',
    },
    emerald: {
      bg: 'bg-emerald-50 text-emerald-600 border-emerald-100',
      bar: 'bg-emerald-500',
      glow: 'hover:border-emerald-300',
    },
    amber: {
      bg: 'bg-amber-50 text-amber-600 border-amber-100',
      bar: 'bg-amber-500',
      glow: 'hover:border-amber-300',
    },
    rose: {
      bg: 'bg-rose-50 text-rose-600 border-rose-100',
      bar: 'bg-rose-500',
      glow: 'hover:border-rose-300',
    },
    indigo: {
      bg: 'bg-indigo-50 text-indigo-600 border-indigo-100',
      bar: 'bg-indigo-500',
      glow: 'hover:border-indigo-300',
    },
  };

  const scheme = colorMap[color] || colorMap.blue;

  return (
    <div
      onClick={onClick}
      className={`relative overflow-hidden bg-white p-5 rounded-xl border border-slate-200/90 shadow-sm transition-all duration-200 ${onClick ? 'cursor-pointer hover:shadow-md' : ''} ${scheme.glow}`}
    >
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</p>
          <h3 className={`mt-2 font-bold tracking-tight text-slate-900 ${typeof value === 'string' && value.length > 10 ? 'text-lg leading-snug' : 'text-2xl'}`}>{value}</h3>
          {subtitle && (
            <p className="mt-1 text-xs text-slate-500 flex items-center gap-1">
              {subtitle}
            </p>
          )}
        </div>
        {Icon && (
          <div className={`p-3 rounded-xl border ${scheme.bg} flex-shrink-0`}>
            <Icon className="w-5 h-5" />
          </div>
        )}
      </div>
      {badge && (
        <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600">
          {badge}
        </div>
      )}
      <div className={`absolute bottom-0 left-0 right-0 h-1 ${scheme.bar}`} />
    </div>
  );
}

