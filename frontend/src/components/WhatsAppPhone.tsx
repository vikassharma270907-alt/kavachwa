import { useEffect, useRef } from 'react';
import {
  CheckCheck,
  ImageIcon,
  IndianRupee,
  Mic,
  Phone,
  Play,
  ShieldCheck,
  UserRound,
} from 'lucide-react';
import { resolveApiUrl } from '../api';
import type { ConversationMessageRecord, OrderRecord } from '../types';
import { formatTime, parseObject, playableRecordingUrl } from '../utils';

interface WhatsAppPhoneProps {
  order: OrderRecord | null;
  messages: ConversationMessageRecord[];
  /** Whether simulated calls have a bundled recording to play. */
  demoAudioAvailable?: boolean;
}

// WhatsApp dark-mode palette, so the mock-up reads as the buyer's real phone.
const WA = {
  chat: '#0B141A',
  header: '#202C33',
  incoming: '#202C33',
  outgoing: '#005C4B',
  text: '#E9EDEF',
  meta: '#8696A0',
  link: '#53BDEB',
  notice: '#182229',
  noticeText: '#FFD279',
};

function senderLabel(m: ConversationMessageRecord): string | null {
  if (m.sender === 'AI_AGENT') return 'KavachWA AI';
  if (m.sender === 'HUMAN_AGENT') return 'Specialist';
  if (m.sender === 'VOICE_AI') return 'Voice AI';
  return null;
}

function Waveform() {
  const bars = [6, 10, 14, 8, 16, 12, 6, 14, 18, 10, 8, 12, 16, 6, 10, 14, 8, 12, 6, 10];
  return (
    <div className="flex items-center gap-[2px] h-5" aria-hidden="true">
      {bars.map((h, i) => (
        <span key={i} className="w-[3px] rounded-full bg-[#8696A0]" style={{ height: `${h}px` }} />
      ))}
    </div>
  );
}

function CallLogPreview() {
  const rows = [
    ['Mom', '09:12', 'Incoming'],
    ['Office', '11:40', 'Outgoing'],
    ['Rahul', '16:05', 'Incoming'],
  ];
  return (
    <div className="w-full max-w-[224px] rounded-md bg-[#111B21] p-2 flex flex-col gap-1">
      <div className="text-[11px] text-[#8696A0]">Recents · Today</div>
      {rows.map(([name, time, kind]) => (
        <div key={name} className="flex items-center justify-between text-[11px] text-[#E9EDEF]">
          <span className="flex items-center gap-1.5">
            <Phone className="h-3 w-3 text-[#8696A0]" />
            {name}
          </span>
          <span className="text-[#8696A0] tabular-nums">
            {kind} · {time}
          </span>
        </div>
      ))}
    </div>
  );
}

function Bubble({ m, demoAudioAvailable }: { m: ConversationMessageRecord; demoAudioAvailable: boolean }) {
  const meta = parseObject(m.meta_json);
  const fromBuyer = m.direction === 'INBOUND' && m.sender === 'BUYER';
  const time = formatTime(m.created_at).slice(0, 5);

  if (m.kind === 'handoff') {
    return (
      <div className="flex justify-center">
        <div
          className="max-w-[85%] rounded-lg px-3 py-2 text-center text-xs leading-snug"
          style={{ background: WA.notice, color: WA.noticeText }}
        >
          <UserRound className="inline h-3.5 w-3.5 mr-1 -mt-0.5" />
          {m.body}
        </div>
      </div>
    );
  }

  if (m.kind === 'call') {
    const recorded = playableRecordingUrl(
      typeof meta.recorded_url === 'string' ? (meta.recorded_url as string) : null,
      demoAudioAvailable,
    );
    return (
      <div className="flex justify-center">
        <div className="w-[86%] rounded-lg px-3 py-2 text-xs" style={{ background: WA.notice, color: WA.text }}>
          <div className="flex items-center gap-1.5 font-medium" style={{ color: '#5EEAD4' }}>
            <Phone className="h-3.5 w-3.5" />
            {m.direction === 'OUTBOUND' ? 'Voice AI is calling…' : 'Voice AI call ended'}
            <span className="ml-auto tabular-nums" style={{ color: WA.meta }}>
              {time}
            </span>
          </div>
          <p className="mt-1 leading-snug" style={{ color: WA.meta }}>
            {m.body}
          </p>
          {recorded && (
            <audio controls preload="none" src={resolveApiUrl(recorded)} className="ops-audio mt-1.5 h-7 w-full" />
          )}
        </div>
      </div>
    );
  }

  const align = fromBuyer ? 'justify-end' : 'justify-start';
  const bg = fromBuyer ? WA.outgoing : WA.incoming;
  const label = senderLabel(m);
  const buttons = Array.isArray(meta.buttons) ? (meta.buttons as string[]) : [];

  return (
    <div className={`flex ${align}`}>
      <div className="max-w-[82%] flex flex-col gap-[2px]">
        {m.kind === 'template' && typeof meta.template_name === 'string' && (
          <span className="text-[11px] font-mono px-1" style={{ color: WA.meta }}>
            Utility template · {meta.template_name as string}
          </span>
        )}
        <div className="rounded-lg px-2.5 pt-1.5 pb-1 shadow-sm" style={{ background: bg, color: WA.text }}>
          {label && (
            <div className="text-[11px] font-medium mb-0.5" style={{ color: m.sender === 'HUMAN_AGENT' ? '#FFD279' : '#53BDEB' }}>
              {label}
            </div>
          )}
          {m.kind === 'template' && typeof meta.header === 'string' && (
            <div className="text-[12.5px] font-semibold mb-0.5">{meta.header as string}</div>
          )}

          {m.kind === 'voice_note' ? (
            <div className="flex flex-col gap-1 py-0.5">
              <div className="flex items-center gap-2">
                <span className="h-7 w-7 rounded-full flex items-center justify-center bg-[#00A884] shrink-0">
                  <Mic className="h-3.5 w-3.5 text-[#0B141A]" />
                </span>
                <Play className="h-3.5 w-3.5 text-[#E9EDEF] shrink-0" />
                <Waveform />
                <span className="text-[11px] tabular-nums" style={{ color: WA.meta }}>
                  0:{String(Number(meta.duration_seconds ?? 6)).padStart(2, '0')}
                </span>
              </div>
              <p className="border-l-2 border-[#00A884]/50 pl-2 text-[11px] leading-snug" style={{ color: '#D1D7DB' }}>
                “{m.body}”
              </p>
              <span className="text-[11px]" style={{ color: WA.meta }}>
                Transcribed by Kipps voice notes
              </span>
            </div>
          ) : m.kind === 'image' ? (
            <div className="flex flex-col gap-1 py-0.5">
              <CallLogPreview />
              <span className="flex items-center gap-1 text-[11px]" style={{ color: WA.meta }}>
                <ImageIcon className="h-3 w-3" />
                {m.body}
              </span>
            </div>
          ) : m.kind === 'payment_link' ? (
            <div className="flex flex-col gap-1.5 py-0.5">
              <p className="text-[12.5px] leading-snug">{m.body}</p>
              <div className="rounded-md bg-[#111B21] p-2 flex items-center justify-between gap-2">
                <div>
                  <div className="text-[11px]" style={{ color: WA.meta }}>
                    Razorpay · UPI
                  </div>
                  <div className="text-[13px] font-semibold tabular-nums">
                    ₹{Number(meta.payable_amount_inr ?? 0).toLocaleString('en-IN')}{' '}
                    <span className="text-[11px] line-through font-normal" style={{ color: WA.meta }}>
                      ₹{Number(meta.original_amount_inr ?? 0).toLocaleString('en-IN')}
                    </span>
                  </div>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full bg-[#00A884] px-2.5 py-1 text-[11px] font-semibold text-[#0B141A]">
                  <IndianRupee className="h-3 w-3" />
                  Pay
                </span>
              </div>
            </div>
          ) : (
            <p className="text-[12.5px] leading-snug whitespace-pre-line">{m.body}</p>
          )}

          {m.kind === 'template' && typeof meta.footer === 'string' && (
            <div className="text-[11px] mt-0.5" style={{ color: WA.meta }}>
              {meta.footer as string}
            </div>
          )}
          <div className="flex items-center justify-end gap-1 text-[11px] mt-0.5 tabular-nums" style={{ color: WA.meta }}>
            {time}
            {fromBuyer && <CheckCheck className="h-3 w-3" style={{ color: WA.link }} aria-label="Read" />}
          </div>
        </div>
        {buttons.length > 0 && (
          <div className="flex flex-col gap-[2px]">
            {buttons.map((b) => (
              <div
                key={b}
                className="rounded-lg py-1.5 text-center text-[12px] font-medium"
                style={{ background: WA.incoming, color: WA.link }}
              >
                {b}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function WhatsAppPhone({ order, messages, demoAudioAvailable = false }: WhatsAppPhoneProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const toBottom = () => el.scrollTo({ top: el.scrollHeight, behavior: reduce ? 'auto' : 'smooth' });
    // Scroll after layout, then once more for bubbles whose height settles late.
    const frame = window.requestAnimationFrame(toBottom);
    const late = window.setTimeout(toBottom, 260);
    return () => {
      window.cancelAnimationFrame(frame);
      window.clearTimeout(late);
    };
  }, [messages.length, order?.id]);

  return (
    <section
      aria-label="Buyer WhatsApp conversation"
      data-shot="phone"
      className="h-full min-h-0 flex justify-center"
    >
      <div className="h-full min-h-0 w-full max-w-[390px] rounded-[28px] border border-[#2A3942] bg-[#111B21] p-2 flex flex-col">
        <div className="rounded-t-[22px] px-3 py-2 flex items-center gap-2.5" style={{ background: WA.header }}>
          <div className="h-8 w-8 rounded-full bg-[#00A884]/20 border border-[#00A884]/40 flex items-center justify-center">
            <ShieldCheck className="h-4 w-4 text-[#00A884]" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-medium text-[#E9EDEF] leading-tight">KavachWA Store</div>
            <div className="text-[11px] leading-tight" style={{ color: WA.meta }}>
              Business account{order ? ` · ${order.customer_name}` : ''}
            </div>
          </div>
          {order && (
            <span className="font-mono text-[11px] text-[#8696A0] tabular-nums shrink-0">{order.id}</span>
          )}
        </div>

        <div
          ref={scrollRef}
          className="ops-scroll flex-1 min-h-0 overflow-y-auto px-2.5 py-3 flex flex-col gap-2"
          style={{ background: WA.chat }}
        >
          {messages.length === 0 ? (
            <div className="m-auto max-w-[80%] text-center text-[12px]" style={{ color: WA.meta }}>
              {order
                ? 'No WhatsApp messages for this order yet.'
                : 'Run the demo or pick an order to see the buyer’s WhatsApp.'}
            </div>
          ) : (
            messages.map((m) => (
              <div key={m.id} className="bubble-enter">
                <Bubble m={m} demoAudioAvailable={demoAudioAvailable} />
              </div>
            ))
          )}
        </div>
        <div className="rounded-b-[22px] px-3 py-2 text-[11px]" style={{ background: WA.header, color: WA.meta }}>
          Message
        </div>
      </div>
    </section>
  );
}
