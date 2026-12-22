import type { DashboardState } from './types';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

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

export async function postAction(
  path: string,
  body?: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const res = await fetch(resolveApiUrl(path), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string; message?: string };
      detail = data.detail || data.message || detail;
    } catch {
      // keep default status text
    }
    throw new Error(detail);
  }
  try {
    return (await res.json()) as Record<string, unknown>;
  } catch {
    return { ok: true };
  }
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
  const a = document.createElement('a');
  a.href = url;
  a.download = `kavachwa-evidence-${orderId}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return data.evidence_pack.integrity?.sha256 ?? '';
}

export function getStreamUrl(): string {
  return resolveApiUrl('/api/v1/dashboard/stream');
}
