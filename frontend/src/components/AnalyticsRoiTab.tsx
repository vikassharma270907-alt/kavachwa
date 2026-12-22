import { useEffect, useMemo, useState } from 'react';
import { Award, BarChart3, Calculator, Lock, MapPin, ShieldCheck } from 'lucide-react';
import { resolveApiUrl } from '../api';
import type { PincodeHeatmapRow } from '../types';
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
}

const BASELINE_PINCODE_PREVIEW: PincodeHeatmapRow[] = [
  { prefix: '22', region: 'Lucknow / Central UP', orders: 420, avg_risk: 76, high_risk_count: 298, is_high_risk_prefix: true },
  { prefix: '80', region: 'Patna / Bihar', orders: 315, avg_risk: 74, high_risk_count: 214, is_high_risk_prefix: true },
  { prefix: '20', region: 'Noida / West UP', orders: 380, avg_risk: 68, high_risk_count: 196, is_high_risk_prefix: true },
  { prefix: '30', region: 'Jaipur / Rajasthan', orders: 290, avg_risk: 61, high_risk_count: 142, is_high_risk_prefix: true },
  { prefix: '45', region: 'Indore / MP', orders: 245, avg_risk: 58, high_risk_count: 108, is_high_risk_prefix: true },
  { prefix: '56', region: 'Bengaluru Metro', orders: 510, avg_risk: 24, high_risk_count: 34, is_high_risk_prefix: false },
];

export function AnalyticsRoiTab({ heatmap }: AnalyticsRoiTabProps) {
  const [showPreview, setShowPreview] = useState(true);
  const [monthlyOrders, setMonthlyOrders] = useState(10000);
  const [codSharePct, setCodSharePct] = useState(65);
  const [aovInr, setAovInr] = useState(1500);
  const [rtoReductionPp, setRtoReductionPp] = useState(12);
  const [guardrails, setGuardrails] = useState<GuardrailsTelemetry | null>(null);

  useEffect(() => {
    let active = true;
    fetch(resolveApiUrl('/api/v1/dashboard/guardrails'), {
      headers: { Accept: 'application/json' },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { ok?: boolean; guardrails?: GuardrailsTelemetry } | null) => {
        if (active && data?.ok && data.guardrails) {
          setGuardrails(data.guardrails);
        }
      })
      .catch(() => {
        // Non-blocking telemetry panel
      });
    return () => {
      active = false;
    };
  }, [heatmap]);

  const hasLiveData = heatmap.length > 0;
  const activeRows = hasLiveData ? heatmap : showPreview ? BASELINE_PINCODE_PREVIEW : [];
  const sortedRows = useMemo(
    () => [...activeRows].sort((a, b) => b.avg_risk - a.avg_risk),
    [activeRows],
  );

  // Blueprint exact Unit Economics math
  const economics = useMemo(() => {
    const codOrders = Math.round(monthlyOrders * (codSharePct / 100));
    const preventedUnits = Math.round(codOrders * (rtoReductionPp / 100));
    const directFreightSavings = preventedUnits * 215; // ₹215 direct freight + packaging
    const fullCacUplift = preventedUnits * 695; // ₹695 CAC-adjusted unit cost
    const upiConvertedOrders = Math.round(codOrders * 0.22); // 22% COD -> UPI
    const discountCost = upiConvertedOrders * 75; // ₹75 instant discount (< ₹215 guardrail)
    const metaUtilitySpend = Math.round(codOrders * 0.73); // ₹0.73/verification (incl. ₹0.115/msg Meta Utility)
    const manualCallingPayroll = codOrders * 15; // ₹15/COD manual call payroll avoided
    const netDirectCashSurplus =
      directFreightSavings + manualCallingPayroll - discountCost - metaUtilitySpend;
    const netCacMarginUplift =
      fullCacUplift + manualCallingPayroll - discountCost - metaUtilitySpend;
    const gmvSaved = preventedUnits * aovInr;

    // 86.7% cheaper vs Marketing rate card
    const marketingCost = codOrders * 0.8631;
    const utilityCost = codOrders * 0.115;

    return {
      codOrders,
      preventedUnits,
      directFreightSavings,
      fullCacUplift,
      upiConvertedOrders,
      discountCost,
      metaUtilitySpend,
      manualCallingPayroll,
      netDirectCashSurplus,
      netCacMarginUplift,
      gmvSaved,
      marketingCost,
      utilityCost,
    };
  }, [monthlyOrders, codSharePct, aovInr, rtoReductionPp]);

  const maxBridge = Math.max(
    economics.fullCacUplift,
    economics.netCacMarginUplift,
    economics.directFreightSavings,
    1,
  );

  return (
    <div className="ops-scroll overflow-y-auto h-full pr-1 grid grid-cols-12 gap-4 pb-2">
      {/* LEFT: Pincode Risk Heatmap + Benchmark */}
      <div className="col-span-12 lg:col-span-5 flex flex-col gap-4 min-h-0">
        <section className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <MapPin className="h-4 w-4 text-[#F59E0B]" />
                <h2 className="text-sm font-semibold text-[#F8FAFC]">Pincode Risk Breakdown</h2>
              </div>
              <p className="text-[11.5px] text-[#94A3B8] mt-0.5">
                {hasLiveData
                  ? 'Live risk telemetry aggregated from screened COD orders.'
                  : 'Database is currently empty — previewing Indian high-RTO corridors.'}
              </p>
            </div>
            {!hasLiveData && (
              <button
                type="button"
                onClick={() => setShowPreview((p) => !p)}
                className="shrink-0 rounded-md border border-borderSubtle bg-[#162033] px-2.5 py-1 text-[10.5px] font-medium text-[#CBD5E1] hover:border-[#38BDF8]/40 transition-colors"
              >
                {showPreview ? 'Hide Preview' : 'Show Preview'}
              </button>
            )}
          </div>

          {!hasLiveData && !showPreview ? (
            <div className="rounded-lg border border-dashed border-borderSubtle py-10 text-center text-xs text-[#64748B]">
              Run the 6-step simulator on the Control Tower tab to populate live pincode cohorts.
            </div>
          ) : (
            <div className="flex flex-col gap-2.5">
              {sortedRows.map((row) => {
                const barWidth = Math.min(100, Math.max(4, Math.round(row.avg_risk)));
                const barColor =
                  row.avg_risk >= 65
                    ? 'bg-[#F43F5E]'
                    : row.avg_risk >= 35
                      ? 'bg-[#F59E0B]'
                      : 'bg-[#10B981]';
                const textColor =
                  row.avg_risk >= 65
                    ? 'text-[#FB7185]'
                    : row.avg_risk >= 35
                      ? 'text-[#FBBF24]'
                      : 'text-[#34D399]';

                return (
                  <div
                    key={row.prefix}
                    className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-3 py-2"
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-mono font-semibold text-[#F8FAFC] bg-[#162033] border border-borderSubtle rounded px-1.5 py-0.5 text-[10.5px]">
                          {row.prefix}xxxx
                        </span>
                        <span className="text-[#CBD5E1] truncate">{row.region}</span>
                        {row.is_high_risk_prefix && (
                          <span className="rounded border border-[#F43F5E]/30 bg-[#F43F5E]/12 px-1 py-0.5 text-[9px] font-mono text-[#FB7185] shrink-0">
                            HIGH-RTO
                          </span>
                        )}
                      </div>
                      <span className={`font-mono font-semibold tabular-nums shrink-0 ${textColor}`}>
                        {Math.round(row.avg_risk)}/100
                      </span>
                    </div>

                    <div className="mt-2 h-2 w-full rounded-full bg-[#1E293B] overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                        style={{ width: `${barWidth}%` }}
                      />
                    </div>

                    <div className="mt-1.5 flex items-center justify-between text-[10.5px] font-mono text-[#64748B] tabular-nums">
                      <span>{row.orders} orders</span>
                      <span>{row.high_risk_count} high-risk flags</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {!hasLiveData && showPreview && (
            <p className="text-[10.5px] font-mono text-[#64748B]">
              * Baseline Tier-2/3 India corridor reference shown until live orders are screened.
            </p>
          )}
        </section>

        {/* Verified 60-Day Benchmark Card */}
        <section className="rounded-xl border border-[#10B981]/25 bg-[#111827] p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Award className="h-4 w-4 text-[#10B981]" />
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F8FAFC]">
                Verified 60-Day D2C Benchmark
              </h3>
            </div>
            <span className="rounded-full border border-[#10B981]/30 bg-[#10B981]/12 px-2 py-0.5 text-[10px] font-mono text-[#34D399]">
              Delhi NCR Footwear
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3">
              <p className="text-[10.5px] uppercase tracking-wider text-[#94A3B8]">RTO Rate</p>
              <p className="mt-1 font-mono text-lg font-semibold text-[#F8FAFC] tabular-nums">
                34.2% <span className="text-[#64748B]">→</span>{' '}
                <span className="text-[#10B981]">19.1%</span>
              </p>
              <p className="text-[10.5px] text-[#34D399] font-mono mt-0.5">-15.1 pp reduction</p>
            </div>

            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3">
              <p className="text-[10.5px] uppercase tracking-wider text-[#94A3B8]">Prepaid Share</p>
              <p className="mt-1 font-mono text-lg font-semibold text-[#F8FAFC] tabular-nums">
                26% <span className="text-[#64748B]">→</span>{' '}
                <span className="text-[#38BDF8]">44%</span>
              </p>
              <p className="text-[10.5px] text-[#7DD3FC] font-mono mt-0.5">+18 pp UPI lift</p>
            </div>
          </div>

          <div className="flex items-center gap-2 text-[11px] text-[#94A3B8]">
            <ShieldCheck className="h-3.5 w-3.5 text-[#10B981] shrink-0" />
            <span>
              Meta Utility rate card (<span className="font-mono text-[#E2E8F0]">₹0.115/msg</span>)
              is <span className="font-mono text-[#10B981]">86.7% cheaper</span> than Marketing
              templates (<span className="font-mono text-[#94A3B8]">₹0.8631/msg</span>).
            </span>
          </div>
        </section>

        {/* Live Machine-Enforced Guardrails Card */}
        <section className="rounded-xl border border-[#38BDF8]/25 bg-[#111827] p-4 flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-[#38BDF8]" />
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[#F8FAFC]">
                Machine-Enforced Guardrails
              </h3>
            </div>
            <span className="rounded-full border border-[#10B981]/30 bg-[#10B981]/12 px-2 py-0.5 text-[10px] font-mono text-[#34D399]">
              {guardrails?.dpdp_masking_enabled === false ? 'DPDP OFF' : 'DPDP ON'}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 text-[11px] font-mono tabular-nums">
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2 flex items-center justify-between">
              <span className="text-[#94A3B8]">Evidence Blocks</span>
              <span className="text-[#FBBF24] font-semibold">
                {guardrails?.evidence_gate_blocks ?? 0}
              </span>
            </div>
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2 flex items-center justify-between">
              <span className="text-[#94A3B8]">Pincode Blocks</span>
              <span className="text-[#FB7185] font-semibold">
                {guardrails?.pincode_changes_blocked ?? 0}
              </span>
            </div>
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2 flex items-center justify-between">
              <span className="text-[#94A3B8]">Duplicates Caught</span>
              <span className="text-[#38BDF8] font-semibold">
                {guardrails?.duplicate_cod_caught ?? 0}
              </span>
            </div>
            <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-2.5 py-2 flex items-center justify-between">
              <span className="text-[#94A3B8]">HMAC Verified</span>
              <span className="text-[#10B981] font-semibold">
                {guardrails?.hmac_payments_verified ?? 0}
              </span>
            </div>
          </div>
          <p className="text-[10.5px] text-[#64748B]">
            Discount cap ≤ ₹{guardrails?.discount_cap_inr ?? 150} (&lt; ₹
            {guardrails?.rto_direct_loss_inr ?? 215} RTO cost) · Sunday→Monday reattempt shift active
          </p>
        </section>
      </div>

      {/* RIGHT: Interactive Merchant ROI Calculator */}
      <section className="col-span-12 lg:col-span-7 rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Calculator className="h-4 w-4 text-[#38BDF8]" />
              <h2 className="text-sm font-semibold text-[#F8FAFC]">
                Interactive Merchant ROI Calculator
              </h2>
            </div>
            <p className="text-[11.5px] text-[#94A3B8] mt-0.5">
              Blueprint unit economics with strict ₹75 UPI discount cap (&lt; ₹215 freight loss).
            </p>
          </div>
          <span className="hidden sm:inline-flex items-center rounded border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-2 py-0.5 text-[10.5px] font-mono text-[#7DD3FC] tabular-nums">
            {economics.codOrders.toLocaleString('en-IN')} COD / mo
          </span>
        </div>

        {/* Sliders */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3.5">
          <div>
            <div className="flex items-center justify-between text-xs mb-1.5">
              <span className="text-[#CBD5E1] font-medium">Monthly Orders</span>
              <span className="font-mono font-semibold text-[#F8FAFC] tabular-nums">
                {monthlyOrders.toLocaleString('en-IN')}
              </span>
            </div>
            <input
              type="range"
              min={1000}
              max={100000}
              step={1000}
              value={monthlyOrders}
              onChange={(e) => setMonthlyOrders(Number(e.target.value))}
              className="ops-slider bg-[#1E293B]"
            />
            <div className="flex justify-between text-[10px] font-mono text-[#64748B] mt-1">
              <span>1,000</span>
              <span>1,00,000</span>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-xs mb-1.5">
              <span className="text-[#CBD5E1] font-medium">COD Share %</span>
              <span className="font-mono font-semibold text-[#F8FAFC] tabular-nums">
                {codSharePct}%
              </span>
            </div>
            <input
              type="range"
              min={20}
              max={90}
              step={1}
              value={codSharePct}
              onChange={(e) => setCodSharePct(Number(e.target.value))}
              className="ops-slider bg-[#1E293B]"
            />
            <div className="flex justify-between text-[10px] font-mono text-[#64748B] mt-1">
              <span>20%</span>
              <span>90%</span>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-xs mb-1.5">
              <span className="text-[#CBD5E1] font-medium">Average Order Value (AOV)</span>
              <span className="font-mono font-semibold text-[#F8FAFC] tabular-nums">
                {formatInr(aovInr)}
              </span>
            </div>
            <input
              type="range"
              min={500}
              max={5000}
              step={100}
              value={aovInr}
              onChange={(e) => setAovInr(Number(e.target.value))}
              className="ops-slider bg-[#1E293B]"
            />
            <div className="flex justify-between text-[10px] font-mono text-[#64748B] mt-1">
              <span>₹500</span>
              <span>₹5,000</span>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-xs mb-1.5">
              <span className="text-[#CBD5E1] font-medium">Assumed RTO Reduction</span>
              <span className="font-mono font-semibold text-[#10B981] tabular-nums">
                {rtoReductionPp} pp
              </span>
            </div>
            <input
              type="range"
              min={5}
              max={20}
              step={1}
              value={rtoReductionPp}
              onChange={(e) => setRtoReductionPp(Number(e.target.value))}
              className="ops-slider bg-[#1E293B]"
            />
            <div className="flex justify-between text-[10px] font-mono text-[#64748B] mt-1">
              <span>5 pp</span>
              <span>20 pp</span>
            </div>
          </div>
        </div>

        {/* Hero Net Outputs */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="rounded-xl border border-[#10B981]/30 bg-[#10B981]/10 p-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#6EE7B7]">
              Net Monthly Direct Cash Surplus
            </p>
            <p className="mt-1.5 text-3xl font-semibold text-[#10B981] font-mono tabular-nums leading-none">
              {formatInrLakhs(economics.netDirectCashSurplus)}
            </p>
            <p className="mt-1.5 text-[11px] text-[#94A3B8] font-mono tabular-nums">
              {formatInr(economics.netDirectCashSurplus)} / mo vs manual calling
            </p>
          </div>

          <div className="rounded-xl border border-[#38BDF8]/30 bg-[#38BDF8]/10 p-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#7DD3FC]">
              Net Monthly CAC-Adjusted Uplift
            </p>
            <p className="mt-1.5 text-3xl font-semibold text-[#38BDF8] font-mono tabular-nums leading-none">
              {formatInrLakhs(economics.netCacMarginUplift)}
            </p>
            <p className="mt-1.5 text-[11px] text-[#94A3B8] font-mono tabular-nums">
              {formatInr(economics.netCacMarginUplift)} / mo full P&amp;L impact
            </p>
          </div>
        </div>

        {/* Line-item Ledger */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
          <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
            <p className="text-[10.5px] text-[#94A3B8]">Prevented RTO Units</p>
            <p className="mt-1 font-mono text-base font-semibold text-[#F8FAFC] tabular-nums">
              {economics.preventedUnits.toLocaleString('en-IN')} / mo
            </p>
            <p className="text-[10px] font-mono text-[#64748B] tabular-nums">
              {formatInrLakhs(economics.gmvSaved)} GMV protected
            </p>
          </div>

          <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
            <p className="text-[10.5px] text-[#94A3B8]">Direct Freight Saved</p>
            <p className="mt-1 font-mono text-base font-semibold text-[#10B981] tabular-nums">
              {formatInr(economics.directFreightSavings)}
            </p>
            <p className="text-[10px] font-mono text-[#64748B]">₹215 × prevented units</p>
          </div>

          <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
            <p className="text-[10.5px] text-[#94A3B8]">Full CAC-Adj Uplift</p>
            <p className="mt-1 font-mono text-base font-semibold text-[#38BDF8] tabular-nums">
              {formatInr(economics.fullCacUplift)}
            </p>
            <p className="text-[10px] font-mono text-[#64748B]">₹695 × prevented units</p>
          </div>

          <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
            <p className="text-[10.5px] text-[#94A3B8]">UPI Discount Cost</p>
            <p className="mt-1 font-mono text-base font-semibold text-[#FBBF24] tabular-nums">
              -{formatInr(economics.discountCost)}
            </p>
            <p className="text-[10px] font-mono text-[#64748B] tabular-nums">
              22% ({economics.upiConvertedOrders}) × ₹75
            </p>
          </div>

          <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
            <p className="text-[10.5px] text-[#94A3B8]">Meta Utility + AI Spend</p>
            <p className="mt-1 font-mono text-base font-semibold text-[#FBBF24] tabular-nums">
              -{formatInr(economics.metaUtilitySpend)}
            </p>
            <p className="text-[10px] font-mono text-[#64748B]">₹0.73 / COD order</p>
          </div>

          <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-2.5">
            <p className="text-[10.5px] text-[#94A3B8]">Manual Calling Avoided</p>
            <p className="mt-1 font-mono text-base font-semibold text-[#34D399] tabular-nums">
              +{formatInr(economics.manualCallingPayroll)}
            </p>
            <p className="text-[10px] font-mono text-[#64748B]">₹15 / COD call payroll</p>
          </div>
        </div>

        {/* Visual Comparison Bridge Bars */}
        <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3.5 flex flex-col gap-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className="inline-flex items-center gap-1.5 font-medium text-[#E2E8F0]">
              <BarChart3 className="h-3.5 w-3.5 text-[#10B981]" />
              Monthly Value Bridge (vs. Costs)
            </span>
            <span className="text-[10.5px] font-mono text-[#64748B]">
              Direct Freight vs CAC-Adjusted
            </span>
          </div>

          {[
            {
              label: 'Gross CAC-Adj Prevented',
              value: economics.fullCacUplift,
              color: 'bg-[#38BDF8]',
              width: (economics.fullCacUplift / maxBridge) * 100,
            },
            {
              label: 'Direct Freight + Payroll Saved',
              value: economics.directFreightSavings + economics.manualCallingPayroll,
              color: 'bg-[#10B981]',
              width:
                ((economics.directFreightSavings + economics.manualCallingPayroll) / maxBridge) *
                100,
            },
            {
              label: 'UPI Discounts (₹75 cap)',
              value: economics.discountCost,
              color: 'bg-[#F59E0B]',
              width: (economics.discountCost / maxBridge) * 100,
            },
            {
              label: 'Meta Utility + AI Spend',
              value: economics.metaUtilitySpend,
              color: 'bg-[#F43F5E]',
              width: (economics.metaUtilitySpend / maxBridge) * 100,
            },
            {
              label: 'Net CAC-Adj Margin Uplift',
              value: economics.netCacMarginUplift,
              color: 'bg-[#10B981]',
              width: (Math.max(0, economics.netCacMarginUplift) / maxBridge) * 100,
            },
          ].map((row) => (
            <div key={row.label} className="grid grid-cols-12 items-center gap-2 text-[11px]">
              <span className="col-span-5 sm:col-span-4 text-[#CBD5E1] truncate">{row.label}</span>
              <div className="col-span-5 sm:col-span-6 h-2.5 rounded-full bg-[#1E293B] overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-200 ${row.color}`}
                  style={{ width: `${Math.min(100, Math.max(2, row.width))}%` }}
                />
              </div>
              <span className="col-span-2 text-right font-mono font-semibold text-[#F8FAFC] tabular-nums">
                {formatInrLakhs(row.value)}
              </span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
