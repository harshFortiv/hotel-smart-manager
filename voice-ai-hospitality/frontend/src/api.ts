const API = import.meta.env.VITE_API_URL || '';
let token = localStorage.getItem('access_token');
let hotelId: number | null = null;

export function setToken(value: string | null) {
  token = value;
  if (value) localStorage.setItem('access_token', value);
  else localStorage.removeItem('access_token');
}

export function setHotelId(value: number | null) {
  hotelId = value;
}

function url(path: string) {
  const target = new URL(`${API}${path}`, window.location.origin);
  if (hotelId !== null && !target.pathname.startsWith('/api/auth/')) {
    target.searchParams.set('hotel_id', String(hotelId));
  }
  return target.toString();
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(url(path), { ...init, headers });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function get<T>(path: string): Promise<T> {
  return request<T>(path);
}

export function postForm<T>(path: string, body: FormData): Promise<T> {
  return request(path, { method: 'POST', body });
}

export function postNoBody<T>(path: string): Promise<T> {
  return request(path, { method: 'POST' });
}

export async function postBlob(path: string, body: unknown): Promise<Blob> {
  const headers = new Headers({ 'Content-Type': 'application/json' });
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(url(path), { method: 'POST', headers, body: JSON.stringify(body) });
  if (!response.ok) throw new Error(await response.text());
  return response.blob();
}

export function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function loginToken(username: string, password: string): Promise<{ access_token: string }> {
  return request('/api/auth/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ username, password }),
  });
}

export function patch<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function remove(path: string): Promise<void> {
  return request<void>(path, { method: 'DELETE' });
}

export function upload<T>(path: string, body: FormData, onProgress: (value: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url(path));
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onerror = () => reject(new Error('Upload failed. Check your network connection.'));
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(new Error(xhr.responseText || `Upload failed (${xhr.status})`));
        return;
      }
      resolve(JSON.parse(xhr.responseText) as T);
    };
    xhr.send(body);
  });
}

export async function getFile(path: string): Promise<Blob> {
  const headers = new Headers();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(url(path), { headers });
  if (!response.ok) throw new Error(await response.text());
  return response.blob();
}
