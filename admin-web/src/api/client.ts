/**
 * Minimal API client for the Ulimi Connect Django API.
 *
 * - JWT access/refresh tokens from /auth/otp/verify/ are kept in sessionStorage,
 *   so closing the tab signs the user out.
 * - A 401 triggers one refresh attempt (/auth/token/refresh/, rotating refresh tokens).
 * - Errors use the API's envelope: { error: { code, message, details, request_id } }.
 */

export const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "/api/v1";

const ACCESS_KEY = "uc.ops.access";
const REFRESH_KEY = "uc.ops.refresh";

export const tokens = {
  get access() {
    return sessionStorage.getItem(ACCESS_KEY);
  },
  get refresh() {
    return sessionStorage.getItem(REFRESH_KEY);
  },
  set(access: string, refresh?: string) {
    sessionStorage.setItem(ACCESS_KEY, access);
    if (refresh) sessionStorage.setItem(REFRESH_KEY, refresh);
  },
  clear() {
    sessionStorage.removeItem(ACCESS_KEY);
    sessionStorage.removeItem(REFRESH_KEY);
  },
};

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown> | null;
  requestId: string | null;

  constructor(status: number, message: string, code = "ERROR", details: Record<string, unknown> | null = null, requestId: string | null = null) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }

  /** Field errors from a 400 response, flattened to one message per field. */
  get fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    if (!this.details) return out;
    for (const [key, value] of Object.entries(this.details)) {
      if (Array.isArray(value)) out[key] = String(value[0]);
      else if (typeof value === "string") out[key] = value;
      else if (value && typeof value === "object") out[key] = Object.values(value).flat().map(String).join(" ");
    }
    return out;
  }
}

let onSessionExpired: (() => void) | null = null;
export function setSessionExpiredHandler(handler: (() => void) | null) {
  onSessionExpired = handler;
}

async function parseError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    /* not JSON */
  }
  const flat = body as { error?: unknown; message?: string };
  if (typeof flat?.error === "string") {
    // e.g. { error: "password_change_required", message: "..." }
    return new ApiError(response.status, flat.message || defaultMessage(response.status), flat.error);
  }
  const envelope = (body as { error?: { code?: string; message?: string; details?: Record<string, unknown>; request_id?: string } })?.error;
  if (envelope && typeof envelope === "object") {
    return new ApiError(response.status, envelope.message || defaultMessage(response.status), envelope.code, envelope.details ?? null, envelope.request_id ?? null);
  }
  const detail = (body as { detail?: string })?.detail;
  return new ApiError(response.status, detail || defaultMessage(response.status));
}

function defaultMessage(status: number): string {
  if (status === 0) return "Cannot reach the server. Check your connection and try again.";
  if (status === 401) return "Your session has ended. Please sign in again.";
  if (status === 403) return "You do not have permission to do this.";
  if (status === 404) return "Not found, or not visible to your account.";
  if (status === 409) return "This change conflicts with the record's current state. Reload and try again.";
  if (status === 429) return "Too many attempts. Wait a moment and try again.";
  if (status >= 500) return "The server had a problem. Try again shortly.";
  return "The request could not be completed.";
}

let refreshing: Promise<boolean> | null = null;

async function refreshAccess(): Promise<boolean> {
  const refresh = tokens.refresh;
  if (!refresh) return false;
  // Concurrent 401s share one refresh call (refresh tokens rotate, so a second call would fail).
  refreshing ??= (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/token/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
      });
      if (!response.ok) return false;
      const data = (await response.json()) as { access: string; refresh?: string };
      tokens.set(data.access, data.refresh);
      return true;
    } catch {
      return false;
    }
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  /** Return the raw Response (used for file downloads). */
  raw?: boolean;
  auth?: boolean;
}

export async function request<T = unknown>(path: string, options: RequestOptions = {}, retried = false): Promise<T> {
  const { method = "GET", body, signal, raw = false, auth = true } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (auth && tokens.access) headers.Authorization = `Bearer ${tokens.access}`;

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method, headers, body: payload, signal });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, defaultMessage(0), "NETWORK_ERROR");
  }

  if (response.status === 401 && auth && tokens.access) {
    if (!retried && (await refreshAccess())) return request<T>(path, options, true);
    tokens.clear();
    onSessionExpired?.();
  }
  if (!response.ok) throw await parseError(response);
  if (raw) return response as unknown as T;
  if (response.status === 204 || response.status === 205) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
};

export function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** Fetch a protected file with the user's token and return an object URL. Caller must revoke it. */
export async function fetchFileUrl(path: string, inline: boolean): Promise<{ url: string; filename: string; type: string }> {
  const response = await request<Response>(`${path}${inline ? "?disposition=inline" : ""}`, { raw: true });
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") || "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  return { url: URL.createObjectURL(blob), filename: match ? decodeURIComponent(match[1]) : "document", type: blob.type };
}

/** Paths below API_BASE: strip it from server-provided absolute URLs like /api/v1/operations/... */
export function apiPath(url: string): string {
  return url.startsWith("/api/v1") ? url.slice("/api/v1".length) : url;
}
