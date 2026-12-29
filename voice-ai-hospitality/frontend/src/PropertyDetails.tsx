import { FormEvent, useState } from 'react';
import { patch } from './api';
import { errorMessage, Property } from './portalTypes';

type Props = { property: Property; canEdit?: boolean; onUpdated?: (property: Property) => void };

export default function PropertyDetails({ property, canEdit = false, onUpdated }: Props) {
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [draft, setDraft] = useState(property);

  function setList(key: 'images' | 'amenities' | 'room_categories' | 'facilities' | 'services', value: string) {
    setDraft((current) => ({ ...current, [key]: value.split(',').map((part) => part.trim()).filter(Boolean) }));
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const updated = await patch<Property>('/api/hotel', draft);
      onUpdated?.(updated);
      setDraft(updated);
      setEditing(false);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSaving(false);
    }
  }

  const heroImage = property.image_url || property.images[0];
  return (
    <section className="portal-panel property-details">
      <div className="portal-section-heading">
        <div><span className="portal-eyebrow">PROPERTY</span><h2>{property.name}</h2></div>
        {canEdit && !editing && <button className="portal-secondary" onClick={() => { setDraft(property); setEditing(true); }}>Edit property</button>}
      </div>
      {error && <div className="portal-error" role="alert">{error}</div>}
      {editing ? (
        <form className="property-edit-grid" onSubmit={save}>
          <label>Property name<input required maxLength={180} value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })}/></label>
          <label>Timezone<input required maxLength={80} value={draft.timezone} onChange={(event) => setDraft({ ...draft, timezone: event.target.value })}/></label>
          <label>Location<input value={draft.location || ''} onChange={(event) => setDraft({ ...draft, location: event.target.value })}/></label>
          <label>Address<textarea value={draft.address || ''} onChange={(event) => setDraft({ ...draft, address: event.target.value })}/></label>
          <label>Description<textarea value={draft.description || ''} onChange={(event) => setDraft({ ...draft, description: event.target.value })}/></label>
          <label>Contact phone<input value={draft.contact_phone || ''} onChange={(event) => setDraft({ ...draft, contact_phone: event.target.value })}/></label>
          <label>Contact email<input type="email" value={draft.contact_email || ''} onChange={(event) => setDraft({ ...draft, contact_email: event.target.value })}/></label>
          <label>Primary image URL<input type="url" value={draft.image_url || ''} onChange={(event) => setDraft({ ...draft, image_url: event.target.value })}/></label>
          <label>Additional image URLs (comma-separated)<input value={draft.images.join(', ')} onChange={(event) => setList('images', event.target.value)}/></label>
          <label>Amenities (comma-separated)<input value={draft.amenities.join(', ')} onChange={(event) => setList('amenities', event.target.value)}/></label>
          <label>Room categories (comma-separated)<input value={draft.room_categories.join(', ')} onChange={(event) => setList('room_categories', event.target.value)}/></label>
          <label>Check-in time<input value={draft.check_in_time || ''} onChange={(event) => setDraft({ ...draft, check_in_time: event.target.value })}/></label>
          <label>Check-out time<input value={draft.check_out_time || ''} onChange={(event) => setDraft({ ...draft, check_out_time: event.target.value })}/></label>
          <label>Restaurant name<input value={draft.restaurant_name || ''} onChange={(event) => setDraft({ ...draft, restaurant_name: event.target.value })}/></label>
          <label>Restaurant information<textarea value={draft.restaurant_info || ''} onChange={(event) => setDraft({ ...draft, restaurant_info: event.target.value })}/></label>
          <label>Facilities (comma-separated)<input value={draft.facilities.join(', ')} onChange={(event) => setList('facilities', event.target.value)}/></label>
          <label>Services (comma-separated)<input value={draft.services.join(', ')} onChange={(event) => setList('services', event.target.value)}/></label>
          <div className="portal-form-actions"><button type="button" className="portal-secondary" onClick={() => setEditing(false)}>Cancel</button><button className="portal-primary" disabled={saving}>{saving ? 'Saving…' : 'Save property'}</button></div>
        </form>
      ) : (
        <>
          {heroImage && <img className="property-hero-image" src={heroImage} alt={`${property.name} property`}/>}
          <div className="property-facts">
            <PropertyFact label="Location" value={property.location}/>
            <PropertyFact label="Address" value={property.address}/>
            <PropertyFact label="Contact" value={[property.contact_phone, property.contact_email].filter(Boolean).join(' · ') || null}/>
            <PropertyFact label="Check-in" value={property.check_in_time}/>
            <PropertyFact label="Check-out" value={property.check_out_time}/>
            <PropertyFact label="Restaurant" value={[property.restaurant_name, property.restaurant_info].filter(Boolean).join(' — ') || null}/>
          </div>
          <p className="property-description">{property.description || 'Property description has not been provided.'}</p>
          <PropertyList label="Amenities" values={property.amenities}/>
          <PropertyList label="Room categories" values={property.room_categories}/>
          <PropertyList label="Facilities" values={property.facilities}/>
          <PropertyList label="Services" values={property.services}/>
          {property.images.filter((url) => url !== heroImage).length > 0 && <div className="property-gallery">
            {property.images.filter((url) => url !== heroImage).map((url) => <img src={url} key={url} alt={`${property.name} property view`}/>)}
          </div>}
        </>
      )}
    </section>
  );
}

function PropertyFact({ label, value }: { label: string; value: string | null }) {
  return <div className="property-fact"><small>{label}</small><b>{value || 'Not provided'}</b></div>;
}

function PropertyList({ label, values }: { label: string; values: string[] }) {
  return <div className="property-list"><h3>{label}</h3>{values.length ? <div className="portal-tags">{values.map((value) => <span key={value}>{value}</span>)}</div> : <p className="portal-muted">No {label.toLowerCase()} listed.</p>}</div>;
}
