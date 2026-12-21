import type { Evidence, JobStatus, ModuleInfo, ReportLink } from "./types";

const TOKEN_KEY = "dac_access_token";
const REFRESH_KEY = "dac_refresh_token";
const SESSION_MSG_KEY = "dac_session_message";

export const SESSION_EXPIRED_MESSAGE = "Sessione scaduta. Accedi di nuovo.";

type TokenPair = { access_token: string; refresh_token: string };
type SessionHandler = (message: string) => void;

let onSessionExpired: SessionHandler | null = null;
let refreshInFlight: Promise<boolean> | null = null;

export function setSessionExpiredHandler(handler: SessionHandler | null): void {
  onSessionExpired = handler;
}

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  return sessionStorage.getItem(REFRESH_KEY);
}

export function setToken(token: string | null): void {
  if (!token) {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(REFRESH_KEY);
    return;
  }
  sessionStorage.setItem(TOKEN_KEY, token);
}

function setTokens(access: string, refresh: string): void {
  sessionStorage.setItem(TOKEN_KEY, access);
  sessionStorage.setItem(REFRESH_KEY, refresh);
  sessionStorage.removeItem(SESSION_MSG_KEY);
}

export function peekSessionMessage(): string | null {
  return sessionStorage.getItem(SESSION_MSG_KEY);
}

export function clearSessionMessage(): void {
  sessionStorage.removeItem(SESSION_MSG_KEY);
}

function expireSession(): void {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(REFRESH_KEY);
  sessionStorage.setItem(SESSION_MSG_KEY, SESSION_EXPIRED_MESSAGE);
  onSessionExpired?.(SESSION_EXPIRED_MESSAGE);
}

/** Exchange the stored refresh token for a new pair. One flight at a time. */
export function refreshSession(): Promise<boolean> {
  const refresh = getRefreshToken();
  if (!refresh) return Promise.resolve(false);
  if (!refreshInFlight) {
    refreshInFlight = performRefresh(refresh).finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

async function performRefresh(refresh: string): Promise<boolean> {
  try {
    const res = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!res.ok) return false;
    const data = (await res.json()) as Partial<TokenPair>;
    if (!data.access_token || !data.refresh_token) return false;
    setTokens(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

function isCredentialPath(path: string): boolean {
  return path.startsWith("/api/v1/auth/login") || path.startsWith("/api/v1/auth/refresh");
}

async function authorizedFetch(path: string, init: RequestInit = {}, retried = false): Promise<Response> {
  const headers = new Headers(init.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(path, { ...init, headers });
  if (res.status !== 401 || retried || isCredentialPath(path)) return res;
  const hadSession = Boolean(getToken() || getRefreshToken());
  if (getRefreshToken()) {
    const ok = await refreshSession();
    if (ok) return authorizedFetch(path, init, true);
  }
  if (hadSession) expireSession();
  return res;
}

async function errorDetail(res: Response): Promise<string> {
  let detail = res.statusText;
  try {
    const j = (await res.json()) as { detail?: string };
    if (j.detail) detail = String(j.detail);
  } catch {
    /* ignore */
  }
  return detail || `HTTP ${res.status}`;
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  const res = await authorizedFetch(path, { ...init, headers });
  if (!res.ok) {
    if (res.status === 401 && !isCredentialPath(path)) {
      throw new Error(SESSION_EXPIRED_MESSAGE);
    }
    throw new Error(await errorDetail(res));
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export async function login(email: string, password: string): Promise<void> {
  const data = await api<TokenPair>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setTokens(data.access_token, data.refresh_token);
}

export async function me(): Promise<{ email: string; role: string; tenant_id: string }> {
  return api("/api/v1/auth/me");
}

export async function fetchModules(): Promise<ModuleInfo[]> {
  const data = await api<{ modules: ModuleInfo[] }>("/api/v1/analysis/modules");
  return data.modules;
}

export async function createJob(body: Record<string, unknown>): Promise<{ job_id: string; status: string }> {
  return api("/api/v1/analysis/jobs", { method: "POST", body: JSON.stringify(body) });
}

export async function getJob(jobId: string): Promise<JobStatus> {
  return api(`/api/v1/analysis/jobs/${jobId}`);
}

export async function setEvidenceActive(
  jobId: string,
  evidenceId: string,
  active: boolean,
): Promise<Evidence> {
  return api(`/api/v1/analysis/jobs/${jobId}/evidence/${evidenceId}`, {
    method: "PATCH",
    body: JSON.stringify({ active }),
  });
}

export async function getReportLink(jobId: string): Promise<ReportLink> {
  return api(`/api/v1/analysis/jobs/${jobId}/report`);
}

export async function createReport(jobId: string): Promise<ReportLink> {
  return api(`/api/v1/analysis/jobs/${jobId}/report`, { method: "POST" });
}

/** Authenticated AOI-clipped index preview PNG (blob for Leaflet ImageOverlay). */
export async function fetchMapOverlayBlob(jobId: string, layer: string): Promise<Blob> {
  const res = await authorizedFetch(
    `/api/v1/analysis/jobs/${jobId}/map-overlay?layer=${encodeURIComponent(layer)}`,
  );
  if (!res.ok) {
    if (res.status === 401) throw new Error(SESSION_EXPIRED_MESSAGE);
    throw new Error(await errorDetail(res));
  }
  return res.blob();
}
