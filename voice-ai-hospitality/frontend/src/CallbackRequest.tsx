import { FormEvent, useState } from 'react';
import { post } from './api';
import { errorMessage } from './portalTypes';

type Callback = { id: number; status: string };

export default function CallbackRequest({ userName, phone }: { userName: string; phone: string | null }) {
  const [preferredTime, setPreferredTime] = useState('');
  const [reason, setReason] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setNotice('');
    setError('');
    try {
      const result = await post<Callback>('/api/customer/callback-requests', {
        phone_number: phone,
        preferred_time: preferredTime,
        reason: reason.trim(),
      });
      setNotice(`Callback request #${result.id} has been sent to property staff.`);
      setPreferredTime('');
      setReason('');
    } catch (reasonValue) {
      setError(errorMessage(reasonValue));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="portal-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">PERSONAL SUPPORT</span><h2>Request a callback</h2></div></div>
      <p className="portal-muted">Your request is added to the property's staff callback inbox.</p>
      {notice && <div className="portal-success" role="status">{notice}</div>}
      {error && <div className="portal-error" role="alert">{error}</div>}
      <form className="portal-form-grid" onSubmit={submit}>
        <label>Your name<input value={userName} readOnly/></label>
        <label>Registered phone number<input value={phone || 'Add a phone number in your profile'} readOnly/></label>
        <label>Preferred callback time<input value={preferredTime} onChange={(event) => setPreferredTime(event.target.value)} placeholder="For example, today after 6 PM" minLength={2} maxLength={180} required/></label>
        <label className="portal-wide">Reason for callback<textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} rows={4} required/></label>
        <div className="portal-form-actions"><button className="portal-primary" disabled={busy || !phone}>{busy ? 'Sending…' : 'Request callback'}</button></div>
      </form>
      {!phone && <p className="portal-muted">Add a phone number to your profile before requesting a callback.</p>}
    </section>
  );
}
