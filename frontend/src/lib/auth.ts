const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

let accessToken: string | null = null;

export type AuthUser = {
  id: number;
  email: string;
  role: "user" | "super_admin";
  display_name?: string;
  status?: string;
  created_at?: string | null;
};

type TokenResponse = {
  access_token: string;
  token_type: "bearer";
};

export const apiUrl = (path: string) => `${API_BASE}/api/v1${path}`;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(apiUrl(path), {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : "Request failed";
    const error = new Error(detail) as Error & { status?: number };
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function login(email: string, password: string): Promise<AuthUser> {
  const tokens = await request<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  accessToken = tokens.access_token;
  return currentUser();
}

export async function signup(email: string, password: string): Promise<void> {
  await request("/auth/register", { method: "POST", body: JSON.stringify({ email, password }) });
}

export async function refreshAccessToken(): Promise<boolean> {
  try {
    const tokens = await request<TokenResponse>("/auth/refresh", { method: "POST" });
    accessToken = tokens.access_token;
    return true;
  } catch {
    accessToken = null;
    return false;
  }
}

export async function currentUser(): Promise<AuthUser> {
  return request<AuthUser>("/auth/me");
}

export async function restoreSession(): Promise<AuthUser | null> {
  if (!accessToken && !(await refreshAccessToken())) return null;
  try {
    return await currentUser();
  } catch {
    if (await refreshAccessToken()) {
      try {
        return await currentUser();
      } catch {
        return null;
      }
    }
    return null;
  }
}

export async function logout(): Promise<void> {
  try {
    await request<void>("/auth/logout", { method: "POST" });
  } finally {
    accessToken = null;
  }
}

export async function logoutAllSessions(): Promise<void> {
  try {
    await request<void>("/auth/logout-all", { method: "POST" });
  } finally {
    accessToken = null;
  }
}

export async function authenticatedFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (!accessToken && !(await refreshAccessToken())) {
    throw new Error("Your session has expired. Please sign in again.");
  }
  try {
    return await request<T>(path, init);
  } catch (error) {
    const status = (error as { status?: number }).status;
    if (status === 401 && await refreshAccessToken()) {
      return request<T>(path, init);
    }
    throw error;
  }
}

export function api<T>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const init: RequestInit = { method: options.method ?? "GET" };
  if (options.body !== undefined) init.body = JSON.stringify(options.body);
  return authenticatedFetch<T>(path, init);
}

export async function apiBlob(path: string): Promise<Blob> {
  if (!accessToken && !(await refreshAccessToken())) throw new Error("Session expired");
  const response = await fetch(apiUrl(path), {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    credentials: "include",
  });
  if (!response.ok) throw new Error("Request failed");
  return response.blob();
}

/** Stream a POST request with auth and return the raw Response for reading SSE. */
export async function streamRequest(path: string, body: unknown, signal?: AbortSignal): Promise<Response> {
  if (!accessToken && !(await refreshAccessToken())) throw new Error("Session expired");
  const doFetch = () => fetch(apiUrl(path), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    credentials: "include",
    body: JSON.stringify(body),
    signal,
  });
  let response = await doFetch();
  if (response.status === 401 && await refreshAccessToken()) {
    response = await doFetch();
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail ?? "Request failed");
  }
  return response;
}
