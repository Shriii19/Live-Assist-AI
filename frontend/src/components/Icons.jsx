import React from 'react';

const symbols = {
  headset: <><path d="M3 14v-3a9 9 0 0 1 18 0v5a4 4 0 0 1-4 4h-3"/><rect x="3" y="10" width="4.5" height="8" rx="2"/><rect x="16.5" y="10" width="4.5" height="7" rx="2"/></>,
  console: <><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18M8 13l2.5 2L8 17m5-1h3"/></>,
  history: <><path d="M3.5 11.5a8.5 8.5 0 1 1 2 6M3 6v5h5M12 7v5l3.3 2"/></>,
  book: <><path d="M12 5.6c-3.5-2-6.7-2.2-9-1v14c3-1.3 6-.7 9 1.4 3-2.1 6-2.7 9-1.4v-14c-2.3-1.2-5.5-1-9 1Z"/><path d="M12 6v14"/></>,
  lock: <><rect x="5" y="10" width="14" height="11" rx="2.6"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  mic: <><rect x="8.5" y="2" width="7" height="13" rx="3.5"/><path d="M5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-3 0h6"/></>,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>,
  play: <path d="m8 4.8 11 7.2-11 7.2z"/>,
  wave: <path d="M3 11v2m4-6v10m5-15v20m5-15v10m4-6v2"/>,
  guide: <><path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/></>,
  message: <path d="M5 3h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V5a2 2 0 0 1 2-2Z"/>,
  send: <><path d="m3 10 18-7-7 18-3.2-7.8Z"/><path d="m11 13 10-10"/></>,
  ticket: <><path d="M3 6h18v4a2 2 0 0 0 0 4v4H3v-4a2 2 0 0 0 0-4Z"/><path d="M15 7.5v1m0 3v1m0 3v1"/></>,
  external: <><path d="M14 3h7v7m0-7-11 11"/><path d="M11 5H6a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-5"/></>,
  check: <path d="m4 12 5 5L20 6"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  search: <><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></>,
  export: <><path d="M12 3v12m-5-5 5 5 5-5"/><path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/></>,
  chevron: <path d="m8 10 4 4 4-4"/>,
  delete: <><path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15m-8 4v7m4-7v7"/></>,
  alert: <><circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 3v.3"/></>,
};

export function Icon({ name, size = 19, className = '' }) {
  return <svg className={className} aria-hidden="true" width={size} height={size}
    viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round">{symbols[name]}</svg>;
}
