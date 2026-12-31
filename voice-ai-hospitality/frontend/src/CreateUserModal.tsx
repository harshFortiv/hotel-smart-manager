import { FormEvent, useState } from 'react';

export type UserRole = 'admin' | 'staff' | 'guest';
export type ManagedUser = {
  id: number;
  full_name: string;
  email: string | null;
  phone: string | null;
  username: string;
  role: UserRole;
  hotel_id: number | null;
  is_active: boolean;
  can_review_documents: boolean;
  created_at: string;
};
type UserPayload = {
  full_name: string;
  email: string;
  phone: string;
  role: UserRole;
  is_active: boolean;
  can_review_documents: boolean;
  password?: string;
};

export default function CreateUserModal({
  current,
  onClose,
  onSave,
}: {
  current: ManagedUser | null;
  onClose: () => void;
  onSave: (payload: UserPayload) => Promise<void>;
}) {
  const [fullName, setFullName] = useState(current?.full_name || '');
  const [email, setEmail] = useState(current?.email || '');
  const [phone, setPhone] = useState(current?.phone || '');
  const [role, setRole] = useState<UserRole>(current?.role || 'guest');
  const [active, setActive] = useState(current?.is_active ?? true);
  const [canReviewDocuments, setCanReviewDocuments] = useState(current?.can_review_documents ?? false);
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
        is_active: active,
        can_review_documents: role === 'staff' && canReviewDocuments,
        ...(password ? { password } : {}),
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the user.');
    } finally {
      setBusy(false);
    }
  }

  const roles: [UserRole, string][] = [['admin', 'Admin'], ['staff', 'Staff'], ['guest', 'Guest']];

  return (
    <div className="portal-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="portal-modal" role="dialog" aria-modal="true" aria-labelledby="user-modal-title">
        <div className="portal-section-heading"><div><span className="portal-eyebrow">USER MANAGEMENT</span><h2 id="user-modal-title">{current ? 'Edit user' : 'Create user'}</h2></div><button className="portal-close" onClick={onClose} aria-label="Close">×</button></div>
        {error && <div className="portal-error" role="alert">{error}</div>}
        <form className="portal-form-grid" onSubmit={submit}>
          <label>Full name<input autoFocus value={fullName} onChange={(event) => setFullName(event.target.value)} minLength={1} maxLength={180} required/></label>
          <label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} maxLength={180} required/></label>
          <label>Phone number<input type="tel" autoComplete="tel" value={phone} onChange={(event) => setPhone(event.target.value)} minLength={5} maxLength={40} required/></label>
          <label>Role<select value={role} onChange={(event) => {
            const nextRole = event.target.value;
            if (nextRole === 'admin' || nextRole === 'staff' || nextRole === 'guest') {
              setRole(nextRole);
              if (nextRole !== 'staff') setCanReviewDocuments(false);
            }
          }}>{roles.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
          <label className="user-active-toggle"><input type="checkbox" checked={active} onChange={(event) => setActive(event.target.checked)}/> Account active</label>
          {role === 'staff' && <label className="user-active-toggle"><input type="checkbox" checked={canReviewDocuments} onChange={(event) => setCanReviewDocuments(event.target.checked)}/> Can review documents</label>}
          <label>{current ? 'New password (optional)' : 'Password'}<input type="password" autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={password ? 12 : undefined} required={!current}/></label>
          <label>{current ? 'Confirm new password' : 'Confirm password'}<input type="password" autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} required={!current || Boolean(password)}/></label>
          <p className="portal-wide portal-muted">Passwords must be at least 12 characters. Only Admins can assign account roles.</p>
          <div className="portal-form-actions"><button type="button" className="portal-secondary" onClick={onClose}>Cancel</button><button className="portal-primary" disabled={busy}>{busy ? 'Saving…' : current ? 'Save changes' : 'Create user'}</button></div>
        </form>
      </section>
    </div>
  );
}
