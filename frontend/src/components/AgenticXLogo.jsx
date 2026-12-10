import React from 'react';
import logoImg from '../assets/agenticx-logo.png';

// Brand lockup used everywhere (27 Nov 2026):  [emblem]  AgenticX WorkHub  (owner: "AgenticX WorkHub is enough")
// size: 'small' | 'default' | 'large'; inverted = light text for dark backgrounds.
export default function AgenticXLogo({ size = 'default', showSubtitle = false, inverted = false }) {
  const s = {
    small: { img: 'w-8 h-8 rounded-lg', title: 'text-[15px]', sub: 'text-[9px]' },
    default: { img: 'w-10 h-10 rounded-xl', title: 'text-[17px]', sub: 'text-[10px]' },
    large: { img: 'w-14 h-14 rounded-2xl', title: 'text-2xl', sub: 'text-xs' },
  }[size] || {};

  return (
    <div className="flex items-center gap-3 min-w-0">
      <img src={logoImg} alt="AgenticX" className={`${s.img} object-cover flex-shrink-0 ring-1 ${inverted ? 'ring-white/10' : 'ring-slate-200'} shadow-sm`} />
      <div className="flex flex-col min-w-0 leading-none">
        <span className={`${s.title} font-bold tracking-tight whitespace-nowrap ${inverted ? 'text-white' : 'text-slate-900'}`}>
          AgenticX <span className={`font-semibold ${inverted ? 'text-cyan-400' : 'text-blue-600'}`}>WorkHub</span>
        </span>
        {showSubtitle && (
          <span className={`${s.sub} mt-1 font-medium uppercase tracking-[0.14em] whitespace-nowrap ${inverted ? 'text-slate-400' : 'text-slate-500'}`}>
            Knowledge Solutions LLP
          </span>
        )}
      </div>
    </div>
  );
}
