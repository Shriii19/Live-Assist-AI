import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { request, requestLive } from './services/api';
import { Icon } from './components/Icons';
import { CallWorkspace } from './components/CallWorkspace';
import { History, Knowledge } from './components/Library';

const pages = {
  call: { name: 'Call workspace', icon: 'console', description: 'Transcribe the call and choose the next troubleshooting step.' },
  history: { name: 'Ticket history', icon: 'history', description: 'Review saved calls, technician notes, and resolutions.' },
  knowledge: { name: 'Knowledge base', icon: 'book', description: 'Find local troubleshooting steps and their reference documentation.' },
};

function Modal({ title, children, close, busy }) {
  const ref = useRef(null);
  useEffect(() => {
    const element = ref.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog className="modal" ref={ref} aria-labelledby="modal-title" onCancel={event => {
    event.preventDefault();
    if (!busy) close();
  }}>
    <header><h2 id="modal-title">{title}</h2><button className="icon-button" aria-label="Close dialog" disabled={busy} onClick={close}><Icon name="close"/></button></header>
    {children}
  </dialog>;
}

function App() {
  const [page, setPage] = useState('call');
  const [live, setLive] = useState(null);
  const [connectionError, setConnectionError] = useState('');
  const [problem, setProblem] = useState('');
  const [message, setMessage] = useState('');
  const [working, setWorking] = useState(false);
  const [replyDraft, setReplyDraft] = useState({ callId: '', text: '' });
  const [openingSave, setOpeningSave] = useState(false);
  const [notes, setNotes] = useState('');
  const [ticketStatus, setTicketStatus] = useState('open');
  const [dialog, setDialog] = useState(null);
  const [tickets, setTickets] = useState([]);
  const [articles, setArticles] = useState([]);
  const [loadedTickets, setLoadedTickets] = useState(false);
  const [loadedArticles, setLoadedArticles] = useState(false);
  const liveVersion = useRef(0);
  const mutation = useRef(false);
  const sequence = useRef(0);
  const etag = useRef(null);
  const latestCall = useRef('');
  const draftCall = useRef('');
  const connected = Boolean(live) && !connectionError;
  const active = Boolean(live && live.mode !== 'idle');
  const hasLines = Boolean(live?.lines?.length);
  const draft = live && replyDraft.callId === live.call_id ? replyDraft.text : '';
  const previousDraft = live && replyDraft.callId !== live.call_id ? replyDraft.text : '';

  function setDraft(value) {
    const callId = live?.call_id;
    setReplyDraft(previous => {
      if (typeof value !== 'function') return { callId, text: value };
      if (previous.callId !== callId) return previous;
      return { callId, text: value(previous.text) };
    });
  }

  const applyLive = useCallback((next) => {
    latestCall.current = next.call_id;
    // Completed lines are append-only for one call. Interim words should not
    // rebuild every completed row while the caller is still speaking.
    setLive(previous => previous?.call_id === next.call_id && previous.lines.length === next.lines.length
      ? { ...next, lines: previous.lines } : next);
    setConnectionError('');
  }, []);

  const refreshLive = useCallback(async () => {
    const current = ++liveVersion.current;
    try {
      const update = await requestLive(etag.current);
      if (current === liveVersion.current) {
        if (update) {
          etag.current = update.etag;
          applyLive(update.live);
        } else setConnectionError('');
      }
    } catch (error) {
      if (current === liveVersion.current) setConnectionError(error.message);
    }
  }, [applyLive]);

  useEffect(() => {
    let closed = false;
    let timer;
    async function poll() {
      if (!mutation.current) await refreshLive();
      if (!closed) timer = setTimeout(poll, document.hidden ? 2000 : active ? 300 : 1500);
    }
    poll();
    return () => { closed = true; clearTimeout(timer); };
  }, [refreshLive, active]);

  async function loadPage(next) {
    const version = ++sequence.current;
    try {
      if (next === 'history') {
        const result = await request('/api/tickets?view=summary');
        if (version === sequence.current) { setTickets(result.tickets); setLoadedTickets(true); }
      } else if (next === 'knowledge') {
        const result = await request('/api/articles');
        if (version === sequence.current) { setArticles(result.articles); setLoadedArticles(true); }
      }
    } catch (error) {
      if (version === sequence.current) setProblem(error.message);
    }
  }

  function navigate(next) {
    setPage(next); setProblem(''); setMessage('');
    document.title = 'Live Assist AI · ' + pages[next].name;
    loadPage(next);
    window.scrollTo(0, 0);
  }

  async function run(path, data) {
    if (mutation.current) return null;
    mutation.current = true;
    ++liveVersion.current;
    setWorking(true); setProblem(''); setMessage('');
    try {
      const changesCall = ['/api/start', '/api/stop', '/api/line', '/api/reset'].includes(path);
      const payload = changesCall ? { call_id: live.call_id, ...data } : data;
      const result = await request(path, payload);
      if (changesCall) {
        etag.current = null;
        applyLive(result);
      }
      return result;
    } catch (error) {
      setProblem(error.message);
      if (error.status === 409) await refreshLive();
      return null;
    } finally {
      mutation.current = false;
      setWorking(false);
    }
  }

  async function openSave() {
    if (openingSave) return;
    const callId = live.call_id;
    const pageVersion = sequence.current;
    setOpeningSave(true);
    setProblem('');
    try {
      // Prefill an existing ticket when the technician adds more to a saved call.
      if (draftCall.current !== callId) {
        const { ticket } = await request('/api/tickets/by-call/' + encodeURIComponent(callId));
        if (latestCall.current !== callId || sequence.current !== pageVersion) return;
        setNotes(ticket?.notes || ''); setTicketStatus(ticket?.status || 'open');
        draftCall.current = callId;
      }
      setDialog({ type: 'save', callId });
    } catch (error) {
      if (latestCall.current === callId && sequence.current === pageVersion) setProblem(error.message);
    } finally {
      setOpeningSave(false);
    }
  }

  async function save(event) {
    event.preventDefault();
    const result = await run('/api/tickets', { notes, status: ticketStatus, call_id: dialog.callId });
    if (result) {
      setDialog(null);
      setMessage('Ticket saved. You can find it in Ticket history.');
    }
  }

  async function newCall() {
    if (await run('/api/reset', { call_id: dialog?.callId || live.call_id })) {
      setReplyDraft({ callId: '', text: '' }); setNotes(''); setTicketStatus('open'); setDialog(null);
      draftCall.current = '';
      setMessage('New call ready.');
    }
  }
  async function changeStatus(ticket) {
    const next = ticket.status === 'resolved' ? 'open' : 'resolved';
    if (await run('/api/tickets/' + encodeURIComponent(ticket.id) + '/status', { status: next })) {
      if (ticket.call_id === draftCall.current) setTicketStatus(next);
      setTickets(items => items.map(item => item.id === ticket.id ? { ...item, status: next } : item));
      setMessage(next === 'resolved' ? 'Ticket marked resolved.' : 'Ticket reopened.');
    }
  }
  async function deleteTicket() {
    const item = dialog.ticket;
    if (await run('/api/tickets/' + encodeURIComponent(item.id) + '/delete', {})) {
      setDialog(null);
      if (item.call_id === draftCall.current) draftCall.current = '';
      setTickets(items => items.filter(ticket => ticket.id !== item.id));
      setMessage('Ticket deleted.');
    }
  }
  function dismiss() { setDialog(null); setProblem(''); }
  const staleDialog = dialog?.callId && live && dialog.callId !== live.call_id;
  const error = staleDialog ? 'Another tab started a new call. Copy any notes you need, then close this dialog.' : problem || connectionError;
  const errorBanner = error && <div className="notice error" role="alert"><Icon name="alert"/><span>{error}</span>
    {!dialog && page !== 'call' && <button className="text-button" onClick={() => { setProblem(''); loadPage(page); }}>Retry</button>}</div>;
  return <div className="app-layout">
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Icon name="headset" size={25}/></span><span>Live Assist <b>AI</b></span></div>
      <nav aria-label="Main navigation">{Object.entries(pages).map(([id, item]) =>
        <button key={id} className={'nav-item' + (page === id ? ' selected' : '')}
          aria-current={page === id ? 'page' : undefined} onClick={() => navigate(id)}><Icon name={item.icon}/><span>{item.name}</span></button>)}</nav>
      <div className="side-foot"><div><i className={connected ? 'online' : ''}/>{connected ? 'Local service online' : live ? 'Service disconnected' : 'Connecting locally'}</div>
        <small>English speech · On-device</small></div>
    </aside>
    <main className="main">
      <div className="page-head"><div><h1>{pages[page].name}</h1><p>{pages[page].description}</p></div>
        {page === 'call' && <div className="page-actions">
          <button className="btn light" disabled={!connected || working || active} title={active ? 'Stop audio before starting a new call.' : 'Clear the current call'}
            onClick={() => hasLines || draft || notes || previousDraft || live?.recordings?.length ? setDialog({ type: 'new', callId: live.call_id }) : newCall()}><Icon name="plus" size={16}/>New call</button>
          <button className="btn ink" disabled={!connected || working || openingSave || !hasLines || active} onClick={openSave}
            title={active ? 'Stop audio to save the final transcript.' : hasLines ? 'Save the current call' : 'Add a caller reply to save a ticket.'}><Icon name="ticket" size={17}/>Save ticket</button>
        </div>}
        {page === 'history' && loadedTickets && tickets.length > 0 && <a className="btn light" href="/api/tickets.csv" download="live-assist-tickets.csv"><Icon name="export" size={16}/>Export CSV</a>}
      </div>
      {!dialog && errorBanner}
      {page === 'call' && previousDraft && <div className="notice" role="status">
        <span>The previous call ended with an unsent reply: {previousDraft}</span>
        <button className="text-button" onClick={() => setReplyDraft({ callId: live.call_id, text: '' })}>Dismiss</button></div>}
      {page !== 'call' && active && <div className="recordings" role="status"><strong><Icon name="wave" size={15}/> {live.mode === 'microphone' ? 'Microphone listening' : 'Call audio active'}</strong>
        <div className="button-row"><button className="btn light" onClick={() => navigate('call')}>Return to call</button>
        <button className="btn ink" disabled={working || live.mode === 'stopping'} onClick={() => run('/api/stop', {})}><Icon name="stop" size={15}/>Stop audio</button></div></div>}
      {page === 'call' && <CallWorkspace live={live} busy={working} connected={connected} run={run}
        status={message} draft={draft} setDraft={setDraft}/>}
      {page === 'history' && <History tickets={tickets} loaded={loadedTickets} busy={working} changeStatus={changeStatus}
        askDelete={ticket => setDialog({ type: 'delete', ticket })} goToCall={() => navigate('call')}/>}
      {page === 'knowledge' && <Knowledge articles={articles} loaded={loadedArticles}/>}
      {page !== 'call' && message && <div className="notice success" role="status"><Icon name="check"/>{message}</div>}
    </main>
    {dialog?.type === 'save' && <Modal title="Save support ticket" close={dismiss} busy={working}>
      <p>The saved ticket includes the call summary and transcript on this laptop.</p>
      <form onSubmit={save}><label htmlFor="ticket-notes">Technician notes <small>(optional)</small></label>
        <textarea id="ticket-notes" rows={4} maxLength={4000} value={notes} onChange={e => setNotes(e.target.value)} placeholder="Record what you tried and what happens next."/>
        <label htmlFor="ticket-status">Ticket status</label><select id="ticket-status" value={ticketStatus} onChange={e => setTicketStatus(e.target.value)}>
          <option value="open">Open</option><option value="resolved">Resolved</option></select>
        {errorBanner}<div className="dialog-actions"><button className="btn light" type="button" disabled={working} onClick={dismiss}>Cancel</button>
          <button className="btn ink" disabled={working || active || !connected || staleDialog}><Icon name="ticket" size={16}/>Save ticket</button></div></form>
    </Modal>}
    {dialog?.type === 'new' && <Modal title="Start a new call?" close={dismiss} busy={working}>
      <p>This clears the current transcript and typed draft. Save a ticket first to keep this call in your history.</p>
      {live?.recordings?.length > 0 && <p className="recording-reset">Download any recordings you want to keep before clearing the call.</p>}{errorBanner}
      <div className="dialog-actions"><button className="btn light" disabled={working} onClick={dismiss}>Keep current call</button>
        <button className="btn ink" disabled={working || active || !connected || staleDialog} onClick={newCall}>Start new call</button></div></Modal>}
    {dialog?.type === 'delete' && <Modal title="Delete this ticket?" close={dismiss} busy={working}>
      <p>Deleting “{dialog.ticket.topic}” permanently removes its saved transcript, summary, and notes from this laptop.</p>{errorBanner}
      <div className="dialog-actions"><button className="btn light" disabled={working} onClick={dismiss}>Keep ticket</button>
        <button className="btn danger" disabled={working} onClick={deleteTicket}>Delete ticket</button></div></Modal>}
  </div>;
}

createRoot(document.getElementById('root')).render(<App/>);
