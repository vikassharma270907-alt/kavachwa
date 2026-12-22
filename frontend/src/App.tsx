import { useCallback, useEffect, useRef, useState } from 'react';
import { BarChart3, CheckCircle2, LayoutDashboard, Shield, Sparkles, XCircle } from 'lucide-react';
import { EMPTY_STATE, downloadEvidencePack, fetchDashboardState, getStreamUrl, postAction } from './api';
import { AnalyticsRoiTab } from './components/AnalyticsRoiTab';
import { DecisionTrail } from './components/DecisionTrail';
import { DemoSimulator } from './components/DemoSimulator';
import { EscalationDossier } from './components/EscalationDossier';
import { KpiStrip } from './components/KpiStrip';
import type { DashboardState, SseUpdateEvent } from './types';

type TabKey = 'control-tower' | 'analytics';

interface ToastMessage {
  id: number;
  kind: 'info' | 'success' | 'error';
  text: string;
}

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('control-tower');
  const [state, setState] = useState<DashboardState>(EMPTY_STATE);
  const [sseConnected, setSseConnected] = useState(false);
  const [activeAction, setActiveAction] = useState<string | null>(null);
  const [demoRunning, setDemoRunning] = useState(false);
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);

  const toastTimerRef = useRef<number | null>(null);
  const demoTimerRef = useRef<number | null>(null);

  const showToast = useCallback((kind: ToastMessage['kind'], text: string) => {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
    setToast({ id: Date.now(), kind, text });
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, 4000);
  }, []);

  const refreshState = useCallback(async () => {
    try {
      const fresh = await fetchDashboardState();
      setState(fresh);
      setLastError(null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to reach backend';
      setLastError(msg);
    }
  }, []);

  // Initial fetch + SSE live stream with automatic reconnect
  useEffect(() => {
    void refreshState();

    let source: EventSource | null = null;
    let reconnectTimer: number | null = null;
    let cancelled = false;

    const connect = () => {
      if (cancelled) return;
      if (source) {
        source.close();
        source = null;
      }

      source = new EventSource(getStreamUrl());

      source.onopen = () => {
        if (!cancelled) {
          setSseConnected(true);
          setLastError(null);
        }
      };

      const handlePayload = (raw: string) => {
        if (cancelled) return;
        try {
          const event = JSON.parse(raw) as SseUpdateEvent;
          if (event.state) {
            setState(event.state);
          } else if (event.log) {
            setState((prev) => {
              const incoming = event.log!;
              const exists = prev.audit_logs.some((l) => l.id === incoming.id);
              const nextLogs = exists ? prev.audit_logs : [incoming, ...prev.audit_logs];
              return { ...prev, audit_logs: nextLogs };
            });
            void refreshState();
          } else {
            void refreshState();
          }

          if (event.type === 'full_demo_complete' || event.type === 'demo_complete') {
            setDemoRunning(false);
            if (demoTimerRef.current) {
              window.clearTimeout(demoTimerRef.current);
              demoTimerRef.current = null;
            }
            showToast('success', 'Full 6-step autonomous demo complete.');
          }
        } catch {
          void refreshState();
        }
      };

      source.addEventListener('update', (e) => {
        handlePayload((e as MessageEvent<string>).data);
      });

      source.onmessage = (e) => {
        handlePayload(e.data);
      };

      source.onerror = () => {
        if (cancelled) return;
        setSseConnected(false);
        if (source) {
          source.close();
          source = null;
        }
        reconnectTimer = window.setTimeout(connect, 2500);
      };
    };

    connect();

    return () => {
      cancelled = true;
      if (source) source.close();
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
      if (demoTimerRef.current) window.clearTimeout(demoTimerRef.current);
    };
  }, [refreshState, showToast]);

  const handleSimulatorTrigger = useCallback(
    async (actionKey: string, endpoint: string, label: string) => {
      setActiveAction(actionKey);
      if (actionKey === 'full-demo') {
        setDemoRunning(true);
      }

      try {
        await postAction(endpoint);
        showToast(
          actionKey === 'full-demo' ? 'info' : 'success',
          actionKey === 'full-demo'
            ? '6-step demo running — watch SSE events stream live.'
            : `${label} executed.`,
        );
        await refreshState();

        if (actionKey === 'full-demo') {
          if (demoTimerRef.current) window.clearTimeout(demoTimerRef.current);
          // Safety release in case SSE event omits explicit completion marker
          demoTimerRef.current = window.setTimeout(() => {
            setDemoRunning(false);
            void refreshState();
          }, 11500);
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Action failed';
        showToast('error', `${label}: ${msg}`);
        if (actionKey === 'full-demo') {
          setDemoRunning(false);
        }
      } finally {
        setActiveAction(null);
      }
    },
    [refreshState, showToast],
  );

  const handleResolveEscalation = useCallback(
    async (escalationId: number, resolutionAction: string) => {
      try {
        await postAction(`/api/v1/dashboard/escalations/${escalationId}/resolve`, {
          resolution_action: resolutionAction,
          operator_note: 'Verified Vision AI proof & Voice transcript from Control Tower.',
        });
        showToast('success', `Escalation ESC-${escalationId} resolved (${resolutionAction}).`);
        await refreshState();
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Unable to resolve escalation';
        showToast('error', msg);
      }
    },
    [refreshState, showToast],
  );

  const handleDownloadEvidence = useCallback(
    async (orderId: string) => {
      try {
        const digest = await downloadEvidencePack(orderId);
        const shortHash = digest ? ` (SHA-256 ${digest.slice(0, 10)}…)` : '';
        showToast('success', `Downloaded DPDP-masked evidence pack for ${orderId}${shortHash}`);
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Download failed';
        showToast('error', msg);
      }
    },
    [showToast],
  );

  const kippsInboxUrl =
    typeof state.config?.kipps_inbox_url === 'string' && state.config.kipps_inbox_url.trim()
      ? state.config.kipps_inbox_url
      : 'https://app.kipps.ai/inbox';

  return (
    <div className="h-screen w-screen overflow-hidden bg-[#0B1120] text-[#F8FAFC] flex flex-col">
      {/* Top Header Bar */}
      <header className="shrink-0 h-14 px-4 border-b border-borderSubtle bg-[#0D1424]/95 backdrop-blur flex items-center justify-between gap-4">
        {/* Brand */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="h-8 w-8 rounded-lg border border-[#10B981]/35 bg-[#10B981]/12 flex items-center justify-center text-[#10B981] shrink-0">
            <Shield className="h-4.5 w-4.5" strokeWidth={2} />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-[#F8FAFC] leading-none">
                KavachWA
              </h1>
              <span className="hidden sm:inline-flex items-center rounded border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-1.5 py-0.5 text-[9.5px] font-mono font-semibold text-[#38BDF8] leading-none">
                CONTROL TOWER
              </span>
            </div>
            <p className="text-[11px] text-[#94A3B8] truncate leading-tight mt-0.5">
              COD RTO Shield &amp; Fake-NDR Rescue · Track 02/03
            </p>
          </div>
        </div>

        {/* Center 2-Tab Switcher */}
        <nav
          aria-label="Primary Views"
          className="flex items-center gap-1 rounded-lg border border-borderSubtle bg-[#111827] p-1 shrink-0"
        >
          <button
            type="button"
            onClick={() => setActiveTab('control-tower')}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === 'control-tower'
                ? 'bg-[#162033] text-[#F8FAFC] border border-[#38BDF8]/30 shadow-sm'
                : 'text-[#94A3B8] hover:text-[#F8FAFC] border border-transparent'
            }`}
          >
            <LayoutDashboard className="h-3.5 w-3.5" />
            <span>Control Tower</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('analytics')}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === 'analytics'
                ? 'bg-[#162033] text-[#F8FAFC] border border-[#38BDF8]/30 shadow-sm'
                : 'text-[#94A3B8] hover:text-[#F8FAFC] border border-transparent'
            }`}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            <span>Analytics &amp; ROI</span>
          </button>
        </nav>

        {/* Right Telemetry Badges */}
        <div className="flex items-center gap-2 shrink-0">
          <div className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-[#10B981]/30 bg-[#10B981]/10 px-2.5 py-1 text-[10.5px] font-mono font-medium text-[#6EE7B7] tabular-nums">
            <Sparkles className="h-3 w-3 text-[#10B981]" />
            <span>≥435 / 1,000 cr protected</span>
          </div>

          <div
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10.5px] font-mono font-semibold tracking-wide ${
              sseConnected
                ? 'border-[#10B981]/35 bg-[#10B981]/12 text-[#34D399]'
                : 'border-[#F59E0B]/35 bg-[#F59E0B]/12 text-[#FBBF24]'
            }`}
            title={lastError ? `Backend error: ${lastError}` : 'Real-time Server-Sent Events stream'}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                sseConnected ? 'bg-[#10B981] live-dot-pulse' : 'bg-[#F59E0B]'
              }`}
            />
            <span>{sseConnected ? 'LIVE SSE' : 'RECONNECTING'}</span>
          </div>
        </div>
      </header>

      {/* Main Content Area — Single-screen 16:9 fit */}
      <main className="flex-1 min-h-0 p-3 flex flex-col gap-3 overflow-hidden">
        {activeTab === 'control-tower' ? (
          <>
            {/* Zone 1: Top KPI Strip */}
            <KpiStrip kpis={state.kpis} />

            {/* Zones 2, 3, 4: Simulator | Decision Trail | Escalation Dossier */}
            <div className="flex-1 min-h-0 grid grid-cols-12 gap-3 overflow-hidden">
              <div className="col-span-12 lg:col-span-3 min-h-0 h-full overflow-hidden">
                <DemoSimulator
                  orders={state.orders}
                  activeAction={activeAction}
                  demoRunning={demoRunning}
                  onTrigger={handleSimulatorTrigger}
                />
              </div>

              <div className="col-span-12 lg:col-span-5 min-h-0 h-full overflow-hidden">
                <DecisionTrail logs={state.audit_logs} />
              </div>

              <div className="col-span-12 lg:col-span-4 min-h-0 h-full overflow-hidden">
                <EscalationDossier
                  escalations={state.escalations}
                  ndrEvents={state.ndr_events}
                  auditLogs={state.audit_logs}
                  kippsInboxUrl={kippsInboxUrl}
                  onResolveEscalation={handleResolveEscalation}
                  onDownloadEvidence={handleDownloadEvidence}
                />
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 min-h-0 overflow-hidden">
            <AnalyticsRoiTab heatmap={state.pincode_heatmap} />
          </div>
        )}
      </main>

      {/* Non-intrusive bottom-right progress/action toast */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className={`fixed bottom-4 right-4 z-50 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs font-medium shadow-xl backdrop-blur ${
            toast.kind === 'error'
              ? 'border-[#F43F5E]/40 bg-[#1F1218]/95 text-[#FDA4AF]'
              : toast.kind === 'success'
                ? 'border-[#10B981]/40 bg-[#0B1F19]/95 text-[#6EE7B7]'
                : 'border-[#38BDF8]/40 bg-[#0D1A2B]/95 text-[#7DD3FC]'
          }`}
        >
          {toast.kind === 'error' ? (
            <XCircle className="h-4 w-4 text-[#F43F5E] shrink-0" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-[#10B981] shrink-0" />
          )}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  );
}
