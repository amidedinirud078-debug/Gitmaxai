const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

let accessToken: string | null = null;

export type AuthUser = {
  id: number;
  email: string;
  role: "user" | "super_admin";
};

type TokenResponse = {
  access_token: string;
  token_type: "bearer";
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(`${API_BASE}/api/v1${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(`HTTP ${response.status}: ${body.detail ?? "Request failed"}`);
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
    if (error instanceof Error && error.message.includes("401") && await refreshAccessToken()) {
      return request<T>(path, init);
    }
    throw error;
  }
}
