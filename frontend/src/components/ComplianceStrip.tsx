import { CheckCircle2, Circle } from 'lucide-react';
import type { ComplianceSummary } from '../types';

interface ComplianceStripProps {
  compliance: ComplianceSummary;
}

const SHORT_LABELS: Record<string, string> = {
  contact_upserted: 'Kipps contact + tags/fields',
  ai_action: 'AI action',
  followups: '2+ automated follow-ups',
  stage_change: 'Contact stage change',
  voice_fallback: 'Voice fallback (bonus)',
};

export function ComplianceStrip({ compliance }: ComplianceStripProps) {
  const items = compliance.items ?? [];
  return (
    <section
      aria-label="Hackathon submission checklist"
      data-shot="compliance"
      className="rounded-xl border border-borderSubtle bg-[#111827] px-3 py-2 flex items-center gap-3 overflow-x-auto ops-scroll"
    >
      <div className="shrink-0 pr-3 border-r border-borderSubtle">
        <div className="text-[11px] text-[#94A3B8]">Every submission must show</div>
        <div className="text-[15px] font-semibold text-[#F8FAFC] tabular-nums leading-tight">
          {compliance.met}/{compliance.total} met
        </div>
      </div>
      <ul className="flex items-stretch gap-2 min-w-0">
        {items.map((item) => (
          <li
            key={item.key}
            title={`${item.label}: ${item.evidence}`}
            className={`shrink-0 rounded-lg border px-2.5 py-1.5 min-w-[170px] ${
              item.met ? 'border-[#10B981]/35 bg-[#10B981]/8' : 'border-borderSubtle bg-[#0F172A]/80'
            }`}
          >
            <div className="flex items-center gap-1.5 text-[11.5px] font-medium text-[#E2E8F0]">
              {item.met ? (
                <CheckCircle2 className="h-3.5 w-3.5 text-[#10B981] shrink-0" aria-label="Met" />
              ) : (
                <Circle className="h-3.5 w-3.5 text-[#475569] shrink-0" aria-label="Not met yet" />
              )}
              {SHORT_LABELS[item.key] ?? item.label}
            </div>
            <div className="mt-0.5 text-[10.5px] text-[#94A3B8] truncate max-w-[220px] tabular-nums">{item.evidence}</div>
          </li>
        ))}
      </ul>
    </section>
  );
}
