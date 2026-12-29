import { FormEvent, useState } from 'react';

export type ManagedUser = {
  id: number;
  full_name: string;
  email: string | null;
  phone: string | null;
  username: string;
  role: string;
  hotel_id: number | null;
  is_active: boolean;
  created_at: string;
};
export type HotelOption = { id: number; name: string };
type UserPayload = {
  full_name: string;
  email: string;
  phone: string;
  role: string;
  hotel_id: number;
  is_active: boolean;
  password?: string;
};

export default function CreateUserModal({
  current,
  hotels,
  initialHotelId,
  actorRole,
  onClose,
  onSave,
}: {
  current: ManagedUser | null;
  hotels: HotelOption[];
  initialHotelId: number | null;
  actorRole: string;
  onClose: () => void;
  onSave: (payload: UserPayload) => Promise<void>;
}) {
  const [fullName, setFullName] = useState(current?.full_name || '');
  const [email, setEmail] = useState(current?.email || '');
  const [phone, setPhone] = useState(current?.phone || '');
  const [role, setRole] = useState(current?.role || 'guest');
  const [hotelId, setHotelId] = useState(String(current?.hotel_id || initialHotelId || hotels[0]?.id || ''));
  const [active, setActive] = useState(current?.is_active ?? true);
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError('');
    if ((!current || password) && password !== confirmPassword) {
      setError('Password and confirmation do not match.');
      return;
    }
    if ((!current || password) && password.length < 12) {
      setError('Password must contain at least 12 characters.');
      return;
    }
    setBusy(true);
    try {
      await onSave({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        phone: phone.trim(),
        role,
        hotel_id: Number(hotelId),
        is_active: active,
        ...(password ? { password } : {}),
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the user.');
    } finally {
      setBusy(false);
    }
  }

  const roles = actorRole === 'super_admin'
    ? [['hotel_admin', 'Hotel Admin'], ['receptionist', 'Staff / Receptionist'], ['document_reviewer', 'Document Reviewer'], ['guest', 'Regular User / Guest']]
    : [['receptionist', 'Staff / Receptionist'], ['document_reviewer', 'Document Reviewer'], ['guest', 'Regular User / Guest']];

  return (
    <div className="portal-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="portal-modal" role="dialog" aria-modal="true" aria-labelledby="user-modal-title">
        <div className="portal-section-heading"><div><span className="portal-eyebrow">USER MANAGEMENT</span><h2 id="user-modal-title">{current ? 'Edit user' : 'Create user'}</h2></div><button className="portal-close" onClick={onClose} aria-label="Close">×</button></div>
        {error && <div className="portal-error" role="alert">{error}</div>}
        <form className="portal-form-grid" onSubmit={submit}>
          <label>Full name<input autoFocus value={fullName} onChange={(event) => setFullName(event.target.value)} minLength={1} maxLength={180} required/></label>
          <label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} maxLength={180} required/></label>
          <label>Phone number<input type="tel" autoComplete="tel" value={phone} onChange={(event) => setPhone(event.target.value)} minLength={5} maxLength={40} required/></label>
          <label>Role<select value={role} onChange={(event) => setRole(event.target.value)}>{roles.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
          <label>Assigned property<select value={hotelId} onChange={(event) => setHotelId(event.target.value)} disabled={actorRole === 'hotel_admin'} required>
            <option value="" disabled>Select a property</option>{hotels.map((hotel) => <option value={hotel.id} key={hotel.id}>{hotel.name}</option>)}
          </select></label>
          <label className="user-active-toggle"><input type="checkbox" checked={active} onChange={(event) => setActive(event.target.checked)}/> Account active</label>
          <label>{current ? 'New password (optional)' : 'Password'}<input type="password" autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={password ? 12 : undefined} required={!current}/></label>
          <label>{current ? 'Confirm new password' : 'Confirm password'}<input type="password" autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} required={!current || Boolean(password)}/></label>
          <p className="portal-wide portal-muted">Passwords must be at least 12 characters. Administrative roles cannot be assigned to yourself from this form.</p>
          <div className="portal-form-actions"><button type="button" className="portal-secondary" onClick={onClose}>Cancel</button><button className="portal-primary" disabled={busy || !hotelId}>{busy ? 'Saving…' : current ? 'Save changes' : 'Create user'}</button></div>
        </form>
      </section>
    </div>
  );
}
