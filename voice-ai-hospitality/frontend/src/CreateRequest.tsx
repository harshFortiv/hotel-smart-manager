import { FormEvent, useState } from 'react';
import { upload } from './api';
import { errorMessage, ServiceRequest } from './portalTypes';

const categories = [
  ['housekeeping', 'Housekeeping'], ['maintenance', 'Maintenance'], ['room_service', 'Room service'],
  ['food_beverages', 'Food and beverages'], ['laundry', 'Laundry'], ['transportation', 'Transportation'],
  ['general_enquiry', 'General enquiry'], ['complaint', 'Complaint'], ['other', 'Other'],
];

export default function CreateRequest({ onCreated }: { onCreated: (request: ServiceRequest) => void }) {
  const [category, setCategory] = useState('housekeeping');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [roomNumber, setRoomNumber] = useState('');
  const [priority, setPriority] = useState('normal');
  const [preferredTime, setPreferredTime] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    const form = new FormData();
    form.set('category', category);
    form.set('title', title.trim());
    form.set('description', description.trim());
    form.set('priority', priority);
    if (roomNumber.trim()) form.set('room_number', roomNumber.trim());
    if (preferredTime) form.set('preferred_service_time', new Date(preferredTime).toISOString());
    if (file) form.set('file', file);
    try {
      const created = await upload<ServiceRequest>('/api/customer/requests', form, setProgress);
      onCreated(created);
      setTitle('');
      setDescription('');
      setRoomNumber('');
      setPreferredTime('');
      setFile(null);
      setProgress(null);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="portal-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">GUEST SERVICES</span><h2>Create a service request</h2></div></div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      <form className="portal-form-grid" onSubmit={submit}>
        <label>Category<select value={category} onChange={(event) => setCategory(event.target.value)}>{categories.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
        <label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value)}><option value="low">Low</option><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option></select></label>
        <label>Request title<input value={title} onChange={(event) => setTitle(event.target.value)} minLength={3} maxLength={180} required/></label>
        <label>Room number (optional)<input value={roomNumber} onChange={(event) => setRoomNumber(event.target.value)} maxLength={30}/></label>
        <label>Preferred service time<input type="datetime-local" value={preferredTime} onChange={(event) => setPreferredTime(event.target.value)}/></label>
        <label className="portal-wide">Description<textarea value={description} onChange={(event) => setDescription(event.target.value)} maxLength={5000} rows={4} required/></label>
        <label className="portal-wide">Attachment (PDF, JPG, PNG, WEBP)<input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={(event) => setFile(event.target.files?.[0] || null)}/></label>
        {progress !== null && <div className="portal-wide upload-progress" role="status">Uploading: {progress}%</div>}
        <div className="portal-form-actions"><button className="portal-primary" disabled={busy}>{busy ? 'Submitting…' : 'Submit request'}</button></div>
      </form>
    </section>
  );
}
