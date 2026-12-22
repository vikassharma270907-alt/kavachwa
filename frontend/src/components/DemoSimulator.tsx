import {
  BellRing,
  Copy,
  CreditCard,
  Loader2,
  Mic,
  Play,
  RotateCcw,
  ShieldAlert,
  Truck,
} from 'lucide-react';
import type { OrderRecord } from '../types';
import { formatInr, getRiskTierStyle, getStatusStyle, hasDuplicateFlag } from '../utils';

interface DemoSimulatorProps {
  orders: OrderRecord[];
  activeAction: string | null;
  demoRunning: boolean;
  onTrigger: (actionKey: string, endpoint: string, label: string) => void;
}

const SIMULATOR_BUTTONS = [
  {
    key: 'high-risk-cod',
    endpoint: '/api/v1/dashboard/simulate/high-risk-cod',
    label: 'High-Risk COD Order ₹1,899',
    hint: 'Score 75/100 · Holds AWB',
    icon: ShieldAlert,
    accent: 'text-[#F59E0B] bg-[#F59E0B]/10 border-[#F59E0B]/25',
  },
  {
    key: 'duplicate-cod',
    endpoint: '/api/v1/dashboard/simulate/duplicate-cod',
    label: 'Duplicate COD Velocity',
    hint: '24h repeat · +30 penalty',
    icon: Copy,
    accent: 'text-[#F43F5E] bg-[#F43F5E]/10 border-[#F43F5E]/25',
  },
  {
    key: 'out-for-delivery',
    endpoint: '/api/v1/dashboard/simulate/out-for-delivery',
    label: 'Arriving Today Ping',
    hint: 'Proactive Utility template',
    icon: BellRing,
    accent: 'text-[#38BDF8] bg-[#38BDF8]/10 border-[#38BDF8]/25',
  },
  {
    key: 'fake-ndr',
    endpoint: '/api/v1/dashboard/simulate/fake-ndr',
    label: 'Courier Fake-NDR Attempt 2',
    hint: 'Vision AI proof dispute',
    icon: Truck,
    accent: 'text-[#FB7185] bg-[#F43F5E]/12 border-[#F43F5E]/30',
  },
  {
    key: 'razorpay-paid',
    endpoint: '/api/v1/dashboard/simulate/razorpay-paid',
    label: 'Razorpay UPI Paid',
    hint: 'Signed HMAC · ₹75 off',
    icon: CreditCard,
    accent: 'text-[#10B981] bg-[#10B981]/10 border-[#10B981]/25',
  },
  {
    key: 'voice-complete',
    endpoint: '/api/v1/dashboard/simulate/voice-complete',
    label: 'Voice AI Complete',
    hint: 'Hinglish audio + transcript',
    icon: Mic,
    accent: 'text-[#C4B5FD] bg-[#A78BFA]/10 border-[#A78BFA]/25',
  },
] as const;

export function DemoSimulator({
  orders,
  activeAction,
  demoRunning,
  onTrigger,
}: DemoSimulatorProps) {
  const isBusy = Boolean(activeAction) || demoRunning;

  return (
    <aside className="flex flex-col gap-3 min-h-0 h-full">
      {/* 1-Click Demo Simulator */}
      <div className="rounded-xl border border-borderSubtle bg-[#111827] p-3 flex flex-col gap-2.5 shrink-0">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F8FAFC]">
              1-Click Demo Simulator
            </h2>
            <p className="text-[11px] text-[#94A3B8]">Zero-credit local webhooks & mocks</p>
          </div>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onTrigger('reset', '/api/v1/dashboard/reset', 'Demo state reset')}
            className="inline-flex items-center gap-1 rounded-md border border-borderSubtle bg-[#162033] px-2 py-1 text-[11px] font-medium text-[#94A3B8] hover:text-[#F8FAFC] hover:border-slate-500/40 transition-colors disabled:opacity-50"
            title="Reset Demo State"
          >
            {activeAction === 'reset' ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <RotateCcw className="h-3 w-3" />
            )}
            Reset
          </button>
        </div>

        {/* Hero Full Demo Button */}
        <button
          type="button"
          disabled={isBusy}
          onClick={() =>
            onTrigger(
              'full-demo',
              '/api/v1/dashboard/simulate/full-demo',
              '6-step autonomous demo started',
            )
          }
          className="w-full flex items-center justify-center gap-2 rounded-lg bg-[#10B981] hover:bg-[#059669] active:bg-[#047857] text-[#052E16] font-semibold text-xs py-2.5 px-3 transition-colors shadow-sm disabled:opacity-65 disabled:cursor-not-allowed"
        >
          {activeAction === 'full-demo' || demoRunning ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>Running 6-Step Demo…</span>
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5 fill-current" />
              <span>Run Full 6-Step Demo</span>
            </>
          )}
        </button>

        {/* Individual Triggers */}
        <div className="grid grid-cols-1 gap-1.5">
          {SIMULATOR_BUTTONS.map((btn) => {
            const Icon = btn.icon;
            const runningThis = activeAction === btn.key;
            return (
              <button
                key={btn.key}
                type="button"
                disabled={isBusy}
                onClick={() => onTrigger(btn.key, btn.endpoint, btn.label)}
                className="group w-full flex items-center justify-between gap-2 rounded-lg border border-borderSubtle bg-[#0F172A]/80 hover:bg-[#162033] hover:border-slate-500/35 px-2.5 py-1.5 text-left transition-colors disabled:opacity-55 disabled:cursor-not-allowed"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className={`h-6 w-6 rounded-md border flex items-center justify-center shrink-0 ${btn.accent}`}
                  >
                    {runningThis ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Icon className="h-3 w-3" strokeWidth={1.9} />
                    )}
                  </span>
                  <div className="min-w-0">
                    <p className="text-[11.5px] font-medium text-[#E2E8F0] truncate leading-tight">
                      {btn.label}
                    </p>
                    <p className="text-[10px] text-[#64748B] truncate leading-tight mt-0.5">
                      {btn.hint}
                    </p>
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Active Orders Queue */}
      <div className="rounded-xl border border-borderSubtle bg-[#111827] flex flex-col min-h-0 flex-1 overflow-hidden">
        <div className="px-3 py-2 border-b border-borderSubtle flex items-center justify-between shrink-0">
          <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#F8FAFC]">
            Active Orders Queue
          </h3>
          <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">{orders.length}</span>
        </div>

        <div className="ops-scroll overflow-y-auto flex-1 p-2 flex flex-col gap-1.5">
          {orders.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center px-3 py-6 text-[#64748B]">
              <p className="text-xs font-medium text-[#94A3B8]">No orders queued</p>
              <p className="text-[11px] mt-1">
                Click <span className="text-[#10B981]">Run Full 6-Step Demo</span> to simulate live
                COD &amp; NDR triage.
              </p>
            </div>
          ) : (
            orders.map((order) => {
              const statusStyle = getStatusStyle(order.status);
              const isDuplicate = hasDuplicateFlag(order.risk_reasons_json);
              return (
                <div
                  key={order.id}
                  className="rounded-lg border border-borderSubtle bg-[#0F172A]/75 px-2.5 py-2 flex flex-col gap-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11.5px] font-semibold text-[#F8FAFC] truncate">
                      {order.id}
                    </span>
                    <span className="font-mono text-[11.5px] font-semibold text-[#E2E8F0] tabular-nums shrink-0">
                      {formatInr(order.cod_amount_inr)}
                    </span>
                  </div>

                  <div className="flex items-center justify-between gap-1.5 flex-wrap">
                    <span
                      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium leading-none ${statusStyle.classes}`}
                    >
                      {statusStyle.label}
                    </span>
                    <div className="flex items-center gap-1">
                      {isDuplicate && (
                        <span className="inline-flex items-center rounded border border-[#F43F5E]/35 bg-[#F43F5E]/15 px-1.5 py-0.5 text-[9.5px] font-mono font-semibold text-[#FB7185] leading-none">
                          DUP
                        </span>
                      )}
                      <span
                        className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-mono font-semibold tabular-nums leading-none ${getRiskTierStyle(
                          order.rto_risk_tier,
                        )}`}
                      >
                        {order.rto_risk_score} {order.rto_risk_tier}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </aside>
  );
}
