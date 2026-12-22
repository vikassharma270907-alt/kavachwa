import { AlertTriangle, CheckCircle2, PhoneCall, ShieldAlert, TrendingUp } from 'lucide-react';
import type { DashboardKpis } from '../types';
import { formatInr } from '../utils';

interface KpiStripProps {
  kpis: DashboardKpis;
}

export function KpiStrip({ kpis }: KpiStripProps) {
  return (
    <section className="flex flex-col gap-2">
      <div className="grid grid-cols-4 gap-3">
        {/* Orders Screened */}
        <div className="rounded-xl border border-borderSubtle bg-[#111827] px-4 py-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#94A3B8]">
              Orders Screened
            </p>
            <p className="mt-1 text-2xl font-semibold text-[#F8FAFC] tabular-nums leading-none">
              {kpis.orders_screened}
            </p>
          </div>
          <div className="h-9 w-9 rounded-lg bg-[#38BDF8]/10 border border-[#38BDF8]/25 flex items-center justify-center text-[#38BDF8]">
            <ShieldAlert className="h-4.5 w-4.5" strokeWidth={1.8} />
          </div>
        </div>

        {/* Avoidable Freight Saved */}
        <div className="rounded-xl border border-[#10B981]/25 bg-[#111827] px-4 py-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#94A3B8]">
              Avoidable Freight Saved
            </p>
            <p className="mt-1 text-2xl font-semibold text-[#10B981] tabular-nums leading-none">
              {formatInr(kpis.avoidable_freight_saved_inr)}
            </p>
          </div>
          <div className="h-9 w-9 rounded-lg bg-[#10B981]/12 border border-[#10B981]/30 flex items-center justify-center text-[#10B981]">
            <TrendingUp className="h-4.5 w-4.5" strokeWidth={1.8} />
          </div>
        </div>

        {/* COD -> UPI Converted */}
        <div className="rounded-xl border border-borderSubtle bg-[#111827] px-4 py-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#94A3B8]">
              COD → UPI Converted
            </p>
            <div className="mt-1 flex items-baseline gap-2">
              <p className="text-2xl font-semibold text-[#38BDF8] tabular-nums leading-none">
                {Number(kpis.cod_to_upi_converted_pct ?? 0).toFixed(1)}%
              </p>
              <span className="text-xs font-mono text-[#94A3B8] tabular-nums">
                ({kpis.prepaid_converted_count})
              </span>
            </div>
          </div>
          <div className="h-9 w-9 rounded-lg bg-[#38BDF8]/10 border border-[#38BDF8]/25 flex items-center justify-center text-[#38BDF8]">
            <CheckCircle2 className="h-4.5 w-4.5" strokeWidth={1.8} />
          </div>
        </div>

        {/* Fake NDRs Disputed */}
        <div className="rounded-xl border border-borderSubtle bg-[#111827] px-4 py-3 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#94A3B8]">
              Fake NDRs Disputed
            </p>
            <p className="mt-1 text-2xl font-semibold text-[#F43F5E] tabular-nums leading-none">
              {kpis.fake_ndrs_disputed}
            </p>
          </div>
          <div className="h-9 w-9 rounded-lg bg-[#F43F5E]/12 border border-[#F43F5E]/30 flex items-center justify-center text-[#F43F5E]">
            <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.8} />
          </div>
        </div>
      </div>

      {/* Compact Secondary Pill Strip */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <div className="inline-flex items-center gap-1.5 rounded-full border border-[#F59E0B]/25 bg-[#111827] px-2.5 py-1 text-[#CBD5E1]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#F59E0B]" />
          <span className="text-[#94A3B8]">Active Holds</span>
          <span className="font-mono font-semibold text-[#FBBF24] tabular-nums">
            {kpis.active_holds}
          </span>
        </div>

        <div className="inline-flex items-center gap-1.5 rounded-full border border-[#F43F5E]/25 bg-[#111827] px-2.5 py-1 text-[#CBD5E1]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#F43F5E]" />
          <span className="text-[#94A3B8]">Duplicate COD Caught</span>
          <span className="font-mono font-semibold text-[#FB7185] tabular-nums">
            {kpis.duplicate_cod_caught}
          </span>
        </div>

        <div className="inline-flex items-center gap-1.5 rounded-full border border-[#38BDF8]/25 bg-[#111827] px-2.5 py-1 text-[#CBD5E1]">
          <span className="h-1.5 w-1.5 rounded-full bg-[#38BDF8]" />
          <span className="text-[#94A3B8]">Proactive Pings</span>
          <span className="font-mono font-semibold text-[#7DD3FC] tabular-nums">
            {kpis.proactive_pings_sent}
          </span>
        </div>

        <div className="inline-flex items-center gap-1.5 rounded-full border border-[#F43F5E]/30 bg-[#111827] px-2.5 py-1 text-[#CBD5E1]">
          <PhoneCall className="h-3 w-3 text-[#F43F5E]" />
          <span className="text-[#94A3B8]">Open Escalations</span>
          <span className="font-mono font-semibold text-[#FDA4AF] tabular-nums">
            {kpis.escalations_open}
          </span>
        </div>

        <div className="ml-auto hidden sm:inline-flex items-center gap-1.5 text-[11px] font-mono text-[#64748B]">
          <span>Unit Economics:</span>
          <span className="text-[#94A3B8]">₹215 freight saved</span>
          <span>·</span>
          <span className="text-[#94A3B8]">₹75 UPI cap</span>
          <span>·</span>
          <span className="text-[#10B981]">₹0.115 Meta Utility</span>
        </div>
      </div>
    </section>
  );
}
