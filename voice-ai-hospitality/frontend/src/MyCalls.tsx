import { useState } from 'react';
import { get } from './api';
import { CallRecord, errorMessage } from './portalTypes';

type Transcript = { call_id: number; items: Array<{ speaker: string; message: string; created_at: string }> };

export default function MyCalls({ calls, loading }: { calls: CallRecord[]; loading: boolean }) {
  const [openCall, setOpenCall] = useState<number | null>(null);
  const [transcripts, setTranscripts] = useState<Record<number, Transcript['items']>>({});
  const [error, setError] = useState('');

  async function showTranscript(callId: number) {
    if (openCall === callId) {
      setOpenCall(null);
      return;
    }
    setOpenCall(callId);
    if (transcripts[callId]) return;
    try {
      const result = await get<Transcript>(`/api/customer/calls/${callId}/transcript`);
      setTranscripts((current) => ({ ...current, [callId]: result.items }));
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <section className="portal-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">CONVERSATION HISTORY</span><h2>My calls</h2></div></div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      {loading ? <div className="portal-empty">Loading your calls…</div> : calls.length ? <div className="portal-call-list">
        {calls.map((call) => <article className="portal-call-card" key={call.id}>
          <div className="portal-request-header"><div><span className="portal-eyebrow">CALL #{call.id}</span><h3>{new Date(call.created_at).toLocaleString()}</h3></div><span className={`portal-status status-${call.status === 'escalated' ? 'waiting_for_guest' : 'resolved'}`}>{call.status}</span></div>
          <div className="portal-request-meta"><span>Type: {call.intent.replaceAll('_', ' ')}</span><span>Duration: {call.duration_seconds ? `${Math.floor(call.duration_seconds / 60)}m ${call.duration_seconds % 60}s` : 'Not recorded'}</span><span>Handled by: {call.handled_by}</span><span>Language: {call.language}</span></div>
          <p>{call.summary || 'No summary was recorded.'}</p>
          {call.transcript_available && <button className="portal-link" onClick={() => void showTranscript(call.id)}>{openCall === call.id ? 'Hide transcript' : 'View transcript'}</button>}
          {openCall === call.id && <div className="portal-transcript">{(transcripts[call.id] || []).map((entry, index) => <div key={`${entry.created_at}-${index}`}><b>{entry.speaker}</b><p>{entry.message}</p></div>)}</div>}
        </article>)}
      </div> : <div className="portal-empty">There are no call records associated with your account yet.</div>}
    </section>
  );
}
