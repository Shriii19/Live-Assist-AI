import React, { memo, useEffect, useRef, useState } from 'react';
import { Icon } from './Icons';

const states = {
  idle: 'Microphone off', loading: 'Starting audio', microphone: 'Listening',
  sample: 'Reading sample', stopping: 'Stopping audio',
};

function InputWave() {
  const bars = Array.from({ length: 61 }, (_, i) => {
    const peak = Math.sin(Math.PI * i / 60) ** 1.5;
    const variation = Math.abs(Math.sin(i * .77) * Math.cos(i * .19));
    const height = 3 + peak * (10 + 60 * variation);
    return <rect key={i} x={i * 4.5} y={(78 - height) / 2} width="2.3" height={height} rx="1.15"/>;
  });
  return <svg className="input-wave" viewBox="0 0 275 78" aria-hidden="true">{bars}</svg>;
}

export function sourceLabel(source) {
  const names = { typed: 'Typed reply', microphone: 'Microphone', sample: 'Sample audio', mic: 'Microphone' };
  return names[source?.toLowerCase()] || source || 'Caller';
}

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
const dateTimeFormat = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit',
});

export function displayTime(value, includeDate = false) {
  if (!value) return '';
  let date = new Date(value);
  if (typeof value === 'number' && value < 1e11) date = new Date(value * 1000);
  if (!Number.isFinite(date.getTime())) return String(value);
  return (includeDate ? dateTimeFormat : timeFormat).format(date);
}

const TranscriptLines = memo(function TranscriptLines({ lines, callId }) {
  return lines.map((line, i) => <article className="utterance" key={callId + ':' + i}>
    <div className="utterance-meta"><span>{sourceLabel(line.source)}</span><time>{displayTime(line.time)}</time></div>
    <p>{line.text}</p>
  </article>);
});

export function Resources({ sources = [], topic, keywords = [], allowSearch = true }) {
  const links = sources.filter(item => /^https:\/\//i.test(item.url));
  const search = keywords.slice(0, 4).join(' ') || topic;
  if (!links.length && (!keywords.length || !allowSearch)) return null;
  return <div className="resources">
    <h3>References</h3>
    {links.map(item => <a key={item.url} href={item.url} target="_blank" rel="noreferrer">
      <Icon name="book" size={15}/><span>{item.title}</span><Icon name="external" size={13}/>
    </a>)}
    {allowSearch && search && <a href={'https://learn.microsoft.com/en-us/search/?terms=' + encodeURIComponent(search)} target="_blank" rel="noreferrer">
      <Icon name="search" size={15}/><span>Search Microsoft Learn</span><Icon name="external" size={13}/>
    </a>}
  </div>;
}

export function CallWorkspace({ live, busy, run, status, connected, draft, setDraft }) {
  const list = useRef(null);
  const stickToBottom = useRef(true);
  const [lastCall, setLastCall] = useState(live?.call_id);
  const [recordAudio, setRecordAudio] = useState(false);
  const lines = live?.lines || [];
  const mode = live?.mode || 'idle';
  const recording = mode === 'microphone' || mode === 'sample';
  const active = mode !== 'idle';
  const guide = live?.guidance;
  useEffect(() => {
    if (list.current && stickToBottom.current) list.current.scrollTop = list.current.scrollHeight;
  }, [lines.length, live?.partial]);
  useEffect(() => {
    if (live?.call_id !== lastCall) {
      stickToBottom.current = true;
      setRecordAudio(false);
      setLastCall(live?.call_id);
    }
  }, [live?.call_id, lastCall]);
  async function submit(e) {
    e.preventDefault();
    const text = draft.trim();
    if (text && await run('/api/line', { text })) {
      setDraft(current => current.trim() === text ? '' : current);
    }
  }
  return <>
    <section className={'audio-deck' + (recording ? ' deck-active' : '')} aria-label="Call audio controls">
      <div className="deck-top"><span className="deck-caption"><Icon name="wave" size={17}/> Audio input</span>
        <span className={'deck-state' + (recording ? ' active' : '')} role="status"><i/>{live ? states[mode] || mode : 'Connecting'}</span>
      </div>
      <InputWave/>
      <div className="deck-body">
        <h2>{mode === 'sample' ? 'Practice recording' : 'Laptop microphone'}</h2>
        <p>{mode === 'sample' ? 'Transcribing the included Wi-Fi support call.' :
            mode === 'microphone' ? 'Speak naturally and pause between sentences.' :
            mode === 'loading' ? 'Preparing the offline English speech engine.' :
            mode === 'stopping' ? 'Finishing the current phrase.' :
            'Use your default input or transcribe a sample call.'}</p>
        <div className="button-row">
          {active ? <button className="btn mint" disabled={busy || mode === 'stopping' || !connected}
            onClick={() => run('/api/stop', {})}><Icon name="stop" size={16}/>Stop audio</button> :
            <button className="btn mint" disabled={busy || !connected}
            onClick={() => run('/api/start', { source: 'microphone', record_audio: recordAudio })}><Icon name="mic" size={17}/>Start microphone</button>}
          <button className="btn deck-secondary" disabled={busy || active || !connected}
            onClick={() => run('/api/start', { source: 'sample', record_audio: recordAudio })}><Icon name="play" size={16}/>Try sample audio</button>
        </div>
        <label className="record-option"><input type="checkbox" checked={active ? Boolean(live.record_audio) : recordAudio} disabled={active || busy || !connected}
          onChange={event => setRecordAudio(event.target.checked)}/>Keep audio for download</label>
        {(active ? live.record_audio : recordAudio) && <small className="record-hint">Get each speaker’s permission before recording.</small>}
      </div>
    </section>
    {live?.recordings?.length > 0 && <section className="recordings" aria-label="Call audio downloads">
      <div><strong>Call recordings</strong><p>Download before starting a new call or closing the server. Tickets keep the text and notes.</p></div>
      <div className="button-row">{live.recordings.map((recording, i) => <a key={recording.id} className="btn light" download
        href={'/api/recordings/' + encodeURIComponent(recording.id) + '.wav'}><Icon name="export" size={15}/>{sourceLabel(recording.source)} {i + 1} · WAV</a>)}</div>
    </section>}
    {live?.error && <div className="notice error" role="alert"><Icon name="alert"/><span>{live.error}</span></div>}
    <div className="call-grid">
      <section className="panel transcript">
        <header className="panel-head"><div className="section-title"><span className="icon-box"><Icon name="message"/></span><h2>Call transcript</h2></div>
          <span className="count">{lines.length} {lines.length === 1 ? 'entry' : 'entries'}</span></header>
        <div className="transcript-lines" ref={list} onScroll={e => {
          const box = e.currentTarget;
          stickToBottom.current = box.scrollHeight - box.clientHeight - box.scrollTop < 48;
        }} role="log" aria-label="Call transcript" aria-live="polite" aria-relevant="additions text" tabIndex={0}>
          {!lines.length && !live?.partial && <div className="transcript-empty">
            <div className="example-label"><Icon name="mic" size={15}/>Try saying</div>
            <p>“My laptop is connected to Wi-Fi, but websites will not open.”</p>
          </div>}
          <TranscriptLines lines={lines} callId={live?.call_id}/>
          {live?.partial && <article className="utterance pending"><div className="utterance-meta">In progress</div><p>{live.partial}</p></article>}
        </div>
        <form className="reply-form" onSubmit={submit}>
          <label htmlFor="typed-reply">Type a caller reply</label>
          <div className="input-combo"><input id="typed-reply" placeholder="Enter a symptom or follow-up…" autoComplete="off" value={draft} disabled={!live}
            maxLength={4000} onChange={e => setDraft(e.target.value)}/>
            <button className="send-btn" disabled={busy || !connected || !draft.trim()} aria-label="Add typed reply" title="Add typed reply"><Icon name="send" size={18}/></button></div>
        </form>
      </section>
      <section className="panel guide">
        <header className="panel-head"><div className="section-title"><span className="icon-box jade"><Icon name="guide"/></span><h2>Technician guide</h2></div></header>
        <div className="guide-content">
          {lines.length > 0 && guide?.topic && <p className="current-topic"><span>Topic</span> {guide.topic}</p>}
          <div className="question"><span>Ask next</span><p>{guide?.question || (connected ? 'What happens when you try to open a website?' : 'Connecting to the local service…')}</p></div>
          {guide?.steps?.length > 0 && <div className="guide-steps"><h3>Suggested checks</h3><ol>{guide.steps.map((step, i) => <li key={i}>{step}</li>)}</ol></div>}
          {guide?.keywords?.length > 0 && <div className="keywords" aria-label="Technical keywords">{guide.keywords.map(word => <span key={word}>{word}</span>)}</div>}
          {lines.length > 0 && guide && <Resources sources={guide.sources} topic={guide.topic} keywords={guide.keywords}/>}
        </div>
      </section>
    </div>
    {status && <div className="notice success" role="status"><Icon name="check"/>{status}</div>}
  </>;
}
