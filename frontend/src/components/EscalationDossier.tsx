import {
  AlertOctagon,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileCheck2,
  Mic,
  Phone,
  ShieldCheck,
} from 'lucide-react';
import { resolveApiUrl } from '../api';
import type { AuditLogRecord, EscalationRecord, NdrEventRecord } from '../types';
import {
  extractDisputeId,
  extractVoiceTranscript,
  formatTime,
  parseJsonSafe,
} from '../utils';

interface EscalationDossierProps {
  escalations: EscalationRecord[];
  ndrEvents: NdrEventRecord[];
  auditLogs: AuditLogRecord[];
  kippsInboxUrl: string;
  onResolveEscalation?: (escalationId: number, action: string) => void;
  onDownloadEvidence?: (orderId: string) => void;
}

export function EscalationDossier({
  escalations,
  ndrEvents,
  auditLogs,
  kippsInboxUrl,
  onResolveEscalation,
  onDownloadEvidence,
}: EscalationDossierProps) {
  const ordered = [...escalations].sort((a, b) => {
    const aOpen = (a.status || '').toUpperCase() === 'OPEN' ? 0 : 1;
    const bOpen = (b.status || '').toUpperCase() === 'OPEN' ? 0 : 1;
    if (aOpen !== bOpen) return aOpen - bOpen;
    if (a.id !== b.id) return b.id - a.id;
    return (b.created_at || '').localeCompare(a.created_at || '');
  });

  return (
    <aside className="rounded-xl border border-borderSubtle bg-[#111827] flex flex-col min-h-0 h-full overflow-hidden">
      <div className="px-3.5 py-2.5 border-b border-borderSubtle flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          <AlertOctagon className="h-3.5 w-3.5 text-[#F43F5E]" />
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#F8FAFC]">
            Escalation Dossier
          </h2>
        </div>
        <span className="font-mono text-[11px] text-[#94A3B8] tabular-nums">
          {ordered.filter((e) => (e.status || '').toUpperCase() === 'OPEN').length} open
        </span>
      </div>

      <div className="ops-scroll overflow-y-auto flex-1 p-2.5 flex flex-col gap-2.5">
        {ordered.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center px-5 py-6">
            <div className="h-10 w-10 rounded-full border border-[#10B981]/25 bg-[#10B981]/10 flex items-center justify-center text-[#10B981] mb-2.5">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <p className="text-xs font-medium text-[#E2E8F0]">All clear — zero escalations</p>
            <p className="text-[11px] text-[#64748B] mt-1 leading-relaxed">
              Human dossiers appear automatically on Attempt-2 Fake NDR disputes, post-dispatch
              pincode changes, or Voice AI fallbacks.
            </p>
          </div>
        ) : (
          ordered.map((esc) => {
            const matchedNdr = ndrEvents
              .filter((n) => n.order_id === esc.order_id)
              .sort((a, b) => b.id - a.id)[0];

            const orderVoiceLog = auditLogs
              .filter(
                (l) =>
                  (l.channel || '').toUpperCase() === 'VOICE_AI' &&
                  (l.order_id === esc.order_id || l.phone === esc.phone),
              )
              .sort((a, b) => b.id - a.id)[0];

            const orderAuditPayloads = auditLogs
              .filter((l) => l.order_id === esc.order_id)
              .sort((a, b) => b.id - a.id)
              .map((l) => parseJsonSafe(l.payload_json));

            const disputeId =
              matchedNdr?.dispute_ticket_id ||
              extractDisputeId(
                [esc.summary_dossier, matchedNdr?.proof_summary, matchedNdr?.courier_api_status],
                orderAuditPayloads,
              );

            const voicePayload = orderVoiceLog ? parseJsonSafe(orderVoiceLog.payload_json) : null;
            const voiceTranscript =
              extractVoiceTranscript(voicePayload) || orderVoiceLog?.decision_detail || null;

            const audioUrl = esc.voice_recording_url
              ? resolveApiUrl(esc.voice_recording_url)
              : null;

            const isOpen = (esc.status || '').toUpperCase() === 'OPEN';

            return (
              <article
                key={esc.id}
                className="rounded-lg border border-[#F43F5E]/25 bg-[#0F172A]/90 p-3 flex flex-col gap-2.5"
              >
                {/* Top pills */}
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="inline-flex items-center rounded border border-[#F43F5E]/35 bg-[#F43F5E]/15 px-1.5 py-0.5 text-[9.5px] font-mono font-semibold text-[#FDA4AF]">
                      {esc.trigger_category}
                    </span>
                    <span
                      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[9.5px] font-mono font-semibold ${
                        isOpen
                          ? 'border-[#F59E0B]/35 bg-[#F59E0B]/12 text-[#FBBF24]'
                          : 'border-[#10B981]/30 bg-[#10B981]/12 text-[#34D399]'
                      }`}
                    >
                      {esc.status}
                    </span>
                  </div>
                  <span className="font-mono text-[10px] text-[#64748B] tabular-nums shrink-0">
                    {formatTime(esc.created_at)}
                  </span>
                </div>

                {/* Order & Phone */}
                <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
                  <span className="text-[#F8FAFC] font-semibold">{esc.order_id}</span>
                  <span className="inline-flex items-center gap-1 text-[#94A3B8]">
                    <Phone className="h-3 w-3" />
                    {esc.phone}
                  </span>
                </div>

                {/* Dossier Summary */}
                <div className="rounded-md border border-borderSubtle bg-[#111827] px-2.5 py-2 text-[11.5px] leading-relaxed text-[#CBD5E1]">
                  {esc.summary_dossier}
                </div>

                {/* Vision AI Screenshot Proof */}
                {(matchedNdr?.proof_summary || matchedNdr?.fake_attempt_flagged) && (
                  <div className="rounded-md border border-[#38BDF8]/25 bg-[#38BDF8]/8 px-2.5 py-2 flex flex-col gap-1">
                    <div className="flex items-center gap-1.5 text-[10px] font-mono font-semibold uppercase tracking-wide text-[#38BDF8]">
                      <Eye className="h-3 w-3" />
                      Vision AI Call-Log Proof
                    </div>
                    <p className="text-[11px] leading-relaxed text-[#E2E8F0]">
                      {matchedNdr?.proof_summary ||
                        'Screenshot inspected — zero inbound courier call attempts verified.'}
                    </p>
                  </div>
                )}

                {/* Courier Dispute ID / AWB */}
                {(disputeId || matchedNdr?.awb_code) && (
                  <div className="flex items-center justify-between gap-2 rounded-md border border-borderSubtle bg-[#162033]/70 px-2.5 py-1.5 text-[10.5px] font-mono">
                    <span className="inline-flex items-center gap-1 text-[#94A3B8]">
                      <FileCheck2 className="h-3 w-3 text-[#F59E0B]" />
                      {disputeId ? 'Dispute ID' : 'AWB Code'}
                    </span>
                    <span className="text-[#F8FAFC] font-semibold truncate">
                      {disputeId || matchedNdr?.awb_code}
                      {disputeId && matchedNdr?.awb_code ? (
                        <span className="text-[#64748B] font-normal"> · {matchedNdr.awb_code}</span>
                      ) : null}
                    </span>
                  </div>
                )}

                {/* Native Voice AI Audio Player + Transcript */}
                {(audioUrl || voiceTranscript) && (
                  <div className="rounded-md border border-[#A78BFA]/25 bg-[#A78BFA]/8 px-2.5 py-2 flex flex-col gap-1.5">
                    <div className="flex items-center gap-1.5 text-[10px] font-mono font-semibold uppercase tracking-wide text-[#C4B5FD]">
                      <Mic className="h-3 w-3" />
                      Voice AI Fallback
                    </div>
                    {audioUrl && (
                      <audio controls preload="metadata" src={audioUrl} className="ops-audio w-full h-8" />
                    )}
                    {voiceTranscript && (
                      <p className="text-[11px] leading-relaxed text-[#CBD5E1] italic">
                        “{voiceTranscript}”
                      </p>
                    )}
                  </div>
                )}

                {/* Actions: Resolve HITL + Download DPDP Evidence Pack + Open in Kipps Inbox */}
                <div className="flex flex-col gap-1.5">
                  <div className="grid grid-cols-2 gap-1.5">
                    {isOpen && onResolveEscalation ? (
                      <button
                        type="button"
                        onClick={() => onResolveEscalation(esc.id, 'APPROVED_DISPUTE')}
                        className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#10B981]/35 bg-[#10B981]/12 hover:bg-[#10B981]/22 text-[#6EE7B7] font-medium text-[11px] py-1.5 px-2 transition-colors"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                        <span>Approve &amp; Resolve</span>
                      </button>
                    ) : (
                      <div className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#10B981]/20 bg-[#10B981]/5 text-[#34D399]/80 font-mono text-[10.5px] py-1.5 px-2">
                        <CheckCircle2 className="h-3 w-3 shrink-0" />
                        <span>Resolved</span>
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={() => onDownloadEvidence?.(esc.order_id)}
                      className="inline-flex items-center justify-center gap-1 rounded-lg border border-[#F59E0B]/35 bg-[#F59E0B]/10 hover:bg-[#F59E0B]/20 text-[#FCD34D] font-medium text-[11px] py-1.5 px-2 transition-colors"
                      title="Download SHA-256 DPDP-masked dispute evidence pack"
                    >
                      <Download className="h-3.5 w-3.5 shrink-0" />
                      <span>Evidence JSON</span>
                    </button>
                  </div>
                  <a
                    href={kippsInboxUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#38BDF8]/35 bg-[#38BDF8]/12 hover:bg-[#38BDF8]/20 text-[#7DD3FC] font-medium text-[11.5px] py-1.5 px-3 transition-colors"
                  >
                    <span>Open in Kipps Inbox</span>
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </article>
            );
          })
        )}
      </div>
    </aside>
  );
}
