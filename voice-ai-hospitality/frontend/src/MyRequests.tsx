import { useState } from 'react';
import { getFile } from './api';
import { errorMessage, ServiceRequest } from './portalTypes';

const titleCase = (value: string) => value.replaceAll('_', ' ');

export default function MyRequests({
  requests,
  loading,
  onCancel,
}: {
  requests: ServiceRequest[];
  loading: boolean;
  onCancel: (id: number) => Promise<void>;
}) {
  const [error, setError] = useState('');

  async function download(request: ServiceRequest) {
    try {
      const blob = await getFile(`/api/customer/requests/${request.id}/attachment`);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = request.attachment_name || 'request-attachment';
      link.click();
      URL.revokeObjectURL(url);
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <section className="portal-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">YOUR STAY</span><h2>My requests</h2></div></div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      {loading ? <div className="portal-empty">Loading your requests…</div> : requests.length ? <div className="portal-request-list">
        {requests.map((request) => <article className="portal-request-card" key={request.id}>
          <div className="portal-request-header"><div><span className="portal-eyebrow">{request.request_number}</span><h3>{request.title}</h3></div><span className={`portal-status status-${request.status}`}>{titleCase(request.status)}</span></div>
          <p>{request.description}</p>
          <div className="portal-request-meta"><span>{titleCase(request.category)}</span><span>{new Date(request.created_at).toLocaleString()}</span><span>Priority: {request.priority}</span></div>
          <div className="portal-request-meta"><span>Room: {request.room_number || 'Not specified'}</span><span>Assigned: {request.assigned_staff_name || 'Awaiting assignment'}</span></div>
          {request.resolved_at && <p className="portal-muted">Resolved {new Date(request.resolved_at).toLocaleString()}</p>}
          {request.attachment_name && <button className="portal-link" onClick={() => void download(request)}>Download {request.attachment_name}</button>}
          {request.history.length > 0 && <details className="portal-history"><summary>Request history</summary>{request.history.map((event, index) => <div key={`${event.created_at}-${index}`}><b>{titleCase(event.new_status)}</b><span>{new Date(event.created_at).toLocaleString()}</span>{event.notes && <p>{event.notes}</p>}</div>)}</details>}
          {['submitted', 'acknowledged'].includes(request.status) && <button className="portal-secondary" onClick={() => void onCancel(request.id)}>Cancel request</button>}
        </article>)}
      </div> : <div className="portal-empty">You have not submitted any service requests.</div>}
    </section>
  );
}
