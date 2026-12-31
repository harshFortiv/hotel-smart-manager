export type PortalUser = {
  id: number;
  username: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  role: 'admin' | 'staff' | 'guest';
  can_review_documents: boolean;
  hotel_id: number | null;
};

export type Property = {
  id: number;
  name: string;
  timezone: string;
  address: string | null;
  location: string | null;
  description: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  image_url: string | null;
  images: string[];
  amenities: string[];
  room_categories: string[];
  check_in_time: string | null;
  check_out_time: string | null;
  restaurant_name: string | null;
  restaurant_info: string | null;
  facilities: string[];
  services: string[];
};

export type ServiceRequest = {
  id: number;
  request_number: string;
  hotel_id: number;
  category: string;
  title: string;
  description: string;
  room_number: string | null;
  priority: string;
  status: string;
  assigned_staff_id: number | null;
  assigned_staff_name: string | null;
  preferred_service_time: string | null;
  attachment_name: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  history: Array<{
    previous_status: string | null;
    new_status: string;
    updated_by: number | null;
    notes: string | null;
    created_at: string;
  }>;
};

export type CallRecord = {
  id: number;
  created_at: string;
  duration_seconds: number;
  intent: string;
  status: string;
  handled_by: string;
  language: string;
  summary: string | null;
  transcript_available: boolean;
};

export function errorMessage(reason: unknown) {
  if (!(reason instanceof Error)) return 'The request failed.';
  try {
    const parsed = JSON.parse(reason.message) as { detail?: string | Array<{ msg?: string }> };
    if (typeof parsed.detail === 'string') return parsed.detail;
    if (Array.isArray(parsed.detail)) return parsed.detail.map((item) => item.msg).filter(Boolean).join(', ');
  } catch {
    return reason.message;
  }
  return reason.message;
}
