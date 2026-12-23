import type {
  CourierScorecardResponse,
  DashboardState,
  HoldoutResponse,
  MerchantSettings,
  MerchantSettingsUpdate,
} from './types';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

const ADMIN_TOKEN_STORAGE_KEY = 'kavachwa_admin_token';
const MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const ADMIN_GUARDED_PREFIXES = ['/api/v1/dashboard', '/api/v1/simulator'];

let memoryAdminToken = '';

/** Read the runtime admin token from memory / sessionStorage. Never bundled at build time. */
export function getAdminToken(): string {
  if (memoryAdminToken) return memoryAdminToken;
  try {
    const stored = window.sessionStorage.getItem(ADMIN_TOKEN_STORAGE_KEY);
    if (stored) {
      memoryAdminToken = stored;
      return stored;
    }
  } catch {
    // sessionStorage unavailable (e.g. restricted iframe/private mode)
  }
  return '';
}

/** Save the runtime admin token in memory and sessionStorage for this browser tab. */
export function setAdminToken(token: string): void {
  const trimmed = token.trim();
  memoryAdminToken = trimmed;
  try {
    if (trimmed) {
      window.sessionStorage.setItem(ADMIN_TOKEN_STORAGE_KEY, trimmed);
    } else {
      window.sessionStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY);
    }
  } catch {
    // keep in-memory fallback
  }
}

/** Clear the runtime admin token from memory and sessionStorage. */
export function clearAdminToken(): void {
  memoryAdminToken = '';
  try {
    window.sessionStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage failures
  }
}

export function hasAdminToken(): boolean {
  return getAdminToken().length > 0;
}

export class AdminAuthError extends Error {
  readonly status = 401;
  readonly path: string;

  constructor(message: string, path: string) {
    super(message);
    this.name = 'AdminAuthError';
    this.path = path;
  }
}

export function isAdminAuthError(err: unknown): err is AdminAuthError {
  return err instanceof AdminAuthError;
}

function extractPathname(pathOrUrl: string): string {
  try {
    const base = typeof window !== 'undefined' ? window.location.origin : 'http://127.0.0.1';
    return new URL(pathOrUrl, base).pathname;
  } catch {
    return pathOrUrl.split('?')[0] ?? pathOrUrl;
  }
}

export function shouldAttachAdminToken(method: string, pathOrUrl: string): boolean {
  if (!MUTATING_METHODS.has(method.toUpperCase())) return false;
  const pathname = extractPathname(pathOrUrl);
  return ADMIN_GUARDED_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export function buildAdminHeaders(
  method: string,
  pathOrUrl: string,
  baseHeaders?: Record<string, string>,
): Record<string, string> {
  const headers: Record<string, string> = { ...(baseHeaders ?? {}) };
  if (shouldAttachAdminToken(method, pathOrUrl)) {
    const token = getAdminToken();
    if (token) {
      headers['X-Admin-Token'] = token;
    }
  }
  return headers;
}

export function resolveApiUrl(path: string): string {
  if (!path) return '';
  if (/^https?:\/\//i.test(path) || path.startsWith('data:') || path.startsWith('blob:')) {
    return path;
  }
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}

export const EMPTY_STATE: DashboardState = {
  kpis: {
    orders_screened: 0,
    avoidable_freight_saved_inr: 0,
    expected_freight_protected_inr: 0,
    cod_to_upi_converted_pct: 0,
    prepaid_converted_count: 0,
    fake_ndrs_disputed: 0,
    duplicate_cod_caught: 0,
    proactive_pings_sent: 0,
    active_holds: 0,
    escalations_open: 0,
    followups_sent: 0,
    followups_scheduled: 0,
    followups_cancelled: 0,
    stage_changes: 0,
    crm_upserts: 0,
    opted_out: 0,
  },
  orders: [],
  upi_links: [],
  ndr_events: [],
  escalations: [],
  audit_logs: [],
  stage_transitions: [],
  followups: [],
  conversation: [],
  crm_events: [],
  pincode_heatmap: [],
  courier_scorecard: [],
  compliance: { met: 0, total: 5, items: [] },
  config: {
    kipps_inbox_url: 'https://app.kipps.ai/inbox',
    razorpay_mock_mode: true,
    mock_courier_mode: true,
    kipps_crm_mode: 'mock',
    upi_discount_inr: 75,
    upi_min_order_inr: 999,
  },
};

/** Merge a server snapshot over EMPTY_STATE so older backends never crash the UI. */
export function normalizeState(raw: Partial<DashboardState> | null | undefined): DashboardState {
  if (!raw) return EMPTY_STATE;
  return {
    ...EMPTY_STATE,
    ...raw,
    kpis: { ...EMPTY_STATE.kpis, ...(raw.kpis ?? {}) },
    compliance: raw.compliance ?? EMPTY_STATE.compliance,
    config: { ...EMPTY_STATE.config, ...(raw.config ?? {}) },
  };
}

export async function fetchDashboardState(): Promise<DashboardState> {
  const res = await fetch(resolveApiUrl('/api/v1/dashboard/state'), {
    headers: { Accept: 'application/json' },
  });
  if (!res.ok) {
    throw new Error(`State request failed (${res.status})`);
  }
  return normalizeState((await res.json()) as Partial<DashboardState>);
}

function extractErrorDetail(data: unknown, fallback: string): string {
  if (!data || typeof data !== 'object') return fallback;
  const record = data as { detail?: unknown; message?: unknown };
  if (typeof record.detail === 'string' && record.detail.trim()) return record.detail;
  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const parts = record.detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object') {
          const entry = item as { loc?: unknown; msg?: unknown };
          const msg = typeof entry.msg === 'string' ? entry.msg : '';
          const loc = Array.isArray(entry.loc)
            ? entry.loc.filter((seg) => seg !== 'body').join('.')
            : '';
          if (loc && msg) return `${loc}: ${msg}`;
          if (msg) return msg;
        }
        return '';
      })
      .filter(Boolean);
    if (parts.length > 0) return parts.join('; ');
  }
  if (typeof record.message === 'string' && record.message.trim()) return record.message;
  return fallback;
}

export async function postAction(
  path: string,
  body?: Record<string, unknown>,
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE' = 'POST',
): Promise<Record<string, unknown>> {
  const url = resolveApiUrl(path);
  const res = await fetch(url, {
    method,
    headers: buildAdminHeaders(method, path, {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    }),
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data: unknown = await res.json();
      detail = extractErrorDetail(data, detail);
    } catch {
      // keep default status text
    }
    if (res.status === 401 && shouldAttachAdminToken(method, path)) {
      throw new AdminAuthError(detail, path);
    }
    throw new Error(detail);
  }
  try {
    return (await res.json()) as Record<string, unknown>;
  } catch {
    return { ok: true };
  }
}

export async function fetchHoldout(): Promise<HoldoutResponse> {
  const res = await fetch(resolveApiUrl('/api/v1/dashboard/holdout'), {
    headers: { Accept: 'application/json' },
  });
  if (!res.ok) {
    throw new Error(`Holdout request failed (${res.status})`);
  }
  return (await res.json()) as HoldoutResponse;
}

export async function fetchCouriers(): Promise<CourierScorecardResponse> {
  const res = await fetch(resolveApiUrl('/api/v1/dashboard/couriers'), {
    headers: { Accept: 'application/json' },
  });
  if (!res.ok) {
    throw new Error(`Courier scorecard request failed (${res.status})`);
  }
  return (await res.json()) as CourierScorecardResponse;
}

export async function fetchMerchantSettings(merchantId = 'default'): Promise<MerchantSettings> {
  const res = await fetch(
    resolveApiUrl(`/api/v1/dashboard/settings?merchant_id=${encodeURIComponent(merchantId)}`),
    { headers: { Accept: 'application/json' } },
  );
  if (!res.ok) {
    throw new Error(`Settings request failed (${res.status})`);
  }
  return (await res.json()) as MerchantSettings;
}

export async function updateMerchantSettings(
  payload: MerchantSettingsUpdate,
): Promise<MerchantSettings> {
  const result = await postAction('/api/v1/dashboard/settings', { ...payload }, 'PUT');
  return result as unknown as MerchantSettings;
}

export async function downloadEvidencePack(orderId: string): Promise<string> {
  const res = await fetch(
    resolveApiUrl(`/api/v1/dashboard/evidence-pack/${encodeURIComponent(orderId)}?masked=true`),
    { headers: { Accept: 'application/json' } },
  );
  if (!res.ok) {
    throw new Error(`Evidence pack failed (${res.status})`);
  }
  const data = (await res.json()) as {
    ok: boolean;
    evidence_pack?: { integrity?: { sha256?: string } };
  };
  if (!data.ok || !data.evidence_pack) {
    throw new Error('Order evidence pack unavailable');
  }
  const blob = new Blob([JSON.stringify(data.evidence_pack, null, 2)], {
    type: 'application/json',
  });
  const url = URL.createObjectURL(blob);
  const safeOrderId = orderId.replace(/[^a-zA-Z0-9._-]/g, '_') || 'order';
  const a = document.createElement('a');
  a.href = url;
  a.download = `kavachwa-evidence-${safeOrderId}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return data.evidence_pack.integrity?.sha256 ?? '';
}

export function getStreamUrl(): string {
  return resolveApiUrl('/api/v1/dashboard/stream');
}
