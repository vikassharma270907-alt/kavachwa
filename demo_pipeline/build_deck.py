#!/usr/bin/env python3
"""Build the KavachWA demo deck with python-pptx.

Layout, text and charts are written here. PowerPoint-only features are encoded
in shape names and applied by render_video.py through PowerPoint COM:

  A|<t>|<effect>          entrance animation, t seconds after the slide starts
  I|<svg>|<t>|<effect>    placeholder replaced by an SVG icon, then animated
  R|<t_in>|<t_out>        highlight ring over a screen recording
  C|<clip>                poster frame replaced by an auto-playing clip

Effects: fade, rise, zoom, wipe. Animation times are cued to the narration:
each cue phrase is located in the slide's spoken text and converted to seconds
using the measured narration length (audio/durations.json).

Usage: python build_deck.py   ->  demo_deck_base.pptx
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parent
SCRIPT = json.loads((ROOT / "demo_script.json").read_text(encoding="utf-8"))
DURATIONS = json.loads((ROOT / "audio" / "durations.json").read_text(encoding="utf-8"))
CLIPS_DIR = ROOT / "clips"
MANIFEST = json.loads((CLIPS_DIR / "manifest.json").read_text(encoding="utf-8"))
ICONS = ROOT / "assets" / "icons"
FRAMES = ROOT / "assets" / "frames"
OUT = ROOT / "demo_deck_base.pptx"

W, H = 13.333, 7.5
MX = 0.75  # side margin
CONTENT_W = W - 2 * MX

INK = "0B1120"
CARD = "111827"
RAISED = "162033"
HAIRLINE = "1F2A3D"
TEXT = "F8FAFC"
TEXT_2 = "CBD5E1"
MUTED = "94A3B8"
DIM = "64748B"
EMERALD = "10B981"
SKY = "38BDF8"
TEAL = "2DD4BF"
AMBER = "F59E0B"
ROSE = "F43F5E"

SANS = "Segoe UI"
SANS_SEMI = "Segoe UI Semibold"
MONO = "Consolas"


# --------------------------------------------------------------------------- helpers


def rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_)


def blend(fg: str, bg: str, alpha: float) -> str:
    """Solid colour equal to `fg` at `alpha` opacity over `bg` (avoids transparency quirks)."""
    f = [int(fg[i:i + 2], 16) for i in (0, 2, 4)]
    b = [int(bg[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(alpha * fc + (1 - alpha) * bc):02X}" for fc, bc in zip(f, b))


def narration_seconds(slide_id: int) -> float:
    return float(next(s for s in DURATIONS["slides"] if int(s["id"]) == slide_id)["duration_seconds"])


def spoken_text(slide_id: int) -> str:
    slide = next(s for s in SCRIPT["slides"] if int(s["id"]) == slide_id)
    return slide.get("tts") or slide["narration"]


class Cues:
    """Seconds into the narration at which a phrase is spoken (by word position)."""

    def __init__(self, slide_id: int):
        self.duration = narration_seconds(slide_id)
        self.words = re.findall(r"[a-z0-9'-]+", spoken_text(slide_id).lower())

    def at(self, phrase: str, lead: float = 0.25) -> float:
        target = re.findall(r"[a-z0-9'-]+", phrase.lower())
        for i in range(len(self.words) - len(target) + 1):
            if self.words[i:i + len(target)] == target:
                return max(0.0, self.duration * i / max(1, len(self.words)) - lead)
        raise ValueError(f"cue phrase not in narration: {phrase!r}")


def name(shape, tag: str) -> None:
    shape.name = tag


def anim(shape, t: float, effect: str = "fade") -> None:
    shape.name = f"A|{t:.2f}|{effect}"


def no_line(shape) -> None:
    shape.line.fill.background()


def add_rect(slide, x, y, w, h, fill: str | None, line: str | None = None, radius: float = 0.12,
             line_w: float = 0.75, shape_type=MSO_SHAPE.ROUNDED_RECTANGLE):
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape_type == MSO_SHAPE.ROUNDED_RECTANGLE:
        shp.adjustments[0] = min(0.5, radius / min(w, h))
    if fill:
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb(fill)
    else:
        shp.fill.background()
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(line_w)
    else:
        no_line(shp)
    shp.shadow.inherit = False
    shp.text_frame.text = ""
    return shp


def add_text(slide, x, y, w, h, paragraphs, *, size=16, color=TEXT, font=SANS, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, spacing: float | None = None, space_after: float = 0):
    """paragraphs: str | list[str | list[(text, {opts})]]; opts: size, color, font, bold."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if spacing:
            p.line_spacing = spacing
        if space_after:
            p.space_after = Pt(space_after)
        runs = [(para, {})] if isinstance(para, str) else para
        for text, opts in runs:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = opts.get("font", font)
            f.size = Pt(opts.get("size", size))
            f.bold = opts.get("bold", False)
            f.color.rgb = rgb(opts.get("color", color))
    return box


def add_title(slide, text: str, t: float = 0.0, *, subtitle: str | None = None, y: float = 0.55):
    title = add_text(slide, MX, y, CONTENT_W, 0.75, text, size=34, font=SANS_SEMI)
    anim(title, t, "rise")
    if subtitle:
        sub = add_text(slide, MX, y + 0.78, CONTENT_W, 0.45, subtitle, size=17, color=MUTED)
        anim(sub, t + 0.3, "fade")
    return title


def icon_placeholder(slide, x, y, size, icon: str, color: str, t: float, effect: str = "fade"):
    svg = ICONS / f"{icon}-{color}.svg"
    if not svg.exists():
        raise FileNotFoundError(svg)
    ph = add_rect(slide, x, y, size, size, None, None, shape_type=MSO_SHAPE.RECTANGLE)
    ph.name = f"I|{svg.name}|{t:.2f}|{effect}"
    return ph


def icon_tile(slide, x, y, size, icon: str, accent: str, t: float, *, effect: str = "fade", round_: bool = False):
    tile = add_rect(slide, x, y, size, size, blend(accent, INK, 0.14), blend(accent, INK, 0.4),
                    radius=size / 2 if round_ else size * 0.24, line_w=1.0)
    anim(tile, t, effect)
    inner = size * 0.54
    icon_placeholder(slide, x + (size - inner) / 2, y + (size - inner) / 2, inner, icon, accent, t, effect)
    return tile


def set_round_picture(pic, radius_ratio: float = 0.04) -> None:
    """Give a picture rounded corners by swapping its preset geometry."""
    sp_pr = pic._element.spPr
    geom = sp_pr.find(qn("a:prstGeom"))
    geom.set("prst", "roundRect")
    av = geom.find(qn("a:avLst"))
    if av is None:
        av = etree.SubElement(geom, qn("a:avLst"))
    for gd in list(av):
        av.remove(gd)
    gd = etree.SubElement(av, qn("a:gd"))
    gd.set("name", "adj")
    gd.set("fmla", f"val {int(radius_ratio * 100000)}")


def add_shadow(shape, blur_pt: float = 18, dist_pt: float = 6, alpha: int = 45) -> None:
    sp_pr = shape._element.spPr
    effect = etree.SubElement(sp_pr, qn("a:effectLst"))
    shdw = etree.SubElement(effect, qn("a:outerShdw"))
    shdw.set("blurRad", str(int(Pt(blur_pt))))
    shdw.set("dist", str(int(Pt(dist_pt))))
    shdw.set("dir", "5400000")
    shdw.set("algn", "t")
    shdw.set("rotWithShape", "0")
    clr = etree.SubElement(shdw, qn("a:srgbClr"))
    clr.set("val", "000000")
    a = etree.SubElement(clr, qn("a:alpha"))
    a.set("val", str(alpha * 1000))


def add_picture(slide, path: Path, x, y, w=None, h=None, *, rounded: float | None = 0.03, frame: str | None = HAIRLINE):
    pic = slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)
    if rounded:
        set_round_picture(pic, rounded)
    if frame:
        pic.line.color.rgb = rgb(frame)
        pic.line.width = Pt(1)
    return pic


def arrow(slide, x1, y1, x2, y2, color: str = "33415C", width: float = 1.5):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    conn.line.color.rgb = rgb(color)
    conn.line.width = Pt(width)
    ln = conn.line._get_or_add_ln()
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    return conn


def px_to_in(v: float) -> float:
    return v * W / 1920.0


def extract_frame(clip: str, at: float, out: Path, crop: str | None = None) -> Path:
    FRAMES.mkdir(parents=True, exist_ok=True)
    vf = ["scale=1920:1080"]
    if crop:
        vf.append(f"crop={crop}")
    args = ["ffmpeg", "-y", "-loglevel", "error"]
    args += ["-sseof", f"{at}"] if at < 0 else ["-ss", f"{at}"]
    args += ["-i", str(CLIPS_DIR / f"{clip}.mp4"), "-frames:v", "1", "-vf", ",".join(vf), str(out)]
    subprocess.run(args, check=True)
    return out


def new_slide(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(INK)
    return slide


# --------------------------------------------------------------------------- slides


def slide_title(prs):
    s = new_slide(prs)
    icon_tile(s, MX, 1.45, 0.86, "shield-check", EMERALD, 0.0, effect="zoom")
    t = add_text(s, MX, 2.5, 6.0, 1.0, "KavachWA", size=60, font=SANS_SEMI)
    anim(t, 0.25, "rise")
    sub = add_text(s, MX, 3.62, 5.7, 1.3,
                   "Stops risky COD orders before they ship. Rescues fake delivery failures after.",
                   size=22, color=TEXT_2, spacing=1.1)
    anim(sub, 0.7, "fade")
    meta = add_text(s, MX, 5.25, 5.9, 0.8, [
        "Kipps.AI hackathon, Season 2 · Track 02, support and escalation",
        "Built by Vikas Sharma",
    ], size=14, color=MUTED, space_after=4)
    anim(meta, 1.1, "fade")
    hero = extract_frame("ndr-rescue", -0.4, FRAMES / "hero.png", crop="1480:935:430:140")
    pic = add_picture(s, hero, 6.95, 1.35, w=5.65, rounded=0.025)
    add_shadow(pic)
    anim(pic, 0.4, "zoom")


def slide_problem(prs):
    c = Cues(2)
    s = new_slide(prs)
    add_title(s, "COD returns eat the margin", 0.0,
              subtitle="Cash on delivery is half to three quarters of D2C orders in India.")
    stats = [
        ("25–40%", ROSE, "of COD orders come back", "against under 2.5% for prepaid", "quarter to forty percent"),
        ("₹215", AMBER, "lost on every returned parcel", "freight both ways plus packing", "each return burns"),
        ("89%", ROSE, "return odds after a third failed delivery", "from 20% after the first; many are marked without a visit",
         "fake customer not available"),
    ]
    gap = 0.3
    cw = (CONTENT_W - 2 * gap) / 3
    for i, (big, color, label, note, cue) in enumerate(stats):
        x = MX + i * (cw + gap)
        t = c.at(cue)
        card = add_rect(s, x, 2.3, cw, 3.25, CARD, HAIRLINE, radius=0.16)
        anim(card, t, "rise")
        n = add_text(s, x + 0.35, 2.62, cw - 0.7, 1.15, big, size=58, color=color, font=SANS_SEMI)
        anim(n, t, "rise")
        lab = add_text(s, x + 0.35, 3.85, cw - 0.7, 0.75, label, size=18, color=TEXT, spacing=1.05)
        anim(lab, t, "rise")
        nt = add_text(s, x + 0.35, 4.68, cw - 0.7, 0.7, note, size=13, color=MUTED, spacing=1.05)
        anim(nt, t, "rise")
    src = add_text(s, MX, 6.72, CONTENT_W, 0.3,
                   "Figures reported by Indian logistics and checkout vendors. Sources are listed in docs/BLUEPRINT.md.",
                   size=11, color=DIM)
    anim(src, c.at("each return burns"), "fade")


def slide_loop(prs):
    c = Cues(3)
    s = new_slide(prs)
    add_title(s, "One loop: decide, act, know when to stop", 0.0)
    steps = [
        ("shield-alert", AMBER, "Score", "Risk from pincode, address quality and order history", "score the order"),
        ("message-circle", SKY, "Verify", "Utility template with confirm, fix address, cancel", "verify on whatsapp"),
        ("map-pin", AMBER, "Collect", "Landmark and flat number from text or a voice note", "collect a landmark"),
        ("indian-rupee", EMERALD, "Convert", "Capped UPI discount, confirmed by a signed webhook", "offer a capped"),
        ("bell-ring", AMBER, "Follow up", "WhatsApp reminder, then a voice call, stopped on reply", "follow up"),
        ("camera", ROSE, "Rescue", "Fake NDR disputed with call-log proof", "rescue failed deliveries"),
        ("user-round", TEXT, "Hand off", "Priority, SLA and a full brief in Kipps Inbox", "hand off to a human"),
    ]
    col = CONTENT_W / len(steps)
    tile = 0.84
    cy = 2.05
    line = add_rect(s, MX + col / 2, cy + tile / 2 - 0.01, CONTENT_W - col, 0.02, "243049", None,
                    shape_type=MSO_SHAPE.RECTANGLE)
    anim(line, 0.4, "wipe")
    for i, (icon, color, label, desc, cue) in enumerate(steps):
        t = c.at(cue)
        cx = MX + col * i + col / 2
        icon_tile(s, cx - tile / 2, cy, tile, icon, color, t, effect="zoom", round_=True)
        lab = add_text(s, cx - col / 2 + 0.05, cy + tile + 0.22, col - 0.1, 0.4, label, size=16,
                       font=SANS_SEMI, align=PP_ALIGN.CENTER)
        anim(lab, t, "fade")
        d = add_text(s, cx - col / 2 + 0.08, cy + tile + 0.66, col - 0.16, 1.2, desc, size=12, color=MUTED,
                     align=PP_ALIGN.CENTER, spacing=1.05)
        anim(d, t, "fade")
    t_stop = c.at("hand off to a human")
    card = add_rect(s, MX, 5.2, CONTENT_W, 1.45, CARD, HAIRLINE, radius=0.16)
    anim(card, t_stop + 0.4, "rise")
    icon_tile(s, MX + 0.35, 5.6, 0.62, "route", EMERALD, t_stop + 0.4)
    head = add_text(s, MX + 1.2, 5.5, CONTENT_W - 1.5, 0.4, "It knows when to stop", size=17, font=SANS_SEMI)
    anim(head, t_stop + 0.4, "rise")
    body = add_text(s, MX + 1.2, 5.9, CONTENT_W - 1.5, 0.65,
                    "Missing proof, a pincode change after dispatch, a repeat dispute, a request for a person "
                    "or an unanswered hold all go to a human with the full context.",
                    size=14, color=TEXT_2, spacing=1.05)
    anim(body, t_stop + 0.4, "rise")


def slide_checklist(prs):
    c = Cues(4)
    s = new_slide(prs)
    add_title(s, "Every checklist item, live in the demo", 0.0,
              subtitle="Mapped to the Kipps idea cheat sheet: what every submission must show.")
    rows = [
        ("Contact created or updated in Kipps, with tags or custom fields",
         "Contacts API upsert on every stage change: 12 kavach_* custom fields plus stage, risk and flag tags",
         "kips contact"),
        ("At least one AI action",
         "Collects the landmark from a Hinglish voice note, qualifies risk, quotes the UPI price",
         "the agent collects"),
        ("At least two automated follow-ups",
         "WhatsApp reminder, voice call, hold expiry, NDR nudge, feedback request; cancelled when the buyer replies",
         "follow ups fire"),
        ("A stage change on the contact",
         "New order → Verification pending → Prepaid or COD confirmed → In transit → Delivery failed → Human review → Delivered",
         "every stage change"),
        ("Bonus: voice fallback when WhatsApp gets no reply",
         "Kipps Voice AI calls in Hinglish, at most twice; the post-call webhook updates the order",
         "the voice agent calls"),
    ]
    y = 1.9
    rh, gap = 0.82, 0.1
    for req, how, cue in rows:
        t = c.at(cue)
        card = add_rect(s, MX, y, CONTENT_W, rh, CARD, HAIRLINE, radius=0.14)
        anim(card, t, "rise")
        icon_placeholder(s, MX + 0.28, y + (rh - 0.4) / 2, 0.4, "circle-check", EMERALD, t, "rise")
        r = add_text(s, MX + 0.92, y + 0.13, 4.0, rh - 0.2, req, size=15, font=SANS_SEMI, anchor=MSO_ANCHOR.MIDDLE,
                     spacing=1.02)
        anim(r, t, "rise")
        hw = add_text(s, MX + 5.2, y + 0.13, CONTENT_W - 5.45, rh - 0.2, how, size=13, color=TEXT_2,
                      anchor=MSO_ANCHOR.MIDDLE, spacing=1.04)
        anim(hw, t, "rise")
        y += rh + gap
    foot = add_text(s, MX, 6.75, CONTENT_W, 0.3,
                    "The control tower shows live evidence for each item; the scripted demo ends at 5 of 5 met.",
                    size=12, color=DIM)
    anim(foot, c.at("the voice agent calls") + 0.6, "fade")


def clip_slide(prs, clip: str, label: str, rings: list[tuple[str, float, float]]):
    s = new_slide(prs)
    info = MANIFEST[clip]
    poster = extract_frame(clip, 0.05, FRAMES / f"poster_{clip}.png")
    pic = s.shapes.add_picture(str(poster), 0, 0, Inches(W), Inches(H))
    pic.name = f"C|{clip}"
    boxes = info.get("boxes", {})
    pad = 6
    for box_name, t_in, t_out in rings:
        if box_name not in boxes:
            continue
        x, y, w, h = boxes[box_name]
        ring = add_rect(s, px_to_in(x - pad), px_to_in(y - pad), px_to_in(w + 2 * pad), px_to_in(h + 2 * pad),
                        None, EMERALD, radius=0.16, line_w=2.5)
        ring.name = f"R|{t_in:.2f}|{t_out:.2f}"
    chip = add_rect(s, 0.28, 6.92, 2.9, 0.38, INK, EMERALD, radius=0.19, line_w=1.0)
    tf = chip.text_frame
    tf.margin_left = tf.margin_right = Inches(0.12)
    tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    r.font.name = SANS
    r.font.size = Pt(12)
    r.font.color.rgb = rgb("E2E8F0")
    anim(chip, 0.3, "fade")


def scene_times(clip: str, offsets: list[float]) -> list[float]:
    """Clip seconds of scripted steps: scene start + offset x pace (see simulator.py)."""
    info = MANIFEST[clip]
    starts = {s["scene"]: s["at"] for s in info.get("sceneStarts", [])}
    pace = float(info["pace"])
    first = info["scenes"][0]
    base = starts.get(first, 1.7)
    return [base + o * pace for o in offsets]


def slide_demo_cod(prs):
    created, voice, confirm, paid = scene_times("cod-shield", [0.0, 2.2, 4.4, 6.8])
    end = MANIFEST["cod-shield"]["seconds"]
    clip_slide(prs, "cod-shield", "Live app · COD shield", [
        ("stages", created + 0.6, voice - 0.2),
        ("phone", voice + 0.3, confirm + 2.5),
        ("contact", paid + 0.5, end),
    ])


def slide_demo_silent(prs):
    created, reminder, call, answered = scene_times("silent-buyer", [0.0, 2.4, 5.0, 7.8])
    end = MANIFEST["silent-buyer"]["seconds"]
    clip_slide(prs, "silent-buyer", "Live app · silent buyer", [
        ("followups", reminder + 0.3, answered - 0.3),
        ("phone", answered + 0.3, end),
    ])


def slide_demo_ndr(prs):
    info = MANIFEST["ndr-rescue"]
    pace = float(info["pace"])
    starts = {s["scene"]: s["at"] for s in info.get("sceneStarts", [])}
    a = starts.get("ndr-rescue", 1.7)
    b = starts.get("resolve-deliver", a + 8.2 * pace + 0.3)
    ndr, nobody, proof = a + 2.2 * pace, a + 4.6 * pace, a + 7.0 * pace
    resolved, delivered = b, b + 2.4 * pace
    end = info["seconds"]
    clip_slide(prs, "ndr-rescue", "Live app · fake-NDR rescue", [
        ("phone", ndr + 0.3, proof + 2.0),
        ("decisions", resolved + 0.3, delivered - 0.2),
        ("contact", delivered + 0.3, end),
    ])


def slide_demo_tower(prs):
    created, stop, ndr, blocked = scene_times("guardrails", [0.0, 2.0, 4.0, 6.0])
    end = MANIFEST["guardrails"]["seconds"]
    clip_slide(prs, "guardrails", "Live app · control tower", [
        ("trail", created + 0.4, blocked - 0.2),
        ("handoff", blocked + 0.3, end),
    ])


def slide_guardrails(prs):
    c = Cues(9)
    s = new_slide(prs)
    add_title(s, "Guardrails live in code, not in the prompt", 0.0)
    cards = [
        ("file-check2", SKY, "Evidence gate", "No dispute without a call-log or SMS screenshot, a voice note or a call recording.",
         "no dispute without"),
        ("copy", ROSE, "Duplicate COD", "Same phone and item within 24 hours is held and flagged before it ships.",
         "duplicate c o d"),
        ("message-square-off", MUTED, "STOP means stop", "Opts the buyer out of every message and call. Ops alerts still run.",
         "stop opts a buyer"),
        ("map-pin-off", AMBER, "Pincode lock", "Couriers cannot apply a pincode change after dispatch, so a human takes it.",
         "pin code changes"),
        ("indian-rupee", EMERALD, "Discount cap", "The UPI discount is capped at ₹150, below the ₹215 cost of a return.",
         "the discount stays"),
        ("lock", SKY, "Signed and idempotent", "Payment webhooks are HMAC-verified and deduplicated by event id.",
         "the discount stays"),
    ]
    gap = 0.3
    cw = (CONTENT_W - 2 * gap) / 3
    ch = 2.35
    for i, (icon, color, head, body, cue) in enumerate(cards):
        x = MX + (i % 3) * (cw + gap)
        y = 1.6 + (i // 3) * (ch + gap)
        t = c.at(cue) + (0.5 if i == 5 else 0.0)
        card = add_rect(s, x, y, cw, ch, CARD, HAIRLINE, radius=0.16)
        anim(card, t, "rise")
        icon_tile(s, x + 0.32, y + 0.32, 0.62, icon, color, t, effect="rise")
        hd = add_text(s, x + 0.32, y + 1.12, cw - 0.64, 0.4, head, size=17, font=SANS_SEMI)
        anim(hd, t, "rise")
        bd = add_text(s, x + 0.32, y + 1.5, cw - 0.64, 0.7, body, size=12.5, color=MUTED, spacing=1.05)
        anim(bd, t, "rise")


def slide_workspace(prs):
    c = Cues(10)
    s = new_slide(prs)
    add_title(s, "Running against a real Kipps workspace", 0.0,
              subtitle="Provisioned through the Kipps Contacts API by tools/Invoke-KippsSetup.ps1")
    y, h = 1.95, 4.0
    fields = ["kavach_order_id", "kavach_stage", "kavach_risk_score", "kavach_risk_tier", "kavach_cod_amount_inr",
              "kavach_payment_mode", "kavach_awb", "kavach_ndr_attempts", "kavach_followups_sent",
              "kavach_last_event", "kavach_escalation_priority", "kavach_handoff_brief"]
    stages = ["new-order", "verification-pending", "cod-confirmed", "prepaid-converted", "cancelled-pre-dispatch",
              "in-transit", "delivery-failed", "reattempt-scheduled", "human-review", "delivered", "returned-rto"]
    flags = ["risk-high", "risk-medium", "risk-low", "cod-hold", "prepaid-converted", "cancelled-pre-dispatch",
             "fake-ndr-disputed", "duplicate-cod", "needs-human", "opted-out", "voice-fallback"]
    t1 = c.at("twelve custom fields")
    t2 = c.at("twenty three tags")
    t3 = c.at("real whatsapp sends")

    w1, w2, gap = 3.2, 5.3, 0.3
    w3 = CONTENT_W - w1 - w2 - 2 * gap
    x1, x2 = MX, MX + w1 + gap
    x3 = x2 + w2 + gap

    card = add_rect(s, x1, y, w1, h, CARD, HAIRLINE, radius=0.16)
    anim(card, t1, "rise")
    icon_tile(s, x1 + 0.3, y + 0.3, 0.5, "sliders-horizontal", SKY, t1, effect="rise")
    hd = add_text(s, x1 + 0.95, y + 0.36, w1 - 1.2, 0.4, "12 custom fields", size=16, font=SANS_SEMI)
    anim(hd, t1, "rise")
    lst = add_text(s, x1 + 0.3, y + 1.0, w1 - 0.5, h - 1.15, fields, size=11.5, color=TEXT_2, font=MONO, space_after=2.5)
    anim(lst, t1, "rise")

    card = add_rect(s, x2, y, w2, h, CARD, HAIRLINE, radius=0.16)
    anim(card, t2, "rise")
    icon_tile(s, x2 + 0.3, y + 0.3, 0.5, "tag", SKY, t2, effect="rise")
    hd = add_text(s, x2 + 0.95, y + 0.36, w2 - 1.2, 0.4, "23 tags", size=16, font=SANS_SEMI)
    anim(hd, t2, "rise")
    col_a = ["kavachwa"] + [f"stage-{x}" for x in stages]
    wa = 2.62  # fits "stage-cancelled-pre-dispatch" at 10.5 pt
    la = add_text(s, x2 + 0.3, y + 1.0, wa, h - 1.15, col_a, size=10.5, color=TEXT_2, font=MONO, space_after=1.5)
    anim(la, t2, "rise")
    # prepaid-converted / cancelled-pre-dispatch are flags; stage tags share the words but carry the stage- prefix.
    lb = add_text(s, x2 + 0.3 + wa, y + 1.0, w2 - 0.6 - wa, h - 1.15, flags, size=10.5, color=TEXT_2,
                  font=MONO, space_after=1.5)
    anim(lb, t2, "rise")

    card = add_rect(s, x3, y, w3, h, "0A0F1A", HAIRLINE, radius=0.16)
    anim(card, t1 - 0.6, "rise")
    term = add_text(s, x3 + 0.28, y + 0.3, w3 - 0.45, h - 0.5, [
        [("> Invoke-KippsSetup.ps1", {"color": MUTED})],
        [("  -Apply", {"color": MUTED})],
        [("credentials ", {}), ("HTTP 200", {"color": EMERALD})],
        [("custom fields ", {}), ("12 / 12", {"color": EMERALD})],
        [("tags ", {}), ("23 / 23", {"color": EMERALD})],
        [("credits used ", {}), ("0", {"color": EMERALD})],
        [(" ", {})],
        [("> GET /test/", {"color": MUTED})],
        [("ok", {"color": EMERALD})],
    ], size=10.5, color=TEXT_2, font=MONO, space_after=5)
    anim(term, t1 - 0.6, "fade")

    note_y = y + h + 0.3
    note = add_rect(s, MX, note_y, CONTENT_W, 0.72, blend(AMBER, INK, 0.08), blend(AMBER, INK, 0.3), radius=0.14)
    anim(note, t3, "rise")
    icon_placeholder(s, MX + 0.25, note_y + 0.2, 0.32, "triangle-alert", AMBER, t3, "rise")
    nt = add_text(s, MX + 0.75, note_y + 0.1, CONTENT_W - 1.0, 0.55,
                  "WhatsApp sends from the hackathon number wait on Meta display-name approval (error 131037). Until then "
                  "the demo runs the same code with KIPPS_CRM_MODE=mock and records the exact Contacts API payloads.",
                  size=12.5, color=TEXT_2, anchor=MSO_ANCHOR.MIDDLE, spacing=1.04)
    anim(nt, t3, "rise")


def slide_economics(prs):
    c = Cues(11)
    s = new_slide(prs)
    add_title(s, "Unit economics", 0.0, subtitle="A model at 10,000 orders a month. Every input is adjustable in the dashboard.")
    t1 = c.at("each verification costs")
    t2 = c.at("cutting c o d returns")
    t3 = c.at("four lakh")

    lw = 3.9
    card = add_rect(s, MX, 1.95, lw, 2.15, CARD, HAIRLINE, radius=0.16)
    anim(card, t1, "rise")
    n = add_text(s, MX + 0.35, 2.18, lw - 0.7, 0.95, "₹0.73", size=54, color=EMERALD, font=SANS_SEMI)
    anim(n, t1, "rise")
    lab = add_text(s, MX + 0.35, 3.15, lw - 0.7, 0.8,
                   ["per verified COD order", [("one utility template plus AI turns", {"size": 12.5, "color": MUTED})]],
                   size=16, space_after=2)
    anim(lab, t1, "rise")

    card = add_rect(s, MX, 4.35, lw, 2.15, CARD, HAIRLINE, radius=0.16)
    anim(card, t1 + 0.6, "rise")
    n = add_text(s, MX + 0.35, 4.58, lw - 0.7, 0.95, "₹15", size=54, color=MUTED, font=SANS_SEMI)
    anim(n, t1 + 0.6, "rise")
    lab = add_text(s, MX + 0.35, 5.55, lw - 0.7, 0.8,
                   ["per manual verification call", [("and calls reach under 35% of buyers", {"size": 12.5, "color": MUTED})]],
                   size=16, space_after=2)
    anim(lab, t1 + 0.6, "rise")

    rx = MX + lw + 0.35
    rw = CONTENT_W - lw - 0.35
    ct = add_text(s, rx, 1.95, rw, 0.35, "Monthly value against cost, ₹ lakh", size=14, color=TEXT_2)
    anim(ct, t2, "fade")
    data = CategoryChartData()
    data.categories = ["Returns avoided, CAC-adjusted", "Freight saved + calls avoided", "UPI discounts", "WhatsApp + AI spend"]
    data.add_series("₹ lakh per month", (5.42, 2.65, 1.07, 0.05))
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(rx), Inches(2.3), Inches(rw), Inches(2.7), data)
    anim(gf, t2, "wipe")
    chart = gf.chart
    chart.has_title = False  # a single-series chart otherwise shows the series name as a title
    chart.has_legend = False
    chart.font.name = SANS
    chart.font.size = Pt(13)
    chart.font.color.rgb = rgb(TEXT_2)
    plot = chart.plots[0]
    plot.gap_width = 55
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format = '"₹"0.00"L"'
    labels.number_format_is_linked = False
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(13)
    labels.font.color.rgb = rgb(TEXT)
    for idx, color in enumerate([SKY, EMERALD, AMBER, ROSE]):
        point = plot.series[0].points[idx]
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = rgb(color)
    cat = chart.category_axis
    cat.reverse_order = True
    cat.has_major_gridlines = False
    cat.format.line.fill.background()
    cat.tick_labels.font.size = Pt(13)
    cat.tick_labels.font.color.rgb = rgb(TEXT_2)
    val = chart.value_axis
    val.has_major_gridlines = False
    val.visible = False
    val.maximum_scale = 6.4
    val.minimum_scale = 0

    bw = (rw - 0.3) / 2
    for i, (head, big, color, t) in enumerate([
        ("Net direct cash", "₹1.53L / month", EMERALD, t2 + 1.2),
        ("Net after acquisition cost", "₹4.30L / month", SKY, t3),
    ]):
        x = rx + i * (bw + 0.3)
        card = add_rect(s, x, 5.2, bw, 1.3, blend(color, INK, 0.1), blend(color, INK, 0.35), radius=0.16)
        anim(card, t, "rise")
        tx = add_text(s, x + 0.3, 5.36, bw - 0.6, 1.0,
                      [[(head, {"size": 13, "color": blend(color, "FFFFFF", 0.55)})], [(big, {"size": 28, "font": SANS_SEMI,
                                                                                            "color": color})]],
                      size=13)
        anim(tx, t, "rise")
    foot = add_text(s, MX, 6.75, CONTENT_W, 0.3,
                    "Assumes 65% COD, 12 points fewer COD returns, 22% take the ₹75 UPI offer, ₹695 CAC-adjusted cost per return.",
                    size=11, color=DIM)
    anim(foot, t3 + 0.4, "fade")


def slide_architecture(prs):
    c = Cues(12)
    s = new_slide(prs)
    add_title(s, "How it is built", 0.0)
    t_backend = c.at("python backend")
    t_tower = c.at("react control tower")
    t_kipps = c.at("whatsapp agent")
    t_tests = c.at("forty five automated tests")

    col_l, wl = MX, 3.05
    col_c, wc = MX + wl + 0.7, 4.0
    col_r = col_c + wc + 0.7
    wr = MX + CONTENT_W - col_r
    top = 1.75

    head_l = add_text(s, col_l, top - 0.45, wl, 0.35, "Store and partners", size=13, color=MUTED)
    anim(head_l, t_backend, "fade")
    left = [("store", "Shopify order webhook"), ("credit-card", "Razorpay payment webhook"),
            ("truck", "Shiprocket NDR and delivery events")]
    left_icon_color = {"store": TEXT, "credit-card": EMERALD, "truck": AMBER}
    lh, lg = 0.78, 0.33
    for i, (icon, label) in enumerate(left):
        y = top + i * (lh + lg)
        card = add_rect(s, col_l, y, wl, lh, CARD, HAIRLINE, radius=0.14)
        anim(card, t_backend, "rise")
        icon_placeholder(s, col_l + 0.22, y + (lh - 0.36) / 2, 0.36, icon, left_icon_color[icon], t_backend, "rise")
        tx = add_text(s, col_l + 0.72, y + 0.08, wl - 0.9, lh - 0.16, label, size=13.5, anchor=MSO_ANCHOR.MIDDLE)
        anim(tx, t_backend, "rise")
        conn = arrow(s, col_l + wl + 0.06, y + lh / 2, col_c - 0.08, y + lh / 2)
        anim(conn, t_backend + 0.3, "fade")

    head_c = add_text(s, col_c, top - 0.45, wc, 0.35, "KavachWA backend", size=13, color=MUTED)
    anim(head_c, t_backend, "fade")
    ch = 3 * lh + 2 * lg
    card = add_rect(s, col_c, top, wc, ch, blend(EMERALD, INK, 0.07), blend(EMERALD, INK, 0.35), radius=0.16)
    anim(card, t_backend, "rise")
    icon_tile(s, col_c + 0.3, top + 0.28, 0.52, "server", SKY, t_backend, effect="rise")
    hd = add_text(s, col_c + 0.98, top + 0.33, wc - 1.2, 0.45, "FastAPI + SQLite", size=17, font=SANS_SEMI)
    anim(hd, t_backend, "rise")
    lines = ["Risk engine and verification holds", "Follow-up scheduler with voice fallback",
             "Guardrails and evidence gate", "Kipps CRM sync: tags and fields", "Escalation briefs, SLAs, audit trail"]
    bl = add_text(s, col_c + 0.32, top + 1.0, wc - 0.6, ch - 1.1, lines, size=13, color=TEXT_2, space_after=4)
    anim(bl, t_backend + 0.2, "rise")

    head_r = add_text(s, col_r, top - 0.45, wr, 0.35, "Kipps.AI", size=13, color=MUTED)
    anim(head_r, t_kipps, "fade")
    right = [("bot", EMERALD, "WhatsApp AI agent + 7 API tools"), ("workflow", EMERALD, "Flows and workflow triggers"),
             ("phone-call", TEAL, "Voice AI + post-call webhook"), ("contact", SKY, "Contacts API: tags, fields"),
             ("user-round", AMBER, "Inbox for human handoff")]
    rh, rg = 0.5, (ch - 5 * 0.5) / 4
    for i, (icon, color, label) in enumerate(right):
        y = top + i * (rh + rg)
        t = t_kipps + i * 0.25
        card = add_rect(s, col_r, y, wr, rh, CARD, HAIRLINE, radius=0.12)
        anim(card, t, "rise")
        icon_placeholder(s, col_r + 0.18, y + 0.1, 0.3, icon, color, t, "rise")
        tx = add_text(s, col_r + 0.6, y + 0.04, wr - 0.75, rh - 0.08, label, size=12.5, anchor=MSO_ANCHOR.MIDDLE)
        anim(tx, t, "rise")
    conn = arrow(s, col_c + wc + 0.06, top + ch / 2, col_r - 0.08, top + ch / 2)
    anim(conn, t_kipps, "fade")
    conn = arrow(s, col_r - 0.08, top + ch / 2 + 0.28, col_c + wc + 0.06, top + ch / 2 + 0.28)
    anim(conn, t_kipps + 0.3, "fade")

    by = top + ch + 0.55
    card = add_rect(s, col_c, by, wc, 0.72, CARD, HAIRLINE, radius=0.14)
    anim(card, t_tower, "rise")
    icon_placeholder(s, col_c + 0.25, by + 0.18, 0.36, "layout-dashboard", EMERALD, t_tower, "rise")
    tx = add_text(s, col_c + 0.78, by + 0.08, wc - 0.95, 0.56, "React control tower, live over SSE", size=13.5,
                  anchor=MSO_ANCHOR.MIDDLE)
    anim(tx, t_tower, "rise")
    conn = arrow(s, col_c + wc / 2, top + ch + 0.06, col_c + wc / 2, by - 0.06)
    anim(conn, t_tower, "fade")

    foot = add_text(s, MX, 6.72, CONTENT_W, 0.32,
                    "45 backend tests (pytest) and 87 legacy tests pass. Kipps config, prompts, templates and the setup script ship in the repo.",
                    size=12, color=DIM)
    anim(foot, t_tests, "fade")


def slide_close(prs):
    c = Cues(13)
    s = new_slide(prs)
    icon_tile(s, MX, 1.6, 0.86, "shield-check", EMERALD, 0.0, effect="zoom")
    big = add_text(s, MX, 2.75, CONTENT_W, 1.0, "Decides. Acts. Knows when to stop.", size=48, font=SANS_SEMI)
    anim(big, c.at("it decides"), "rise")
    sub = add_text(s, MX, 3.8, CONTENT_W, 0.5, "KavachWA on Kipps.AI · COD RTO shield and fake-NDR rescue", size=20,
                   color=TEXT_2)
    anim(sub, c.at("it decides") + 0.5, "fade")
    t_code = c.at("the code is on github")
    icon_placeholder(s, MX, 4.86, 0.42, "github", TEXT, t_code, "fade")
    repo = add_text(s, MX + 0.6, 4.87, CONTENT_W - 0.6, 0.45, SCRIPT.get("repo_url", "github.com/vikassharma270907-alt/kavachwa"),
                    size=18, color=TEXT, font=MONO)
    anim(repo, t_code, "fade")
    thanks = add_text(s, MX, 5.75, CONTENT_W, 0.4, "Thanks for watching.", size=16, color=MUTED)
    anim(thanks, c.at("thanks for watching"), "fade")


BUILDERS = [
    slide_title, slide_problem, slide_loop, slide_checklist, slide_demo_cod, slide_demo_silent,
    slide_demo_ndr, slide_demo_tower, slide_guardrails, slide_workspace, slide_economics,
    slide_architecture, slide_close,
]


def main() -> int:
    prs = Presentation()
    prs.slide_width = Emu(int(W * 914400))
    prs.slide_height = Emu(int(H * 914400))
    for build in BUILDERS:
        build(prs)
    for i, slide in enumerate(prs.slides, start=1):
        entry = next((s for s in SCRIPT["slides"] if int(s["id"]) == i), None)
        if entry:
            slide.notes_slide.notes_text_frame.text = entry["narration"]
    prs.save(OUT)
    print(f"Saved {OUT} ({len(prs.slides)} slides)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
