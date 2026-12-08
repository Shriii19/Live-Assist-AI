import React, { useEffect, useState } from 'react';
import { Icon } from './Icons';
import { Resources, displayTime, sourceLabel } from './CallWorkspace';
import { request } from '../services/api';

function SearchBox({ label, value, onChange }) {
  return <label className="search-box"><Icon name="search" size={17}/>
    <input type="search" aria-label={label} placeholder={label} value={value} onChange={e => onChange(e.target.value)}/></label>;
}

function SavedTranscript({ ticket }) {
  const [open, setOpen] = useState(false);
  const [cached, setCached] = useState(null);
  const ready = cached?.ticket === ticket;
  useEffect(() => {
    if (!open || ready) return;
    let cancelled = false;
    request('/api/tickets/' + encodeURIComponent(ticket.id)).then(({ ticket: full }) => {
      if (!cancelled) setCached({ ticket, lines: full.lines });
    }).catch(error => {
      if (!cancelled) setCached({ ticket, error: error.message });
    });
    return () => { cancelled = true; };
  }, [open, ticket, ready]);

  return <details className="saved-transcript" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>View transcript ({ticket.line_count})</summary>
    {open && (!ready ? <p role="status">Loading transcript…</p> : cached.error
      ? <p role="alert">{cached.error} <button className="text-button" onClick={() => setCached(null)}>Retry</button></p>
      : cached.lines.map((line, i) => <p key={i}><strong>{sourceLabel(line.source)}</strong> {line.text}</p>))}
  </details>;
}

export function History({ tickets, loaded, busy, changeStatus, askDelete, goToCall }) {
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const resolved = tickets.filter(ticket => ticket.status === 'resolved').length;
  const visible = tickets.filter(ticket =>
    (filter === 'all' || ticket.status === filter) &&
    [ticket.id, ticket.topic, ticket.summary, ticket.notes].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  return <>
    <div className="metrics">{[['Saved tickets', tickets.length], ['Open tickets', tickets.length - resolved], ['Resolved tickets', resolved]].map(([label, value]) =>
      <div className="metric" key={label}><span>{label}</span><strong>{loaded ? value : '…'}</strong></div>)}</div>
    <section className="panel library-panel"><header className="library-tools">
      <div className="section-title"><span className="icon-box"><Icon name="ticket"/></span><h2>Saved tickets</h2></div>
      <div className="search-tools"><SearchBox label="Search tickets" value={query} onChange={setQuery}/>
      <select aria-label="Filter ticket status" value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="all">All statuses</option><option value="open">Open</option><option value="resolved">Resolved</option></select></div>
    </header>
    {!loaded && <p className="list-empty">Loading saved tickets…</p>}
    {loaded && !tickets.length && <div className="list-empty"><h3>No tickets saved yet</h3><p>Save a call from the workspace to keep its transcript, summary, and notes here.</p>
      <button className="btn light" onClick={goToCall}><Icon name="console" size={16}/>Open call workspace</button></div>}
    {loaded && tickets.length > 0 && !visible.length && <p className="list-empty">No saved tickets match your search.</p>}
    {visible.map(item => <details className="ticket-row" key={item.id}><summary>
      <div className="ticket-icon"><Icon name="ticket" size={19}/></div>
      <div className="row-title"><strong>{item.topic || 'Support call'}</strong><small>{displayTime(item.created_at, true)}</small></div>
      <span className={'status-tag ' + (item.status === 'resolved' ? 'resolved' : 'open')}>{item.status === 'resolved' ? 'Resolved' : 'Open'}</span>
      <Icon name="chevron" size={16} className="expand-icon"/></summary>
      <div className="row-detail">
        <h3>Call summary</h3><p>{item.summary || 'No summary available.'}</p>
        {item.notes && <><h3>Technician notes</h3><p>{item.notes}</p></>}
        {item.line_count > 0 && <SavedTranscript ticket={item}/>}
        <div className="button-row">
          <button className="btn light" disabled={busy} onClick={() => changeStatus(item)}>
            <Icon name={item.status === 'resolved' ? 'history' : 'check'} size={16}/>{item.status === 'resolved' ? 'Reopen ticket' : 'Mark resolved'}</button>
          <button className="btn danger-text" disabled={busy} onClick={() => askDelete(item)}><Icon name="delete" size={15}/>Delete</button>
        </div>
      </div>
    </details>)}</section>
  </>;
}

export function Knowledge({ articles, loaded }) {
  const [query, setQuery] = useState('');
  const search = query.trim().toLowerCase();
  const results = articles.filter(item => [item.topic, item.question, ...(item.keywords || [])].join(' ').toLowerCase().includes(search));
  return <section className="panel library-panel"><header className="library-tools">
    <div className="section-title"><span className="icon-box jade"><Icon name="book"/></span><h2>Troubleshooting articles</h2></div>
    <SearchBox label="Search symptoms or topics" value={query} onChange={setQuery}/>
    </header>
    {!loaded && <p className="list-empty">Loading the local knowledge base…</p>}
    {loaded && results.length === 0 && <p className="list-empty">No articles match your search. Try a symptom such as Wi-Fi or printing.</p>}
    {results.map((item, index) => <details className="article-row" key={item.id || item.topic + index}><summary>
      <span className="ticket-icon"><Icon name="book" size={18}/></span><span className="row-title"><strong>{item.topic}</strong>
        {item.keywords?.length > 0 && <small>{item.keywords.slice(0, 4).join(' · ')}</small>}</span><Icon name="chevron" size={16} className="expand-icon"/></summary>
      <div className="row-detail"><div className="question"><span>Ask next</span><p>{item.question}</p></div>
        {item.steps?.length > 0 && <div className="guide-steps"><h3>Suggested checks</h3><ol>{item.steps.map((step, i) => <li key={i}>{step}</li>)}</ol></div>}
        <Resources sources={item.sources} topic={item.topic} keywords={item.keywords}/>
      </div></details>)}
    </section>;
}
