import { FormEvent, useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle, Bot, Building2, CalendarDays, CheckCircle2, ClipboardList,
  Headphones, LayoutDashboard, PhoneCall, RefreshCw, Send, Users, UserCog,
} from 'lucide-react';
import { get, loginToken, patch, post, setHotelId, setToken } from './api';
import GuestDocuments from './GuestDocuments';
import CustomerHome from './CustomerHome';
import UserManagement from './UserManagement';
import ServiceRequests from './ServiceRequests';
import PropertyDetails from './PropertyDetails';
import SystemAnalytics from './SystemAnalytics';
import { PortalUser, Property } from './portalTypes';

type Summary = { calls_today: number; reservations: number; guests: number; open_escalations: number; open_service_requests: number; open_callback_requests: number };
type Reservation = {
  id: number; reference: string; guest: string; room: string; room_type: string;
  check_in: string; check_out: string; status: string; total_amount: number;
};
type Escalation = {
  id: number; reason: string; guest_name: string | null; phone: string | null;
  priority: string; status: string; notes: string | null; created_at: string;
};
type Call = {
  id: number; phone: string | null; language: string; intent: string;
  status: string; summary: string | null; created_at: string;
};
type User = PortalUser;
type Hotel = { id: number; name: string };
type RegistrationResult = { id: number; full_name: string; email: string };
type Tab = 'Overview' | 'Reservations' | 'Calls' | 'Escalations' | 'Guest Documents' | 'AI Playground' | 'Service Requests' | 'User Management' | 'Property Profile' | 'System Analytics';

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [hotel, setHotel] = useState<Hotel | null>(null);
  const [hotelProfile, setHotelProfile] = useState<Property | null>(null);
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [loginError, setLoginError] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [registrationOpen, setRegistrationOpen] = useState(false);
  const [registrationName, setRegistrationName] = useState('');
  const [registrationEmail, setRegistrationEmail] = useState('');
  const [registrationPhone, setRegistrationPhone] = useState('');
  const [registrationPassword, setRegistrationPassword] = useState('');
  const [registrationConfirmation, setRegistrationConfirmation] = useState('');
  const [registrationHotelId, setRegistrationHotelId] = useState('');
  const [registrationHotels, setRegistrationHotels] = useState<Hotel[]>([]);
  const [registrationLoading, setRegistrationLoading] = useState(false);
  const [registrationBusy, setRegistrationBusy] = useState(false);
  const [registrationError, setRegistrationError] = useState('');
  const [registrationSuccess, setRegistrationSuccess] = useState('');
  const [hotelName, setHotelName] = useState('');
  const [hotelTimezone, setHotelTimezone] = useState('');
  const [tab, setTab] = useState<Tab>('Overview');
  const [summary, setSummary] = useState<Summary>();
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [escalations, setEscalations] = useState<Escalation[]>([]);
  const [calls, setCalls] = useState<Call[]>([]);
  const [message, setMessage] = useState('');
  const [answer, setAnswer] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const loadUser = useCallback(async () => {
    const current = await get<User>('/api/auth/me');
    if (current.hotel_id !== null) {
      setHotelId(current.hotel_id);
      const currentHotel = current.role === 'guest'
        ? await get<Property>('/api/customer/property')
        : await get<Property>('/api/hotel');
      setHotel(currentHotel);
      setHotelProfile(currentHotel);
    } else {
      const availableHotels = await get<Hotel[]>('/api/hotels');
      setHotels(availableHotels);
      const selectedId = Number(sessionStorage.getItem('active_hotel_id'));
      const selected = availableHotels.find((item) => item.id === selectedId) || availableHotels[0];
      if (selected) {
        setHotelId(selected.id);
        setHotel(selected);
        const profile = await get<Property>('/api/hotel');
        setHotelProfile(profile);
        sessionStorage.setItem('active_hotel_id', String(selected.id));
      } else {
        setHotel(null);
        setHotelProfile(null);
      }
    }

    setUser(current);
  }, []);

  const refresh = useCallback(async () => {
    if (!user || !hotel || user.role === 'guest') return;
    setLoading(true);
    try {
      const [dashboard, bookingRows, escalationRows, callRows] = await Promise.all([
        get<Summary>('/api/dashboard/summary'),
        get<Reservation[]>('/api/reservations'),
        get<Escalation[]>('/api/escalations'),
        get<Call[]>('/api/calls'),
      ]);
      setSummary(dashboard);
      setReservations(bookingRows);
      setEscalations(escalationRows);
      setCalls(callRows);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  }, [user, hotel]);

  useEffect(() => {
    if (!localStorage.getItem('access_token')) return;
    loadUser().catch((reason: unknown) => {
      setToken(null);
      setLoginError(errorMessage(reason));
    });
  }, [loadUser]);

  useEffect(() => {
    if (!registrationOpen) return;
    let cancelled = false;
    setRegistrationLoading(true);
    setRegistrationError('');
    get<Hotel[]>('/api/auth/properties')
      .then((items) => {
        if (!cancelled) setRegistrationHotels(items);
      })
      .catch((reason: unknown) => {
        if (!cancelled) setRegistrationError(errorMessage(reason));
      })
      .finally(() => {
        if (!cancelled) setRegistrationLoading(false);
      });
    return () => { cancelled = true; };
  }, [registrationOpen]);

  useEffect(() => {
    if (!user || !hotel || user.role === 'guest') return;
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15_000);
    return () => window.clearInterval(timer);
  }, [user, hotel, refresh]);

  async function login(event: FormEvent) {
    event.preventDefault();
    setLoginError('');
    try {
      const result = await loginToken(username, password);
      setToken(result.access_token);
      setPassword('');
      await loadUser();
    } catch (reason) {
      setToken(null);
      setLoginError(errorMessage(reason));
    }
  }

  async function registerGuest(event: FormEvent) {
    event.preventDefault();
    setRegistrationError('');
    if (registrationPassword !== registrationConfirmation) {
      setRegistrationError('Password and confirmation do not match.');
      return;
    }
    if (registrationPassword.length < 12) {
      setRegistrationError('Password must contain at least 12 characters.');
      return;
    }
    setRegistrationBusy(true);
    try {
      const created = await post<RegistrationResult>('/api/auth/register', {
        full_name: registrationName.trim(),
        email: registrationEmail.trim().toLowerCase(),
        phone: registrationPhone.trim(),
        password: registrationPassword,
        hotel_id: Number(registrationHotelId),
      });
      setUsername(created.email);
      setPassword('');
      setRegistrationPassword('');
      setRegistrationConfirmation('');
      setRegistrationSuccess('Account created. Sign in with your email and password.');
      setRegistrationOpen(false);
      setLoginError('');
    } catch (reason) {
      setRegistrationError(errorMessage(reason));
    } finally {
      setRegistrationBusy(false);
    }
  }

  async function createHotel(event: FormEvent) {
    event.preventDefault();
    setError('');
    try {
      await post<Hotel>('/api/hotels', { name: hotelName.trim(), timezone: hotelTimezone.trim() });
      setHotelName('');
      setHotelTimezone('');
      await loadUser();
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function logout() {
    setToken(null);
    setHotelId(null);
    setUser(null);
    setHotel(null);
    setHotelProfile(null);
    setSummary(undefined);
    sessionStorage.removeItem('active_hotel_id');
  }

  async function sendMessage() {
    if (!message.trim()) return;
    setBusy(true);
    setAnswer('');
    setError('');
    try {
      const result = await post<{ reply: string; escalated: boolean }>('/api/chat', {
        message: message.trim(),
        session_id: crypto.randomUUID(),
        language: 'auto',
        hotel_id: hotel?.id,
      });
      setAnswer(result.reply + (result.escalated ? ' (Escalation created)' : ''));
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function resolve(id: number) {
    try {
      await patch(`/api/escalations/${id}`, { status: 'resolved' });
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function selectHotel(id: number) {
    const selected = hotels.find((item) => item.id === id);
    if (!selected) return;
    setHotelId(selected.id);
    setHotel(selected);
    try {
      setHotelProfile(await get<Property>('/api/hotel'));
    } catch (reason) {
      setError(errorMessage(reason));
    }
    sessionStorage.setItem('active_hotel_id', String(selected.id));
  }

  if (!user) {
    return (
      <div className="login-shell">
        <form className="login-card" onSubmit={registrationOpen ? registerGuest : login}>
          <div className="brand-icon"><Bot size={22}/></div>
          <h1>{registrationOpen ? 'Create your StayVoice account' : 'Sign in to StayVoice'}</h1>
          <p>{registrationOpen ? 'Create a guest account to access your selected property services.' : 'Sign in to access your property services and StayVoice account.'}</p>
          {loginError && <div className="error" role="alert">{loginError}</div>}
          {registrationSuccess && <div className="registration-success" role="status">{registrationSuccess}</div>}
          {registrationOpen ? (
            <>
              {registrationError && <div className="error" role="alert">{registrationError}</div>}
              <label>Full name<input autoComplete="name" value={registrationName} onChange={(event) => setRegistrationName(event.target.value)} maxLength={180} required/></label>
              <label>Email address<input type="email" autoComplete="email" value={registrationEmail} onChange={(event) => setRegistrationEmail(event.target.value)} maxLength={180} required/></label>
              <label>Phone number<input type="tel" autoComplete="tel" value={registrationPhone} onChange={(event) => setRegistrationPhone(event.target.value)} minLength={5} maxLength={40} required/></label>
              <label>Property<select value={registrationHotelId} onChange={(event) => setRegistrationHotelId(event.target.value)} required disabled={registrationLoading || registrationHotels.length === 0}>
                <option value="" disabled>{registrationLoading ? 'Loading properties…' : registrationHotels.length ? 'Select a property' : 'No properties available'}</option>
                {registrationHotels.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select></label>
              <label>Password<input type="password" autoComplete="new-password" value={registrationPassword} onChange={(event) => setRegistrationPassword(event.target.value)} minLength={12} maxLength={128} required/></label>
              <label>Confirm password<input type="password" autoComplete="new-password" value={registrationConfirmation} onChange={(event) => setRegistrationConfirmation(event.target.value)} minLength={12} maxLength={128} required/></label>
              <button className="primary-btn" type="submit" disabled={registrationBusy || registrationLoading || registrationHotels.length === 0}>
                {registrationBusy ? 'Creating account…' : 'Create account'}
              </button>
              <button className="login-link" type="button" onClick={() => { setRegistrationOpen(false); setRegistrationError(''); }}>Already have an account? Sign in</button>
            </>
          ) : (
            <>
              <label>Email or username<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required/></label>
              <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required/></label>
              <button className="primary-btn" type="submit">Sign in</button>
              <button className="login-link" type="button" onClick={() => { setRegistrationOpen(true); setRegistrationSuccess(''); setLoginError(''); }}>Create account</button>
            </>
          )}
        </form>
      </div>
    );
  }

  if (user.role === 'guest') {
    return <CustomerHome user={user} onLogout={logout}/>;
  }

  const nav: [Tab, typeof LayoutDashboard][] = [
    ['Overview', LayoutDashboard], ['Reservations', CalendarDays], ['Calls', PhoneCall],
    ['Escalations', AlertTriangle], ['Guest Documents', Users], ['AI Playground', Bot],
  ];
  if (['super_admin', 'hotel_admin', 'receptionist'].includes(user.role)) nav.push(['Service Requests', ClipboardList]);
  if (['super_admin', 'hotel_admin'].includes(user.role)) nav.push(['User Management', UserCog]);
  if (['super_admin', 'hotel_admin'].includes(user.role)) nav.push(['Property Profile', Building2]);
  if (user.role === 'super_admin') nav.push(['System Analytics', Building2]);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-icon"><Bot size={22}/></div><div><b>StayVoice</b><small>Hospitality AI</small></div></div>
        {user.role === 'super_admin' && hotels.length > 0 ? (
          <label className="hotel hotel-picker">HOTEL
            <select value={hotel?.id || ''} onChange={(event) => void selectHotel(Number(event.target.value))}>
              {hotels.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
            </select>
          </label>
        ) : <div className="hotel"><span className="dot"/>{hotel?.name || 'No hotel selected'}</div>}
        <div className="nav-label">WORKSPACE</div>
        {nav.map(([name, Icon]) => (
          <button key={name} className={`nav ${tab === name ? 'active' : ''}`} onClick={() => setTab(name)}>
            <Icon size={18}/>{name}
            {name === 'Escalations' && summary?.open_escalations ? <span className="count">{summary.open_escalations}</span> : null}
            {name === 'Service Requests' && summary && summary.open_service_requests + summary.open_callback_requests > 0
              ? <span className="count">{summary.open_service_requests + summary.open_callback_requests}</span> : null}
          </button>
        ))}
        <div className="sidebar-bottom">
          <div className="avatar">{user.username.slice(0, 2).toUpperCase()}</div>
          <div><b>{user.full_name || user.username}</b><small>{user.role.replaceAll('_', ' ')}</small></div>
          <button className="logout-btn" onClick={logout}>Sign out</button>
        </div>
      </aside>
      <main className="main">
        <header>
          <div><div className="eyebrow">HOTEL OPERATIONS / {tab.toUpperCase()}</div><h1>{tab}</h1></div>
          <div className="header-actions">
            <span className="live"><i/>{loading ? 'Refreshing' : error ? 'Connection error' : 'Connected'}</span>
            <button className="icon-btn" onClick={() => void refresh()} title="Refresh"><RefreshCw size={17}/></button>
          </div>
        </header>
        {error && <div className="error" role="alert">{error}</div>}
        {!hotel && user.role === 'super_admin' && <form className="panel hotel-create" onSubmit={createHotel}>
          <h3>Create a hotel</h3><p className="muted">Set up a hotel before adding its staff and guest records.</p>
          <label>Hotel name<input value={hotelName} onChange={(event) => setHotelName(event.target.value)} maxLength={180} required/></label>
          <label>Timezone<input value={hotelTimezone} onChange={(event) => setHotelTimezone(event.target.value)} maxLength={80} placeholder="e.g. Europe/London" required/></label>
          <button className="primary-btn" type="submit">Create hotel</button>
        </form>}
        {!hotel && user.role !== 'super_admin' && <div className="empty">No hotel is assigned to this account. Ask a Super Admin to assign a hotel.</div>}
        {hotel && tab === 'Overview' && <>
          <div className="welcome">
            <div><div className="eyebrow light">VOICE AI CONTROL CENTER</div><h2>Hotel operations</h2>
              <p>Monitor conversations, reservations and human handoffs for {hotel.name}.</p></div>
            <div className="welcome-icon"><Headphones size={62}/></div>
          </div>
          <div className="stats">
            {[
              [PhoneCall, 'Calls today', summary?.calls_today ?? '—'],
              [CalendarDays, 'Reservations', summary?.reservations ?? '—'],
              [Users, 'Guest profiles', summary?.guests ?? '—'],
              [AlertTriangle, 'Open escalations', summary?.open_escalations ?? '—'],
            ].map(([Icon, label, value]: any) => <div className="stat" key={label}>
              <div className="stat-top"><span>{label}</span><Icon size={18}/></div>
              <strong>{value}</strong><small>Live database totals</small>
            </div>)}
          </div>
          <div className="grid-two">
            <section className="panel"><div className="panel-head"><div><h3>Recent reservations</h3><p>Latest confirmed guest bookings</p></div>
              <button className="text-btn" onClick={() => setTab('Reservations')}>View all →</button></div>
              <ReservationTable rows={reservations.slice(0, 5)}/></section>
            <section className="panel"><div className="panel-head"><div><h3>Human attention</h3><p>Requests waiting for hotel staff</p></div>
              <button className="text-btn" onClick={() => setTab('Escalations')}>View all →</button></div>
              {escalations.filter((item) => item.status !== 'resolved').slice(0, 4).map((item) => <div className="attention" key={item.id}>
                <span className="alert-icon"><AlertTriangle size={16}/></span><div><b>{item.reason}</b><small>{item.guest_name || item.phone || 'Guest'} · {item.priority} priority</small></div>
              </div>)}
              {!escalations.filter((item) => item.status !== 'resolved').length && <div className="empty">No pending escalations.</div>}
            </section>
          </div>
        </>}
        {hotel && tab === 'Reservations' && <section className="panel">
          <div className="panel-head"><div><h3>Reservations</h3><p>Bookings created through the reservation service</p></div></div>
          <ReservationTable rows={reservations}/>
        </section>}
        {hotel && tab === 'Calls' && <section className="panel">
          <div className="panel-head"><div><h3>Call activity</h3><p>Conversation records and intent classification</p></div></div>
          <div className="table-wrap"><table><thead><tr><th>CALL ID</th><th>CALLER</th><th>LANGUAGE</th><th>INTENT</th><th>STATUS</th><th>SUMMARY</th></tr></thead>
            <tbody>{calls.map((call) => <tr key={call.id}><td>#{call.id}</td><td>{call.phone || 'Web conversation'}</td>
              <td>{call.language}</td><td>{call.intent}</td><td><span className={`pill ${call.status === 'escalated' ? 'warn' : 'good'}`}>{call.status}</span></td>
              <td>{call.summary || '—'}</td></tr>)}</tbody></table>
            {!calls.length && <div className="empty">No calls recorded.</div>}
          </div>
        </section>}
        {hotel && tab === 'Escalations' && <section className="panel">
          <div className="panel-head"><div><h3>Escalation inbox</h3><p>Human review and guest support queue</p></div></div>
          {escalations.map((item) => <div className="escalation" key={item.id}><div className="alert-icon"><AlertTriangle size={18}/></div>
            <div className="esc-content"><b>{item.reason}</b><p>{item.notes || 'No additional notes'}</p>
              <small>{item.guest_name || 'Guest'} · {item.phone || 'No phone'} · {new Date(item.created_at).toLocaleString()}</small></div>
            <span className={`pill ${item.status === 'resolved' ? 'good' : 'warn'}`}>{item.status}</span>
            {item.status !== 'resolved' && <button className="resolve" onClick={() => void resolve(item.id)}><CheckCircle2 size={15}/> Resolve</button>}
          </div>)}
          {!escalations.length && <div className="empty">No escalations have been created.</div>}
        </section>}
        {hotel && tab === 'Guest Documents' && <GuestDocuments user={user}/>}
        {hotel && tab === 'Service Requests' && <ServiceRequests hotelId={hotel.id}/>}
        {hotel && tab === 'User Management' && <UserManagement actorRole={user.role} currentUserId={user.id} hotelId={hotel.id} hotelName={hotel.name}/>}
        {hotel && tab === 'Property Profile' && hotelProfile && <PropertyDetails
          property={hotelProfile}
          canEdit={user.role === 'super_admin' || user.role === 'hotel_admin'}
          onUpdated={(updated) => { setHotelProfile(updated); setHotel({ id: updated.id, name: updated.name }); }}
        />}
        {tab === 'System Analytics' && user.role === 'super_admin' && <SystemAnalytics/>}
        {hotel && tab === 'AI Playground' && <div className="playground">
          <section className="panel"><div className="panel-head"><div><h3><Bot size={18}/> Test the hotel receptionist</h3>
            <p>Submit a message to the configured LLM-backed conversation service.</p></div></div>
            {answer && <div className="chat-bubble ai response">{answer}</div>}
            <div className="composer"><input value={message} onChange={(event) => setMessage(event.target.value)}
              onKeyDown={(event) => { if (event.key === 'Enter') void sendMessage(); }}
              placeholder="Ask a question..." aria-label="Message"/>
              <button onClick={() => void sendMessage()} disabled={busy || !message.trim()}><Send size={16}/>{busy ? 'Sending' : 'Send'}</button>
            </div><p className="hint">If provider credentials are missing, the API returns a configuration error; no simulated answer is used.</p>
          </section>
          <section className="panel"><h3>Voice configuration</h3><p className="muted">Set credentials in backend environment configuration.</p>
            <div className="config-row"><span>Speech recognition</span><b>Fish Audio ASR</b></div>
            <div className="config-row"><span>Speech synthesis</span><b>Fish Audio TTS</b></div>
            <div className="config-row"><span>Language mode</span><b>Multilingual</b></div>
            <div className="config-row"><span>Credentials</span><b>Server-side only</b></div>
          </section>
        </div>}
      </main>
    </div>
  );
}

function errorMessage(reason: unknown) {
  return reason instanceof Error ? reason.message : 'The request failed.';
}

function ReservationTable({ rows }: { rows: Reservation[] }) {
  return <div className="table-wrap"><table><thead><tr><th>REFERENCE</th><th>GUEST</th><th>ROOM</th><th>DATES</th><th>AMOUNT</th><th>STATUS</th></tr></thead>
    <tbody>{rows.map((row) => <tr key={row.id}><td className="ref">{row.reference}</td><td>{row.guest}</td>
      <td>{row.room} · {row.room_type}</td><td>{row.check_in} → {row.check_out}</td>
      <td>₹{row.total_amount.toLocaleString('en-IN')}</td><td><span className="pill good">{row.status}</span></td></tr>)}</tbody></table>
    {!rows.length && <div className="empty">No reservations found for this hotel.</div>}
  </div>;
}
