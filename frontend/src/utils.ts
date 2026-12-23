import type { AuditLogRecord, ChannelFilter } from './types';

const inrFormatter = new Intl.NumberFormat('en-IN', {
  maximumFractionDigits: 0,
});

const inrCompactFormatter = new Intl.NumberFormat('en-IN', {
  maximumFractionDigits: 2,
});

export function formatInr(amount: number): string {
  const safe = Number.isFinite(amount) ? Math.round(amount) : 0;
  return `₹${inrFormatter.format(safe)}`;
}

export function formatInrLakhs(amount: number): string {
  if (!Number.isFinite(amount)) return '₹0';
  if (Math.abs(amount) >= 100000) {
    return `₹${inrCompactFormatter.format(amount / 100000)}L`;
  }
  return formatInr(amount);
}

export function formatTime(iso?: string | null): string {
  if (!iso) return '--:--:--';
  const normalized = iso.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 19) || iso;
  return d.toLocaleTimeString('en-IN', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function parseJsonSafe(raw?: string | null): unknown {
  if (!raw) return null;
  if (typeof raw !== 'string') return raw;
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

export function parseRiskReasons(raw?: string | null): string[] {
  const parsed = parseJsonSafe(raw);
  if (Array.isArray(parsed)) {
    return parsed.filter((x): x is string => typeof x === 'string');
  }
  if (typeof parsed === 'string' && parsed.trim()) {
    return [parsed];
  }
  return [];
}

export function hasDuplicateFlag(raw?: string | null): boolean {
  const reasons = parseRiskReasons(raw);
  return reasons.some((r) => /duplicate|velocity|24h/i.test(r));
}

export function getDisplayChannel(log: AuditLogRecord): {
  label: string;
  classes: string;
  dot: string;
  filterKey: Exclude<ChannelFilter, 'All'>;
} {
  const ch = (log.channel || 'SYSTEM').toUpperCase();
  const step = (log.step_name || '').toUpperCase();

  if (ch === 'WHATSAPP_FLOW') {
    return {
      label: 'WHATSAPP_FLOW',
      classes: 'bg-[#38BDF8]/12 text-[#38BDF8] border-[#38BDF8]/30',
      dot: 'bg-[#38BDF8]',
      filterKey: 'WhatsApp',
    };
  }
  if (ch === 'WHATSAPP_AI') {
    return {
      label: 'WHATSAPP_AI',
      classes: 'bg-[#38BDF8]/15 text-[#7DD3FC] border-[#38BDF8]/35',
      dot: 'bg-[#7DD3FC]',
      filterKey: 'WhatsApp',
    };
  }
  if (ch === 'VISION_AI') {
    return {
      label: 'VISION_AI',
      classes: 'bg-[#F43F5E]/12 text-[#FB7185] border-[#F43F5E]/30',
      dot: 'bg-[#F43F5E]',
      filterKey: 'Vision',
    };
  }
  if (ch === 'VOICE_AI') {
    return {
      label: 'VOICE_AI',
      classes: 'bg-[#2DD4BF]/12 text-[#5EEAD4] border-[#2DD4BF]/30',
      dot: 'bg-[#2DD4BF]',
      filterKey: 'Voice',
    };
  }
  if (ch === 'KIPPS_CRM') {
    return {
      label: 'KIPPS_CRM',
      classes: 'bg-[#E2E8F0]/10 text-[#E2E8F0] border-[#E2E8F0]/25',
      dot: 'bg-[#E2E8F0]',
      filterKey: 'Kipps CRM',
    };
  }
  if (ch === 'FOLLOW_UP') {
    return {
      label: 'FOLLOW_UP',
      classes: 'bg-[#F59E0B]/12 text-[#FCD34D] border-[#F59E0B]/30',
      dot: 'bg-[#FCD34D]',
      filterKey: 'Follow-ups',
    };
  }
  if (ch === 'RAZORPAY') {
    return {
      label: 'RAZORPAY',
      classes: 'bg-[#10B981]/12 text-[#34D399] border-[#10B981]/30',
      dot: 'bg-[#10B981]',
      filterKey: 'Razorpay',
    };
  }
  if (ch === 'COURIER') {
    return {
      label: 'COURIER',
      classes: 'bg-[#F59E0B]/12 text-[#FBBF24] border-[#F59E0B]/30',
      dot: 'bg-[#F59E0B]',
      filterKey: 'Courier',
    };
  }

  const isRisk = /RISK|SCREEN|SCORE|DUPLICATE|HOLD|CANCEL|ORDER_CREATED|VELOCITY/.test(step);
  return {
    label: isRisk ? 'RISK ENGINE' : 'SYSTEM',
    classes: 'bg-slate-400/10 text-slate-300 border-slate-400/25',
    dot: isRisk ? 'bg-[#F59E0B]' : 'bg-slate-400',
    filterKey: 'Risk',
  };
}

export function extractDisputeId(
  sources: Array<string | null | undefined>,
  payloads: Array<unknown>,
): string | null {
  for (const p of payloads) {
    if (p && typeof p === 'object') {
      const obj = p as Record<string, unknown>;
      for (const key of ['dispute_ticket_id', 'dispute_id', 'ticket_id']) {
        const val = obj[key];
        if (typeof val === 'string' && val.trim() && !val.startsWith('ESC-')) {
          return val.trim();
        }
      }
      if (obj.courier_response && typeof obj.courier_response === 'object') {
        const nested = obj.courier_response as Record<string, unknown>;
        if (typeof nested.dispute_ticket_id === 'string' && nested.dispute_ticket_id.trim()) {
          return nested.dispute_ticket_id.trim();
        }
      }
    }
  }
  for (const s of sources) {
    if (!s) continue;
    const match = s.match(/(?:DISP|NDR-DISP|TICKET|DR)[-_][A-Z0-9-]{4,}/i);
    if (match) return match[0];
  }
  return null;
}

export function extractVoiceTranscript(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null;
  const obj = payload as Record<string, unknown>;
  if (typeof obj.transcript === 'string' && obj.transcript.trim()) {
    return obj.transcript.trim();
  }
  if (obj.user_data && typeof obj.user_data === 'object') {
    const ud = obj.user_data as Record<string, unknown>;
    if (typeof ud.transcript === 'string' && ud.transcript.trim()) {
      return ud.transcript.trim();
    }
  }
  return null;
}

export function getStatusStyle(status: string): { label: string; classes: string } {
  const s = (status || '').toUpperCase();
  switch (s) {
    case 'HOLD_PENDING_VERIFY':
      return {
        label: 'HOLD · VERIFY',
        classes: 'bg-[#F59E0B]/12 text-[#FBBF24] border-[#F59E0B]/30',
      };
    case 'CONFIRMED_COD':
      return {
        label: 'COD CONFIRMED',
        classes: 'bg-[#38BDF8]/12 text-[#38BDF8] border-[#38BDF8]/30',
      };
    case 'PREPAID_CONVERTED':
      return {
        label: 'PREPAID UPI',
        classes: 'bg-[#10B981]/14 text-[#34D399] border-[#10B981]/30',
      };
    case 'CANCELLED_PRE_DISPATCH':
      return {
        label: 'CANCELLED · SAVED',
        classes: 'bg-[#10B981]/10 text-[#6EE7B7] border-[#10B981]/25',
      };
    case 'DISPATCHED':
      return {
        label: 'DISPATCHED',
        classes: 'bg-[#38BDF8]/10 text-[#7DD3FC] border-[#38BDF8]/25',
      };
    case 'NDR_ACTIVE':
      return {
        label: 'NDR ACTIVE',
        classes: 'bg-[#F43F5E]/12 text-[#FB7185] border-[#F43F5E]/30',
      };
    case 'REATTEMPT_SCHEDULED':
      return {
        label: 'REATTEMPT SET',
        classes: 'bg-[#38BDF8]/12 text-[#38BDF8] border-[#38BDF8]/30',
      };
    case 'ESCALATED_HUMAN':
      return {
        label: 'ESCALATED',
        classes: 'bg-[#F43F5E]/18 text-[#FDA4AF] border-[#F43F5E]/40',
      };
    case 'RTO_CONFIRMED':
      return {
        label: 'RTO',
        classes: 'bg-slate-500/15 text-slate-300 border-slate-400/30',
      };
    case 'DELIVERED':
      return {
        label: 'DELIVERED',
        classes: 'bg-[#10B981]/14 text-[#34D399] border-[#10B981]/30',
      };
    case 'NEW':
      return {
        label: 'NEW',
        classes: 'bg-slate-500/10 text-slate-300 border-slate-400/20',
      };
    default:
      return {
        label: s || 'UNKNOWN',
        classes: 'bg-slate-500/10 text-slate-300 border-slate-400/20',
      };
  }
}

export const STAGE_LABELS: Record<string, string> = {
  new_order: 'New order',
  verification_pending: 'Verification pending',
  cod_confirmed: 'COD confirmed',
  prepaid_converted: 'Prepaid (UPI)',
  cancelled_pre_dispatch: 'Cancelled before dispatch',
  in_transit: 'In transit',
  delivery_failed: 'Delivery failed',
  reattempt_scheduled: 'Reattempt scheduled',
  human_review: 'Human review',
  delivered: 'Delivered',
  returned_rto: 'Returned (RTO)',
};

export function stageLabel(stage?: string | null): string {
  if (!stage) return 'New order';
  return STAGE_LABELS[stage] ?? stage.replace(/_/g, ' ');
}

export const FOLLOWUP_LABELS: Record<string, string> = {
  COD_REMINDER: 'WhatsApp reminder',
  VOICE_FALLBACK: 'Voice AI fallback call',
  HOLD_EXPIRY: 'Hold expiry → human',
  NDR_NUDGE: 'NDR reminder',
  NDR_VOICE_FALLBACK: 'NDR voice call',
  FEEDBACK_REQUEST: 'Delivery feedback',
  ESCALATION_SLA: 'Escalation SLA check',
};

/**
 * Allow only http(s) URLs or same-origin relative paths (reject protocol-relative
 * `//`, `javascript:`, `data:`, etc.).
 */
export function isSafeMediaOrRelativeUrl(url: string): boolean {
  const trimmed = url.trim();
  if (!trimmed) return false;
  if (trimmed.startsWith('/') && !trimmed.startsWith('//')) return true;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

/** Allow only http(s) external links, returning `fallback` otherwise. */
export function safeExternalUrl(url: string | null | undefined, fallback = 'https://app.kipps.ai/inbox'): string {
  if (!url) return fallback;
  const trimmed = url.trim();
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') return trimmed;
  } catch {
    // fall through
  }
  return fallback;
}

/**
 * Simulated Voice AI calls point at the backend's demo-audio endpoint. Only show a
 * player for them when a real recording is bundled; live Kipps recordings always play.
 */
export function playableRecordingUrl(url: string | null | undefined, demoAudioAvailable: boolean): string | null {
  if (!url || !isSafeMediaOrRelativeUrl(url)) return null;
  const trimmed = url.trim();
  if (trimmed.includes('/dashboard/demo-audio.wav') && !demoAudioAvailable) return null;
  return trimmed;
}

export function parseIso(iso?: string | null): number {
  if (!iso) return Number.NaN;
  const normalized = iso.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  return new Date(normalized).getTime();
}

/** "in 0:42", "2m 05s ago" style countdown relative to `nowMs`. */
export function formatCountdown(iso: string | null | undefined, nowMs: number): string {
  const target = parseIso(iso);
  if (Number.isNaN(target)) return '';
  const diff = Math.round((target - nowMs) / 1000);
  const abs = Math.abs(diff);
  const minutes = Math.floor(abs / 60);
  const seconds = abs % 60;
  const text = minutes >= 60
    ? `${Math.floor(minutes / 60)}h ${minutes % 60}m`
    : `${minutes}:${String(seconds).padStart(2, '0')}`;
  return diff >= 0 ? `in ${text}` : `${text} ago`;
}

export function parseStringList(raw?: string | null): string[] {
  const parsed = parseJsonSafe(raw);
  return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : [];
}

export function parseObject(raw?: string | null): Record<string, unknown> {
  const parsed = parseJsonSafe(raw);
  return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
    ? (parsed as Record<string, unknown>)
    : {};
}

export function getRiskTierStyle(tier: string): string {
  const t = (tier || '').toUpperCase();
  if (t === 'HIGH') return 'bg-[#F43F5E]/15 text-[#FB7185] border-[#F43F5E]/35';
  if (t === 'MEDIUM') return 'bg-[#F59E0B]/14 text-[#FBBF24] border-[#F59E0B]/30';
  return 'bg-[#10B981]/12 text-[#34D399] border-[#10B981]/30';
}
