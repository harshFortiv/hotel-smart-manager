import { useCallback, useEffect, useState } from 'react';
import { get, getFile, patch } from './api';
import { errorMessage } from './portalTypes';

type RequestRow = {
  id: number; request_number: string; title: string; description: string; category: string; user_name: string | null;
  room_number: string | null; priority: string; status: string; assigned_staff_id: number | null; assigned_staff_name: string | null;
  attachment_name: string | null; created_at: string;
};
type CallbackRow = { id: number; user_name: string | null; phone_number: string; preferred_time: string; reason: string; status: string; created_at: string };
type PropertyStaff = { id: number; full_name: string; role: string };

export default function ServiceRequests({ hotelId }: { hotelId: number }) {
  const [requests, setRequests] = useState<RequestRow[]>([]);
  const [callbacks, setCallbacks] = useState<CallbackRow[]>([]);
  const [staff, setStaff] = useState<PropertyStaff[]>([]);
  const [tab, setTab] = useState<'requests' | 'callbacks'>('requests');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [requestRows, callbackRows, staffRows] = await Promise.all([
        get<{ items: RequestRow[] }>('/api/service-requests'),
        get<{ items: CallbackRow[] }>('/api/callback-requests'),
        get<PropertyStaff[]>('/api/property-staff'),
      ]);
      setRequests(requestRows.items);
      setCallbacks(callbackRows.items);
      setStaff(staffRows);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  }, [hotelId]);

  useEffect(() => { void refresh(); }, [refresh]);

  async function updateRequest(id: number, status: string, assignedStaffId?: number | null) {
    try {
      const body: { status: string; assigned_staff_id?: number | null } = { status };
      if (assignedStaffId !== undefined) body.assigned_staff_id = assignedStaffId;
      await patch(`/api/service-requests/${id}`, body);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function updateCallback(id: number, status: string) {
    try {
      await patch(`/api/callback-requests/${id}`, { status });
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function download(id: number, filename: string) {
    try {
      const blob = await getFile(`/api/service-requests/${id}/attachment`);
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <section className="portal-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">PROPERTY INBOX</span><h2>Guest requests</h2><p className="portal-muted">New guest requests and callback submissions appear here for staff review.</p></div><button className="portal-secondary" onClick={() => void refresh()}>Refresh</button></div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      <div className="request-inbox-tabs"><button className={tab === 'requests' ? 'active' : ''} onClick={() => setTab('requests')}>Service requests ({requests.filter((item) => !['resolved', 'cancelled'].includes(item.status)).length})</button><button className={tab === 'callbacks' ? 'active' : ''} onClick={() => setTab('callbacks')}>Callbacks ({callbacks.filter((item) => !['completed', 'cancelled'].includes(item.status)).length})</button></div>
      {loading ? <div className="portal-empty">Loading property inbox…</div> : tab === 'requests' ? (
        requests.length ? <div className="portal-request-list">{requests.map((item) => <article className="portal-request-card" key={item.id}>
          <div className="portal-request-header"><div><span className="portal-eyebrow">{item.request_number} · {item.category.replaceAll('_', ' ')}</span><h3>{item.title}</h3></div><span className={`portal-status status-${item.status}`}>{item.status.replaceAll('_', ' ')}</span></div>
          <p>{item.description}</p><div className="portal-request-meta"><span>Guest: {item.user_name || 'Guest account'}</span><span>Room: {item.room_number || 'Not provided'}</span><span>Priority: {item.priority}</span><span>{new Date(item.created_at).toLocaleString()}</span><span>Assigned: {item.assigned_staff_name || 'Unassigned'}</span></div>
          {item.attachment_name && <button className="portal-link" onClick={() => void download(item.id, item.attachment_name!)}>Download {item.attachment_name}</button>}
          {!['resolved', 'cancelled'].includes(item.status) && <div className="staff-request-controls">
            <label>Assign to<select value={item.assigned_staff_id || ''} onChange={(event) => void updateRequest(item.id, item.status, event.target.value ? Number(event.target.value) : null)}>
              <option value="">Unassigned</option>{staff.map((person) => <option value={person.id} key={person.id}>{person.full_name} · {person.role.replaceAll('_', ' ')}</option>)}
            </select></label>
            <label>Update status<select value={item.status} onChange={(event) => void updateRequest(item.id, event.target.value)}>{['submitted', 'acknowledged', 'in_progress', 'waiting_for_guest', 'resolved', 'cancelled'].map((status) => <option value={status} key={status}>{status.replaceAll('_', ' ')}</option>)}</select></label>
          </div>}
        </article>)}</div> : <div className="portal-empty">No guest requests for this property.</div>
      ) : callbacks.length ? <div className="portal-request-list">{callbacks.map((item) => <article className="portal-request-card" key={item.id}>
        <div className="portal-request-header"><div><span className="portal-eyebrow">CALLBACK #{item.id}</span><h3>{item.user_name || 'Guest callback request'}</h3></div><span className={`portal-status status-${item.status}`}>{item.status}</span></div>
        <p>{item.reason}</p><div className="portal-request-meta"><span>Phone: {item.phone_number}</span><span>Preferred time: {item.preferred_time}</span><span>{new Date(item.created_at).toLocaleString()}</span></div>
        {!['completed', 'cancelled'].includes(item.status) && <div className="staff-request-controls"><label>Update callback<select value={item.status} onChange={(event) => void updateCallback(item.id, event.target.value)}>{['pending', 'acknowledged', 'completed', 'cancelled'].map((status) => <option value={status} key={status}>{status}</option>)}</select></label></div>}
      </article>)}</div> : <div className="portal-empty">No callback requests for this property.</div>}
    </section>
  );
}
