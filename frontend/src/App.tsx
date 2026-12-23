import { useCallback, useEffect, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent } from 'react';
import { BarChart3, CheckCircle2, KeyRound, LayoutDashboard, MessageCircle, Shield, XCircle } from 'lucide-react';
import {
  EMPTY_STATE,
  clearAdminToken,
  downloadEvidencePack,
  fetchDashboardState,
  getStreamUrl,
  hasAdminToken,
  isAdminAuthError,
  normalizeState,
  postAction,
  setAdminToken,
} from './api';
import { AdminTokenModal } from './components/AdminTokenModal';
import { AnalyticsRoiTab } from './components/AnalyticsRoiTab';
import { BuyerJourney } from './components/BuyerJourney';
import { ComplianceStrip } from './components/ComplianceStrip';
import { DecisionTrail } from './components/DecisionTrail';
import { DemoSimulator } from './components/DemoSimulator';
import { EscalationDossier } from './components/EscalationDossier';
import { KpiStrip } from './components/KpiStrip';
import { PanelErrorBoundary } from './components/PanelErrorBoundary';
import type { DashboardState, SseUpdateEvent } from './types';

type TabKey = 'control-tower' | 'journey' | 'analytics';

const TABS: Array<{ key: TabKey; label: string; icon: typeof LayoutDashboard }> = [
  { key: 'control-tower', label: 'Control tower', icon: LayoutDashboard },
  { key: 'journey', label: 'Buyer journey', icon: MessageCircle },
  { key: 'analytics', label: 'Analytics and ROI', icon: BarChart3 },
];

const SCENE_LABELS: Record<string, string> = {
  'cod-shield': 'COD shield',
  'silent-buyer': 'Silent buyer follow-ups',
  'ndr-rescue': 'Fake-NDR rescue',
  'resolve-deliver': 'Human review and delivery',
  guardrails: 'Guardrails',
};

// The full demo takes about 40 s at pace 1; this only releases the button if the
// completion event is lost.
const DEMO_SAFETY_RELEASE_MS = 150_000;

interface ToastMessage {
  id: number;
  kind: 'info' | 'success' | 'error';
  text: string;
}

interface SceneProgress {
  scene: string;
  index: number;
  total: number;
}

function initialTab(): TabKey {
  const tab = new URLSearchParams(window.location.search).get('tab');
  return tab === 'journey' || tab === 'analytics' ? tab : 'control-tower';
}

/** ?present hides toasts so screen recordings stay clean. */
const PRESENT_MODE = new URLSearchParams(window.location.search).has('present');

/** Optional ?pace= query value (0–10) to slow the scripted demo down for recordings. */
function demoPaceParam(): string | null {
  const raw = new URLSearchParams(window.location.search).get('pace');
  if (raw === null) return null;
  const pace = Number(raw);
  return Number.isFinite(pace) && pace >= 0 && pace <= 10 ? String(pace) : null;
}

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>(initialTab);
  const [state, setState] = useState<DashboardState>(EMPTY_STATE);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [sseConnected, setSseConnected] = useState(false);
  const [activeAction, setActiveAction] = useState<string | null>(null);
  const [demoRunning, setDemoRunning] = useState(false);
  const [sceneProgress, setSceneProgress] = useState<SceneProgress | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [tokenModalOpen, setTokenModalOpen] = useState(false);
  const [tokenSaved, setTokenSaved] = useState<boolean>(() => hasAdminToken());
  const [tokenError, setTokenError] = useState<string | null>(null);
  const [pendingActionLabel, setPendingActionLabel] = useState<string | null>(null);

  const toastTimerRef = useRef<number | null>(null);
  const demoTimerRef = useRef<number | null>(null);
  const refreshTimerRef = useRef<number | null>(null);
  const pendingRetryRef = useRef<(() => Promise<void>) | null>(null);
  // While the scripted demo runs, the Buyer journey follows the order each scene is about,
  // until the operator picks an order by hand.
  const followLiveRef = useRef(true);

  const showToast = useCallback((kind: ToastMessage['kind'], text: string) => {
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    setToast({ id: Date.now(), kind, text });
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, 4000);
  }, []);

  const refreshState = useCallback(async () => {
    try {
      setState(await fetchDashboardState());
      setLastError(null);
    } catch (err) {
      setLastError(err instanceof Error ? err.message : 'Unable to reach the backend');
    }
  }, []);

  /** Coalesce bursts of audit-log events into one state fetch. */
  const scheduleRefresh = useCallback(() => {
    if (refreshTimerRef.current) window.clearTimeout(refreshTimerRef.current);
    refreshTimerRef.current = window.setTimeout(() => {
      refreshTimerRef.current = null;
      void refreshState();
    }, 500);
  }, [refreshState]);

  /** Release the demo controls even if the completion event never arrives. */
  const armDemoSafety = useCallback(() => {
    if (demoTimerRef.current) window.clearTimeout(demoTimerRef.current);
    demoTimerRef.current = window.setTimeout(() => {
      demoTimerRef.current = null;
      setDemoRunning(false);
      setSceneProgress(null);
      void refreshState();
    }, DEMO_SAFETY_RELEASE_MS);
  }, [refreshState]);

  const finishDemo = useCallback(
    (snapshot: DashboardState | null, sceneCount: number) => {
      setDemoRunning(false);
      setSceneProgress(null);
      if (demoTimerRef.current) {
        window.clearTimeout(demoTimerRef.current);
        demoTimerRef.current = null;
      }
      const compliance = snapshot?.compliance;
      const label = sceneCount === 1 ? 'Scene complete.' : 'Demo complete.';
      showToast(
        'success',
        compliance ? `${label} ${compliance.met} of ${compliance.total} submission checks met.` : label,
      );
    },
    [showToast],
  );

  // Initial fetch plus the SSE stream, with automatic reconnect.
  useEffect(() => {
    void refreshState();

    let source: EventSource | null = null;
    let reconnectTimer: number | null = null;
    let cancelled = false;

    const handlePayload = (raw: string) => {
      if (cancelled) return;
      let event: SseUpdateEvent;
      try {
        event = JSON.parse(raw) as SseUpdateEvent;
      } catch {
        scheduleRefresh();
        return;
      }

      const snapshot = event.state ? normalizeState(event.state) : null;
      if (snapshot) {
        if (refreshTimerRef.current) {
          window.clearTimeout(refreshTimerRef.current);
          refreshTimerRef.current = null;
        }
        setState(snapshot);
      } else if (event.log) {
        const incoming = event.log;
        setState((prev) =>
          prev.audit_logs.some((l) => l.id === incoming.id)
            ? prev
            : { ...prev, audit_logs: [incoming, ...prev.audit_logs] },
        );
        scheduleRefresh();
      } else if (event.type !== 'scene_start' && event.type !== 'scene_complete') {
        scheduleRefresh();
      }

      if (event.type === 'scene_start') {
        const scene = String(event.scene ?? '');
        // A demo started from another tab or a script still shows its progress here.
        setDemoRunning(true);
        armDemoSafety();
        setSceneProgress({ scene, index: Number(event.index ?? 0), total: Number(event.total ?? 0) });
        const focus = typeof event.order_id === 'string' ? event.order_id : null;
        if (focus && followLiveRef.current) setSelectedOrderId(focus);
      }
      if (event.type === 'full_demo_complete') {
        finishDemo(snapshot, Array.isArray(event.scenes) ? event.scenes.length : 0);
      }
    };

    const connect = () => {
      if (cancelled) return;
      source?.close();
      source = new EventSource(getStreamUrl());
      source.onopen = () => {
        if (cancelled) return;
        setSseConnected(true);
        setLastError(null);
      };
      // The backend names every event "update"; unnamed messages are handled too.
      source.addEventListener('update', (e) => handlePayload((e as MessageEvent<string>).data));
      source.onmessage = (e: MessageEvent<string>) => handlePayload(e.data);
      source.onerror = () => {
        if (cancelled) return;
        setSseConnected(false);
        source?.close();
        source = null;
        reconnectTimer = window.setTimeout(connect, 2500);
      };
    };

    connect();

    return () => {
      cancelled = true;
      source?.close();
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
      if (demoTimerRef.current) window.clearTimeout(demoTimerRef.current);
      if (refreshTimerRef.current) window.clearTimeout(refreshTimerRef.current);
    };
  }, [refreshState, scheduleRefresh, finishDemo, armDemoSafety]);

  const promptForAdminToken = useCallback((label: string, message: string, retry: () => Promise<void>) => {
    pendingRetryRef.current = retry;
    setPendingActionLabel(label);
    setTokenError(message);
    setTokenModalOpen(true);
  }, []);

  const handleSaveAdminToken = useCallback(
    (token: string) => {
      setAdminToken(token);
      setTokenSaved(hasAdminToken());
      setTokenError(null);
      const retry = pendingRetryRef.current;
      pendingRetryRef.current = null;
      setPendingActionLabel(null);
      setTokenModalOpen(false);
      if (retry) {
        void retry();
      } else {
        showToast('success', 'Admin token saved for this tab session.');
      }
    },
    [showToast],
  );

  const handleClearAdminToken = useCallback(() => {
    clearAdminToken();
    setTokenSaved(false);
    setTokenError(null);
    pendingRetryRef.current = null;
    setPendingActionLabel(null);
    setTokenModalOpen(false);
    showToast('info', 'Admin token cleared from this tab session.');
  }, [showToast]);

  const handleCloseAdminTokenModal = useCallback(() => {
    pendingRetryRef.current = null;
    setPendingActionLabel(null);
    setTokenError(null);
    setTokenModalOpen(false);
  }, []);

  const handleSimulatorTrigger = useCallback(
    async (actionKey: string, endpoint: string, label: string) => {
      const isFullDemo = actionKey === 'full-demo';
      setActiveAction(actionKey);
      if (isFullDemo) {
        setDemoRunning(true);
        followLiveRef.current = true;
      }

      const pace = isFullDemo ? demoPaceParam() : null;
      const url = pace === null ? endpoint : `${endpoint}${endpoint.includes('?') ? '&' : '?'}pace=${pace}`;

      try {
        await postAction(url);
        showToast(isFullDemo ? 'info' : 'success', isFullDemo ? 'Full demo running. Events stream in live.' : `${label}.`);
        await refreshState();
        if (isFullDemo) armDemoSafety();
      } catch (err) {
        if (isFullDemo) {
          setDemoRunning(false);
          setSceneProgress(null);
        }
        if (isAdminAuthError(err)) {
          promptForAdminToken(label, err.message, () => handleSimulatorTrigger(actionKey, endpoint, label));
        } else {
          showToast('error', `${label}: ${err instanceof Error ? err.message : 'action failed'}`);
        }
      } finally {
        setActiveAction(null);
      }
    },
    [refreshState, showToast, armDemoSafety, promptForAdminToken],
  );

  const openOrder = useCallback((orderId: string) => {
    followLiveRef.current = false;
    setSelectedOrderId(orderId);
    setActiveTab('journey');
  }, []);

  const selectOrder = useCallback((orderId: string) => {
    followLiveRef.current = false;
    setSelectedOrderId(orderId);
  }, []);

  const handleResolveEscalation = useCallback(
    async (escalationId: number, resolutionAction: string) => {
      try {
        await postAction(`/api/v1/dashboard/escalations/${escalationId}/resolve`, {
          resolution_action: resolutionAction,
          operator_note: 'Reviewed the handoff brief and evidence in the KavachWA control tower.',
        });
        showToast('success', `ESC-${escalationId} resolved (${resolutionAction.toLowerCase().replace(/_/g, ' ')}).`);
        await refreshState();
      } catch (err) {
        if (isAdminAuthError(err)) {
          promptForAdminToken(
            `Resolve ESC-${escalationId}`,
            err.message,
            () => handleResolveEscalation(escalationId, resolutionAction),
          );
        } else {
          showToast('error', err instanceof Error ? err.message : 'Unable to resolve the escalation');
        }
      }
    },
    [refreshState, showToast, promptForAdminToken],
  );

  const handleDownloadEvidence = useCallback(
    async (orderId: string) => {
      try {
        const digest = await downloadEvidencePack(orderId);
        const shortHash = digest ? ` (SHA-256 ${digest.slice(0, 10)}…)` : '';
        showToast('success', `Downloaded the masked evidence pack for ${orderId}${shortHash}.`);
      } catch (err) {
        showToast('error', err instanceof Error ? err.message : 'Download failed');
      }
    },
    [showToast],
  );

  const handleTabKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();
    const current = TABS.findIndex((t) => t.key === activeTab);
    const step = event.key === 'ArrowRight' ? 1 : -1;
    const next = TABS[(current + step + TABS.length) % TABS.length];
    setActiveTab(next.key);
    document.getElementById(`tab-${next.key}`)?.focus();
  };

  const kippsInboxUrl =
    typeof state.config?.kipps_inbox_url === 'string' && state.config.kipps_inbox_url.trim()
      ? state.config.kipps_inbox_url
      : 'https://app.kipps.ai/inbox';
  const crmMode = state.config?.kipps_crm_mode === 'live' ? 'live' : 'mock';

  return (
    <div
      className="h-screen w-screen overflow-hidden bg-[#0B1120] text-[#F8FAFC] flex flex-col"
      data-demo-running={demoRunning ? 'true' : 'false'}
    >
      <header className="shrink-0 h-14 px-4 border-b border-borderSubtle bg-[#0D1424] flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <div className="h-8 w-8 rounded-lg border border-[#10B981]/35 bg-[#10B981]/12 flex items-center justify-center text-[#10B981] shrink-0">
            <Shield className="h-4 w-4" strokeWidth={2} aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h1 className="text-sm font-semibold text-[#F8FAFC] leading-none">KavachWA</h1>
            <p className="text-[11px] text-[#94A3B8] truncate leading-tight mt-1">
              COD RTO shield and fake-NDR rescue on Kipps WhatsApp
            </p>
          </div>
        </div>

        <div
          role="tablist"
          aria-label="Views"
          onKeyDown={handleTabKeyDown}
          className="flex items-center gap-1 rounded-lg border border-borderSubtle bg-[#111827] p-1 shrink-0"
        >
          {TABS.map(({ key, label, icon: Icon }) => {
            const selected = activeTab === key;
            return (
              <button
                key={key}
                id={`tab-${key}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`panel-${key}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => setActiveTab(key)}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8] ${
                  selected
                    ? 'bg-[#162033] text-[#F8FAFC] border border-[#38BDF8]/30'
                    : 'text-[#94A3B8] hover:text-[#F8FAFC] border border-transparent'
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {demoRunning && !PRESENT_MODE && (
            <div
              role="status"
              className="hidden lg:inline-flex items-center gap-1.5 rounded-full border border-[#10B981]/30 bg-[#10B981]/10 px-2.5 py-1 text-[11px] font-medium text-[#6EE7B7] tabular-nums"
            >
              {sceneProgress
                ? `Scene ${sceneProgress.index} of ${sceneProgress.total}: ${SCENE_LABELS[sceneProgress.scene] ?? sceneProgress.scene}`
                : 'Starting the demo…'}
            </div>
          )}
          <div
            className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-borderSubtle bg-[#111827] px-2.5 py-1 text-[11px] font-medium text-[#CBD5E1]"
            title={
              crmMode === 'live'
                ? 'Contact upserts are written to the Kipps Contacts API for allowlisted phones.'
                : 'Contact upserts are recorded locally with the exact payload the Kipps Contacts API receives.'
            }
          >
            Kipps CRM: {crmMode}
          </div>
          <button
            type="button"
            onClick={() => {
              setTokenError(null);
              setPendingActionLabel(null);
              pendingRetryRef.current = null;
              setTokenModalOpen(true);
            }}
            aria-label={tokenSaved ? 'Manage saved admin token' : 'Set admin token'}
            title={
              tokenSaved
                ? 'X-Admin-Token saved in this tab session (click to update or clear)'
                : 'Set runtime X-Admin-Token for protected dashboard and simulator writes'
            }
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8] ${
              tokenSaved
                ? 'border-[#10B981]/35 bg-[#10B981]/12 text-[#6EE7B7] hover:bg-[#10B981]/20'
                : 'border-borderSubtle bg-[#111827] text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-[#162033]'
            }`}
          >
            <KeyRound className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span className="hidden sm:inline">{tokenSaved ? 'Token set' : 'Admin token'}</span>
          </button>
          <div
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
              sseConnected
                ? 'border-[#10B981]/35 bg-[#10B981]/12 text-[#34D399]'
                : 'border-[#F59E0B]/35 bg-[#F59E0B]/12 text-[#FBBF24]'
            }`}
            title={lastError ? `Backend error: ${lastError}` : 'Server-sent events stream'}
          >
            <span className={`h-2 w-2 rounded-full ${sseConnected ? 'bg-[#10B981]' : 'bg-[#F59E0B]'}`} aria-hidden="true" />
            <span>{sseConnected ? 'Live' : 'Reconnecting'}</span>
          </div>
        </div>
      </header>

      <main className="flex-1 min-h-0 p-3 flex flex-col gap-3 overflow-hidden">
        {activeTab === 'control-tower' && (
          <div
            id="panel-control-tower"
            role="tabpanel"
            aria-labelledby="tab-control-tower"
            className="flex-1 min-h-0 flex flex-col gap-3"
          >
            <PanelErrorBoundary name="KPI strip">
              <KpiStrip kpis={state.kpis} crmMode={crmMode} />
              <ComplianceStrip compliance={state.compliance} />
            </PanelErrorBoundary>
            <div className="flex-1 min-h-0 grid grid-cols-12 gap-3 overflow-hidden">
              <div className="col-span-12 lg:col-span-3 min-h-0 h-full overflow-hidden">
                <PanelErrorBoundary name="Demo simulator">
                  <DemoSimulator
                    orders={state.orders}
                    activeAction={activeAction}
                    demoRunning={demoRunning}
                    onTrigger={handleSimulatorTrigger}
                    onOpenOrder={openOrder}
                  />
                </PanelErrorBoundary>
              </div>
              <div className="col-span-12 lg:col-span-5 min-h-0 h-full overflow-hidden">
                <PanelErrorBoundary name="Decision trail">
                  <DecisionTrail logs={state.audit_logs} />
                </PanelErrorBoundary>
              </div>
              <div className="col-span-12 lg:col-span-4 min-h-0 h-full overflow-hidden">
                <PanelErrorBoundary name="Human handoff queue">
                  <EscalationDossier
                    escalations={state.escalations}
                    ndrEvents={state.ndr_events}
                    auditLogs={state.audit_logs}
                    kippsInboxUrl={kippsInboxUrl}
                    demoAudioAvailable={state.config?.demo_call_recording_available === true}
                    onResolveEscalation={handleResolveEscalation}
                    onDownloadEvidence={handleDownloadEvidence}
                  />
                </PanelErrorBoundary>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'journey' && (
          <div
            id="panel-journey"
            role="tabpanel"
            aria-labelledby="tab-journey"
            className="flex-1 min-h-0 flex flex-col gap-3"
          >
            <ComplianceStrip compliance={state.compliance} />
            <div className="flex-1 min-h-0">
              <PanelErrorBoundary name="Buyer journey">
                <BuyerJourney state={state} selectedOrderId={selectedOrderId} onSelectOrder={selectOrder} />
              </PanelErrorBoundary>
            </div>
          </div>
        )}

        {activeTab === 'analytics' && (
          <div id="panel-analytics" role="tabpanel" aria-labelledby="tab-analytics" className="flex-1 min-h-0 overflow-hidden">
            <PanelErrorBoundary name="Analytics">
              <AnalyticsRoiTab
                heatmap={state.pincode_heatmap}
                courierScorecard={state.courier_scorecard}
                kpis={state.kpis}
                onAdminAuthError={promptForAdminToken}
                onNotify={showToast}
              />
            </PanelErrorBoundary>
          </div>
        )}
      </main>

      <AdminTokenModal
        open={tokenModalOpen}
        hasToken={tokenSaved}
        initialError={tokenError}
        pendingLabel={pendingActionLabel}
        onSave={handleSaveAdminToken}
        onClear={handleClearAdminToken}
        onClose={handleCloseAdminTokenModal}
      />

      {toast && !PRESENT_MODE && (
        <div
          key={toast.id}
          role="status"
          aria-live="polite"
          className={`fixed bottom-4 right-4 z-50 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs font-medium shadow-xl toast-enter ${
            toast.kind === 'error'
              ? 'border-[#F43F5E]/40 bg-[#1F1218] text-[#FDA4AF]'
              : toast.kind === 'success'
                ? 'border-[#10B981]/40 bg-[#0B1F19] text-[#6EE7B7]'
                : 'border-[#38BDF8]/40 bg-[#0D1A2B] text-[#7DD3FC]'
          }`}
        >
          {toast.kind === 'error' ? (
            <XCircle className="h-4 w-4 text-[#F43F5E] shrink-0" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-[#10B981] shrink-0" aria-hidden="true" />
          )}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  );
}
