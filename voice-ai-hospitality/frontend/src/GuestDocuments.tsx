import { ChangeEvent, DragEvent, useEffect, useState } from 'react';
import { Check, Download, Eye, FileText, Trash2, UploadCloud, X } from 'lucide-react';
import { get, getFile, patch, remove, upload } from './api';

type Guest = { id: number; name: string; phone: string; };
type Document = {
  id: number;
  guest_id: number;
  document_type: string;
  original_filename: string;
  mime_type: string;
  file_size: number;
  expiry_date: string | null;
  verification_status: 'pending' | 'verified' | 'rejected';
  verification_notes: string | null;
  uploaded_at: string;
  assigned_reviewer_id: number | null;
  verification_history: {
    previous_status: string; new_status: string; notes: string | null; created_at: string;
  }[];
  assignment_history: {
    previous_reviewer_id: number | null;
    new_reviewer_id: number | null;
    assigned_by: number;
    created_at: string;
  }[];
};
type User = { id: number; role: string; can_review_documents?: boolean; };
type Reviewer = { id: number; full_name: string; can_review_documents: boolean; };
const types = [
  ['aadhaar_card', 'Aadhaar Card'], ['passport', 'Passport'],
  ['driving_licence', 'Driving Licence'], ['pan_card', 'PAN Card'],
  ['visa', 'Visa'], ['booking_confirmation', 'Booking Confirmation'],
  ['payment_receipt', 'Payment Receipt'], ['other', 'Other'],
];
const allowed = '.pdf,.jpg,.jpeg,.png,.webp';

export default function GuestDocuments({ user }: { user: User }) {
  const isGuest = user.role === 'guest';
  const canAssign = user.role === 'admin';
  const [guests, setGuests] = useState<Guest[]>([]);
  const [reviewers, setReviewers] = useState<Reviewer[]>([]);
  const [guestId, setGuestId] = useState('');
  const [documents, setDocuments] = useState<Document[]>([]);
  const [category, setCategory] = useState('');
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [documentType, setDocumentType] = useState('other');
  const [expiry, setExpiry] = useState('');
  const [documentNumber, setDocumentNumber] = useState('');
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [preview, setPreview] = useState<{ url: string; mimeType: string; name: string } | null>(null);
  const canUpload = isGuest || ['admin', 'staff'].includes(user.role);
  const canReview = user.role === 'admin' ||
    (user.role === 'staff' && Boolean(user.can_review_documents));
  const canDelete = user.role === 'admin';
  const canEditMetadata = canUpload && !isGuest;

  useEffect(() => {
    if (isGuest) return;
    get<Guest[]>('/api/guests').then((items) => {
      setGuests(items);
      if (items.length) setGuestId(String(items[0].id));
    }).catch((reason: unknown) => setError(errorMessage(reason)));
  }, [isGuest]);

  useEffect(() => {
    if (!canAssign) return;
    get<Reviewer[]>('/api/property-staff')
      .then((items) => setReviewers(items.filter((item) => item.can_review_documents)))
      .catch((reason: unknown) => setError(errorMessage(reason)));
  }, [canAssign]);

  async function loadDocuments() {
    if (!isGuest && !guestId) {
      setDocuments([]);
      return;
    }
    const params = new URLSearchParams();
    if (category) params.set('category', category);
    if (status) params.set('verification_status', status);
    if (search.trim()) params.set('search', search.trim());
    try {
      const result = await get<{ items: Document[] }>(
        `${isGuest ? '/api/customer/documents' : `/api/guests/${guestId}/documents`}?${params.toString()}`,
      );
      setDocuments(result.items);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function assignReviewer(document: Document, value: string) {
    try {
      const result = await patch<Document>(`/api/documents/${document.id}/assign`, {
        reviewer_id: value ? Number(value) : null,
      });
      setDocuments((current) => current.map((item) => item.id === document.id ? result : item));
      setNotice('Document review assignment updated.');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  useEffect(() => { void loadDocuments(); }, [guestId, category, status, search, isGuest]);

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    setFile(event.target.files?.[0] || null);
  }

  function dropFile(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setFile(event.dataTransfer.files[0] || null);
  }

  async function submitUpload() {
    if (!file || (!isGuest && !guestId)) return;
    setProgress(0);
    setError('');
    const body = new FormData();
    body.append('file', file);
    body.append('document_type', documentType);
    if (expiry) body.append('expiry_date', expiry);
    if (documentNumber.trim()) body.append('document_number', documentNumber.trim());
    try {
      await upload(isGuest ? '/api/customer/documents' : `/api/guests/${guestId}/documents`, body, setProgress);
      setNotice('Document uploaded.');
      setFile(null);
      setExpiry('');
      setDocumentNumber('');
      const input = document.getElementById('guest-document-file') as HTMLInputElement | null;
      if (input) input.value = '';
      await loadDocuments();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setProgress(null);
    }
  }

  async function openDocument(document: Document, mode: 'preview' | 'download') {
    try {
      const blob = await getFile(`/api/documents/${document.id}/${mode}`);
      const objectUrl = URL.createObjectURL(blob);
      if (mode === 'preview') {
        if (preview) URL.revokeObjectURL(preview.url);
        setPreview({ url: objectUrl, mimeType: document.mime_type, name: document.original_filename });
      } else {
        const anchor = window.document.createElement('a');
        anchor.href = objectUrl;
        anchor.download = document.original_filename;
        anchor.click();
      }
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function decide(document: Document, decision: 'verify' | 'reject') {
    try {
      const notes = window.prompt(`Optional ${decision} notes:`, '') || '';
      if (decision === 'reject' && !notes.trim()) {
        setError('A rejection reason is required.');
        return;
      }
      await patch(`/api/documents/${document.id}/${decision}`, { notes });
      setNotice(`Document ${decision === 'verify' ? 'verified' : 'rejected'}.`);
      await loadDocuments();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function deleteDocument(document: Document) {
    if (!window.confirm(`Delete ${document.original_filename}?`)) return;
    try {
      await remove(`/api/documents/${document.id}`);
      setNotice('Document deleted.');
      await loadDocuments();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function saveExpiry(document: Document, value: string) {
    try {
      await patch(`/api/documents/${document.id}`, { expiry_date: value || null });
      setNotice('Document metadata updated.');
      await loadDocuments();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function updateCategory(document: Document, value: string) {
    try {
      await patch(`/api/documents/${document.id}`, { document_type: value });
      setNotice('Document metadata updated.');
      await loadDocuments();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function closePreview() {
    if (preview) URL.revokeObjectURL(preview.url);
    setPreview(null);
  }

  const selectedGuest = guests.find((guest) => String(guest.id) === guestId);
  return (
    <section className="panel documents-panel">
      <div className="panel-head">
        <div><h3>{isGuest ? 'My Documents' : 'Guest Documents'}</h3><p>{isGuest ? 'Your private documents and their review status' : 'Private identity and reservation files for hotel guests'}</p></div>
        {!isGuest && <label className="guest-select">
          Guest
          <select value={guestId} onChange={(event) => setGuestId(event.target.value)}>
            {guests.map((guest) => <option value={guest.id} key={guest.id}>{guest.name} · {guest.phone}</option>)}
          </select>
        </label>}
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {notice && <div className="notice" role="status" onClick={() => setNotice('')}>{notice} <button aria-label="Dismiss"><X size={14}/></button></div>}
      {!isGuest && !guests.length && <div className="empty">No guest profiles are available. Add a guest to this hotel before uploading documents.</div>}
      {(isGuest || guests.length > 0) && canUpload && (
        <div className="document-upload">
          <label className="drop-zone" htmlFor="guest-document-file" onDragOver={(event) => event.preventDefault()} onDrop={dropFile}>
            <UploadCloud size={24}/>
            <b>{file ? file.name : 'Drop a document here or browse files'}</b>
            <span>PDF, JPG, JPEG, PNG or WEBP · upload limit is enforced by the server</span>
            <input id="guest-document-file" type="file" accept={allowed} onChange={chooseFile}/>
          </label>
          <div className="upload-fields">
            <label>Document type<select value={documentType} onChange={(event) => setDocumentType(event.target.value)}>
              {types.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
            </select></label>
            <label>Expiry date<input type="date" value={expiry} onChange={(event) => setExpiry(event.target.value)}/></label>
            <label>Document number (encrypted)<input type="password" autoComplete="off" maxLength={120} value={documentNumber} onChange={(event) => setDocumentNumber(event.target.value)}/></label>
            <button className="primary-btn" disabled={!file || progress !== null} onClick={submitUpload}>
              <UploadCloud size={15}/>{progress === null ? 'Upload document' : `Uploading ${progress}%`}
            </button>
          </div>
          {progress !== null && <progress max="100" value={progress}/>}
        </div>
      )}
      <div className="document-filters">
        <input aria-label="Search documents" placeholder="Search filename..." value={search} onChange={(event) => setSearch(event.target.value)}/>
        <select aria-label="Filter by category" value={category} onChange={(event) => setCategory(event.target.value)}>
          <option value="">All categories</option>{types.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
        </select>
        <select aria-label="Filter by verification status" value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">All statuses</option><option value="pending">Pending</option>
          <option value="verified">Verified</option><option value="rejected">Rejected</option>
        </select>
      </div>
      {!documents.length && (isGuest || selectedGuest) && <div className="empty">No documents match this guest and filter.</div>}
      {documents.map((document) => (
        <article className="document-row" key={document.id}>
          <div className="file-icon"><FileText size={18}/></div>
          <div className="document-info">
            <b>{document.original_filename}</b>
            <small>{(document.file_size / 1024).toFixed(0)} KB · uploaded {new Date(document.uploaded_at).toLocaleDateString()}</small>
            <span className={`pill ${document.verification_status === 'verified' ? 'good' : document.verification_status === 'rejected' ? 'bad' : 'warn'}`}>
              {document.verification_status}
            </span>
            {document.verification_notes && <small>Reviewer note: {document.verification_notes}</small>}
            {document.verification_history.length > 0 && <details className="verification-history">
              <summary>Verification history ({document.verification_history.length})</summary>
              {document.verification_history.map((event, index) => <small key={`${document.id}-${index}`}>
                {event.previous_status} → {event.new_status} · {new Date(event.created_at).toLocaleString()}
                {event.notes ? ` · ${event.notes}` : ''}
              </small>)}
            </details>}
            {document.assignment_history.length > 0 && <details className="verification-history">
              <summary>Review assignment history ({document.assignment_history.length})</summary>
              {document.assignment_history.map((event, index) => <small key={`${document.id}-assignment-${index}`}>
                {event.previous_reviewer_id ? `#${event.previous_reviewer_id}` : 'Unassigned'} → {event.new_reviewer_id ? `#${event.new_reviewer_id}` : 'Unassigned'}
                {' · '}{new Date(event.created_at).toLocaleString()}
              </small>)}
            </details>}
          </div>
          {canAssign && <label className="type-field">Assigned reviewer
            <select value={document.assigned_reviewer_id ?? ''} onChange={(event) => void assignReviewer(document, event.target.value)}>
              <option value="">Unassigned</option>
              {reviewers.map((reviewer) => <option value={reviewer.id} key={reviewer.id}>{reviewer.full_name}</option>)}
            </select>
          </label>}
          {!isGuest && <label className="type-field">Category
            <select value={document.document_type} disabled={!canEditMetadata} onChange={(event) => void updateCategory(document, event.target.value)}>
              {types.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
            </select>
          </label>}
          {!isGuest && <label className="expiry-field">Expires
            <input type="date" defaultValue={document.expiry_date || ''} disabled={!canEditMetadata} onBlur={(event) => {
              if (event.target.value !== (document.expiry_date || '')) void saveExpiry(document, event.target.value);
            }}/>
          </label>}
          <div className="document-actions">
            <button title="Preview" onClick={() => openDocument(document, 'preview')}><Eye size={16}/></button>
            <button title="Download" onClick={() => openDocument(document, 'download')}><Download size={16}/></button>
            {canReview && document.verification_status === 'pending' && <>
              <button title="Verify" onClick={() => decide(document, 'verify')}><Check size={16}/></button>
              <button title="Reject" onClick={() => decide(document, 'reject')}><X size={16}/></button>
            </>}
            {canDelete && <button title="Delete" onClick={() => deleteDocument(document)}><Trash2 size={16}/></button>}
          </div>
        </article>
      ))}
      <small className="privacy-note">Files are delivered only through authenticated, hotel-scoped endpoints.</small>
      {preview && <div className="preview-backdrop" role="dialog" aria-modal="true" aria-label={`Preview ${preview.name}`}>
        <div className="preview-dialog"><header><b>{preview.name}</b><button onClick={closePreview} aria-label="Close preview"><X size={18}/></button></header>
          {preview.mimeType.startsWith('image/') ? <img src={preview.url} alt={preview.name}/> :
            <iframe title={preview.name} src={preview.url}/>}
        </div>
      </div>}
    </section>
  );
}

function errorMessage(reason: unknown) {
  return reason instanceof Error ? reason.message : 'The document request failed.';
}
