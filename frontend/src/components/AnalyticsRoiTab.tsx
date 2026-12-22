import { useEffect, useMemo, useState } from 'react';
import { BarChart3, BookOpen, Calculator, Lock, MapPin, Truck, Wallet } from 'lucide-react';
import { resolveApiUrl } from '../api';
import type { CourierScoreRow, DashboardKpis, PincodeHeatmapRow } from '../types';
import { formatInr, formatInrLakhs } from '../utils';

interface GuardrailsTelemetry {
  evidence_gate_blocks: number;
  pincode_changes_blocked: number;
  duplicate_cod_caught: number;
  hmac_payments_verified: number;
  discount_cap_inr: number;
  rto_direct_loss_inr: number;
  dpdp_masking_enabled: boolean;
  sunday_auto_shift_enabled: boolean;
}

interface AnalyticsRoiTabProps {
  heatmap: PincodeHeatmapRow[];
  courierScorecard: CourierScoreRow[];
  kpis: DashboardKpis;
}

// Unit economics used by the calculator. Sources are listed in docs/BLUEPRINT.md.
const RTO_DIRECT_LOSS_INR = 215; // forward + reverse freight + packaging per returned parcel
const RTO_CAC_ADJUSTED_INR = 695; // direct loss plus the acquisition cost of the lost sale
const UPI_DISCOUNT_INR = 75;
const UPI_TAKE_RATE = 0.22; // share of COD orders assumed to accept the UPI offer
const VERIFY_COST_INR = 0.73; // utility template + AI turns per verified COD order
const MANUAL_CALL_COST_INR = 15; // cost of one manual verification call

const REFERENCE_CORRIDORS: PincodeHeatmapRow[] = [
  { prefix: '22', region: 'Lucknow / Central UP', orders: 420, avg_risk: 76, high_risk_count: 298, is_high_risk_prefix: true },
  { prefix: '80', region: 'Patna / Bihar', orders: 315, avg_risk: 74, high_risk_count: 214, is_high_risk_prefix: true },
  { prefix: '20', region: 'Noida / West UP', orders: 380, avg_risk: 68, high_risk_count: 196, is_high_risk_prefix: true },
  { prefix: '30', region: 'Jaipur / Rajasthan', orders: 290, avg_risk: 61, high_risk_count: 142, is_high_risk_prefix: true },
  { prefix: '45', region: 'Indore / MP', orders: 245, avg_risk: 58, high_risk_count: 108, is_high_risk_prefix: true },
  { prefix: '56', region: 'Bengaluru Metro', orders: 510, avg_risk: 24, high_risk_count: 34, is_high_risk_prefix: false },
];

function riskTone(avgRisk: number): { bar: string; text: string } {
  if (avgRisk >= 65) return { bar: 'bg-[#F43F5E]', text: 'text-[#FB7185]' };
  if (avgRisk >= 35) return { bar: 'bg-[#F59E0B]', text: 'text-[#FBBF24]' };
  return { bar: 'bg-[#10B981]', text: 'text-[#34D399]' };
}

function Bar({ fraction, color, height = 'h-2' }: { fraction: number; color: string; height?: string }) {
  const clamped = Math.min(1, Math.max(0.02, fraction));
  return (
    <div className={`${height} w-full rounded-full bg-[#1E293B] overflow-hidden`}>
      <div className={`bar-fill h-full w-full rounded-full ${color}`} style={{ transform: `scaleX(${clamped})` }} />
    </div>
  );
}

function Slider({
  label,
  value,
  display,
  min,
  max,
  step,
  minLabel,
  maxLabel,
  onChange,
}: {
  label: string;
  value: number;
  display: string;
  min: number;
  max: number;
  step: number;
  minLabel: string;
  maxLabel: string;
  onChange: (v: number) => void;
}) {
  const id = `slider-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;
  return (
    <div>
      <div className="flex items-center justify-between text-xs mb-1.5">
        <label htmlFor={id} className="text-[#CBD5E1] font-medium">
          {label}
        </label>
        <span className="font-mono font-semibold text-[#F8FAFC] tabular-nums">{display}</span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="ops-slider bg-[#1E293B]"
      />
      <div className="flex justify-between text-[10px] font-mono text-[#64748B] mt-1 tabular-nums">
        <span>{minLabel}</span>
        <span>{maxLabel}</span>
      </div>
    </div>
  );
}

export function AnalyticsRoiTab({ heatmap, courierScorecard, kpis }: AnalyticsRoiTabProps) {
  const [showReference, setShowReference] = useState(true);
  const [monthlyOrders, setMonthlyOrders] = useState(10000);
  const [codSharePct, setCodSharePct] = useState(65);
  const [aovInr, setAovInr] = useState(1500);
  const [rtoReductionPp, setRtoReductionPp] = useState(12);
  const [guardrails, setGuardrails] = useState<GuardrailsTelemetry | null>(null);

  useEffect(() => {
    let active = true;
    fetch(resolveApiUrl('/api/v1/dashboard/guardrails'), { headers: { Accept: 'application/json' } })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { ok?: boolean; guardrails?: GuardrailsTelemetry } | null) => {
        if (active && data?.ok && data.guardrails) setGuardrails(data.guardrails);
      })
      .catch(() => {
        // Telemetry is optional; the panel shows zeros without it.
      });
    return () => {
      active = false;
    };
  }, [kpis.orders_screened, kpis.fake_ndrs_disputed, kpis.escalations_open]);

  const hasLiveData = heatmap.length > 0;
  const rows = useMemo(() => {
    const source = hasLiveData ? heatmap : showReference ? REFERENCE_CORRIDORS : [];
    return [...source].sort((a, b) => b.avg_risk - a.avg_risk);
  }, [hasLiveData, heatmap, showReference]);

  const economics = useMemo(() => {
    const codOrders = Math.round(monthlyOrders * (codSharePct / 100));
    const preventedUnits = Math.round(codOrders * (rtoReductionPp / 100));
    const freightSaved = preventedUnits * RTO_DIRECT_LOSS_INR;
    const cacAdjustedSaved = preventedUnits * RTO_CAC_ADJUSTED_INR;
    const upiOrders = Math.round(codOrders * UPI_TAKE_RATE);
    const discountCost = upiOrders * UPI_DISCOUNT_INR;
    const messagingCost = Math.round(codOrders * VERIFY_COST_INR);
    const callsAvoided = codOrders * MANUAL_CALL_COST_INR;
    return {
      codOrders,
      preventedUnits,
      freightSaved,
      cacAdjustedSaved,
      upiOrders,
      discountCost,
      messagingCost,
      callsAvoided,
      netDirect: freightSaved + callsAvoided - discountCost - messagingCost,
      // Conservative: the CAC-adjusted view leaves out the manual-call saving.
      netCacAdjusted: cacAdjustedSaved - discountCost - messagingCost,
      gmvProtected: preventedUnits * aovInr,
    };
  }, [monthlyOrders, codSharePct, aovInr, rtoReductionPp]);

  const bridge = [
    { label: 'CAC-adjusted returns avoided', value: economics.cacAdjustedSaved, color: 'bg-[#38BDF8]' },
    { label: 'Freight saved + calls avoided', value: economics.freightSaved + economics.callsAvoided, color: 'bg-[#10B981]' },
    { label: 'UPI discounts', value: economics.discountCost, color: 'bg-[#F59E0B]' },
    { label: 'WhatsApp + AI spend', value: economics.messagingCost, color: 'bg-[#F43F5E]' },
  ];
  const bridgeMax = Math.max(...bridge.map((b) => b.value), 1);
  const courierMax = Math.max(...courierScorecard.map((c) => c.ndrs), 1);

  return (
    <div className="ops-scroll overflow-y-auto h-full pr-1 grid grid-cols-12 gap-4 pb-2">
      <div className="col-span-12 lg:col-span-5 flex flex-col gap-4 min-h-0">
        <section className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3">
          <div className="flex items-center gap-2">
            <Wallet className="h-4 w-4 text-[#10B981]" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#F8FAFC]">This session</h2>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3">
              <p className="text-[11px] text-[#94A3B8]">Freight saved, realized</p>
              <p className="mt-1 font-mono text-xl font-semibold text-[#10B981] tabular-nums">
                {formatInr(kpis.avoidable_freight_saved_inr)}
              </p>
              <p className="mt-1 text-[10.5px] text-[#64748B] leading-snug">
                ₹215 per pre-dispatch cancel and per delivery after an NDR rescue
              </p>
            </div>
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3">
              <p className="text-[11px] text-[#94A3B8]">Expected, from UPI conversions</p>
              <p className="mt-1 font-mono text-xl font-semibold text-[#38BDF8] tabular-nums">
                {formatInr(kpis.expected_freight_protected_inr)}
              </p>
              <p className="mt-1 text-[10.5px] text-[#64748B] leading-snug">
                ₹215 × (COD return risk of the tier − 2.5% prepaid risk)
              </p>
            </div>
          </div>
          <div className="grid grid-cols-3 gap-2 text-[11px] tabular-nums">
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2">
              <div className="text-[#94A3B8]">Follow-ups sent</div>
              <div className="font-mono font-semibold text-[#F8FAFC]">{kpis.followups_sent}</div>
            </div>
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2">
              <div className="text-[#94A3B8]">Stage changes</div>
              <div className="font-mono font-semibold text-[#F8FAFC]">{kpis.stage_changes}</div>
            </div>
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2">
              <div className="text-[#94A3B8]">Contact upserts</div>
              <div className="font-mono font-semibold text-[#F8FAFC]">{kpis.crm_upserts}</div>
            </div>
          </div>
        </section>

        <section className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <MapPin className="h-4 w-4 text-[#F59E0B]" aria-hidden="true" />
                <h2 className="text-sm font-semibold text-[#F8FAFC]">Pincode risk</h2>
              </div>
              <p className="text-[11.5px] text-[#94A3B8] mt-0.5">
                {hasLiveData
                  ? 'Average risk score of the COD orders screened in this session.'
                  : 'No orders screened yet. Showing illustrative reference corridors.'}
              </p>
            </div>
            {!hasLiveData && (
              <button
                type="button"
                onClick={() => setShowReference((p) => !p)}
                className="shrink-0 rounded-md border border-borderSubtle bg-[#162033] px-2.5 py-1 text-[11px] font-medium text-[#CBD5E1] hover:border-[#38BDF8]/40 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
              >
                {showReference ? 'Hide reference' : 'Show reference'}
              </button>
            )}
          </div>

          {rows.length === 0 ? (
            <div className="rounded-lg border border-dashed border-borderSubtle py-10 text-center text-xs text-[#64748B]">
              Run the full demo from the control tower to fill this panel.
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              {rows.map((row) => {
                const tone = riskTone(row.avg_risk);
                return (
                  <div key={row.prefix} className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-3 py-2">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-mono font-semibold text-[#F8FAFC] bg-[#162033] border border-borderSubtle rounded px-1.5 py-0.5 text-[10.5px]">
                          {row.prefix}xxxx
                        </span>
                        <span className="text-[#CBD5E1] truncate">{row.region}</span>
                        {row.is_high_risk_prefix && (
                          <span className="rounded border border-[#F43F5E]/30 bg-[#F43F5E]/12 px-1.5 py-0.5 text-[10px] text-[#FB7185] shrink-0">
                            High-return corridor
                          </span>
                        )}
                      </div>
                      <span className={`font-mono font-semibold tabular-nums shrink-0 ${tone.text}`}>
                        {Math.round(row.avg_risk)}/100
                      </span>
                    </div>
                    <div className="mt-2">
                      <Bar fraction={row.avg_risk / 100} color={tone.bar} />
                    </div>
                    <div className="mt-1.5 flex items-center justify-between text-[10.5px] font-mono text-[#64748B] tabular-nums">
                      <span>
                        {row.orders} {row.orders === 1 ? 'order' : 'orders'}
                      </span>
                      <span>{row.high_risk_count} high-risk</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3">
          <div className="flex items-center gap-2">
            <Truck className="h-4 w-4 text-[#FB7185]" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#F8FAFC]">Courier NDR scorecard</h2>
          </div>
          {courierScorecard.length === 0 ? (
            <p className="text-[12px] text-[#64748B]">NDRs per courier appear here once a delivery fails.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {courierScorecard.map((row) => (
                <li key={row.courier} className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-3 py-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-[#E2E8F0]">{row.courier}</span>
                    <span className="font-mono tabular-nums text-[#CBD5E1]">
                      {row.ndrs} {row.ndrs === 1 ? 'NDR' : 'NDRs'} ·{' '}
                      <span className="text-[#FB7185]">{row.fake_disputed} disputed as fake</span>
                    </span>
                  </div>
                  <div className="mt-2">
                    <Bar fraction={row.ndrs / courierMax} color="bg-[#FB7185]" height="h-1.5" />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-[#F8FAFC]">Guardrails enforced in code</h2>
            </div>
            <span className="rounded-full border border-[#10B981]/30 bg-[#10B981]/12 px-2 py-0.5 text-[10.5px] text-[#34D399]">
              {guardrails?.dpdp_masking_enabled === false ? 'PII masking off' : 'PII masking on'}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 text-[11px] tabular-nums">
            {[
              ['Disputes blocked for missing proof', guardrails?.evidence_gate_blocks ?? 0, 'text-[#FBBF24]'],
              ['Post-dispatch pincode changes blocked', guardrails?.pincode_changes_blocked ?? 0, 'text-[#FB7185]'],
              ['Duplicate COD orders caught', guardrails?.duplicate_cod_caught ?? 0, 'text-[#38BDF8]'],
              ['Signed payment webhooks verified', guardrails?.hmac_payments_verified ?? 0, 'text-[#10B981]'],
            ].map(([label, value, tone]) => (
              <div
                key={String(label)}
                className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2 flex items-center justify-between gap-2"
              >
                <span className="text-[#94A3B8] leading-snug">{label}</span>
                <span className={`font-mono font-semibold ${tone}`}>{value}</span>
              </div>
            ))}
          </div>
          <p className="text-[10.5px] text-[#64748B]">
            UPI discount capped at ₹{guardrails?.discount_cap_inr ?? 150}, below the ₹
            {guardrails?.rto_direct_loss_inr ?? RTO_DIRECT_LOSS_INR} cost of a return. Sunday reattempts move to Monday.
          </p>
        </section>
      </div>

      <section className="col-span-12 lg:col-span-7 rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Calculator className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-[#F8FAFC]">Merchant ROI model</h2>
            </div>
            <p className="text-[11.5px] text-[#94A3B8] mt-0.5">
              A model, not a measurement. Change the assumptions to match your store.
            </p>
          </div>
          <span className="hidden sm:inline-flex items-center rounded border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-2 py-0.5 text-[11px] font-mono text-[#7DD3FC] tabular-nums">
            {economics.codOrders.toLocaleString('en-IN')} COD orders / month
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3.5">
          <Slider
            label="Monthly orders"
            value={monthlyOrders}
            display={monthlyOrders.toLocaleString('en-IN')}
            min={1000}
            max={100000}
            step={1000}
            minLabel="1,000"
            maxLabel="1,00,000"
            onChange={setMonthlyOrders}
          />
          <Slider
            label="COD share"
            value={codSharePct}
            display={`${codSharePct}%`}
            min={20}
            max={90}
            step={1}
            minLabel="20%"
            maxLabel="90%"
            onChange={setCodSharePct}
          />
          <Slider
            label="Average order value"
            value={aovInr}
            display={formatInr(aovInr)}
            min={500}
            max={5000}
            step={100}
            minLabel="₹500"
            maxLabel="₹5,000"
            onChange={setAovInr}
          />
          <Slider
            label="COD return reduction"
            value={rtoReductionPp}
            display={`${rtoReductionPp} pp`}
            min={5}
            max={20}
            step={1}
            minLabel="5 pp"
            maxLabel="20 pp"
            onChange={setRtoReductionPp}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="rounded-xl border border-[#10B981]/30 bg-[#10B981]/10 p-3.5">
            <p className="text-[11.5px] font-medium text-[#6EE7B7]">Net direct cash, per month</p>
            <p className="mt-1.5 text-3xl font-semibold text-[#10B981] font-mono tabular-nums leading-none">
              {formatInrLakhs(economics.netDirect)}
            </p>
            <p className="mt-1.5 text-[10.5px] text-[#94A3B8] font-mono tabular-nums">
              freight saved + calls avoided − discounts − messaging
            </p>
          </div>
          <div className="rounded-xl border border-[#38BDF8]/30 bg-[#38BDF8]/10 p-3.5">
            <p className="text-[11.5px] font-medium text-[#7DD3FC]">Net CAC-adjusted margin, per month</p>
            <p className="mt-1.5 text-3xl font-semibold text-[#38BDF8] font-mono tabular-nums leading-none">
              {formatInrLakhs(economics.netCacAdjusted)}
            </p>
            <p className="mt-1.5 text-[10.5px] text-[#94A3B8] font-mono tabular-nums">
              ₹695 per avoided return − discounts − messaging
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
          {[
            ['Returns avoided', `${economics.preventedUnits.toLocaleString('en-IN')} / month`, `${formatInrLakhs(economics.gmvProtected)} of GMV`, 'text-[#F8FAFC]'],
            ['Freight saved', formatInr(economics.freightSaved), '₹215 × returns avoided', 'text-[#10B981]'],
            ['CAC-adjusted saving', formatInr(economics.cacAdjustedSaved), '₹695 × returns avoided', 'text-[#38BDF8]'],
            ['UPI discounts', `−${formatInr(economics.discountCost)}`, `${economics.upiOrders.toLocaleString('en-IN')} orders × ₹75 (22% take rate)`, 'text-[#FBBF24]'],
            ['WhatsApp + AI spend', `−${formatInr(economics.messagingCost)}`, '₹0.73 per verified COD order', 'text-[#FBBF24]'],
            ['Manual calls avoided', `+${formatInr(economics.callsAvoided)}`, '₹15 per call, if every COD order is called today', 'text-[#34D399]'],
          ].map(([label, value, note, tone]) => (
            <div key={label} className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
              <p className="text-[11px] text-[#94A3B8]">{label}</p>
              <p className={`mt-1 font-mono text-base font-semibold tabular-nums ${tone}`}>{value}</p>
              <p className="text-[10px] font-mono text-[#64748B] tabular-nums leading-snug">{note}</p>
            </div>
          ))}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3.5 flex flex-col gap-2.5">
          <div className="flex items-center gap-1.5 text-xs font-medium text-[#E2E8F0]">
            <BarChart3 className="h-3.5 w-3.5 text-[#10B981]" aria-hidden="true" />
            Monthly value against cost
          </div>
          {bridge.map((row) => (
            <div key={row.label} className="grid grid-cols-12 items-center gap-2 text-[11px]">
              <span className="col-span-5 sm:col-span-4 text-[#CBD5E1] truncate">{row.label}</span>
              <div className="col-span-5 sm:col-span-6">
                <Bar fraction={row.value / bridgeMax} color={row.color} height="h-2.5" />
              </div>
              <span className="col-span-2 text-right font-mono font-semibold text-[#F8FAFC] tabular-nums">
                {formatInrLakhs(row.value)}
              </span>
            </div>
          ))}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3.5 flex flex-col gap-2">
          <div className="flex items-center gap-1.5 text-xs font-medium text-[#E2E8F0]">
            <BookOpen className="h-3.5 w-3.5 text-[#94A3B8]" aria-hidden="true" />
            Published reference points (vendor-reported, not KavachWA results)
          </div>
          <ul className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 text-[11px] text-[#94A3B8] leading-snug">
            <li>COD return rate 25–40%, prepaid under 2.5%</li>
            <li>One 60-day D2C case study: RTO 34.2% → 19.1%, prepaid 26% → 44%</li>
            <li>After a failed delivery, return odds rise from 20% to 46% to 89% by attempt 3</li>
            <li>Meta utility message ₹0.115 vs marketing ₹0.8631</li>
          </ul>
        </div>
      </section>
    </div>
  );
}
