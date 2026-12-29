import { useEffect, useRef, useState } from 'react';
import { Mic, MicOff, Volume2 } from 'lucide-react';
import { get, post, postBlob, postForm } from './api';
import { errorMessage } from './portalTypes';

type Availability = {
  fish_audio_configured: boolean;
  llm_configured: boolean;
  voice_turns_available: boolean;
  live_streaming_available: boolean;
};

export default function VoiceAssistant() {
  const [availability, setAvailability] = useState<Availability | null>(null);
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [reply, setReply] = useState('');
  const [error, setError] = useState('');
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const sessionId = useRef(crypto.randomUUID());

  useEffect(() => {
    get<Availability>('/api/customer/voice/availability')
      .then(setAvailability)
      .catch((reason: unknown) => setError(errorMessage(reason)));
    return () => {
      stream.current?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  async function startRecording() {
    setError('');
    setTranscript('');
    setReply('');
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError('This browser does not support microphone recording.');
      return;
    }
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      stream.current = media;
      chunks.current = [];
      const instance = new MediaRecorder(media);
      recorder.current = instance;
      instance.ondataavailable = (event) => {
        if (event.data.size) chunks.current.push(event.data);
      };
      instance.onstop = () => {
        media.getTracks().forEach((track) => track.stop());
        stream.current = null;
        const audio = new Blob(chunks.current, { type: instance.mimeType || 'audio/webm' });
        void sendTurn(audio);
      };
      instance.start();
      setRecording(true);
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function stopRecording() {
    if (recorder.current?.state === 'recording') {
      setRecording(false);
      recorder.current.stop();
    }
  }

  async function sendTurn(audio: Blob) {
    setBusy(true);
    setError('');
    try {
      const ext = audio.type.split('/')[1]?.split(';')[0] || 'webm';
      const form = new FormData();
      form.set('audio', audio, `voice.${ext}`);
      const asr = await postForm<{ text: string }>('/api/customer/voice/transcribe', form);
      if (!asr.text.trim()) throw new Error('No speech was recognized. Try again in a quieter place.');
      setTranscript(asr.text);
      const result = await post<{ reply: string; call_id: number }>('/api/customer/voice/chat', {
        message: asr.text,
        session_id: sessionId.current,
        language: 'auto',
      });
      setReply(result.reply);
      const synthesized = await postBlob('/api/customer/voice/synthesize', { text: result.reply });
      const url = URL.createObjectURL(synthesized);
      const player = new Audio(url);
      player.onended = () => URL.revokeObjectURL(url);
      player.onerror = () => URL.revokeObjectURL(url);
      await player.play();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="portal-panel voice-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">VOICE RECEPTION</span><h2>Talk to the AI receptionist</h2></div><Volume2 size={22}/></div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      {!availability ? <div className="portal-empty">Checking voice provider configuration…</div> : !availability.voice_turns_available ? (
        <div className="portal-notice" role="status">
          Voice conversations are currently unavailable. The property must configure both Fish Audio and an LLM provider before voice interactions can start.
          <small>Fish Audio: {availability.fish_audio_configured ? 'configured' : 'not configured'} · LLM: {availability.llm_configured ? 'configured' : 'not configured'}</small>
        </div>
      ) : (
        <>
          <div className="portal-notice">Voice is handled one turn at a time using microphone recording, Fish Audio speech recognition/synthesis, and the configured AI provider. Live phone streaming is not available.</div>
          <button className={`voice-record ${recording ? 'is-recording' : ''}`} onClick={recording ? stopRecording : () => void startRecording()} disabled={busy}>
            {recording ? <><MicOff size={18}/> Stop and send</> : <><Mic size={18}/>{busy ? 'Processing your message…' : 'Record a voice message'}</>}
          </button>
          {transcript && <div className="voice-turn"><b>You said</b><p>{transcript}</p></div>}
          {reply && <div className="voice-turn assistant-turn"><b>AI receptionist</b><p>{reply}</p></div>}
          {!availability.live_streaming_available && <p className="portal-muted">Allow microphone access when your browser asks. Your voice turn is sent to the configured provider only after you stop recording.</p>}
        </>
      )}
    </section>
  );
}
