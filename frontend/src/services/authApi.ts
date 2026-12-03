export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";

export interface AuthTokenResponse {
  access_token: string;
  token_type: "Bearer";
  expires_in: number;
}

export interface OrganizationAccess {
  id: string;
  name: string;
  slug: string;
  membership_id: string;
  membership_status: string;
  roles: string[];
  permissions: string[];
  permission_scopes: Array<{ key: string; branch_id: string | null }>;
}

export interface CurrentUser {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  organizations: OrganizationAccess[];
}

export interface ApiMessage {
  message: string;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function csrfCookie(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const prefix = "bizflow_csrf=";
  const entry = document.cookie.split(";").map((value) => value.trim()).find((value) => value.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : undefined;
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  const body = (await response.json().catch(() => null)) as
    | { detail?: string; message?: string }
    | null;
  if (!response.ok) {
    throw new ApiError(body?.detail ?? body?.message ?? "Request failed", response.status);
  }
  return body as T;
}

export async function publicRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const csrf = csrfCookie();
  if (csrf) headers.set("X-CSRF-Token", csrf);
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
  return parseResponse<T>(response);
}

export async function refreshAccessToken(): Promise<AuthTokenResponse> {
  if (!refreshInFlight) {
    refreshInFlight = publicRequest<AuthTokenResponse>("/auth/refresh", { method: "POST" })
      .finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

let refreshInFlight: Promise<AuthTokenResponse> | null = null;

export async function authenticatedRequest<T>(
  path: string,
  accessToken: string,
  init: RequestInit = {},
  onRefreshed?: (token: string) => void,
  allowRefresh = true,
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const csrf = csrfCookie();
  if (csrf) headers.set("X-CSRF-Token", csrf);
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 401 && allowRefresh) {
    const refreshed = await refreshAccessToken();
    onRefreshed?.(refreshed.access_token);
    return authenticatedRequest<T>(path, refreshed.access_token, init, onRefreshed, false);
  }
  return parseResponse<T>(response);
}

export async function authenticatedBlobRequest(
  path: string,
  accessToken: string,
  onRefreshed?: (token: string) => void,
  allowRefresh = true,
): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
    credentials: "include",
  });
  if (response.status === 401 && allowRefresh) {
    const refreshed = await refreshAccessToken();
    onRefreshed?.(refreshed.access_token);
    return authenticatedBlobRequest(path, refreshed.access_token, onRefreshed, false);
  }
  if (!response.ok) await parseResponse(response);
  return response.blob();
}
