import { useEffect, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent as ReactKeyboardEvent } from 'react';
import { Eye, EyeOff, KeyRound, Trash2, X } from 'lucide-react';

interface AdminTokenModalProps {
  open: boolean;
  hasToken: boolean;
  initialError?: string | null;
  pendingLabel?: string | null;
  onSave: (token: string) => void;
  onClear: () => void;
  onClose: () => void;
}

export function AdminTokenModal({
  open,
  hasToken,
  initialError,
  pendingLabel,
  onSave,
  onClear,
  onClose,
}: AdminTokenModalProps) {
  const [value, setValue] = useState('');
  const [showValue, setShowValue] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    returnFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setValue('');
    setShowValue(false);
    setLocalError(null);
    const id = window.requestAnimationFrame(() => inputRef.current?.focus());
    return () => {
      window.cancelAnimationFrame(id);
      returnFocusRef.current?.focus();
    };
  }, [open]);

  if (!open) return null;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = value.trim();
    if (!trimmed) {
      setLocalError('Enter the admin token before saving.');
      inputRef.current?.focus();
      return;
    }
    setLocalError(null);
    onSave(trimmed);
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
      return;
    }
    if (event.key === 'Tab' && dialogRef.current) {
      const focusable = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => el.offsetParent !== null);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || !dialogRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !dialogRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }
  };

  const displayedError = localError || initialError;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#020617]/75 backdrop-blur-sm p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={handleKeyDown}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="admin-token-title"
        aria-describedby="admin-token-desc"
        className="w-full max-w-md rounded-xl border border-borderSubtle bg-[#111827] shadow-2xl toast-enter"
      >
        <div className="flex items-start justify-between gap-3 px-4 pt-4 pb-3 border-b border-borderSubtle">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-lg border border-[#38BDF8]/30 bg-[#38BDF8]/10 flex items-center justify-center text-[#38BDF8] shrink-0">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <h2 id="admin-token-title" className="text-[13.5px] font-semibold text-[#F8FAFC] leading-tight">
                Admin token
              </h2>
              <p className="text-[11px] text-[#94A3B8] mt-0.5">
                {hasToken ? 'Token saved in this tab session' : 'Optional for local dev · required when configured'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close admin token dialog"
            className="rounded-md p-1 text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-[#162033] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-4 flex flex-col gap-3">
          <p id="admin-token-desc" className="text-[12px] leading-relaxed text-[#CBD5E1]">
            {pendingLabel
              ? `The backend rejected “${pendingLabel}” (HTTP 401). Enter the runtime X-Admin-Token to continue.`
              : 'Mutating dashboard and simulator requests send this token as the X-Admin-Token header.'}
          </p>

          {displayedError && (
            <div
              role="alert"
              className="rounded-lg border border-[#F43F5E]/35 bg-[#1F1218] px-3 py-2 text-[11.5px] text-[#FDA4AF]"
            >
              {displayedError}
            </div>
          )}

          <div className="flex flex-col gap-1.5">
            <label htmlFor="admin-token-input" className="text-[11.5px] font-medium text-[#E2E8F0]">
              X-Admin-Token
            </label>
            <div className="relative flex items-center">
              <input
                ref={inputRef}
                id="admin-token-input"
                type={showValue ? 'text' : 'password'}
                value={value}
                onChange={(e) => {
                  setValue(e.target.value);
                  if (localError) setLocalError(null);
                }}
                autoComplete="off"
                spellCheck={false}
                placeholder={hasToken ? 'Enter a new token to replace the saved one' : 'Paste operator token'}
                className="w-full rounded-lg border border-borderSubtle bg-[#0F172A] px-3 py-2 pr-9 text-[12px] font-mono text-[#F8FAFC] placeholder:text-[#64748B] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
              />
              <button
                type="button"
                onClick={() => setShowValue((v) => !v)}
                aria-label={showValue ? 'Hide token' : 'Show token'}
                className="absolute right-2 rounded p-1 text-[#94A3B8] hover:text-[#F8FAFC] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
              >
                {showValue ? <EyeOff className="h-3.5 w-3.5" aria-hidden="true" /> : <Eye className="h-3.5 w-3.5" aria-hidden="true" />}
              </button>
            </div>
            <p className="text-[11px] text-[#64748B]">
              Stored only in this browser tab’s <code className="font-mono text-[#94A3B8]">sessionStorage</code> (or memory) — never bundled into the build.
            </p>
          </div>

          <div className="flex items-center justify-between gap-2 pt-1">
            <div>
              {hasToken && (
                <button
                  type="button"
                  onClick={onClear}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[#F43F5E]/35 bg-[#F43F5E]/10 hover:bg-[#F43F5E]/20 px-2.5 py-1.5 text-[11.5px] font-medium text-[#FDA4AF] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Clear token
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-borderSubtle bg-[#162033] hover:bg-[#1E293B] px-3 py-1.5 text-[11.5px] font-medium text-[#CBD5E1] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#38BDF8]"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-lg bg-[#10B981] hover:bg-[#059669] px-3.5 py-1.5 text-[11.5px] font-semibold text-[#052E16] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#F8FAFC]"
              >
                {pendingLabel ? 'Save & retry' : 'Save token'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
