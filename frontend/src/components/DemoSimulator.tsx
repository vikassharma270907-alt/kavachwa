import type { LucideIcon } from 'lucide-react';
import {
  BellRing,
  Camera,
  CheckCheck,
  Copy,
  CreditCard,
  FastForward,
  Loader2,
  MapPinOff,
  Mic,
  MessageSquareOff,
  PackageCheck,
  PhoneCall,
  Play,
  RotateCcw,
  ShieldAlert,
  ShieldX,
  Truck,
  UserX,
} from 'lucide-react';
import type { OrderRecord } from '../types';
import { formatInr, getRiskTierStyle, getStatusStyle, hasDuplicateFlag } from '../utils';

interface DemoSimulatorProps {
  orders: OrderRecord[];
  activeAction: string | null;
  demoRunning: boolean;
  onTrigger: (actionKey: string, endpoint: string, label: string) => void;
  onOpenOrder: (orderId: string) => void;
}

interface SimButton {
  key: string;
  endpoint: string;
  label: string;
  icon: LucideIcon;
  tone: string;
}

const S = '/api/v1/dashboard/simulate';

const GROUPS: Array<{ title: string; buttons: SimButton[] }> = [
  {
    title: 'Before dispatch',
    buttons: [
      { key: 'high-risk-cod', endpoint: `${S}/high-risk-cod`, label: 'High-risk COD order ₹1,899', icon: ShieldAlert, tone: 'text-[#F59E0B]' },
      { key: 'voice-note', endpoint: `${S}/buyer-voice-note`, label: 'Buyer sends Hinglish voice note', icon: Mic, tone: 'text-[#5EEAD4]' },
      { key: 'buyer-confirms', endpoint: `${S}/buyer-reply`, label: 'Buyer confirms order', icon: CheckCheck, tone: 'text-[#38BDF8]' },
      { key: 'razorpay-paid', endpoint: `${S}/razorpay-paid`, label: 'Buyer pays UPI (signed webhook)', icon: CreditCard, tone: 'text-[#10B981]' },
    ],
  },
  {
    title: 'Follow-ups',
    buttons: [
      { key: 'silent-buyer', endpoint: `${S}/silent-buyer`, label: 'Silent buyer order', icon: UserX, tone: 'text-[#F59E0B]' },
      { key: 'advance', endpoint: '/api/v1/dashboard/followups/advance?seconds=25', label: 'Fast-forward 25 s', icon: FastForward, tone: 'text-[#FCD34D]' },
      { key: 'voice-complete', endpoint: `${S}/voice-complete`, label: 'Voice AI call answered', icon: PhoneCall, tone: 'text-[#5EEAD4]' },
    ],
  },
  {
    title: 'Delivery',
    buttons: [
      { key: 'out-for-delivery', endpoint: `${S}/out-for-delivery`, label: 'Out-for-delivery ping', icon: BellRing, tone: 'text-[#38BDF8]' },
      { key: 'fake-ndr', endpoint: `${S}/fake-ndr`, label: 'Courier NDR, attempt 2', icon: Truck, tone: 'text-[#FB7185]' },
      { key: 'nobody-came', endpoint: `${S}/nobody-came`, label: 'Nobody came + call-log screenshot', icon: Camera, tone: 'text-[#FB7185]' },
      { key: 'delivered', endpoint: `${S}/delivered`, label: 'Courier delivered', icon: PackageCheck, tone: 'text-[#10B981]' },
    ],
  },
  {
    title: 'Guardrails',
    buttons: [
      { key: 'duplicate-cod', endpoint: `${S}/duplicate-cod`, label: 'Duplicate COD within 24 h', icon: Copy, tone: 'text-[#F43F5E]' },
      { key: 'opt-out', endpoint: `${S}/opt-out`, label: 'Buyer sends STOP', icon: MessageSquareOff, tone: 'text-[#94A3B8]' },
      { key: 'evidence-gate', endpoint: `${S}/evidence-gate-block`, label: 'Dispute without proof', icon: ShieldX, tone: 'text-[#F43F5E]' },
      { key: 'pincode-change', endpoint: `${S}/pincode-change`, label: 'Pincode change after dispatch', icon: MapPinOff, tone: 'text-[#F59E0B]' },
    ],
  },
];

export function DemoSimulator({ orders, activeAction, demoRunning, onTrigger, onOpenOrder }: DemoSimulatorProps) {
  const isBusy = Boolean(activeAction) || demoRunning;

  return (
    <aside className="flex flex-col gap-3 lg:min-h-0 lg:h-full">
      <div className="rounded-xl border border-borderSubtle bg-[#111827] p-3 flex flex-col gap-2.5 lg:min-h-0 lg:flex-[3]">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[13px] font-semibold text-[#F8FAFC]">Demo simulator</h2>
            <p className="text-[11px] text-[#94A3B8]">Real webhook and tool code paths, zero credits</p>
          </div>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onTrigger('reset', '/api/v1/dashboard/reset', 'Demo state reset')}
            className="inline-flex items-center gap-1 rounded-md border border-borderSubtle bg-[#162033] px-2 py-1 text-[11px] font-medium text-[#94A3B8] hover:text-[#F8FAFC] transition-colors disabled:opacity-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
          >
            {activeAction === 'reset' ? <Loader2 className="h-3 w-3 animate-spin" /> : <RotateCcw className="h-3 w-3" />}
            Reset
          </button>
        </div>

        <button
          type="button"
          disabled={isBusy}
          onClick={() => onTrigger('full-demo', `${S}/full-demo`, 'Full demo started')}
          className="w-full flex items-center justify-center gap-2 rounded-lg bg-[#10B981] hover:bg-[#059669] active:scale-[0.98] text-[#052E16] font-semibold text-[12.5px] py-2.5 px-3 transition-[background-color,transform] duration-150 disabled:opacity-65 disabled:cursor-not-allowed focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#F8FAFC]"
        >
          {activeAction === 'full-demo' || demoRunning ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>Running the demo…</span>
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5 fill-current" />
              <span>Run full demo (5 scenes)</span>
            </>
          )}
        </button>

        <div className="ops-scroll overflow-y-auto max-h-[320px] lg:max-h-none lg:min-h-0 flex flex-col gap-2.5 pr-0.5">
          {GROUPS.map((group) => (
            <div key={group.title} className="flex flex-col gap-1">
              <h3 className="text-[11px] font-medium text-[#64748B] px-0.5">{group.title}</h3>
              {group.buttons.map((btn) => {
                const Icon = btn.icon;
                const running = activeAction === btn.key;
                return (
                  <button
                    key={btn.key}
                    type="button"
                    disabled={isBusy}
                    onClick={() => onTrigger(btn.key, btn.endpoint, btn.label)}
                    className="w-full flex items-center gap-2 rounded-lg border border-borderSubtle bg-[#0F172A]/80 hover:bg-[#162033] px-2.5 py-1.5 text-left transition-colors disabled:opacity-55 disabled:cursor-not-allowed focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
                  >
                    {running ? (
                      <Loader2 className={`h-3.5 w-3.5 animate-spin shrink-0 ${btn.tone}`} />
                    ) : (
                      <Icon className={`h-3.5 w-3.5 shrink-0 ${btn.tone}`} strokeWidth={1.9} />
                    )}
                    <span className="text-[11.5px] font-medium text-[#E2E8F0] truncate">{btn.label}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-borderSubtle bg-[#111827] flex flex-col max-h-[280px] lg:max-h-none lg:min-h-0 lg:flex-[2] overflow-hidden">
        <div className="px-3 py-2 border-b border-borderSubtle flex items-center justify-between shrink-0">
          <h3 className="text-[12.5px] font-semibold text-[#F8FAFC]">Orders</h3>
          <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">{orders.length}</span>
        </div>
        <div className="ops-scroll overflow-y-auto flex-1 p-2 flex flex-col gap-1.5">
          {orders.length === 0 ? (
            <p className="m-auto px-3 text-center text-[11.5px] text-[#64748B]">
              Click <span className="text-[#10B981]">Run full demo</span> to stream a live COD and NDR story.
            </p>
          ) : (
            orders.map((order) => {
              const statusStyle = getStatusStyle(order.status);
              return (
                <button
                  key={order.id}
                  type="button"
                  onClick={() => onOpenOrder(order.id)}
                  title="Open the buyer journey"
                  className="text-left rounded-lg border border-borderSubtle bg-[#0F172A]/75 hover:bg-[#162033] px-2.5 py-1.5 flex flex-col gap-1 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11.5px] font-semibold text-[#F8FAFC] truncate">{order.id}</span>
                    <span className="font-mono text-[11.5px] text-[#E2E8F0] tabular-nums shrink-0">{formatInr(order.cod_amount_inr)}</span>
                  </div>
                  <div className="flex items-center justify-between gap-1.5 flex-wrap">
                    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium leading-none ${statusStyle.classes}`}>
                      {statusStyle.label}
                    </span>
                    <span className="flex items-center gap-1">
                      {hasDuplicateFlag(order.risk_reasons_json) && (
                        <span className="rounded border border-[#F43F5E]/35 bg-[#F43F5E]/15 px-1.5 py-0.5 text-[9.5px] font-mono text-[#FB7185] leading-none">
                          DUP
                        </span>
                      )}
                      {order.opted_out && (
                        <span className="rounded border border-borderSubtle px-1.5 py-0.5 text-[9.5px] font-mono text-[#94A3B8] leading-none">
                          STOP
                        </span>
                      )}
                      <span className={`rounded border px-1.5 py-0.5 text-[10px] font-mono tabular-nums leading-none ${getRiskTierStyle(order.rto_risk_tier)}`}>
                        {order.rto_risk_score} {order.rto_risk_tier}
                      </span>
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>
    </aside>
  );
}
