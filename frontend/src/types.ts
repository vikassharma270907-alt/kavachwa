export type OrderStatus =
  | 'NEW'
  | 'HOLD_PENDING_VERIFY'
  | 'CONFIRMED_COD'
  | 'PREPAID_CONVERTED'
  | 'CANCELLED_PRE_DISPATCH'
  | 'DISPATCHED'
  | 'NDR_ACTIVE'
  | 'REATTEMPT_SCHEDULED'
  | 'ESCALATED_HUMAN'
  | 'DELIVERED'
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
  | 'KIPPS_CRM'
  | 'FOLLOW_UP'
  | string;

export interface DashboardKpis {
  orders_screened: number;
  avoidable_freight_saved_inr: number;
  expected_freight_protected_inr: number;
  cod_to_upi_converted_pct: number;
  prepaid_converted_count: number;
  fake_ndrs_disputed: number;
  duplicate_cod_caught: number;
  proactive_pings_sent: number;
  active_holds: number;
  escalations_open: number;
  followups_sent: number;
  followups_scheduled: number;
  followups_cancelled: number;
  stage_changes: number;
  crm_upserts: number;
  opted_out: number;
  verification_holds_total?: number;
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
  crm_stage?: string;
  opted_out?: boolean;
  preferred_language?: string;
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

export interface HandoffBrief {
  headline?: string;
  category?: string;
  priority?: string;
  sla_due_at?: string;
  customer?: { name?: string; phone_masked?: string; language?: string };
  order?: Record<string, unknown>;
  ai_actions_taken?: string[];
  guardrails_triggered?: string[];
  evidence?: Record<string, unknown>;
  timeline?: Array<{ at?: string; channel?: string; step?: string; detail?: string }>;
  recommended_action?: string;
  default_resolution?: string;
  default_resolution_label?: string;
}

export interface EscalationRecord {
  id: number;
  order_id: string;
  phone: string;
  trigger_category: string;
  summary_dossier: string;
  voice_recording_url?: string | null;
  status: 'OPEN' | 'RESOLVED' | string;
  priority?: string;
  sla_due_at?: string | null;
  sla_breached?: boolean;
  handoff_brief_json?: string;
  resolution_action?: string | null;
  resolved_at?: string | null;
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

export interface StageTransitionRecord {
  id: number;
  order_id: string;
  from_stage: string;
  to_stage: string;
  trigger: string;
  created_at: string;
}

export interface FollowUpRecord {
  id: number;
  order_id: string;
  phone: string;
  kind: string;
  channel: string;
  due_at: string;
  status: 'SCHEDULED' | 'RUNNING' | 'SENT' | 'CANCELLED' | 'SKIPPED' | string;
  attempt: number;
  reason: string;
  detail: string;
  created_at: string;
  completed_at?: string | null;
}

export interface ConversationMessageRecord {
  id: number;
  order_id: string;
  phone: string;
  direction: 'OUTBOUND' | 'INBOUND' | 'SYSTEM' | string;
  sender: 'TEMPLATE' | 'AI_AGENT' | 'BUYER' | 'VOICE_AI' | 'HUMAN_AGENT' | 'SYSTEM' | string;
  kind: 'template' | 'text' | 'buttons' | 'voice_note' | 'image' | 'payment_link' | 'call' | 'handoff' | string;
  body: string;
  meta_json: string;
  created_at: string;
}

export interface CrmSyncEventRecord {
  id: number;
  order_id: string;
  phone_masked: string;
  mode: 'mock' | 'live' | string;
  operation: string;
  stage: string;
  trigger: string;
  tags_json: string;
  custom_fields_json: string;
  assignee?: string | null;
  status: 'RECORDED' | 'PENDING' | 'SYNCED' | 'FAILED' | 'SKIPPED' | string;
  http_status?: number | null;
  error?: string | null;
  kipps_contact_id?: string | null;
  created_at: string;
}

export interface ComplianceItem {
  key: string;
  label: string;
  met: boolean;
  evidence: string;
}

export interface ComplianceSummary {
  met: number;
  total: number;
  items: ComplianceItem[];
}

export interface PincodeHeatmapRow {
  prefix: string;
  region: string;
  orders: number;
  avg_risk: number;
  high_risk_count: number;
  is_high_risk_prefix: boolean;
}

export interface CourierScoreRow {
  courier: string;
  ndrs: number;
  fake_disputed: number;
}

export interface HoldoutGroupStats {
  total: number;
  returned_rto: number;
  delivered: number;
  rto_rate: number;
}

export interface HoldoutResponse {
  holdout_pct: number;
  min_sample_per_group: number;
  control: HoldoutGroupStats;
  treatment: HoldoutGroupStats;
  lift_pp: number | null;
  has_enough_data: boolean;
  status: 'measured' | 'not enough data' | string;
  note: string;
}

export interface CourierScorecardItem {
  courier: string;
  shipments: number;
  fake_ndr_with_evidence: number;
  fake_ndr_rate: number;
  has_enough_sample: boolean;
  alert: boolean;
}

export interface CourierScorecardResponse {
  min_sample: number;
  alert_threshold: number;
  couriers: CourierScorecardItem[];
}

export interface MerchantSettings {
  merchant_id: string;
  upi_discount_inr: number;
  hold_window_minutes: number;
  sla_p1_minutes: number;
  sla_p2_minutes: number;
  sla_p3_minutes: number;
  holdout_pct: number;
  updated_at?: string | null;
}

export type MerchantSettingsUpdate = Omit<MerchantSettings, 'updated_at'>;

export interface DashboardConfig {
  kipps_inbox_url?: string;
  razorpay_mock_mode?: boolean;
  mock_courier_mode?: boolean;
  kipps_crm_mode?: string;
  upi_discount_inr?: number;
  upi_min_order_inr?: number;
  demo_wait_seconds?: number;
  demo_call_recording_available?: boolean;
  followup_cadence_seconds?: { reminder: number; voice: number; expiry: number };
  [key: string]: unknown;
}

export interface DashboardState {
  kpis: DashboardKpis;
  orders: OrderRecord[];
  upi_links: UpiLinkRecord[];
  ndr_events: NdrEventRecord[];
  escalations: EscalationRecord[];
  audit_logs: AuditLogRecord[];
  stage_transitions: StageTransitionRecord[];
  followups: FollowUpRecord[];
  conversation: ConversationMessageRecord[];
  crm_events: CrmSyncEventRecord[];
  pincode_heatmap: PincodeHeatmapRow[];
  courier_scorecard: CourierScoreRow[];
  compliance: ComplianceSummary;
  server_time?: string;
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
  | 'Courier'
  | 'Kipps CRM'
  | 'Follow-ups';
