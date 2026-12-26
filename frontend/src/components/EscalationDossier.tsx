import { useEffect, useState } from 'react';
import {
  AlertOctagon,
  CheckCircle2,
  Clock3,
  Download,
  ExternalLink,
  Eye,
  FileCheck2,
  ListChecks,
  Mic,
  Route,
  ShieldCheck,
} from 'lucide-react';
import { resolveApiUrl } from '../api';
import type { AuditLogRecord, EscalationRecord, HandoffBrief, NdrEventRecord } from '../types';
import {
  extractVoiceTranscript,
  formatCountdown,
  formatTime,
  parseJsonSafe,
  parseObject,
  playableRecordingUrl,
  safeExternalUrl,
} from '../utils';

interface EscalationDossierProps {
  escalations: EscalationRecord[];
  ndrEvents: NdrEventRecord[];
  auditLogs: AuditLogRecord[];
  kippsInboxUrl: string;
  /** Whether simulated calls have a bundled recording to play. */
  demoAudioAvailable?: boolean;
  onResolveEscalation?: (escalationId: number, action: string) => void;
  onDownloadEvidence?: (orderId: string) => void;
}

const PRIORITY_STYLE: Record<string, string> = {
  P1: 'border-[#F43F5E]/45 bg-[#F43F5E]/15 text-[#FDA4AF]',
  P2: 'border-[#F59E0B]/40 bg-[#F59E0B]/12 text-[#FCD34D]',
  P3: 'border-borderSubtle bg-[#162033] text-[#CBD5E1]',
};

function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}

export function EscalationDossier({
  escalations,
  ndrEvents,
  auditLogs,
  kippsInboxUrl,
  demoAudioAvailable = false,
  onResolveEscalation,
  onDownloadEvidence,
}: EscalationDossierProps) {
  const now = useNow();
  const ordered = [...escalations].sort((a, b) => {
    const aOpen = a.status === 'OPEN' ? 0 : 1;
    const bOpen = b.status === 'OPEN' ? 0 : 1;
    if (aOpen !== bOpen) return aOpen - bOpen;
    return b.id - a.id;
  });
  const openCount = ordered.filter((e) => e.status === 'OPEN').length;

  return (
    <aside data-shot="handoff" className="rounded-xl border border-borderSubtle bg-[#111827] flex flex-col min-h-0 h-full overflow-hidden">
      <div className="px-3.5 py-2.5 border-b border-borderSubtle flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          <AlertOctagon className="h-4 w-4 text-[#F43F5E]" />
          <h2 className="text-[13px] font-semibold text-[#F8FAFC]">Human handoff queue</h2>
        </div>
        <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">{openCount} open</span>
      </div>

      <div className="ops-scroll overflow-y-auto flex-1 p-2.5 lg:pb-20 flex flex-col gap-2.5">
        {ordered.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center px-5 py-6">
            <ShieldCheck className="h-6 w-6 text-[#10B981] mb-2" />
            <p className="text-[12px] font-medium text-[#E2E8F0]">No escalations</p>
            <p className="text-[11px] text-[#94A3B8] mt-1 leading-relaxed">
              Repeat fake-attempt disputes, missing proof, post-dispatch pincode changes, legal threats and
              human requests land here with a full brief.
            </p>
          </div>
        ) : (
          ordered.map((esc) => {
            const brief = parseObject(esc.handoff_brief_json) as HandoffBrief;
            const ndr = ndrEvents.filter((n) => n.order_id === esc.order_id).sort((a, b) => b.id - a.id)[0];
            const voiceLog = auditLogs
              .filter((l) => l.channel === 'VOICE_AI' && l.order_id === esc.order_id && l.step_name === 'VOICE_CALL_COMPLETED')
              .sort((a, b) => b.id - a.id)[0];
            const transcript = voiceLog ? extractVoiceTranscript(parseJsonSafe(voiceLog.payload_json)) : null;
            const recording = playableRecordingUrl(esc.voice_recording_url, demoAudioAvailable);
            const audioUrl = recording ? resolveApiUrl(recording) : null;
            const isOpen = esc.status === 'OPEN';
            const priority = esc.priority || brief.priority || 'P2';
            const sla = esc.sla_due_at ? formatCountdown(esc.sla_due_at, now) : '';
            const resolution = {
              action:
                brief.default_resolution ??
                (esc.trigger_category === 'NO_RESPONSE_HOLD_EXPIRED' ? 'CANCEL_ORDER' : 'APPROVED_DISPUTE'),
              label: brief.default_resolution_label ?? 'Resolve',
            };

            return (
              <article key={esc.id} className="rounded-lg border border-borderSubtle bg-[#0F172A]/90 p-3 flex flex-col gap-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`rounded border px-1.5 py-0.5 text-[11px] font-mono font-semibold ${PRIORITY_STYLE[priority] ?? PRIORITY_STYLE.P3}`}>
                      {priority}
                    </span>
                    <span className="rounded border border-borderSubtle bg-[#162033] px-1.5 py-0.5 text-[11px] font-mono text-[#E2E8F0]">
                      ESC-{esc.id} · {esc.trigger_category}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[11px] font-mono ${
                        isOpen ? 'border-[#F59E0B]/35 text-[#FBBF24]' : 'border-[#10B981]/30 text-[#34D399]'
                      }`}
                    >
                      {isOpen
                        ? 'Open'
                        : `Resolved · ${(esc.resolution_action ?? '').toLowerCase().replace(/_/g, ' ')}`}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums shrink-0">{formatTime(esc.created_at)}</span>
                </div>

                <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
                  <span className="text-[#F8FAFC] font-semibold">{esc.order_id}</span>
                  {isOpen && sla && (
                    <span className={`inline-flex items-center gap-1 tabular-nums ${esc.sla_breached ? 'text-[#FB7185]' : 'text-[#94A3B8]'}`}>
                      <Clock3 className="h-3 w-3" />
                      {esc.sla_breached ? `SLA breached ${sla}` : `SLA ${sla}`}
                    </span>
                  )}
                </div>

                <p className="text-xs leading-relaxed text-[#CBD5E1]">{esc.summary_dossier}</p>

                {brief.ai_actions_taken && brief.ai_actions_taken.length > 0 && (
                  <div className="rounded-md border border-borderSubtle bg-[#111827] px-2.5 py-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#94A3B8]">
                      <ListChecks className="h-3.5 w-3.5" />
                      Already done by automation
                    </div>
                    <ul className="mt-1 flex flex-wrap gap-1">
                      {brief.ai_actions_taken.map((a, idx) => (
                        <li key={`${idx}-${a}`} className="rounded bg-[#162033] px-1.5 py-0.5 text-[11px] text-[#E2E8F0]">
                          {a}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {(ndr?.proof_summary || ndr?.dispute_ticket_id) && (
                  <div className="rounded-md border border-[#38BDF8]/25 bg-[#38BDF8]/5 px-2.5 py-2 flex flex-col gap-1">
                    <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#38BDF8]">
                      <Eye className="h-3.5 w-3.5" />
                      Evidence
                    </div>
                    {ndr?.proof_summary && <p className="text-[11px] leading-relaxed text-[#E2E8F0]">{ndr.proof_summary}</p>}
                    {ndr?.dispute_ticket_id && (
                      <p className="flex items-center gap-1 text-[11px] font-mono text-[#94A3B8] flex-wrap">
                        <FileCheck2 className="h-3 w-3 text-[#F59E0B] shrink-0" />
                        {[
                          ndr.dispute_ticket_id,
                          ndr.awb_code || null,
                          `attempt ${ndr.attempt_count}`,
                          ndr.reattempt_date ? `reattempt ${ndr.reattempt_date}` : null,
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                    )}
                  </div>
                )}

                {(audioUrl || transcript) && (
                  <div className="rounded-md border border-[#2DD4BF]/25 bg-[#2DD4BF]/5 px-2.5 py-2 flex flex-col gap-1.5">
                    <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#5EEAD4]">
                      <Mic className="h-3.5 w-3.5" />
                      Voice AI call
                    </div>
                    {audioUrl && <audio controls preload="metadata" src={audioUrl} className="ops-audio w-full h-8" />}
                    {transcript && <p className="border-l-2 border-[#2DD4BF]/40 pl-2.5 text-[11px] leading-relaxed text-[#CBD5E1]">“{transcript}”</p>}
                  </div>
                )}

                {brief.recommended_action && (
                  <div className="rounded-md border border-[#10B981]/25 bg-[#10B981]/5 px-2.5 py-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#34D399]">
                      <Route className="h-3.5 w-3.5" aria-hidden="true" />
                      Recommended next step
                    </div>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-[#E2E8F0]">{brief.recommended_action}</p>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-1.5">
                  {isOpen && onResolveEscalation ? (
                    <button
                      type="button"
                      onClick={() => onResolveEscalation(esc.id, resolution.action)}
                      title={`Resolve ESC-${esc.id}: ${resolution.label}`}
                      className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#10B981]/35 bg-[#10B981]/12 hover:bg-[#10B981]/22 active:scale-[0.98] text-[#6EE7B7] font-medium text-[11px] py-1.5 px-2 transition-[background-color,transform] duration-150 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#10B981]"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span className="truncate">{resolution.label}</span>
                    </button>
                  ) : (
                    <div className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#10B981]/20 text-[#34D399]/80 text-[11px] py-1.5 px-2">
                      <CheckCircle2 className="h-3 w-3 shrink-0" />
                      Resolved
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={() => onDownloadEvidence?.(esc.order_id)}
                    className="inline-flex items-center justify-center gap-1 rounded-lg border border-borderSubtle bg-[#162033] hover:bg-[#1E293B] active:scale-[0.98] text-[#E2E8F0] font-medium text-[11px] py-1.5 px-2 transition-[background-color,transform] duration-150 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
                    title="Download the SHA-256, DPDP-masked courier dispute evidence pack"
                  >
                    <Download className="h-3.5 w-3.5 shrink-0" />
                    Evidence pack
                  </button>
                </div>
                <a
                  href={safeExternalUrl(kippsInboxUrl)}
                  target="_blank"
                  rel="noreferrer"
                  className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#38BDF8]/35 bg-[#38BDF8]/10 hover:bg-[#38BDF8]/20 text-[#7DD3FC] font-medium text-xs py-1.5 px-3 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
                >
                  Open in Kipps Inbox
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </article>
            );
          })
        )}
      </div>
    </aside>
  );
}
