import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { CheckCircle2, RotateCcw, Save, SlidersHorizontal } from 'lucide-react';
import { fetchMerchantSettings, isAdminAuthError, updateMerchantSettings } from '../api';
import type { MerchantSettings, MerchantSettingsUpdate } from '../types';

interface MerchantSettingsPanelProps {
  merchantId?: string;
  connectionEpoch?: number;
  onAdminAuthError?: (label: string, message: string, retry: () => Promise<void>) => void;
  onSaved?: (settings: MerchantSettings) => void;
}

interface FormValues {
  upi_discount_inr: string;
  hold_window_minutes: string;
  sla_p1_minutes: string;
  sla_p2_minutes: string;
  sla_p3_minutes: string;
  holdout_pct: string;
}

function toFormValues(s: MerchantSettings): FormValues {
  return {
    upi_discount_inr: String(s.upi_discount_inr),
    hold_window_minutes: String(s.hold_window_minutes),
    sla_p1_minutes: String(s.sla_p1_minutes),
    sla_p2_minutes: String(s.sla_p2_minutes),
    sla_p3_minutes: String(s.sla_p3_minutes),
    holdout_pct: String(s.holdout_pct),
  };
}

function parseNumericField(raw: string, label: string): { value: number } | { error: string } {
  const trimmed = raw.trim();
  if (!trimmed) return { error: `${label} is required.` };
  const num = Number(trimmed);
  if (!Number.isFinite(num)) return { error: `${label} must be a valid number.` };
  return { value: num };
}

export function MerchantSettingsPanel({
  merchantId = 'default',
  connectionEpoch = 0,
  onAdminAuthError,
  onSaved,
}: MerchantSettingsPanelProps) {
  const [saved, setSaved] = useState<MerchantSettings | null>(null);
  const [form, setForm] = useState<FormValues | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await fetchMerchantSettings(merchantId);
      setSaved(next);
      setForm(toFormValues(next));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load merchant settings');
    } finally {
      setLoading(false);
    }
  }, [merchantId]);

  useEffect(() => {
    void load();
  }, [load, connectionEpoch]);

  const updateField = (key: keyof FormValues, value: string) => {
    setForm((prev) => (prev ? { ...prev, [key]: value } : prev));
    if (error) setError(null);
    if (successMsg) setSuccessMsg(null);
  };

  const submitPayload = useCallback(
    async (payload: MerchantSettingsUpdate) => {
      setSaving(true);
      setError(null);
      setSuccessMsg(null);
      try {
        const updated = await updateMerchantSettings(payload);
        setSaved(updated);
        setForm(toFormValues(updated));
        setSuccessMsg('Settings saved.');
        onSaved?.(updated);
      } catch (err) {
        if (isAdminAuthError(err) && onAdminAuthError) {
          onAdminAuthError(
            'Save merchant settings',
            err.message,
            () => submitPayload(payload),
          );
          return;
        }
        setError(err instanceof Error ? err.message : 'Unable to save settings');
      } finally {
        setSaving(false);
      }
    },
    [onAdminAuthError, onSaved],
  );

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form) return;

    const upi = parseNumericField(form.upi_discount_inr, 'UPI discount');
    if ('error' in upi) return setError(upi.error);
    const hold = parseNumericField(form.hold_window_minutes, 'Hold window');
    if ('error' in hold) return setError(hold.error);
    const p1 = parseNumericField(form.sla_p1_minutes, 'SLA P1');
    if ('error' in p1) return setError(p1.error);
    const p2 = parseNumericField(form.sla_p2_minutes, 'SLA P2');
    if ('error' in p2) return setError(p2.error);
    const p3 = parseNumericField(form.sla_p3_minutes, 'SLA P3');
    if ('error' in p3) return setError(p3.error);
    const holdout = parseNumericField(form.holdout_pct, 'Holdout %');
    if ('error' in holdout) return setError(holdout.error);

    // Send to server so server-side validation (HTTP 422) is authoritative.
    void submitPayload({
      merchant_id: merchantId,
      upi_discount_inr: upi.value,
      hold_window_minutes: Math.round(hold.value),
      sla_p1_minutes: Math.round(p1.value),
      sla_p2_minutes: Math.round(p2.value),
      sla_p3_minutes: Math.round(p3.value),
      holdout_pct: holdout.value,
    });
  };

  const handleReset = () => {
    if (!saved) return;
    setForm(toFormValues(saved));
    setError(null);
    setSuccessMsg(null);
  };

  const inputClass =
    'w-full rounded-lg border border-borderSubtle bg-[#0F172A] px-2.5 py-1.5 text-[12px] font-mono text-[#F8FAFC] tabular-nums focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]';

  return (
    <section
      aria-labelledby="merchant-settings-heading"
      className="rounded-xl border border-borderSubtle bg-[#111827] p-4 flex flex-col gap-3"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-[#38BDF8] shrink-0" aria-hidden="true" />
            <h2 id="merchant-settings-heading" className="text-sm font-semibold text-[#F8FAFC]">
              Merchant settings
            </h2>
          </div>
          <p className="text-[10.5px] text-[#94A3B8] mt-0.5">
            Merchant <code className="font-mono text-[#CBD5E1]">{merchantId}</code> · saves require{' '}
            <code className="font-mono text-[#CBD5E1]">X-Admin-Token</code> when enabled
          </p>
        </div>
        {saved?.updated_at && (
          <span className="shrink-0 text-[10px] font-mono text-[#64748B] tabular-nums">
            Updated
          </span>
        )}
      </div>

      {loading ? (
        <div className="rounded-lg border border-borderSubtle bg-[#0F172A]/80 px-3 py-6 text-center text-[11.5px] text-[#64748B]">
          Loading settings…
        </div>
      ) : !form ? (
        <div
          role="alert"
          className="rounded-lg border border-[#F43F5E]/35 bg-[#1F1218] px-3 py-3 flex items-center justify-between gap-3 text-[11.5px] text-[#FDA4AF]"
        >
          <span>{error || 'Unable to load merchant settings.'}</span>
          <button
            type="button"
            onClick={() => void load()}
            className="shrink-0 rounded-md border border-[#F43F5E]/40 bg-[#F43F5E]/15 hover:bg-[#F43F5E]/25 px-2.5 py-1 text-[11px] font-medium text-[#FDA4AF] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
          >
            Retry
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-3">
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
            <div className="flex flex-col gap-1">
              <label htmlFor="setting-upi-discount" className="text-[11px] font-medium text-[#CBD5E1]">
                UPI discount (₹)
              </label>
              <input
                id="setting-upi-discount"
                type="number"
                step="1"
                value={form.upi_discount_inr}
                onChange={(e) => updateField('upi_discount_inr', e.target.value)}
                className={inputClass}
              />
              <span className="text-[10px] text-[#64748B]">Code cap ₹150</span>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="setting-holdout-pct" className="text-[11px] font-medium text-[#CBD5E1]">
                Holdout share (%)
              </label>
              <input
                id="setting-holdout-pct"
                type="number"
                step="0.5"
                value={form.holdout_pct}
                onChange={(e) => updateField('holdout_pct', e.target.value)}
                className={inputClass}
              />
              <span className="text-[10px] text-[#64748B]">0–50%</span>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="setting-hold-window" className="text-[11px] font-medium text-[#CBD5E1]">
                Hold window (min)
              </label>
              <input
                id="setting-hold-window"
                type="number"
                step="5"
                value={form.hold_window_minutes}
                onChange={(e) => updateField('hold_window_minutes', e.target.value)}
                className={inputClass}
              />
              <span className="text-[10px] text-[#64748B]">Pre-dispatch wait</span>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="setting-sla-p1" className="text-[11px] font-medium text-[#CBD5E1]">
                SLA P1 (min)
              </label>
              <input
                id="setting-sla-p1"
                type="number"
                step="1"
                value={form.sla_p1_minutes}
                onChange={(e) => updateField('sla_p1_minutes', e.target.value)}
                className={inputClass}
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="setting-sla-p2" className="text-[11px] font-medium text-[#CBD5E1]">
                SLA P2 (min)
              </label>
              <input
                id="setting-sla-p2"
                type="number"
                step="1"
                value={form.sla_p2_minutes}
                onChange={(e) => updateField('sla_p2_minutes', e.target.value)}
                className={inputClass}
              />
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="setting-sla-p3" className="text-[11px] font-medium text-[#CBD5E1]">
                SLA P3 (min)
              </label>
              <input
                id="setting-sla-p3"
                type="number"
                step="1"
                value={form.sla_p3_minutes}
                onChange={(e) => updateField('sla_p3_minutes', e.target.value)}
                className={inputClass}
              />
            </div>
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-[#F43F5E]/35 bg-[#1F1218] px-3 py-2 text-[11.5px] text-[#FDA4AF]"
            >
              {error}
            </div>
          )}

          {successMsg && !error && (
            <div
              role="status"
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#10B981]/35 bg-[#0B1F19] px-3 py-2 text-[11.5px] text-[#6EE7B7]"
            >
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{successMsg}</span>
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={handleReset}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg border border-borderSubtle bg-[#162033] hover:bg-[#1E293B] disabled:opacity-50 px-2.5 py-1.5 text-[11.5px] font-medium text-[#CBD5E1] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Reset
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#10B981] hover:bg-[#059669] disabled:opacity-50 px-3 py-1.5 text-[11.5px] font-semibold text-[#052E16] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#F8FAFC]"
            >
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              {saving ? 'Saving…' : 'Save settings'}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
