import { useEffect, useState } from 'react';
import { get } from './api';
import { errorMessage } from './portalTypes';

type Summary = {
  properties: number;
  active_users: number;
  guests: number;
  reservations: number;
  calls: number;
  open_service_requests: number;
  properties_breakdown: Array<{ id: number; name: string; guests: number; reservations: number; calls: number; open_requests: number }>;
};

export default function SystemAnalytics() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    get<Summary>('/api/admin/system-summary').then(setSummary).catch((reason: unknown) => setError(errorMessage(reason)));
  }, []);

  if (error) return <div className="portal-error" role="alert">{error}</div>;
  if (!summary) return <div className="portal-panel portal-empty">Loading system analytics…</div>;
  const metrics: Array<[string, number]> = [
    ['Properties', summary.properties], ['Active users', summary.active_users],
    ['Guests', summary.guests], ['Reservations', summary.reservations],
    ['Calls', summary.calls], ['Open service requests', summary.open_service_requests],
  ];
  return <section className="portal-panel system-analytics">
    <div className="portal-section-heading"><div><span className="portal-eyebrow">ALL PROPERTIES</span><h2>System analytics</h2><p className="portal-muted">Live totals from the platform database.</p></div></div>
    <div className="system-metrics">{metrics.map(([label, value]) => <div className="system-metric" key={label}><small>{label}</small><b>{value.toLocaleString()}</b></div>)}</div>
    <div className="table-wrap"><table><thead><tr><th>PROPERTY</th><th>GUESTS</th><th>RESERVATIONS</th><th>CALLS</th><th>OPEN REQUESTS</th></tr></thead>
      <tbody>{summary.properties_breakdown.map((property) => <tr key={property.id}><td>{property.name}</td><td>{property.guests}</td><td>{property.reservations}</td><td>{property.calls}</td><td>{property.open_requests}</td></tr>)}</tbody>
    </table>{!summary.properties_breakdown.length && <div className="portal-empty">No properties have been created.</div>}</div>
  </section>;
}
