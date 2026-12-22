export type OrderStatus =
  | 'HOLD_PENDING_VERIFY'
  | 'CONFIRMED_COD'
  | 'PREPAID_CONVERTED'
  | 'CANCELLED_PRE_DISPATCH'
  | 'DISPATCHED'
  | 'NDR_ACTIVE'
  | 'REATTEMPT_SCHEDULED'
  | 'ESCALATED_HUMAN'
  | 'RTO_CONFIRMED'
  | string;

export type RiskTier = 'HIGH' | 'MEDIUM' | 'LOW' | string;

export type AuditChannel =
  | 'SYSTEM'
  | 'WHATSAPP_FLOW'
  | 'WHATSAPP_AI'
  | 'VISION_AI'
  | 'VOICE_AI'
  | 'RAZORPAY'
  | 'COURIER'
  | string;

export interface DashboardKpis {
  orders_screened: number;
  avoidable_freight_saved_inr: number;
  cod_to_upi_converted_pct: number;
  prepaid_converted_count: number;
  fake_ndrs_disputed: number;
  duplicate_cod_caught: number;
  proactive_pings_sent: number;
  active_holds: number;
  escalations_open: number;
}

export interface OrderRecord {
  id: string;
  customer_name: string;
  phone: string;
  item_summary: string;
  cod_amount_inr: number;
  address_raw: string;
  address_enriched?: string | null;
  landmark?: string | null;
  pincode: string;
  payment_mode: 'COD' | 'PREPAID_CONVERTED' | string;
  status: OrderStatus;
  rto_risk_score: number;
  rto_risk_tier: RiskTier;
  risk_reasons_json?: string | null;
  awb_code?: string | null;
  courier_name?: string | null;
  shiprocket_order_id?: string | null;
  shiprocket_shipment_id?: string | null;
  created_at: string;
  updated_at?: string | null;
}

export interface UpiLinkRecord {
  id: string;
  order_id: string;
  original_amount_inr: number;
  discount_inr: number;
  payable_amount_inr: number;
  short_url: string;
  status: 'CREATED' | 'PAID' | 'EXPIRED' | 'CANCELLED' | string;
  razorpay_payment_id?: string | null;
  created_at: string;
  paid_at?: string | null;
}

export interface NdrEventRecord {
  id: number;
  order_id: string;
  awb_code?: string | null;
  courier_name?: string | null;
  attempt_count: number;
  reason_code?: string | null;
  buyer_action?: string | null;
  reattempt_date?: string | null;
  fake_attempt_flagged: boolean;
  proof_type?: string | null;
  proof_summary?: string | null;
  courier_api_status?: string | null;
  dispute_ticket_id?: string | null;
  created_at: string;
}

export interface EscalationRecord {
  id: number;
  order_id: string;
  phone: string;
  trigger_category: string;
  summary_dossier: string;
  voice_recording_url?: string | null;
  status: 'OPEN' | 'RESOLVED' | string;
  created_at: string;
}

export interface AuditLogRecord {
  id: number;
  order_id?: string | null;
  phone?: string | null;
  channel: AuditChannel;
  step_name: string;
  decision_detail: string;
  payload_json?: string | null;
  rupees_saved_delta: number;
  created_at: string;
}

export interface PincodeHeatmapRow {
  prefix: string;
  region: string;
  orders: number;
  avg_risk: number;
  high_risk_count: number;
  is_high_risk_prefix: boolean;
}

export interface DashboardConfig {
  kipps_inbox_url?: string;
  razorpay_mock_mode?: boolean;
  mock_courier_mode?: boolean;
  upi_discount_inr?: number;
  upi_min_order_inr?: number;
  demo_wait_seconds?: number;
  [key: string]: unknown;
}

export interface DashboardState {
  kpis: DashboardKpis;
  orders: OrderRecord[];
  upi_links: UpiLinkRecord[];
  ndr_events: NdrEventRecord[];
  escalations: EscalationRecord[];
  audit_logs: AuditLogRecord[];
  pincode_heatmap: PincodeHeatmapRow[];
  config: DashboardConfig;
}

export interface SseUpdateEvent {
  type: string;
  log?: AuditLogRecord;
  state?: DashboardState;
  [key: string]: unknown;
}

export type ChannelFilter =
  | 'All'
  | 'Risk'
  | 'WhatsApp'
  | 'Vision'
  | 'Voice'
  | 'Razorpay'
  | 'Courier';
