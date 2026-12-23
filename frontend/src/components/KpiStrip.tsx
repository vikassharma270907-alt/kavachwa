import type { ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, ShieldAlert, TrendingUp } from 'lucide-react';
import type { DashboardKpis } from '../types';
import { formatInr } from '../utils';

interface KpiStripProps {
  kpis: DashboardKpis;
  crmMode?: string;
}

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

function Tile({
  label,
  value,
  sub,
  icon,
  accent,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  icon: ReactNode;
  accent: string;
}) {
  return (
    <div className="rounded-xl border border-borderSubtle bg-[#111827] px-4 py-3 flex items-center justify-between gap-3">
      <div className="min-w-0">
        <p className="text-[11.5px] font-medium text-[#94A3B8]">{label}</p>
        <p className={`mt-1 text-2xl font-semibold tabular-nums leading-none ${accent}`}>{value}</p>
        {sub && <p className="mt-1 text-[10.5px] font-mono text-[#64748B] tabular-nums truncate">{sub}</p>}
      </div>
      <div className="h-9 w-9 rounded-lg bg-[#162033] border border-borderSubtle flex items-center justify-center shrink-0">
        {icon}
      </div>
    </div>
  );
}

function Pill({ label, value, dot }: { label: string; value: number | string; dot: string }) {
  return (
    <div className="inline-flex items-center gap-1.5 rounded-full border border-borderSubtle bg-[#111827] px-2.5 py-1">
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      <span className="text-[#94A3B8]">{label}</span>
      <span className="font-mono font-semibold text-[#E2E8F0] tabular-nums">{value}</span>
    </div>
  );
}

export function KpiStrip({ kpis, crmMode }: KpiStripProps) {
  return (
    <section data-shot="kpis" className="flex flex-col gap-2">
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        <Tile
          label="Orders screened"
          value={kpis.orders_screened}
          sub={`${kpis.active_holds} on hold · ${plural(kpis.duplicate_cod_caught, 'duplicate')}`}
          icon={<ShieldAlert className="h-4 w-4 text-[#38BDF8]" strokeWidth={1.8} />}
          accent="text-[#F8FAFC]"
        />
        <Tile
          label="Freight saved (realized)"
          value={formatInr(kpis.avoidable_freight_saved_inr)}
          sub={`+${formatInr(kpis.expected_freight_protected_inr)} expected from prepaid conversions`}
          icon={<TrendingUp className="h-4 w-4 text-[#10B981]" strokeWidth={1.8} />}
          accent="text-[#10B981]"
        />
        <Tile
          label="COD → UPI converted"
          value={`${Number(kpis.cod_to_upi_converted_pct ?? 0).toFixed(1)}%`}
          sub={
            kpis.verification_holds_total
              ? `${kpis.prepaid_converted_count} of ${kpis.verification_holds_total} risky COD orders paid by UPI`
              : `${kpis.prepaid_converted_count} risky COD orders paid by UPI`
          }
          icon={<CheckCircle2 className="h-4 w-4 text-[#38BDF8]" strokeWidth={1.8} />}
          accent="text-[#38BDF8]"
        />
        <Tile
          label="Fake NDRs disputed"
          value={kpis.fake_ndrs_disputed}
          sub={`${plural(kpis.escalations_open, 'escalation')} open`}
          icon={<AlertTriangle className="h-4 w-4 text-[#F43F5E]" strokeWidth={1.8} />}
          accent="text-[#F43F5E]"
        />
      </div>
      <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
        <Pill label="Follow-ups sent" value={kpis.followups_sent} dot="bg-[#FCD34D]" />
        <Pill label="Scheduled" value={kpis.followups_scheduled} dot="bg-[#F59E0B]" />
        <Pill label="Cancelled on reply" value={kpis.followups_cancelled} dot="bg-[#64748B]" />
        <Pill label="Stage changes" value={kpis.stage_changes} dot="bg-[#38BDF8]" />
        <Pill label={`Kipps contact upserts (${crmMode ?? 'mock'})`} value={kpis.crm_upserts} dot="bg-[#E2E8F0]" />
        <Pill label="Opted out" value={kpis.opted_out} dot="bg-[#94A3B8]" />
        <span className="ml-auto hidden xl:inline text-[11px] font-mono text-[#64748B]">
          ₹215 per avoided return · UPI discount capped at ₹150 · ₹0.115 per Meta utility message
        </span>
      </div>
    </section>
  );
}
