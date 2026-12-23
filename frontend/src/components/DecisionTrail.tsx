import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Radio } from 'lucide-react';
import type { AuditLogRecord, ChannelFilter } from '../types';
import { formatInr, formatTime, getDisplayChannel, parseJsonSafe } from '../utils';

interface DecisionTrailProps {
  logs: AuditLogRecord[];
}

const FILTERS: ChannelFilter[] = [
  'All',
  'Risk',
  'WhatsApp',
  'Vision',
  'Voice',
  'Razorpay',
  'Courier',
  'Kipps CRM',
  'Follow-ups',
];

export function DecisionTrail({ logs }: DecisionTrailProps) {
  const [filter, setFilter] = useState<ChannelFilter>('All');
  const [expandedIds, setExpandedIds] = useState<Set<number>>(() => new Set());

  const sortedAndFiltered = useMemo(() => {
    const sorted = [...logs].sort((a, b) => {
      if (a.id !== b.id) return b.id - a.id;
      return (b.created_at || '').localeCompare(a.created_at || '');
    });
    if (filter === 'All') return sorted;
    return sorted.filter((log) => getDisplayChannel(log).filterKey === filter);
  }, [logs, filter]);

  const toggleExpand = (id: number) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <section data-shot="trail" className="rounded-xl border border-borderSubtle bg-[#111827] flex flex-col min-h-0 h-full overflow-hidden">
      {/* Header + Filter Chips */}
      <div className="px-3.5 py-2.5 border-b border-borderSubtle flex flex-col gap-2 shrink-0">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Radio className="h-3.5 w-3.5 text-[#38BDF8]" />
            <h2 className="text-[13px] font-semibold text-[#F8FAFC]">Live decision trail</h2>
          </div>
          <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">
            {sortedAndFiltered.length} events
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {FILTERS.map((f) => {
            const active = filter === f;
            return (
              <button
                key={f}
                type="button"
                onClick={() => setFilter(f)}
                aria-pressed={active}
                className={`rounded-full px-2.5 py-0.5 text-[10.5px] font-medium border transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8] ${
                  active
                    ? 'bg-[#38BDF8]/15 text-[#38BDF8] border-[#38BDF8]/40'
                    : 'bg-[#0F172A]/70 text-[#94A3B8] border-borderSubtle hover:text-[#E2E8F0] hover:border-slate-500/35'
                }`}
              >
                {f}
              </button>
            );
          })}
        </div>
      </div>

      {/* Event Feed */}
      <div className="ops-scroll overflow-y-auto flex-1 p-2.5 flex flex-col gap-2">
        {sortedAndFiltered.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center px-6 text-[#64748B]">
            <Radio className="h-6 w-6 text-[#38BDF8]/40 mb-2" />
            <p className="text-xs font-medium text-[#94A3B8]">
              {logs.length === 0
                ? 'Awaiting autonomous events…'
                : `No events matching "${filter}"`}
            </p>
            <p className="text-[11px] mt-1">
              Trigger a simulator action to watch risk checks, WhatsApp templates, Kipps contact
              updates, follow-ups and escalations stream in.
            </p>
          </div>
        ) : (
          sortedAndFiltered.map((log) => {
            const badge = getDisplayChannel(log);
            const hasPayload = Boolean(log.payload_json && log.payload_json.trim());
            const isExpanded = expandedIds.has(log.id);
            const parsedPayload = isExpanded ? parseJsonSafe(log.payload_json) : null;

            return (
              <article
                key={log.id}
                className="audit-row-enter rounded-lg border border-borderSubtle bg-[#0F172A]/85 hover:bg-[#162033]/75 transition-colors px-3 py-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1.5 flex-wrap min-w-0">
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[9.5px] font-mono font-semibold tracking-wide ${badge.classes}`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${badge.dot}`} />
                      {badge.label}
                    </span>

                    <span className="text-[12px] font-semibold text-[#F8FAFC] truncate">
                      {log.step_name}
                    </span>

                    {log.order_id && (
                      <span className="font-mono text-[10.5px] text-[#94A3B8] bg-[#162033] px-1.5 py-0.5 rounded border border-borderSubtle">
                        {log.order_id}
                      </span>
                    )}

                    {log.rupees_saved_delta > 0 && (
                      <span className="inline-flex items-center rounded border border-[#10B981]/35 bg-[#10B981]/14 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-[#34D399] tabular-nums">
                        +{formatInr(log.rupees_saved_delta)} saved
                      </span>
                    )}
                  </div>

                  <span className="font-mono text-[10.5px] text-[#64748B] tabular-nums shrink-0 mt-0.5">
                    {formatTime(log.created_at)}
                  </span>
                </div>

                <p className="mt-1.5 text-[12px] leading-relaxed text-[#CBD5E1]">
                  {log.decision_detail}
                </p>

                {hasPayload && (
                  <div className="mt-1.5">
                    <button
                      type="button"
                      onClick={() => toggleExpand(log.id)}
                      className="inline-flex items-center gap-1 text-[10.5px] font-mono text-[#38BDF8] hover:text-[#7DD3FC] transition-colors"
                    >
                      {isExpanded ? (
                        <ChevronDown className="h-3 w-3" />
                      ) : (
                        <ChevronRight className="h-3 w-3" />
                      )}
                      {isExpanded ? 'Hide JSON payload' : 'Inspect JSON payload'}
                    </button>

                    {isExpanded && (
                      <pre className="mt-1.5 ops-scroll overflow-x-auto max-h-44 rounded-md border border-borderSubtle bg-[#070B14] p-2.5 text-[10.5px] leading-relaxed font-mono text-[#93C5FD]">
                        {typeof parsedPayload === 'string'
                          ? parsedPayload
                          : JSON.stringify(parsedPayload, null, 2)}
                      </pre>
                    )}
                  </div>
                )}
              </article>
            );
          })
        )}
      </div>
    </section>
  );
}
