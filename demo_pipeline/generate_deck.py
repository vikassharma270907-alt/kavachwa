#!/usr/bin/env python3
"""Generate KavachWA 16:9 animated PowerPoint deck (demo_pipeline/demo_deck.pptx)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent
SCRIPT_PATH = ROOT / "demo_script.json"
ASSETS_DIR = ROOT / "assets"
OUTPUT_PPTX = ROOT / "demo_deck.pptx"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

# Dark fintech palette
BG = RGBColor(0x0B, 0x11, 0x20)
CARD = RGBColor(0x11, 0x18, 0x27)
CARD_ALT = RGBColor(0x16, 0x20, 0x33)
BORDER = RGBColor(0x28, 0x35, 0x48)
BORDER_SOFT = RGBColor(0x1E, 0x29, 0x3B)

EMERALD = RGBColor(0x10, 0xB9, 0x81)
EMERALD_BG = RGBColor(0x0A, 0x24, 0x1D)
CYAN = RGBColor(0x38, 0xBD, 0xF8)
CYAN_BG = RGBColor(0x0B, 0x22, 0x32)
AMBER = RGBColor(0xF5, 0x9E, 0x0B)
AMBER_BG = RGBColor(0x29, 0x1E, 0x0B)
ROSE = RGBColor(0xF4, 0x3F, 0x5E)
ROSE_BG = RGBColor(0x2A, 0x10, 0x19)

TEXT = RGBColor(0xF8, 0xFA, 0xFC)
MUTED = RGBColor(0x94, 0xA3, 0xB8)
DIM = RGBColor(0x64, 0x74, 0x8B)

FONT_MAIN = "Segoe UI"
FONT_MONO = "Consolas"


def set_bg(slide, color: RGBColor = BG) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_rect(
    slide,
    left,
    top,
    width,
    height,
    fill_color: RGBColor = CARD,
    border_color: RGBColor | None = BORDER,
    border_pt: float = 1.0,
    shape_type=MSO_SHAPE.ROUNDED_RECTANGLE,
    radius: float = 0.06,
):
    shp = slide.shapes.add_shape(shape_type, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill_color
    if border_color is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = border_color
        shp.line.width = Pt(border_pt)
    if shape_type == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            shp.adjustments[0] = radius
        except Exception:
            pass
    shp.shadow.inherit = False
    return shp


def add_text(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    size: float = 14,
    color: RGBColor = TEXT,
    bold: bool = False,
    font_name: str = FONT_MAIN,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    line_spacing: float = 1.15,
):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = valign
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line_spacing
    run = p.add_run()
    run.text = text
    run.font.name = font_name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return tb


def add_pill(
    slide,
    left,
    top,
    width,
    height,
    label: str,
    fg: RGBColor,
    bg: RGBColor,
    border: RGBColor | None = None,
    size: float = 10,
    mono: bool = False,
):
    r = add_rect(
        slide,
        left,
        top,
        width,
        height,
        fill_color=bg,
        border_color=border or fg,
        border_pt=0.9,
        radius=0.45,
    )
    tf = r.text_frame
    tf.word_wrap = False
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.0)
    tf.margin_bottom = Inches(0.0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = label
    run.font.name = FONT_MONO if mono else FONT_MAIN
    run.font.size = Pt(size)
    run.font.bold = True
    run.font.color.rgb = fg
    return r


def add_chrome(slide, slide_num: int, total: int, kicker: str, title: str, time_range: str) -> None:
    set_bg(slide, BG)

    # Subtle top accent rule
    add_rect(slide, Inches(0), Inches(0), SLIDE_W, Inches(0.05), fill_color=EMERALD, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)

    # Header brand badge
    add_pill(slide, Inches(0.55), Inches(0.32), Inches(1.55), Inches(0.30), "KAVACHWA", EMERALD, EMERALD_BG, EMERALD, size=9.5, mono=True)
    add_text(slide, Inches(2.22), Inches(0.33), Inches(5.8), Inches(0.30), kicker, size=10, color=CYAN, bold=True, font_name=FONT_MONO)

    # Top-right timestamp + slide index
    add_pill(slide, Inches(10.85), Inches(0.32), Inches(1.05), Inches(0.30), time_range, MUTED, CARD, BORDER, size=9.0, mono=True)
    add_pill(slide, Inches(12.00), Inches(0.32), Inches(0.78), Inches(0.30), f"0{slide_num}/0{total}", TEXT, CARD_ALT, BORDER, size=9.0, mono=True)

    # Main title
    add_text(slide, Inches(0.55), Inches(0.72), Inches(12.2), Inches(0.60), title, size=27, color=TEXT, bold=True)

    # Subtle divider
    add_rect(slide, Inches(0.55), Inches(1.36), Inches(12.23), Inches(0.018), fill_color=BORDER_SOFT, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)

    # Bottom footer + progress bar
    add_text(
        slide,
        Inches(0.55),
        Inches(7.05),
        Inches(9.5),
        Inches(0.28),
        "Kipps.AI Season 2  ·  Track 02 (Support & Escalation) & Track 03 (Growth)  ·  KavachWA COD RTO Shield",
        size=9.5,
        color=DIM,
    )
    add_text(slide, Inches(9.90), Inches(7.05), Inches(2.88), Inches(0.28), "whatsapp-first  ·  guardrailed", size=9, color=DIM, font_name=FONT_MONO, align=PP_ALIGN.RIGHT)
    add_rect(slide, Inches(0), Inches(7.42), SLIDE_W, Inches(0.08), fill_color=CARD, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)
    prog_w = SLIDE_W * (slide_num / total)
    add_rect(slide, Inches(0), Inches(7.42), prog_w, Inches(0.08), fill_color=EMERALD, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)


def add_framed_image(slide, img_path: Path, left, top, max_w, max_h, caption: str, accent: RGBColor = CYAN) -> None:
    frame = add_rect(slide, left, top, max_w, max_h, fill_color=CARD, border_color=BORDER, border_pt=1.2, radius=0.03)
    pad = Inches(0.10)
    cap_h = Inches(0.32)
    inner_w = max_w - pad * 2
    inner_h = max_h - pad * 2 - cap_h

    if img_path.exists():
        with Image.open(img_path) as im:
            iw, ih = im.size
        aspect = iw / ih
        box_w = inner_w
        box_h = box_w / aspect
        if box_h > inner_h:
            box_h = inner_h
            box_w = box_h * aspect
        pic_left = left + pad + (inner_w - box_w) / 2
        pic_top = top + pad + (inner_h - box_h) / 2
        slide.shapes.add_picture(str(img_path), pic_left, pic_top, width=box_w, height=box_h)
    else:
        add_rect(slide, left + pad, top + pad, inner_w, inner_h, fill_color=CARD_ALT, border_color=accent, border_pt=1.0, radius=0.03)
        add_text(
            slide,
            left + pad + Inches(0.2),
            top + pad,
            inner_w - Inches(0.4),
            inner_h,
            f"Pending Live Capture:\n{img_path.name}",
            size=13,
            color=MUTED,
            align=PP_ALIGN.CENTER,
            valign=MSO_ANCHOR.MIDDLE,
            font_name=FONT_MONO,
        )

    add_text(
        slide,
        left + pad,
        top + max_h - cap_h - Inches(0.02),
        inner_w,
        cap_h,
        caption,
        size=9.5,
        color=MUTED,
        align=PP_ALIGN.CENTER,
        valign=MSO_ANCHOR.MIDDLE,
        font_name=FONT_MONO,
    )
    return frame


def add_arrow_right(slide, left, top, width=Inches(0.32), height=Inches(0.24), color: RGBColor = CYAN):
    shp = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, left, top, width, height)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    return shp


def build_slide_1(slide, meta, total):
    add_chrome(slide, 1, total, meta["kicker"], meta["title"], meta["time_range"])

    stats = [
        ("25–40%", "COD RTO RATE", "Indian D2C parcels returned undelivered", ROSE, ROSE_BG),
        ("₹215", "DIRECT LOSS / RTO", "Forward + reverse freight & packaging", AMBER, AMBER_BG),
        ("₹695", "CAC-ADJUSTED LOSS", "Real P&L burn per failed COD order", ROSE, ROSE_BG),
        ("₹15", "MANUAL CALLING", "Slow agent calls · <35% buyer reach", MUTED, CARD_ALT),
    ]
    w = Inches(2.90)
    gap = Inches(0.21)
    y = Inches(1.75)
    for idx, (val, label, sub, fg, bg) in enumerate(stats):
        x = Inches(0.55) + idx * (w + gap)
        add_rect(slide, x, y, w, Inches(2.10), fill_color=CARD, border_color=BORDER, radius=0.05)
        add_rect(slide, x, y, w, Inches(0.07), fill_color=fg, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)
        add_text(slide, x + Inches(0.22), y + Inches(0.26), w - Inches(0.44), Inches(0.30), label, size=10.5, color=fg, bold=True, font_name=FONT_MONO)
        add_text(slide, x + Inches(0.22), y + Inches(0.62), w - Inches(0.44), Inches(0.75), val, size=38, color=TEXT, bold=True, font_name=FONT_MONO)
        add_text(slide, x + Inches(0.22), y + Inches(1.42), w - Inches(0.44), Inches(0.55), sub, size=12, color=MUTED)

    # Cost comparison visual bar card
    add_rect(slide, Inches(0.55), Inches(4.20), Inches(12.23), Inches(2.48), fill_color=CARD, border_color=BORDER, radius=0.04)
    add_text(slide, Inches(0.85), Inches(4.42), Inches(8.0), Inches(0.32), "UNIT COST REALITY  ·  PER FAILED ORDER VS KAVACHWA", size=11, color=CYAN, bold=True, font_name=FONT_MONO)

    bars = [
        ("Full CAC-Adjusted RTO Burn", 1.0, "₹695 / parcel", ROSE),
        ("Direct Freight + Packaging", 215 / 695, "₹215 / parcel", AMBER),
        ("Manual Verification Call (<35% reach)", 0.14, "₹15 / order", MUTED),
        ("KavachWA Automated Verification", 0.045, "₹0.73 / order (95% cheaper)", EMERALD),
    ]
    by = Inches(4.92)
    bar_max = Inches(6.95)
    for label, frac, tag, col in bars:
        add_text(slide, Inches(0.85), by, Inches(3.25), Inches(0.30), label, size=12, color=TEXT, bold=(col == EMERALD))
        add_rect(slide, Inches(4.15), by + Inches(0.04), bar_max, Inches(0.22), fill_color=CARD_ALT, border_color=None, radius=0.35)
        add_rect(slide, Inches(4.15), by + Inches(0.04), max(Inches(0.18), bar_max * frac), Inches(0.22), fill_color=col, border_color=None, radius=0.35)
        add_text(slide, Inches(11.22), by, Inches(1.4), Inches(0.30), tag, size=11, color=col, bold=True, font_name=FONT_MONO)
        by += Inches(0.41)


def build_slide_2(slide, meta, total):
    add_chrome(slide, 2, total, meta["kicker"], meta["title"], meta["time_range"])

    add_text(
        slide,
        Inches(0.55),
        Inches(1.62),
        Inches(12.23),
        Inches(0.42),
        "6-step autonomous multilingual WhatsApp-first RTO Shield & Fake-NDR Rescue — natively orchestrated on Kipps.AI",
        size=15,
        color=MUTED,
    )

    steps = [
        ("01", "Risk & Dup\nScore", "Flags Tier-3 COD\n& 24h duplicates", "RISK ENGINE", AMBER, AMBER_BG),
        ("02", "Hinglish\nVerify", "Meta Utility +\nvoice-note address", "WHATSAPP AI", CYAN, CYAN_BG),
        ("03", "1-Click UPI\nConvert", "₹75 capped discount\nHMAC webhook", "RAZORPAY", EMERALD, EMERALD_BG),
        ("04", "Morning\nOFD Ping", "Proactive confirm\nor reschedule", "WHATSAPP FLOW", CYAN, CYAN_BG),
        ("05", "Fake-NDR\nRescue", "Call-log screenshot\n& non-Sun reattempt", "VISION AI", ROSE, ROSE_BG),
        ("06", "Voice AI &\nEscalate", "2-min fallback +\nHuman Inbox dossier", "VOICE + INBOX", EMERALD, EMERALD_BG),
    ]
    cw = Inches(1.82)
    gap = Inches(0.26)
    y = Inches(2.28)
    for i, (num, title, desc, badge, fg, bg) in enumerate(steps):
        x = Inches(0.55) + i * (cw + gap)
        add_rect(slide, x, y, cw, Inches(2.68), fill_color=CARD, border_color=fg if i in (2, 4, 5) else BORDER, border_pt=1.2, radius=0.05)
        add_pill(slide, x + Inches(0.16), y + Inches(0.18), Inches(0.52), Inches(0.30), num, fg, bg, fg, size=10, mono=True)
        add_text(slide, x + Inches(0.16), y + Inches(0.62), cw - Inches(0.32), Inches(0.75), title, size=16.5, color=TEXT, bold=True)
        add_text(slide, x + Inches(0.16), y + Inches(1.42), cw - Inches(0.32), Inches(0.68), desc, size=11, color=MUTED)
        add_pill(slide, x + Inches(0.14), y + Inches(2.18), cw - Inches(0.28), Inches(0.30), badge, fg, bg, border=fg, size=8.5, mono=True)
        if i < len(steps) - 1:
            add_arrow_right(slide, x + cw + Inches(0.03), y + Inches(1.22), Inches(0.20), Inches(0.20), MUTED)

    # Bottom Kipps platform pillars
    pillars = [
        ("KIPPS FLOW", "Meta Utility templates, branching logic & 2-min wait timers", CYAN),
        ("KIPPS AI + VISION", "Bilingual EN/HI/Hinglish voice notes & call-log verification", AMBER),
        ("KIPPS VOICE AI", "Outbound Hinglish fallback via Sarvam/Deepgram STT + TTS", EMERALD),
        ("SHARED INBOX", "Full structured escalation dossier with audio & Dispute ID", ROSE),
    ]
    pw = Inches(2.90)
    pgap = Inches(0.21)
    py = Inches(5.32)
    for i, (head, body, col) in enumerate(pillars):
        px = Inches(0.55) + i * (pw + pgap)
        add_rect(slide, px, py, pw, Inches(1.30), fill_color=CARD_ALT, border_color=BORDER, radius=0.05)
        add_rect(slide, px, py, Inches(0.07), Inches(1.30), fill_color=col, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)
        add_text(slide, px + Inches(0.22), py + Inches(0.20), pw - Inches(0.35), Inches(0.30), head, size=11, color=col, bold=True, font_name=FONT_MONO)
        add_text(slide, px + Inches(0.22), py + Inches(0.54), pw - Inches(0.35), Inches(0.62), body, size=11.5, color=MUTED)


def build_slide_3(slide, meta, total):
    add_chrome(slide, 3, total, meta["kicker"], meta["title"], meta["time_range"])

    tiers = [
        ("TIER 1 · CONVERSATIONAL AI", "Kipps Flow  ·  WhatsApp AI (EN/HI/Hinglish)  ·  Vision AI (Call-Log Proof)  ·  Voice AI Fallback", CYAN, CYAN_BG, "Conversational Layer"),
        ("TIER 2 · API & AUDIT SPINE", "FastAPI Async Backend  ·  SQLite (5 Relational Tables)  ·  SSE Live Event Stream  ·  Shared Secret Auth", EMERALD, EMERALD_BG, "Telemetry & State"),
        ("TIER 3 · DETERMINISTIC GUARDRAILS", "COD Risk Engine  ·  24h Duplicate Shield  ·  Razorpay HMAC Webhook  ·  Shiprocket Non-Sunday NDR API", AMBER, AMBER_BG, "Zero-Hallucination"),
        ("TIER 4 · MERCHANT CONTROL TOWER", "React + Vite + Tailwind  ·  1-Click 6-Step Orchestrator  ·  Live SSE Trail  ·  Escalation Dossier  ·  ROI Tab", ROSE, ROSE_BG, "Ops Visibility"),
    ]
    y = Inches(1.75)
    for i, (tname, tdesc, col, bg, tag) in enumerate(tiers):
        add_rect(slide, Inches(0.55), y, Inches(9.10), Inches(1.04), fill_color=CARD, border_color=col, border_pt=1.3, radius=0.05)
        add_rect(slide, Inches(0.55), y, Inches(0.11), Inches(1.04), fill_color=col, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)
        add_text(slide, Inches(0.85), y + Inches(0.16), Inches(6.5), Inches(0.30), tname, size=11.5, color=col, bold=True, font_name=FONT_MONO)
        add_text(slide, Inches(0.85), y + Inches(0.50), Inches(8.6), Inches(0.40), tdesc, size=13, color=TEXT)
        add_pill(slide, Inches(7.70), y + Inches(0.14), Inches(1.78), Inches(0.28), tag, col, bg, col, size=8.5, mono=True)
        if i < len(tiers) - 1:
            add_text(slide, Inches(4.8), y + Inches(1.00), Inches(0.6), Inches(0.28), "▼", size=14, color=MUTED, align=PP_ALIGN.CENTER)
        y += Inches(1.28)

    # Right sidebar: Hard Guardrails panel
    add_rect(slide, Inches(9.95), Inches(1.75), Inches(2.83), Inches(4.88), fill_color=CARD_ALT, border_color=EMERALD, border_pt=1.2, radius=0.05)
    add_text(slide, Inches(10.18), Inches(1.98), Inches(2.38), Inches(0.34), "HARD GUARDRAILS", size=11.5, color=EMERALD, bold=True, font_name=FONT_MONO)
    rules = [
        ("Flat Kipps JSON", "No nested arrays/dicts; <3s tool timeout"),
        ("Discount Cap", "UPI discount ₹75 strictly < ₹215 loss"),
        ("HMAC Raw Body", "SHA-256 verified before state update"),
        ("No Sunday NDR", "Courier reattempts auto-shift Mon"),
        ("Post-Dispatch Pin", "Pincode edit forces human escalation"),
        ("Clean Webhooks", "Zero brand names in route paths"),
    ]
    ry = Inches(2.45)
    for head, body in rules:
        add_text(slide, Inches(10.18), ry, Inches(2.38), Inches(0.24), f"✓  {head}", size=11, color=TEXT, bold=True)
        add_text(slide, Inches(10.40), ry + Inches(0.24), Inches(2.16), Inches(0.34), body, size=10, color=MUTED)
        ry += Inches(0.68)


def build_slide_4(slide, meta, total):
    add_chrome(slide, 4, total, meta["kicker"], meta["title"], meta["time_range"])

    # Left: Risk scoring breakdown card
    add_rect(slide, Inches(0.55), Inches(1.75), Inches(5.35), Inches(4.90), fill_color=CARD, border_color=AMBER, border_pt=1.3, radius=0.05)
    add_pill(slide, Inches(0.80), Inches(1.98), Inches(1.85), Inches(0.30), "RISK SCORE · 75/100", ROSE, ROSE_BG, ROSE, size=9.5, mono=True)
    add_pill(slide, Inches(2.78), Inches(1.98), Inches(1.45), Inches(0.30), "TIER: HIGH", AMBER, AMBER_BG, AMBER, size=9.5, mono=True)
    add_text(slide, Inches(0.80), Inches(2.42), Inches(4.8), Inches(0.45), "₹1,899 Tier-3 COD Order (226010)", size=18, color=TEXT, bold=True)

    factors = [
        ("High-RTO Pincode Prefix (22)", "+30 pts", AMBER),
        ("Incomplete Address / Missing Landmark", "+25 pts", AMBER),
        ("High COD Ticket (≥ ₹1,500)", "+20 pts", CYAN),
        ("Base Score → Pre-Dispatch Hold", "= 75 / 100", ROSE),
        ("Duplicate 24h COD Velocity Check", "+30 pts (capped 100)", ROSE),
    ]
    fy = Inches(3.05)
    for label, pts, col in factors:
        is_dup = "Duplicate" in label
        row_bg = ROSE_BG if is_dup else CARD_ALT
        add_rect(slide, Inches(0.80), fy, Inches(4.85), Inches(0.58), fill_color=row_bg, border_color=col if is_dup else BORDER_SOFT, radius=0.06)
        add_text(slide, Inches(0.98), fy + Inches(0.14), Inches(3.1), Inches(0.30), label, size=11.5, color=TEXT, bold=is_dup)
        add_text(slide, Inches(3.98), fy + Inches(0.14), Inches(1.52), Inches(0.30), pts, size=11, color=col, bold=True, font_name=FONT_MONO, align=PP_ALIGN.RIGHT)
        fy += Inches(0.68)

    # Right: WhatsApp Hinglish flow simulation
    add_rect(slide, Inches(6.25), Inches(1.75), Inches(6.53), Inches(4.90), fill_color=CARD, border_color=CYAN, border_pt=1.3, radius=0.05)
    add_text(slide, Inches(6.55), Inches(1.98), Inches(5.9), Inches(0.32), "PRE-DISPATCH WHATSAPP FLOW  ·  META UTILITY TEMPLATE", size=10.5, color=CYAN, bold=True, font_name=FONT_MONO)

    bubbles = [
        ("KAVACHWA · UTILITY TEMPLATE (₹0.115)", "\"Namaste Rahul! Your ₹1,899 Sneakers COD order is on hold. Please confirm delivery landmark before we dispatch.\"", CYAN_BG, CYAN, 0),
        ("BUYER · HINGLISH VOICE NOTE", "🎤 \"Haan bhaiya, Sector 14 Gomti Nagar, Shiv Mandir ke paas bhej dena.\"", EMERALD_BG, EMERALD, 0.35),
        ("KIPPS AI · ADDRESS READ-BACK", "\"Confirmed! Updated address: Sector 14, Gomti Nagar, Near Shiv Mandir, 226010. Pay via UPI now to save ₹75?\"", CYAN_BG, CYAN, 0),
        ("BACKEND TOOL · enrich_address()", "status: HOLD_PENDING_VERIFY  →  landmark enriched  →  AWB unlocked after payment/confirm", CARD_ALT, AMBER, 0),
    ]
    by = Inches(2.45)
    for sender, msg, bg, col, indent in bubbles:
        bx = Inches(6.55) + Inches(indent)
        bw = Inches(5.93) - Inches(indent)
        add_rect(slide, bx, by, bw, Inches(0.88), fill_color=bg, border_color=col, border_pt=0.9, radius=0.08)
        add_text(slide, bx + Inches(0.18), by + Inches(0.10), bw - Inches(0.36), Inches(0.24), sender, size=8.8, color=col, bold=True, font_name=FONT_MONO)
        add_text(slide, bx + Inches(0.18), by + Inches(0.34), bw - Inches(0.36), Inches(0.48), msg, size=11, color=TEXT)
        by += Inches(1.01)


def build_slide_5(slide, meta, total):
    add_chrome(slide, 5, total, meta["kicker"], meta["title"], meta["time_range"])

    # Margin protection comparison bar
    add_rect(slide, Inches(0.55), Inches(1.75), Inches(12.23), Inches(2.05), fill_color=CARD, border_color=EMERALD, border_pt=1.3, radius=0.05)
    add_text(slide, Inches(0.85), Inches(1.98), Inches(9.5), Inches(0.32), "MARGIN PROTECTION GUARDRAIL  ·  NEVER OVER-DISCOUNT", size=11, color=EMERALD, bold=True, font_name=FONT_MONO)

    add_text(slide, Inches(0.85), Inches(2.42), Inches(3.2), Inches(0.32), "Avoidable Freight Loss (₹215)", size=12, color=MUTED)
    add_rect(slide, Inches(0.85), Inches(2.78), Inches(11.60), Inches(0.42), fill_color=ROSE_BG, border_color=ROSE, radius=0.18)
    add_text(slide, Inches(8.60), Inches(2.85), Inches(3.6), Inches(0.28), "₹215 / parcel exposure", size=11, color=ROSE, bold=True, font_name=FONT_MONO, align=PP_ALIGN.RIGHT)

    disc_w = Inches(11.60 * (75 / 215))
    add_rect(slide, Inches(0.85), Inches(2.78), disc_w, Inches(0.42), fill_color=EMERALD, border_color=None, radius=0.18)
    add_text(slide, Inches(0.95), Inches(2.85), disc_w - Inches(0.2), Inches(0.28), "₹75 Instant UPI Discount", size=11, color=BG, bold=True, align=PP_ALIGN.CENTER)

    add_text(slide, Inches(0.85), Inches(3.32), Inches(11.6), Inches(0.32), "₹75 discount < ₹215 direct freight loss  →  ₹140 net direct margin protected per converted COD order (min order ₹999)", size=12.5, color=EMERALD, bold=True)

    # 4-step payment sequence
    steps = [
        ("1 · CREATE LINK", "create_upi_link()", "₹1,899 → ₹1,824\nRazorpay short_url\nissued in WhatsApp", CYAN),
        ("2 · BUYER PAYS", "1-Click UPI Tap", "GPay / PhonePe /\nPaytm completes\npayment_link.paid", AMBER),
        ("3 · HMAC VERIFY", "Raw-Body SHA-256", "Verifies X-Razorpay-\nSignature on raw bytes\n401 on invalid sig", ROSE),
        ("4 · RELEASE AWB", "PREPAID_CONVERTED", "Marks link PAID,\nlogs audit trail &\nreleases shipment", EMERALD),
    ]
    cw = Inches(2.82)
    gap = Inches(0.31)
    sy = Inches(4.18)
    for i, (tag, head, desc, col) in enumerate(steps):
        sx = Inches(0.55) + i * (cw + gap)
        add_rect(slide, sx, sy, cw, Inches(2.40), fill_color=CARD_ALT, border_color=col, border_pt=1.2, radius=0.05)
        add_pill(slide, sx + Inches(0.20), sy + Inches(0.20), Inches(1.55), Inches(0.28), tag, col, CARD, col, size=8.8, mono=True)
        add_text(slide, sx + Inches(0.20), sy + Inches(0.68), cw - Inches(0.40), Inches(0.40), head, size=16.5, color=TEXT, bold=True)
        add_text(slide, sx + Inches(0.20), sy + Inches(1.16), cw - Inches(0.40), Inches(1.05), desc, size=12, color=MUTED, font_name=FONT_MONO)
        if i < 3:
            add_arrow_right(slide, sx + cw + Inches(0.05), sy + Inches(1.08), Inches(0.22), Inches(0.22), col)


def build_slide_6(slide, meta, total):
    add_chrome(slide, 6, total, meta["kicker"], meta["title"], meta["time_range"])

    # Left: Proactive OFD Ping
    add_rect(slide, Inches(0.55), Inches(1.75), Inches(4.05), Inches(4.90), fill_color=CARD, border_color=CYAN, border_pt=1.2, radius=0.05)
    add_pill(slide, Inches(0.80), Inches(1.98), Inches(2.05), Inches(0.28), "PROACTIVE OFD PING", CYAN, CYAN_BG, CYAN, size=9, mono=True)
    add_text(slide, Inches(0.80), Inches(2.42), Inches(3.55), Inches(0.40), "Arriving Today Check", size=19, color=TEXT, bold=True)
    add_text(slide, Inches(0.80), Inches(2.90), Inches(3.55), Inches(0.80), "Sent every delivery morning via Meta Utility template kavachwa_ofd_ping_v1.", size=12, color=MUTED)
    add_rect(slide, Inches(0.80), Inches(3.85), Inches(3.55), Inches(0.68), fill_color=EMERALD_BG, border_color=EMERALD, radius=0.10)
    add_text(slide, Inches(0.95), Inches(4.04), Inches(3.25), Inches(0.30), "✓  I'm Available Today", size=13, color=EMERALD, bold=True, align=PP_ALIGN.CENTER)
    add_rect(slide, Inches(0.80), Inches(4.68), Inches(3.55), Inches(0.68), fill_color=AMBER_BG, border_color=AMBER, radius=0.10)
    add_text(slide, Inches(0.95), Inches(4.87), Inches(3.25), Inches(0.30), "↻  Reschedule Tomorrow", size=13, color=AMBER, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, Inches(0.80), Inches(5.62), Inches(3.55), Inches(0.75), "Prevents wasted courier door-knocks and boosts first-attempt delivery rate.", size=11.5, color=MUTED)

    # Center: Fake-NDR + Vision AI
    add_rect(slide, Inches(4.88), Inches(1.75), Inches(4.05), Inches(4.90), fill_color=CARD, border_color=ROSE, border_pt=1.3, radius=0.05)
    add_pill(slide, Inches(5.12), Inches(1.98), Inches(2.25), Inches(0.28), "VISION AI DISPUTE", ROSE, ROSE_BG, ROSE, size=9, mono=True)
    add_text(slide, Inches(5.12), Inches(2.42), Inches(3.55), Inches(0.40), "Fake-NDR Attempt 2", size=19, color=TEXT, bold=True)
    items = [
        ("1. Courier Webhook", "Logs CUSTOMER_NOT_AVAILABLE on Attempt 2"),
        ("2. Buyer Taps Button", "\"Nobody Came — Dispute Fake Attempt\""),
        ("3. Call-Log Upload", "Buyer sends phone screenshot on WhatsApp"),
        ("4. Kipps Vision AI", "Verifies zero incoming courier calls in window"),
    ]
    iy = Inches(3.00)
    for h, d in items:
        add_rect(slide, Inches(5.12), iy, Inches(3.55), Inches(0.72), fill_color=CARD_ALT, border_color=BORDER_SOFT, radius=0.06)
        add_text(slide, Inches(5.28), iy + Inches(0.10), Inches(3.2), Inches(0.24), h, size=11, color=ROSE, bold=True, font_name=FONT_MONO)
        add_text(slide, Inches(5.28), iy + Inches(0.35), Inches(3.2), Inches(0.30), d, size=10.8, color=TEXT)
        iy += Inches(0.84)

    # Right: Non-Sunday Reattempt
    add_rect(slide, Inches(9.20), Inches(1.75), Inches(3.58), Inches(4.90), fill_color=CARD, border_color=EMERALD, border_pt=1.3, radius=0.05)
    add_pill(slide, Inches(9.45), Inches(1.98), Inches(2.20), Inches(0.28), "SHIPROCKET API", EMERALD, EMERALD_BG, EMERALD, size=9, mono=True)
    add_text(slide, Inches(9.45), Inches(2.42), Inches(3.08), Inches(0.40), "Non-Sunday Guardrail", size=19, color=TEXT, bold=True)
    add_rect(slide, Inches(9.45), Inches(3.05), Inches(3.08), Inches(1.15), fill_color=AMBER_BG, border_color=AMBER, radius=0.06)
    add_text(slide, Inches(9.62), Inches(3.22), Inches(2.74), Inches(0.28), "IF REQUESTED = SUNDAY", size=9.5, color=AMBER, bold=True, font_name=FONT_MONO)
    add_text(slide, Inches(9.62), Inches(3.56), Inches(2.74), Inches(0.42), "Auto-Shift → Monday", size=16.5, color=TEXT, bold=True)
    add_rect(slide, Inches(9.45), Inches(4.45), Inches(3.08), Inches(1.15), fill_color=EMERALD_BG, border_color=EMERALD, radius=0.06)
    add_text(slide, Inches(9.62), Inches(4.62), Inches(2.74), Inches(0.28), "REATTEMPT SCHEDULED", size=9.5, color=EMERALD, bold=True, font_name=FONT_MONO)
    add_text(slide, Inches(9.62), Inches(4.96), Inches(2.74), Inches(0.42), "+₹215 Freight Saved", size=16.5, color=EMERALD, bold=True)
    add_text(slide, Inches(9.45), Inches(5.82), Inches(3.08), Inches(0.60), "Logs Dispute Ticket ID + flags fake_attempt_flagged=True.", size=11, color=MUTED)


def build_slide_7(slide, meta, total):
    add_chrome(slide, 7, total, meta["kicker"], meta["title"], meta["time_range"])

    # Left: Outbound Voice AI + Smart Escalation
    add_rect(slide, Inches(0.55), Inches(1.75), Inches(5.55), Inches(4.90), fill_color=CARD, border_color=BORDER, radius=0.05)
    add_pill(slide, Inches(0.80), Inches(1.98), Inches(2.45), Inches(0.28), "OUTBOUND VOICE AI BONUS", EMERALD, EMERALD_BG, EMERALD, size=9, mono=True)
    add_text(slide, Inches(0.80), Inches(2.40), Inches(5.05), Inches(0.40), "2-Minute Hinglish Fallback Call", size=19, color=TEXT, bold=True)

    voice_rows = [
        ("Trigger", "Unresponsive 2 min on WhatsApp (DEMO_WAIT_SECONDS=120)", CYAN),
        ("Speech Stack", "Sarvam / Deepgram STT  ·  Bulbul / ElevenLabs Hinglish TTS", EMERALD),
        ("Callback", "Logs transcript + recorded_url straight into audit trail", AMBER),
        ("Escalate Rule 1", "Attempt-2 Fake-NDR dispute → Assign to Human Agent", ROSE),
        ("Escalate Rule 2", "Post-dispatch pincode change → PINCODE_CHANGE_POST_DISPATCH", ROSE),
    ]
    vy = Inches(2.98)
    for k, v, col in voice_rows:
        add_rect(slide, Inches(0.80), vy, Inches(5.05), Inches(0.62), fill_color=CARD_ALT, border_color=BORDER_SOFT, radius=0.05)
        add_text(slide, Inches(0.96), vy + Inches(0.08), Inches(4.7), Inches(0.22), k.upper(), size=8.8, color=col, bold=True, font_name=FONT_MONO)
        add_text(slide, Inches(0.96), vy + Inches(0.30), Inches(4.7), Inches(0.28), v, size=9.8, color=TEXT)
        vy += Inches(0.71)

    # Right: Embedded Escalation Dossier screenshot
    add_framed_image(
        slide,
        ASSETS_DIR / "02_escalation_dossier.png",
        Inches(6.38),
        Inches(1.75),
        Inches(6.40),
        Inches(4.90),
        "LIVE UI · ESCALATION DOSSIER (VOICE AUDIO + VISION PROOF + KIPPS INBOX LINK)",
        accent=ROSE,
    )


def build_slide_8(slide, meta, total):
    add_chrome(slide, 8, total, meta["kicker"], meta["title"], meta["time_range"])

    kpis = [
        ("₹0.115", "META UTILITY / MSG", CYAN),
        ("₹0.73", "COST / VERIFICATION", EMERALD),
        ("95%", "CHEAPER VS ₹15 CALL", EMERALD),
        ("₹1.53L", "DIRECT CASH SURPLUS/MO", AMBER),
        ("₹4.30L", "CAC-ADJ. UPLIFT / MO", EMERALD),
    ]
    kw = Inches(2.30)
    kgap = Inches(0.18)
    ky = Inches(1.62)
    for i, (val, label, col) in enumerate(kpis):
        kx = Inches(0.55) + i * (kw + kgap)
        add_rect(slide, kx, ky, kw, Inches(1.06), fill_color=CARD, border_color=BORDER, radius=0.05)
        add_rect(slide, kx, ky, kw, Inches(0.05), fill_color=col, border_color=None, shape_type=MSO_SHAPE.RECTANGLE)
        add_text(slide, kx + Inches(0.14), ky + Inches(0.16), kw - Inches(0.28), Inches(0.46), val, size=24, color=col, bold=True, font_name=FONT_MONO, align=PP_ALIGN.CENTER)
        add_text(slide, kx + Inches(0.10), ky + Inches(0.68), kw - Inches(0.20), Inches(0.28), label, size=8.3, color=MUTED, bold=True, font_name=FONT_MONO, align=PP_ALIGN.CENTER)

    add_framed_image(
        slide,
        ASSETS_DIR / "01_control_tower_live.png",
        Inches(0.55),
        Inches(2.90),
        Inches(6.00),
        Inches(3.85),
        "CONTROL TOWER · LIVE SSE STREAM & 1-CLICK ORCHESTRATOR",
        accent=CYAN,
    )
    add_framed_image(
        slide,
        ASSETS_DIR / "03_analytics_roi_tab.png",
        Inches(6.78),
        Inches(2.90),
        Inches(6.00),
        Inches(3.85),
        "ANALYTICS & ROI · PINCODE HEATMAP & INTERACTIVE CALCULATOR",
        accent=EMERALD,
    )


def build_slide_9(slide, meta, total):
    add_chrome(slide, 9, total, meta["kicker"], meta["title"], meta["time_range"])

    pillars = [
        ("ZERO-FLAKE RUNTIME", "Mock + Live Toggles", "RAZORPAY_MOCK_MODE and MOCK_COURIER_MODE flip seamlessly to live Razorpay & Shiprocket keys.", CYAN),
        ("TESTED END-TO-END", "8 / 8 Pytest Passing", "Risk tiers, ₹75 HMAC UPI guardrail, Sunday→Monday shift, Vision NDR, pincode escalation, duplicate COD, OFD ping.", EMERALD),
        ("CREDIT DISCIPLINE", "≥435 / 1,000 Reserved", "Zero wasted live calls during testing. Ready for live judge walkthrough on WhatsApp & Voice AI.", AMBER),
    ]
    pw = Inches(3.86)
    pgap = Inches(0.32)
    py = Inches(1.85)
    for i, (tag, head, desc, col) in enumerate(pillars):
        px = Inches(0.55) + i * (pw + pgap)
        add_rect(slide, px, py, pw, Inches(2.55), fill_color=CARD, border_color=col, border_pt=1.3, radius=0.05)
        add_pill(slide, px + Inches(0.24), py + Inches(0.24), Inches(2.15), Inches(0.30), tag, col, CARD_ALT, col, size=9, mono=True)
        add_text(slide, px + Inches(0.24), py + Inches(0.76), pw - Inches(0.48), Inches(0.45), head, size=21, color=TEXT, bold=True)
        add_text(slide, px + Inches(0.24), py + Inches(1.30), pw - Inches(0.48), Inches(1.05), desc, size=12.5, color=MUTED, line_spacing=1.25)

    # Close CTA Banner
    add_rect(slide, Inches(0.55), Inches(4.80), Inches(12.23), Inches(1.88), fill_color=EMERALD_BG, border_color=EMERALD, border_pt=1.6, radius=0.05)
    add_text(slide, Inches(0.85), Inches(5.08), Inches(11.63), Inches(0.50), "Protect every parcel. Rescue every fake NDR. Turn COD chaos into prepaid revenue.", size=19, color=TEXT, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, Inches(0.85), Inches(5.72), Inches(11.63), Inches(0.40), "KavachWA  ·  Kipps.AI Season 2  ·  Track 02 (Support & Escalation) & Track 03 (Growth)", size=13, color=EMERALD, bold=True, font_name=FONT_MONO, align=PP_ALIGN.CENTER)
    add_text(slide, Inches(0.85), Inches(6.16), Inches(11.63), Inches(0.32), "github.com  ·  backend/ (FastAPI)  ·  frontend/ (React+Vite)  ·  kipps_config/  ·  demo_pipeline/", size=10.5, color=MUTED, font_name=FONT_MONO, align=PP_ALIGN.CENTER)


def apply_powerpoint_animations(pptx_path: Path) -> None:
    """Apply native Fade transitions and subtle sequential entrance animations via PowerPoint COM."""
    import win32com.client  # type: ignore

    # PowerPoint constants
    ppEffectFade = 1793
    msoAnimEffectFade = 10
    msoAnimTriggerAfterPrevious = 3

    ppt = None
    pres = None
    try:
        ppt = win32com.client.Dispatch("PowerPoint.Application")
        # Keep hidden/minimized if allowed; some Office versions require Visible=1
        try:
            ppt.Visible = 1
        except Exception:
            pass
        pres = ppt.Presentations.Open(str(pptx_path.resolve()), WithWindow=False)

        for slide in pres.Slides:
            tr = slide.SlideShowTransition
            tr.EntryEffect = ppEffectFade
            tr.Duration = 0.45

            # Animate major body shapes (skip thin decorative bars/headers at top/bottom)
            seq = slide.TimeLine.MainSequence
            animated = 0
            for shp in slide.Shapes:
                try:
                    top_pt = float(shp.Top)
                    h_pt = float(shp.Height)
                    w_pt = float(shp.Width)
                    if top_pt < 105 or top_pt > 500 or h_pt < 22 or w_pt < 22:
                        continue
                    eff = seq.AddEffect(Shape=shp, effectId=msoAnimEffectFade, Level=0, trigger=msoAnimTriggerAfterPrevious)
                    eff.Timing.Duration = 0.28
                    eff.Timing.TriggerDelayTime = 0.04
                    animated += 1
                    if animated >= 8:
                        break
                except Exception:
                    continue

        pres.Save()
        pres.Close()
        pres = None
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:
                pass
        if ppt is not None:
            try:
                ppt.Quit()
            except Exception:
                pass
        time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build KavachWA animated PowerPoint deck.")
    parser.add_argument("--skip-com", action="store_true", help="Skip PowerPoint COM transition/animation pass.")
    parser.add_argument("--output", type=Path, default=OUTPUT_PPTX)
    args = parser.parse_args()

    script = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    slides_meta = script["slides"]
    total = len(slides_meta)

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank_layout = prs.slide_layouts[6]

    builders = [
        build_slide_1,
        build_slide_2,
        build_slide_3,
        build_slide_4,
        build_slide_5,
        build_slide_6,
        build_slide_7,
        build_slide_8,
        build_slide_9,
    ]

    for meta, builder in zip(slides_meta, builders):
        slide = prs.slides.add_slide(blank_layout)
        builder(slide, meta, total)
        notes = slide.notes_slide.notes_text_frame
        notes.text = meta["narration"]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(args.output))
    print(f"Saved raw deck: {args.output} ({total} slides)")

    if not args.skip_com:
        try:
            apply_powerpoint_animations(args.output)
            print("Applied PowerPoint COM Fade transitions & sequential entrance animations.")
        except Exception as exc:
            print(f"WARNING: COM animation pass failed ({exc}); keeping raw python-pptx deck.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
