import { useCallback, useEffect, useState } from 'react';
import {
  Building2, ClipboardList, FileText, Headphones, LogOut, PhoneCall, PlusCircle, RefreshCw,
  UserRound, Utensils,
} from 'lucide-react';
import { get, patch, postNoBody, setToken } from './api';
import CallbackRequest from './CallbackRequest';
import CreateRequest from './CreateRequest';
import GuestDocuments from './GuestDocuments';
import MyCalls from './MyCalls';
import MyRequests from './MyRequests';
import PropertyDetails from './PropertyDetails';
import VoiceAssistant from './VoiceAssistant';
import { errorMessage, PortalUser, Property, ServiceRequest, CallRecord } from './portalTypes';

type Tab = 'Home' | 'Property' | 'Create Request' | 'My Requests' | 'Talk to AI' | 'Request Callback' | 'My Calls' | 'My Documents' | 'My Profile';
type RequestList = { items: ServiceRequest[] };
type CallList = { items: CallRecord[] };

export default function CustomerHome({ user: initialUser, onLogout }: { user: PortalUser; onLogout: () => void }) {
  const [user, setUser] = useState(initialUser);
  const [property, setProperty] = useState<Property | null>(null);
  const [requests, setRequests] = useState<ServiceRequest[]>([]);
  const [calls, setCalls] = useState<CallRecord[]>([]);
  const [tab, setTab] = useState<Tab>('Home');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [profileName, setProfileName] = useState(initialUser.full_name);
  const [profilePhone, setProfilePhone] = useState(initialUser.phone || '');
  const [profileNotice, setProfileNotice] = useState('');

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [propertyData, requestData, callData] = await Promise.all([
        get<Property>('/api/customer/property'),
        get<RequestList>('/api/customer/requests'),
        get<CallList>('/api/customer/calls'),
      ]);
      setProperty(propertyData);
      setRequests(requestData.items);
      setCalls(callData.items);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  function logout() {
    setToken(null);
    onLogout();
  }

  async function cancelRequest(id: number) {
    if (!window.confirm('Cancel this service request?')) return;
    try {
      await postNoBody(`/api/customer/requests/${id}/cancel`);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function saveProfile(event: React.FormEvent) {
    event.preventDefault();
    setError('');
    setProfileNotice('');
    try {
      const updated = await patch<{ id: number; full_name: string; email: string | null; phone: string | null }>(
        '/api/customer/profile',
        { full_name: profileName.trim(), phone: profilePhone.trim() },
      );
      setUser({ ...user, full_name: updated.full_name, phone: updated.phone });
      setProfileName(updated.full_name);
      setProfilePhone(updated.phone || '');
      setProfileNotice('Your profile has been updated.');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  const navigation: Array<[Tab, typeof Building2]> = [
    ['Home', Building2], ['Property', Building2], ['Create Request', PlusCircle],
    ['My Requests', ClipboardList], ['Talk to AI', Headphones], ['Request Callback', PhoneCall],
    ['My Calls', PhoneCall], ['My Documents', FileText], ['My Profile', UserRound],
  ];

  return (
    <div className="customer-shell">
      <header className="customer-topbar">
        <div className="customer-brand"><span className="customer-brand-icon"><Building2 size={18}/></span><b>StayVoice</b></div>
        <nav aria-label="Customer navigation">
          {navigation.map(([name, Icon]) => <button key={name} className={tab === name ? 'selected' : ''} onClick={() => setTab(name)}><Icon size={16}/>{name}</button>)}
        </nav>
        <div className="customer-account"><span>{user.full_name}</span><button className="portal-secondary" onClick={logout}><LogOut size={15}/> Sign out</button></div>
      </header>

      <main className="customer-main">
        <div className="portal-page-heading">
          <div><span className="portal-eyebrow">{property?.name || 'GUEST PORTAL'}</span><h1>{tab === 'Home' ? `Welcome, ${user.full_name}` : tab}</h1></div>
          <button className="portal-secondary" onClick={() => void refresh()} title="Refresh portal data"><RefreshCw size={15}/> Refresh</button>
        </div>
        {error && <div className="portal-error" role="alert">{error}</div>}
        {loading && !property ? <div className="portal-panel portal-empty">Loading property information…</div> : !property ? (
          <div className="portal-panel portal-empty">Your account is not assigned to a property. Please contact the hotel administrator.</div>
        ) : (
          <>
            {tab === 'Home' && <div className="portal-home-grid">
              <section className="customer-welcome">
                {property.image_url && <img src={property.image_url} alt={`${property.name} property`}/>}
                <div className="customer-welcome-copy"><span className="portal-eyebrow">YOUR STAY</span><h2>{property.name}</h2>
                  <p>{property.location || property.address || 'Property location is not listed.'}</p>
                  {property.description && <p>{property.description}</p>}
                  <button className="customer-welcome-button" onClick={() => setTab('Property')}>Explore property</button>
                </div>
              </section>
              <section className="portal-panel quick-actions"><div className="portal-section-heading"><div><span className="portal-eyebrow">HOW CAN WE HELP?</span><h2>Quick actions</h2></div></div>
                <div className="quick-action-grid">
                  <QuickAction icon={PlusCircle} title="Create service request" onClick={() => setTab('Create Request')}/>
                  <QuickAction icon={Headphones} title="Talk to AI receptionist" onClick={() => setTab('Talk to AI')}/>
                  <QuickAction icon={PhoneCall} title="Request a callback" onClick={() => setTab('Request Callback')}/>
                  <QuickAction icon={ClipboardList} title="View my requests" onClick={() => setTab('My Requests')}/>
                  <QuickAction icon={PhoneCall} title="View my calls" onClick={() => setTab('My Calls')}/>
                  <QuickAction icon={Building2} title="Property information" onClick={() => setTab('Property')}/>
                </div>
              </section>
              <section className="portal-panel"><div className="portal-section-heading"><div><span className="portal-eyebrow">PROPERTY SERVICES</span><h2>Available services</h2></div><Utensils size={21}/></div>
                {property.services.length ? <div className="portal-tags">{property.services.map((service) => <span key={service}>{service}</span>)}</div> : <p className="portal-muted">Property services have not been listed yet.</p>}
              </section>
              <section className="portal-panel"><div className="portal-section-heading"><div><span className="portal-eyebrow">REQUESTS</span><h2>Recent requests</h2></div><button className="portal-link" onClick={() => setTab('My Requests')}>View all</button></div>
                {requests.slice(0, 3).map((request) => <div className="portal-compact-row" key={request.id}><div><b>{request.title}</b><small>{request.request_number} · {new Date(request.created_at).toLocaleDateString()}</small></div><span className={`portal-status status-${request.status}`}>{request.status.replaceAll('_', ' ')}</span></div>)}
                {!requests.length && <div className="portal-empty">No service requests yet.</div>}
              </section>
              <section className="portal-panel"><div className="portal-section-heading"><div><span className="portal-eyebrow">CONVERSATIONS</span><h2>Recent calls</h2></div><button className="portal-link" onClick={() => setTab('My Calls')}>View all</button></div>
                {calls.slice(0, 3).map((call) => <div className="portal-compact-row" key={call.id}><div><b>Call #{call.id} · {call.intent.replaceAll('_', ' ')}</b><small>{new Date(call.created_at).toLocaleString()}</small></div><span className="portal-muted">{call.handled_by}</span></div>)}
                {!calls.length && <div className="portal-empty">No call history is associated with your account yet.</div>}
              </section>
            </div>}
            {tab === 'Property' && <PropertyDetails property={property}/>}
            {tab === 'Create Request' && <CreateRequest onCreated={async () => { await refresh(); setTab('My Requests'); }}/>}
            {tab === 'My Requests' && <MyRequests requests={requests} loading={loading} onCancel={cancelRequest}/>}
            {tab === 'Talk to AI' && <VoiceAssistant/>}
            {tab === 'Request Callback' && <CallbackRequest userName={user.full_name} phone={user.phone}/>}
            {tab === 'My Calls' && <MyCalls calls={calls} loading={loading}/>}
            {tab === 'My Documents' && <GuestDocuments user={user}/>}
            {tab === 'My Profile' && <section className="portal-panel customer-profile">
              <div className="portal-section-heading"><div><span className="portal-eyebrow">ACCOUNT</span><h2>My profile</h2></div></div>
              {profileNotice && <div className="portal-success" role="status">{profileNotice}</div>}
              <form className="portal-form-grid" onSubmit={saveProfile}>
                <label>Full name<input value={profileName} onChange={(event) => setProfileName(event.target.value)} maxLength={180} required/></label>
                <label>Email address<input value={user.email || ''} readOnly/></label>
                <label>Phone number<input value={profilePhone} onChange={(event) => setProfilePhone(event.target.value)} minLength={5} maxLength={40}/></label>
                <div className="portal-form-actions"><button className="portal-primary">Save profile</button></div>
              </form>
            </section>}
          </>
        )}
      </main>
    </div>
  );
}

function QuickAction({ icon: Icon, title, onClick }: { icon: typeof Building2; title: string; onClick: () => void }) {
  return <button className="quick-action" onClick={onClick}><span><Icon size={19}/></span><b>{title}</b></button>;
}
