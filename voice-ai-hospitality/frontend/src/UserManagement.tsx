import { useCallback, useEffect, useState } from 'react';
import { Activity, Pencil, Plus, Search, Trash2, UserRoundCheck } from 'lucide-react';
import { get, patch, post, remove } from './api';
import CreateUserModal, { HotelOption, ManagedUser } from './CreateUserModal';
import { errorMessage } from './portalTypes';

type UserList = { items: ManagedUser[] };
type ActivityItem = { action: string; details: string | null; created_at: string; actor_id: number | null };
type Props = { actorRole: string; currentUserId: number; hotelId: number | null; hotelName: string | null };

export default function UserManagement({ actorRole, currentUserId, hotelId, hotelName }: Props) {
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [hotels, setHotels] = useState<HotelOption[]>([]);
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('');
  const [modalUser, setModalUser] = useState<ManagedUser | null | undefined>(undefined);
  const [activityUser, setActivityUser] = useState<ManagedUser | null>(null);
  const [activity, setActivity] = useState<ActivityItem[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set('search', search.trim());
      if (roleFilter) params.set('role', roleFilter);
      if (activeFilter) params.set('active', activeFilter);
      const query = params.toString();
      const result = await get<UserList>(`/api/users${query ? `?${query}` : ''}`);
      setUsers(result.items);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  }, [search, roleFilter, activeFilter, hotelId]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (actorRole !== 'super_admin') return;
    get<HotelOption[]>('/api/hotels').then(setHotels).catch((reason: unknown) => setError(errorMessage(reason)));
  }, [actorRole]);

  async function saveUser(payload: Record<string, unknown>) {
    if (modalUser) await patch(`/api/users/${modalUser.id}`, payload);
    else await post('/api/users', payload);
    setModalUser(undefined);
    await refresh();
  }

  async function toggleActive(user: ManagedUser) {
    setError('');
    try {
      await patch(`/api/users/${user.id}`, { is_active: !user.is_active });
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function archiveUser(user: ManagedUser) {
    if (!window.confirm(`Archive ${user.full_name}'s account? Their history is retained.`)) return;
    setError('');
    try {
      await remove(`/api/users/${user.id}`);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function showActivity(user: ManagedUser) {
    setError('');
    try {
      setActivity(await get<ActivityItem[]>(`/api/users/${user.id}/activity`));
      setActivityUser(user);
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  const propertyOptions = actorRole === 'super_admin'
    ? hotels
    : hotelId && hotelName ? [{ id: hotelId, name: hotelName }] : [];

  return (
    <section className="portal-panel user-management-panel">
      <div className="portal-section-heading"><div><span className="portal-eyebrow">ACCESS CONTROL</span><h2>User management</h2><p className="portal-muted">Create, update, and archive property accounts.</p></div>
        <button className="portal-primary" onClick={() => setModalUser(null)}><Plus size={16}/> Create user</button>
      </div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      <div className="user-filters">
        <label className="user-search"><Search size={16}/><input aria-label="Search users" placeholder="Search name, email, or phone" value={search} onChange={(event) => setSearch(event.target.value)}/></label>
        <select aria-label="Filter by role" value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)}><option value="">All roles</option><option value="hotel_admin">Hotel Admin</option><option value="receptionist">Staff / Receptionist</option><option value="document_reviewer">Document Reviewer</option><option value="guest">Regular User / Guest</option></select>
        <select aria-label="Filter by status" value={activeFilter} onChange={(event) => setActiveFilter(event.target.value)}><option value="">All statuses</option><option value="true">Active</option><option value="false">Inactive</option></select>
      </div>
      {loading ? <div className="portal-empty">Loading users…</div> : users.length ? <div className="table-wrap"><table><thead><tr><th>USER</th><th>EMAIL / PHONE</th><th>ROLE</th><th>PROPERTY</th><th>STATUS</th><th>CREATED</th><th>ACTIONS</th></tr></thead>
        <tbody>{users.map((user) => <tr key={user.id}><td><b>{user.full_name}</b><small className="user-subline">#{user.id}</small></td>
          <td>{user.email || '—'}<small className="user-subline">{user.phone || '—'}</small></td>
          <td>{user.role.replaceAll('_', ' ')}</td><td>{propertyOptions.find((item) => item.id === user.hotel_id)?.name || (user.hotel_id ? `Property #${user.hotel_id}` : '—')}</td>
          <td><span className={`portal-status ${user.is_active ? 'status-resolved' : 'status-cancelled'}`}>{user.is_active ? 'Active' : 'Inactive'}</span></td>
          <td>{new Date(user.created_at).toLocaleDateString()}</td><td><div className="user-row-actions">
            <button title="View user activity" onClick={() => void showActivity(user)}><Activity size={15}/></button>
            <button title="Edit user" onClick={() => setModalUser(user)}><Pencil size={15}/></button>
            {user.id !== currentUserId && <button title={user.is_active ? 'Deactivate user' : 'Activate user'} onClick={() => void toggleActive(user)}><UserRoundCheck size={15}/></button>}
            {user.id !== currentUserId && <button title="Archive user" onClick={() => void archiveUser(user)}><Trash2 size={15}/></button>}
          </div></td></tr>)}</tbody></table></div> : <div className="portal-empty">No users match these filters. Create a user to get started.</div>}

      {modalUser !== undefined && <CreateUserModal current={modalUser} hotels={propertyOptions} initialHotelId={hotelId} actorRole={actorRole} onClose={() => setModalUser(undefined)} onSave={saveUser}/>}
      {activityUser && <div className="portal-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setActivityUser(null); }}>
        <section className="portal-modal" role="dialog" aria-modal="true" aria-labelledby="activity-title">
          <div className="portal-section-heading"><div><span className="portal-eyebrow">AUDIT TRAIL</span><h2 id="activity-title">{activityUser.full_name}</h2></div><button className="portal-close" onClick={() => setActivityUser(null)} aria-label="Close">×</button></div>
          {activity.length ? activity.map((item, index) => <div className="portal-activity-row" key={`${item.created_at}-${index}`}><b>{item.action.replaceAll('_', ' ')}</b><span>{new Date(item.created_at).toLocaleString()}</span><p>{item.details || 'Account activity'}</p></div>) : <div className="portal-empty">No account activity recorded.</div>}
        </section>
      </div>}
    </section>
  );
}
