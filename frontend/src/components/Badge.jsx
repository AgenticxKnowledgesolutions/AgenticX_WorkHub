import React from 'react';

export default function Badge({ variant = 'neutral', children, size = 'sm', className = '' }) {
  const sizeClasses = size === 'xs'
    ? 'px-2 py-0.5 text-[10px]'
    : size === 'md'
    ? 'px-3 py-1 text-xs'
    : 'px-2.5 py-0.5 text-xs';

  const variants = {
    // Status colors
    ASSIGNED: 'bg-slate-100 text-slate-700 border-slate-200',
    ACKNOWLEDGED: 'bg-blue-50 text-blue-700 border-blue-200',
    IN_PROGRESS: 'bg-blue-100 text-blue-800 border-blue-300 font-medium animate-pulse-slow',
    PENDING: 'bg-amber-50 text-amber-800 border-amber-200',
    SUBMITTED_FOR_REVIEW: 'bg-indigo-50 text-indigo-800 border-indigo-200 font-medium',
    REWORK_REQUIRED: 'bg-rose-50 text-rose-800 border-rose-200 font-medium',
    COMPLETED: 'bg-emerald-50 text-emerald-700 border-emerald-200 font-semibold',
    CANCELLED: 'bg-slate-100 text-slate-500 border-slate-200 line-through',
    REVOKED: 'bg-violet-50 text-violet-700 border-violet-200',

    // Priorities
    HIGH: 'bg-red-50 text-red-700 border-red-200 font-semibold',
    MEDIUM: 'bg-amber-50 text-amber-700 border-amber-200',
    LOW: 'bg-emerald-50 text-emerald-700 border-emerald-200',

    // Attendance
    PRESENT: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    ABSENT: 'bg-red-50 text-red-700 border-red-200',
    HALF_DAY: 'bg-amber-50 text-amber-700 border-amber-200',
    LEAVE: 'bg-purple-50 text-purple-700 border-purple-200',
    WFH: 'bg-cyan-50 text-cyan-700 border-cyan-200',

    // LMS Batches
    ONGOING: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    UPCOMING: 'bg-blue-50 text-blue-700 border-blue-200',
    PAUSED: 'bg-amber-50 text-amber-700 border-amber-200',

    // Generic
    neutral: 'bg-slate-100 text-slate-700 border-slate-200',
    primary: 'bg-blue-600 text-white border-blue-700',
    cyan: 'bg-cyan-100 text-cyan-800 border-cyan-200',
  };

  const style = variants[variant] || variants.neutral;

  return (
    <span className={`inline-flex items-center gap-1 rounded-full border font-medium whitespace-nowrap ${sizeClasses} ${style} ${className}`}>
      {friendly(children)}
    </span>
  );
}

// Plain words instead of system codes (owner, 4 Dec 2026: "easily identify"): 'SUBMITTED_FOR_REVIEW' or
// 'SUBMITTED FOR REVIEW' -> 'Waiting for review', 'APPROVED' -> 'Approved'. Other text is shown as it is.
const LABELS = {
  ASSIGNED: 'Assigned', ACKNOWLEDGED: 'Acknowledged', IN_PROGRESS: 'In progress', PENDING: 'Waiting for approval',
  SUBMITTED_FOR_REVIEW: 'Waiting for review', REWORK_REQUIRED: 'Rework needed', COMPLETED: 'Completed',
  CANCELLED: 'Cancelled', REVOKED: 'Revoked (came to work)', APPROVED: 'Approved', REJECTED: 'Rejected',
  RECOVERED: 'Fully recovered', PRESENT: 'Present', ABSENT: 'Absent', HALF_DAY: 'Half day', LEAVE: 'On leave',
  WFH: 'Work from home', ONGOING: 'Ongoing', UPCOMING: 'Upcoming', PAUSED: 'Paused', SCHEDULED: 'Scheduled',
  HIGH: 'High', MEDIUM: 'Medium', LOW: 'Low', URGENT: 'Urgent', DRAFT: 'Draft', FINALIZED: 'Finalised',
  ACTIVE: 'Active', INACTIVE: 'Inactive', RESIGNED: 'Resigned',
};

function friendly(children) {
  if (typeof children !== 'string') return children;
  const key = children.trim().toUpperCase().replace(/\s+/g, '_');
  if (LABELS[key] && children === children.toUpperCase()) return LABELS[key];
  return children;
}

