import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, RefreshCw, Truck } from 'lucide-react';
import { fetchCouriers } from '../api';
import type { CourierScorecardResponse } from '../types';

interface CourierScorecardPanelProps {
  refreshKey?: number;
}

function formatPct(rate: number): string {
  const pct = rate > 1 ? rate : rate * 100;
  return `${pct.toFixed(1)}%`;
}

function rateFraction(rate: number): number {
  const frac = rate > 1 ? rate / 100 : rate;
  return Math.min(1, Math.max(0.02, frac));
}

export function CourierScorecardPanel({ refreshKey = 0 }: CourierScorecardPanelProps) {
  const [data, setData] = useState<CourierScorecardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await fetchCouriers();
      setData(next);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load courier scorecard');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const couriers = data?.couriers ?? [];
  const thresholdPct = data ? formatPct(data.alert_threshold) : '15.0%';

  return (
    <section
      aria-labelledby="courier-scorecard-heading"
      className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <Truck className="h-4 w-4 text-[#FB7185] shrink-0" aria-hidden="true" />
            <h2 id="courier-scorecard-heading" className="text-sm font-semibold text-[#F8FAFC]">
              Courier scorecard
            </h2>
          </div>
          <p className="text-[10.5px] text-[#94A3B8] mt-0.5">
            Verified fake-NDR rate from merchant shipments
            {data ? ` · alert at ≥${thresholdPct} (min ${data.min_sample} shipments)` : ''}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          aria-label="Refresh courier scorecard"
          className="shrink-0 rounded-md border border-borderSubtle bg-[#162033] p-1.5 text-[#94A3B8] hover:text-[#F8FAFC] hover:border-[#38BDF8]/40 disabled:opacity-50 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        </button>
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded-lg border border-[#F43F5E]/35 bg-[#1F1218] px-3 py-2 text-[11.5px] text-[#FDA4AF]"
        >
          {error}
        </div>
      ) : !data ? (
        <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-3 py-6 text-center text-[11.5px] text-[#64748B]">
          Loading courier scorecard…
        </div>
      ) : couriers.length === 0 ? (
        <p className="text-[12px] text-[#64748B]">
          No dispatched courier shipments recorded yet.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {couriers.map((row) => (
            <li
              key={row.courier}
              className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-3 py-2.5 flex flex-col gap-2"
            >
              <div className="flex items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-[#E2E8F0] font-medium truncate">{row.courier}</span>
                  {row.alert && (
                    <span className="inline-flex items-center gap-1 rounded border border-[#F43F5E]/40 bg-[#F43F5E]/15 px-1.5 py-0.5 text-[10px] font-medium text-[#FDA4AF] shrink-0">
                      <AlertTriangle className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
                      Alert
                    </span>
                  )}
                  {!row.has_enough_sample && (
                    <span className="rounded border border-borderSubtle bg-[#162033] px-1.5 py-0.5 text-[10px] text-[#94A3B8] shrink-0">
                      Low sample
                    </span>
                  )}
                </div>
                <span
                  className={`font-mono font-semibold tabular-nums shrink-0 ${
                    row.alert ? 'text-[#FB7185]' : 'text-[#F8FAFC]'
                  }`}
                >
                  {formatPct(row.fake_ndr_rate)}
                </span>
              </div>

              <div className="h-1.5 w-full rounded-full bg-[#1E293B] overflow-hidden">
                {row.fake_ndr_with_evidence > 0 && (
                  <div
                    className={`bar-fill h-full w-full rounded-full ${
                      row.alert ? 'bg-[#F43F5E]' : row.has_enough_sample ? 'bg-[#F59E0B]' : 'bg-[#64748B]'
                    }`}
                    style={{ transform: `scaleX(${rateFraction(row.fake_ndr_rate)})` }}
                  />
                )}
              </div>

              <div className="flex items-center justify-between text-[10.5px] font-mono text-[#64748B] tabular-nums">
                <span>
                  {row.shipments} {row.shipments === 1 ? 'shipment' : 'shipments'}
                </span>
                <span>
                  {row.fake_ndr_with_evidence} verified fake{' '}
                  {row.fake_ndr_with_evidence === 1 ? 'NDR' : 'NDRs'}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
