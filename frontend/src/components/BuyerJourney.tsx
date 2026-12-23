import { useEffect, useMemo, useState } from 'react';
import {
  BellRing,
  CheckCircle2,
  CircleDashed,
  Clock3,
  Contact,
  GitCommitHorizontal,
  ListTree,
  PhoneCall,
  XCircle,
} from 'lucide-react';
import type {
  AuditLogRecord,
  ConversationMessageRecord,
  CrmSyncEventRecord,
  DashboardState,
  FollowUpRecord,
  OrderRecord,
  StageTransitionRecord,
} from '../types';
import {
  FOLLOWUP_LABELS,
  formatCountdown,
  formatInr,
  formatTime,
  getDisplayChannel,
  getRiskTierStyle,
  getStatusStyle,
  parseObject,
  parseStringList,
  stageLabel,
} from '../utils';
import { WhatsAppPhone } from './WhatsAppPhone';

interface BuyerJourneyProps {
  state: DashboardState;
  selectedOrderId: string | null;
  onSelectOrder: (orderId: string) => void;
}

function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}

function OrderPicker({
  orders,
  selectedId,
  onSelect,
}: {
  orders: OrderRecord[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <aside className="rounded-xl border border-borderSubtle bg-[#111827] flex flex-col min-h-0 h-full overflow-hidden">
      <div className="px-3 py-2.5 border-b border-borderSubtle flex items-center justify-between">
        <h2 className="text-[13px] font-semibold text-[#F8FAFC]">Orders</h2>
        <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">{orders.length}</span>
      </div>
      <div className="ops-scroll overflow-y-auto flex-1 p-2 flex flex-col gap-1.5">
        {orders.length === 0 && (
          <p className="px-2 py-6 text-center text-[12px] text-[#64748B]">No orders yet. Run the demo.</p>
        )}
        {orders.map((o) => {
          const active = o.id === selectedId;
          const status = getStatusStyle(o.status);
          return (
            <button
              key={o.id}
              type="button"
              onClick={() => onSelect(o.id)}
              aria-pressed={active}
              className={`text-left rounded-lg border px-2.5 py-2 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8] ${
                active ? 'border-[#38BDF8]/50 bg-[#162033]' : 'border-borderSubtle bg-[#0F172A]/80 hover:bg-[#162033]/70'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[11.5px] font-semibold text-[#F8FAFC]">{o.id}</span>
                <span className="font-mono text-[11px] text-[#CBD5E1] tabular-nums">{formatInr(o.cod_amount_inr)}</span>
              </div>
              <div className="mt-0.5 text-[11.5px] text-[#CBD5E1] truncate">{o.customer_name}</div>
              <div className="mt-1 flex items-center justify-between gap-1.5">
                <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${status.classes}`}>{status.label}</span>
                <span className={`rounded border px-1.5 py-0.5 text-[10px] font-mono tabular-nums ${getRiskTierStyle(o.rto_risk_tier)}`}>
                  {o.rto_risk_score} {o.rto_risk_tier}
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </aside>
  );
}

function KippsContactCard({ order, event }: { order: OrderRecord | null; event: CrmSyncEventRecord | null }) {
  const tags = parseStringList(event?.tags_json).filter((t) => t !== 'kavachwa');
  const fields = parseObject(event?.custom_fields_json);
  const shown: Array<[string, string]> = [
    ['kavach_stage', 'Stage'],
    ['kavach_risk_score', 'Risk score'],
    ['kavach_payment_mode', 'Payment'],
    ['kavach_awb', 'AWB'],
    ['kavach_followups_sent', 'Follow-ups sent'],
    ['kavach_last_event', 'Last event'],
  ];
  const statusText =
    event?.status === 'SYNCED'
      ? 'Synced to Kipps'
      : event?.status === 'RECORDED'
        ? 'Recorded (mock mode)'
        : event?.status ?? '—';

  return (
    <section data-shot="contact" className="rounded-xl border border-borderSubtle bg-[#111827] p-3 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Contact className="h-4 w-4 text-[#E2E8F0]" />
          <h3 className="text-[13px] font-semibold text-[#F8FAFC]">Kipps contact</h3>
        </div>
        <span className="rounded border border-borderSubtle bg-[#162033] px-1.5 py-0.5 text-[10px] font-mono text-[#CBD5E1]">
          {statusText}
        </span>
      </div>
      {!order || !event ? (
        <p className="text-[12px] text-[#64748B]">The contact upsert appears here after the first stage change.</p>
      ) : (
        <>
          <div className="flex items-center justify-between text-[12px]">
            <span className="text-[#E2E8F0] font-medium">{order.customer_name}</span>
            <span className="font-mono text-[11px] text-[#94A3B8]">{event.phone_masked}</span>
          </div>
          <div className="flex flex-wrap gap-1">
            {tags.map((t, i) => (
              <span
                key={`${i}-${t}`}
                className={`rounded-full border px-2 py-0.5 text-[10.5px] font-mono ${
                  t === 'needs-human'
                    ? 'border-[#F43F5E]/40 bg-[#F43F5E]/12 text-[#FDA4AF]'
                    : t.startsWith('stage-')
                      ? 'border-[#38BDF8]/40 bg-[#38BDF8]/12 text-[#7DD3FC]'
                      : 'border-borderSubtle bg-[#0F172A] text-[#CBD5E1]'
                }`}
              >
                {t}
              </span>
            ))}
          </div>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11.5px]">
            {shown.map(([key, label]) => (
              <div key={key} className="flex items-baseline justify-between gap-2 border-b border-borderSubtle/60 py-0.5">
                <dt className="text-[#94A3B8]">{label}</dt>
                <dd className="font-mono text-[#E2E8F0] tabular-nums truncate max-w-[60%] text-right">
                  {key === 'kavach_stage' ? stageLabel(String(fields[key] ?? '')) : String(fields[key] ?? '—') || '—'}
                </dd>
              </div>
            ))}
          </dl>
          {event.assignee && (
            <p className="text-[11px] text-[#FDA4AF]">Assigned to a human agent in Kipps Inbox.</p>
          )}
        </>
      )}
    </section>
  );
}

function StageTimeline({ transitions }: { transitions: StageTransitionRecord[] }) {
  return (
    <section data-shot="stages" className="rounded-xl border border-borderSubtle bg-[#111827] p-3 flex flex-col gap-2 min-h-0">
      <div className="flex items-center gap-2">
        <GitCommitHorizontal className="h-4 w-4 text-[#38BDF8]" />
        <h3 className="text-[13px] font-semibold text-[#F8FAFC]">Stage changes</h3>
        <span className="ml-auto font-mono text-[11px] text-[#94A3B8] tabular-nums">{transitions.length}</span>
      </div>
      {transitions.length === 0 ? (
        <p className="text-[12px] text-[#64748B]">No stage changes yet.</p>
      ) : (
        <ol className="flex flex-col gap-1.5">
          {transitions.map((t, i) => (
            <li key={t.id} className="flex items-start gap-2 text-[11.5px]">
              <span
                className={`mt-1 h-2 w-2 rounded-full shrink-0 ${
                  i === transitions.length - 1 ? 'bg-[#38BDF8]' : 'bg-[#475569]'
                }`}
              />
              <div className="min-w-0 flex-1">
                <div className="text-[#E2E8F0]">
                  {stageLabel(t.from_stage)} <span className="text-[#64748B]">→</span>{' '}
                  <span className="font-medium text-[#F8FAFC]">{stageLabel(t.to_stage)}</span>
                </div>
                <div className="font-mono text-[10px] text-[#64748B] truncate">{t.trigger}</div>
              </div>
              <span className="font-mono text-[10px] text-[#64748B] tabular-nums shrink-0">{formatTime(t.created_at)}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function followUpNote(f: FollowUpRecord): string {
  if (f.detail) return f.detail;
  // The SLA check stores the escalation id in `reason`.
  if (f.kind === 'ESCALATION_SLA') return `Alerts ops if ESC-${f.reason} is still open at the deadline`;
  return f.reason;
}

const ACRONYMS = new Set(['ndr', 'upi', 'ai', 'cod', 'sla', 'crm', 'awb', 'ofd', 'rto', 'hmac', 'esc']);

/** FAKE_NDR_DISPUTED -> "Fake NDR disputed"; FOLLOWUP_* -> "Follow-up ...". */
function humanizeStep(step: string): string {
  const words = step
    .toLowerCase()
    .split('_')
    .filter(Boolean)
    .map((w) => (w === 'followup' ? 'follow-up' : ACRONYMS.has(w) ? w.toUpperCase() : w));
  const text = words.join(' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function OrderTimeline({ logs }: { logs: AuditLogRecord[] }) {
  return (
    <section data-shot="decisions" className="rounded-xl border border-borderSubtle bg-[#111827] p-3 flex flex-col gap-2 min-h-0">
      <div className="flex items-center gap-2">
        <ListTree className="h-4 w-4 text-[#94A3B8]" aria-hidden="true" />
        <h3 className="text-[13px] font-semibold text-[#F8FAFC]">Decisions for this order</h3>
        <span className="ml-auto font-mono text-[11px] text-[#94A3B8] tabular-nums">{logs.length}</span>
      </div>
      {logs.length === 0 ? (
        <p className="text-[12px] text-[#64748B]">Every decision the agent takes for this buyer is listed here.</p>
      ) : (
        <ol className="flex flex-col">
          {logs.map((log) => {
            const channel = getDisplayChannel(log);
            return (
              <li key={log.id} className="flex items-start gap-2 border-b border-borderSubtle/60 py-1.5 last:border-b-0">
                <span className={`mt-1.5 h-1.5 w-1.5 rounded-full shrink-0 ${channel.dot}`} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline gap-2">
                    <span className="text-[11.5px] font-medium text-[#E2E8F0]">{humanizeStep(log.step_name)}</span>
                    {log.rupees_saved_delta > 0 && (
                      <span className="font-mono text-[10.5px] text-[#34D399] tabular-nums">+{formatInr(log.rupees_saved_delta)}</span>
                    )}
                    <span className="ml-auto font-mono text-[10px] text-[#64748B] tabular-nums shrink-0">
                      {formatTime(log.created_at)}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#94A3B8] leading-snug line-clamp-2">{log.decision_detail}</p>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

function FollowUpList({ followups, now }: { followups: FollowUpRecord[]; now: number }) {
  const icon = (f: FollowUpRecord) => {
    if (f.status === 'SENT') return <CheckCircle2 className="h-3.5 w-3.5 text-[#34D399]" />;
    if (f.status === 'CANCELLED' || f.status === 'SKIPPED') return <XCircle className="h-3.5 w-3.5 text-[#64748B]" />;
    if (f.kind.includes('VOICE')) return <PhoneCall className="h-3.5 w-3.5 text-[#5EEAD4]" />;
    if (f.status === 'RUNNING') return <CircleDashed className="h-3.5 w-3.5 text-[#FCD34D]" />;
    return <Clock3 className="h-3.5 w-3.5 text-[#FCD34D]" />;
  };
  return (
    <section data-shot="followups" className="rounded-xl border border-borderSubtle bg-[#111827] p-3 flex flex-col gap-2 min-h-0">
      <div className="flex items-center gap-2">
        <BellRing className="h-4 w-4 text-[#FCD34D]" />
        <h3 className="text-[13px] font-semibold text-[#F8FAFC]">Automated follow-ups</h3>
        <span className="ml-auto font-mono text-[11px] text-[#94A3B8] tabular-nums">
          {followups.filter((f) => f.status === 'SENT').length} sent
        </span>
      </div>
      {followups.length === 0 ? (
        <p className="text-[12px] text-[#64748B]">Follow-ups are scheduled when an order is held for verification.</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {followups.map((f) => (
            <li key={f.id} className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-1.5">
              <div className="flex items-center gap-2 text-[11.5px]">
                {icon(f)}
                <span className="text-[#E2E8F0] font-medium">{FOLLOWUP_LABELS[f.kind] ?? f.kind}</span>
                <span
                  className={`ml-auto font-mono text-[10.5px] tabular-nums ${
                    f.status === 'SCHEDULED' ? 'text-[#FCD34D]' : f.status === 'SENT' ? 'text-[#34D399]' : 'text-[#64748B]'
                  }`}
                >
                  {f.status === 'SCHEDULED' ? formatCountdown(f.due_at, now) : f.status.toLowerCase()}
                </span>
              </div>
              {followUpNote(f) && (
                <p className="mt-0.5 pl-5 text-[10.5px] text-[#64748B] leading-snug">{followUpNote(f)}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function BuyerJourney({ state, selectedOrderId, onSelectOrder }: BuyerJourneyProps) {
  const now = useNow();
  const order = useMemo(
    () => state.orders.find((o) => o.id === selectedOrderId) ?? state.orders[0] ?? null,
    [state.orders, selectedOrderId],
  );
  const orderId = order?.id ?? null;

  const messages = useMemo<ConversationMessageRecord[]>(
    () => state.conversation.filter((m) => m.order_id === orderId).sort((a, b) => a.id - b.id),
    [state.conversation, orderId],
  );
  const transitions = useMemo(
    () => state.stage_transitions.filter((t) => t.order_id === orderId).sort((a, b) => a.id - b.id),
    [state.stage_transitions, orderId],
  );
  const followups = useMemo(
    () => state.followups.filter((f) => f.order_id === orderId),
    [state.followups, orderId],
  );
  const latestCrm = useMemo(
    () => state.crm_events.filter((c) => c.order_id === orderId).sort((a, b) => b.id - a.id)[0] ?? null,
    [state.crm_events, orderId],
  );
  const orderLogs = useMemo(
    () =>
      state.audit_logs
        .filter((l) => l.order_id === orderId && l.channel !== 'KIPPS_CRM')
        .sort((a, b) => b.id - a.id),
    [state.audit_logs, orderId],
  );

  return (
    <div className="lg:h-full lg:min-h-0 grid grid-cols-12 gap-3 content-start items-stretch">
      <div className="col-span-12 md:col-span-3 xl:col-span-2 h-[220px] lg:h-full lg:min-h-0">
        <OrderPicker orders={state.orders} selectedId={orderId} onSelect={onSelectOrder} />
      </div>
      <div className="col-span-12 md:col-span-5 xl:col-span-4 h-[520px] lg:h-full lg:min-h-0">
        <WhatsAppPhone
          order={order}
          messages={messages}
          demoAudioAvailable={state.config?.demo_call_recording_available === true}
        />
      </div>
      <div className="col-span-12 md:col-span-4 xl:col-span-6 lg:min-h-0 lg:h-full ops-scroll lg:overflow-y-auto flex flex-col gap-3 pr-0.5">
        <KippsContactCard order={order} event={latestCrm} />
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
          <StageTimeline transitions={transitions} />
          <FollowUpList followups={followups} now={now} />
        </div>
        <OrderTimeline logs={orderLogs} />
      </div>
    </div>
  );
}
