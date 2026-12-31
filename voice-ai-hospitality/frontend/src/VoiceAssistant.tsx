import { useEffect, useRef, useState } from 'react';
import { AgentSession, type SessionToken } from '@fishaudio/agent-client';
import { Mic, MicOff, Volume2 } from 'lucide-react';
import { get, post } from './api';
import { errorMessage } from './portalTypes';

type Availability = {
  fish_audio_configured: boolean;
  agent_configured: boolean;
  voice_turns_available: boolean;
  live_streaming_available: boolean;
  execution_mode: string | null;
};

type ConversationMessage = { role: 'user' | 'agent'; text: string };

export default function VoiceAssistant() {
  const [availability, setAvailability] = useState<Availability | null>(null);
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState('');
  const session = useRef<AgentSession | null>(null);

  useEffect(() => {
    get<Availability>('/api/customer/voice/availability')
      .then(setAvailability)
      .catch((reason: unknown) => setError(errorMessage(reason)));
    return () => {
      void session.current?.end();
    };
  }, []);

  async function startSession() {
    setError('');
    setMessages([]);
    setBusy(true);
    try {
      const sessionToken = await post<SessionToken>('/api/customer/voice/session', {});
      let activeSession: AgentSession | undefined;
      activeSession = await AgentSession.start({
        sessionToken,
        callbacks: {
          onMessage: (message) => setMessages((current) => [...current, message]),
          onStatusChange: (status) => setConnected(status === 'connected'),
          onDisconnect: () => {
            if (activeSession) {
              void post(`/api/customer/voice/sessions/${activeSession.sessionId}/complete`, {})
                .catch((reason: unknown) => setError(errorMessage(reason)));
            }
          },
          onError: (reason) => setError(reason.message),
        },
      });
      session.current = activeSession;
      setConnected(true);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function stopSession() {
    setBusy(true);
    try {
      await session.current?.end();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      session.current = null;
      setConnected(false);
      setBusy(false);
    }
  }

  return (
    <section className="portal-panel voice-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">VOICE RECEPTION</span><h2>Talk to the AI receptionist</h2></div><Volume2 size={22}/></div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      {!availability ? <div className="portal-empty">Checking voice provider configuration…</div> : !availability.voice_turns_available ? (
        <div className="portal-notice" role="status">
          Voice conversations are unavailable until a published Fish Audio agent is configured for this hotel.
          <small>Fish Audio: {availability.fish_audio_configured ? 'configured' : 'not configured'} · Hotel agent: {availability.agent_configured ? 'configured' : 'not configured'}</small>
        </div>
      ) : (
        <>
          <div className="portal-notice">Fish Audio hosts speech recognition, conversation, and speech synthesis for this live session. Mode: {availability.execution_mode}.</div>
          <button className={`voice-record ${connected ? 'is-recording' : ''}`} onClick={connected ? () => void stopSession() : () => void startSession()} disabled={busy}>
            {connected ? <><MicOff size={18}/> End conversation</> : <><Mic size={18}/>{busy ? 'Connecting…' : 'Start voice conversation'}</>}
          </button>
          {messages.map((message, index) => <div className={`voice-turn ${message.role === 'agent' ? 'assistant-turn' : ''}`} key={`${index}-${message.role}`}>
            <b>{message.role === 'agent' ? 'AI receptionist' : 'You'}</b><p>{message.text}</p>
          </div>)}
          {!connected && <p className="portal-muted">Allow microphone access when prompted. Audio stays in the live Fish Audio conversation and is not sent to a separate LLM.</p>}
        </>
      )}
    </section>
  );
}
