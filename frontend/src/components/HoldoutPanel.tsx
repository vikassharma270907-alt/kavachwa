import { useCallback, useEffect, useState } from 'react';
import { Database, FlaskConical, RefreshCw } from 'lucide-react';
import { fetchHoldout } from '../api';
import type { HoldoutGroupStats, HoldoutResponse } from '../types';

interface HoldoutPanelProps {
  refreshKey?: number;
}

function formatRatePct(stats: HoldoutGroupStats): string {
  if (stats.total <= 0) return '—';
  // Backend may return 0..1 fraction (standard) or 0..100 percentage.
  const raw = stats.rto_rate;
  const pct =
    raw > 1 ? raw : raw === 1 && stats.returned_rto < stats.total ? raw : raw * 100;
  return `${pct.toFixed(1)}%`;
}

function rateFraction(stats: HoldoutGroupStats): number {
  if (stats.total <= 0) return 0;
  const raw = stats.rto_rate;
  const frac =
    raw > 1 ? raw / 100 : raw === 1 && stats.returned_rto < stats.total ? raw / 100 : raw;
  return Math.min(1, Math.max(0.02, frac));
}

function GroupCard({
  label,
  subtitle,
  stats,
  barColor,
  minSample,
}: {
  label: string;
  subtitle: string;
  stats: HoldoutGroupStats;
  barColor: string;
  minSample: number;
}) {
  const meetsMin = stats.total >= minSample;
  return (
    <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 p-3 flex flex-col gap-2">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[12px] font-medium text-[#E2E8F0]">{label}</p>
          <p className="text-[10.5px] text-[#64748B]">{subtitle}</p>
        </div>
        <span
          className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-mono tabular-nums border ${
            meetsMin
              ? 'border-[#10B981]/30 bg-[#10B981]/10 text-[#6EE7B7]'
              : 'border-borderSubtle bg-[#162033] text-[#94A3B8]'
          }`}
        >
          n={stats.total}
        </span>
      </div>

      <div className="flex items-baseline justify-between gap-2">
        <span className="text-[10.5px] text-[#94A3B8]">RTO rate</span>
        <span className="font-mono text-lg font-semibold text-[#F8FAFC] tabular-nums leading-none">
          {formatRatePct(stats)}
        </span>
      </div>

      <div className="h-1.5 w-full rounded-full bg-[#1E293B] overflow-hidden">
        {stats.total > 0 && stats.returned_rto > 0 && (
          <div
            className={`bar-fill h-full w-full rounded-full ${barColor}`}
            style={{ transform: `scaleX(${rateFraction(stats)})` }}
          />
        )}
      </div>

      <div className="flex items-center justify-between text-[10.5px] font-mono text-[#64748B] tabular-nums">
        <span>{stats.delivered} delivered</span>
        <span>{stats.returned_rto} RTO</span>
      </div>
    </div>
  );
}

export function HoldoutPanel({ refreshKey = 0 }: HoldoutPanelProps) {
  const [data, setData] = useState<HoldoutResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await fetchHoldout();
      setData(next);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load holdout data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const hasEnough = data?.has_enough_data === true;
  const liftPp = data?.lift_pp;

  return (
    <section
      aria-labelledby="holdout-panel-heading"
      className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <FlaskConical className="h-4 w-4 text-[#38BDF8] shrink-0" aria-hidden="true" />
            <h2 id="holdout-panel-heading" className="text-sm font-semibold text-[#F8FAFC]">
              Holdout experiment
            </h2>
            {data && (
              <span className="rounded border border-borderSubtle bg-[#162033] px-1.5 py-0.5 text-[10px] font-mono text-[#CBD5E1] tabular-nums">
                {data.holdout_pct}% control
              </span>
            )}
          </div>
          <p className="mt-1 inline-flex items-center gap-1 text-[10.5px] text-[#94A3B8]">
            <Database className="h-3 w-3 text-[#64748B] shrink-0" aria-hidden="true" />
            <span>Measured from merchant orders in the DB — never vendor benchmarks.</span>
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          aria-label="Refresh holdout experiment metrics"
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
          Loading holdout stats…
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <GroupCard
              label="Control (holdout)"
              subtitle="No automated intervention"
              stats={data.control}
              barColor="bg-[#F59E0B]"
              minSample={data.min_sample_per_group}
            />
            <GroupCard
              label="Treatment"
              subtitle="KavachWA COD shield active"
              stats={data.treatment}
              barColor="bg-[#10B981]"
              minSample={data.min_sample_per_group}
            />
          </div>

          <div
            className={`rounded-lg border px-3 py-2.5 flex items-center justify-between gap-3 ${
              hasEnough
                ? 'border-[#10B981]/30 bg-[#10B981]/10'
                : 'border-borderSubtle bg-[#0F172A]/80'
            }`}
          >
            <div className="min-w-0">
              <p className="text-[11px] font-medium text-[#CBD5E1]">Measured lift (control − treatment)</p>
              <p className="text-[10.5px] text-[#64748B] mt-0.5 leading-snug">
                {data.note ||
                  (hasEnough
                    ? `Both groups meet minimum sample (n ≥ ${data.min_sample_per_group}).`
                    : `Requires at least ${data.min_sample_per_group} resolved orders per group.`)}
              </p>
            </div>
            <div className="shrink-0 text-right">
              {hasEnough && typeof liftPp === 'number' ? (
                <span
                  className={`font-mono text-base font-semibold tabular-nums ${
                    liftPp > 0
                      ? 'text-[#34D399]'
                      : liftPp < 0
                        ? 'text-[#FB7185]'
                        : 'text-[#F8FAFC]'
                  }`}
                >
                  {liftPp > 0 ? '+' : ''}
                  {liftPp.toFixed(1)} pp
                </span>
              ) : (
                <span className="inline-flex items-center rounded border border-[#F59E0B]/35 bg-[#F59E0B]/10 px-2 py-0.5 text-[11px] font-medium text-[#FBBF24]">
                  Not enough data
                </span>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
