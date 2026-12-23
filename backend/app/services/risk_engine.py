"""Deterministic COD RTO risk engine and 24-hour duplicate/prank velocity detector."""

from datetime import timedelta
import re
from sqlmodel import Session, select

from app.models import Order, utcnow

HIGH_RTO_PINCODE_PREFIXES: tuple[str, ...] = (
    "20",
    "22",
    "24",
    "27",
    "28",
    "80",
    "82",
    "84",
    "45",
    "46",
    "30",
    "31",
)

LANDMARK_KEYWORDS: tuple[str, ...] = (
    "near",
    "opp",
    "opposite",
    "behind",
    "beside",
    "next to",
    "mandir",
    "temple",
    "masjid",
    "church",
    "gurudwara",
    "hospital",
    "school",
    "college",
    "mall",
    "chowk",
    "crossing",
    "gate",
    "tower",
    "apartment",
    "flat",
    "floor",
    "sector",
    "block",
    "colony",
    "road",
    "marg",
    "gali",
    "lane",
    "park",
    "statue",
    "bank",
    "atm",
    "petrol",
    "station",
    "metro",
    "bus stand",
    "circle",
    "plaza",
    "complex",
    "bazaar",
    "market",
    "ke paas",
    "ke samne",
    "ke peeche",
)

HISTORICAL_RTO_PHONES: set[str] = {"+919999900001", "+919876543210"}

PINCODE_PREFIX_REGIONS: dict[str, str] = {
    "11": "Delhi NCR",
    "12": "Haryana NCR",
    "20": "Noida / W. UP",
    "22": "Lucknow / Central UP",
    "24": "Bareilly / W. UP",
    "27": "Gorakhpur / E. UP",
    "28": "Agra / Braj",
    "30": "Jaipur / E. Raj",
    "31": "Udaipur / S. Raj",
    "38": "Ahmedabad / Gujarat",
    "40": "Mumbai Metro",
    "41": "Pune / W. MH",
    "45": "Indore / W. MP",
    "46": "Bhopal / Central MP",
    "50": "Hyderabad / TS",
    "56": "Bengaluru / KA",
    "60": "Chennai / TN",
    "70": "Kolkata / WB",
    "80": "Patna / Bihar",
    "82": "Gaya / S. Bihar",
    "84": "Muzaffarpur / N. Bihar",
}

_LANDMARK_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(kw) for kw in LANDMARK_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

STREET_OR_AREA_KEYWORDS: tuple[str, ...] = (
    "road",
    "rd",
    "marg",
    "street",
    "st",
    "gali",
    "lane",
    "avenue",
    "ave",
    "sector",
    "block",
    "phase",
    "colony",
    "nagar",
    "vihar",
    "khand",
    "enclave",
    "layout",
    "extension",
    "ext",
    "extn",
    "park",
    "west",
    "east",
    "north",
    "south",
    "chowk",
    "market",
    "bazaar",
    "cross",
    "main",
    "theru",
    "veedhi",
)

_STREET_OR_AREA_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(kw) for kw in STREET_OR_AREA_KEYWORDS) + r")\b",
    re.IGNORECASE,
)


def analyze_address_completeness(address: str) -> dict[str, object]:
    """Inspect an address for missing house/flat number, landmark, and street/area."""
    raw = (address or "").strip()
    without_pincode = re.sub(r"\b[1-9]\d{5}\b", " ", raw)

    has_house_or_flat = bool(re.search(r"\d", without_pincode))
    has_lm = has_landmark(raw)
    has_street_or_area = bool(_STREET_OR_AREA_PATTERN.search(raw))

    missing_parts: list[str] = []
    if not has_house_or_flat:
        missing_parts.append("house/flat number")
    if not has_lm:
        missing_parts.append("landmark")
    if not has_street_or_area:
        missing_parts.append("street/area")

    prompt_hint = (
        f"Please share your {', '.join(missing_parts)} so the courier can find you easily."
        if missing_parts
        else ""
    )
    return {
        "has_house_or_flat": has_house_or_flat,
        "has_landmark": has_lm,
        "has_street_or_area": has_street_or_area,
        "missing_parts": missing_parts,
        "prompt_hint": prompt_hint,
    }


def normalize_phone(phone: str) -> str:
    """Normalize Indian phone numbers to +91XXXXXXXXXX when 10/12 digits."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return (phone or "").strip()


def normalize_address(addr: str) -> str:
    """Lowercase, strip punctuation, and collapse whitespace for duplicate matching."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (addr or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def has_landmark(addr: str) -> bool:
    """Return True if address includes a recognized landmark keyword."""
    return bool(_LANDMARK_PATTERN.search(addr or ""))


def get_region_for_prefix(prefix: str) -> str:
    """Return human-readable region name for a 2-digit Indian pincode prefix."""
    return PINCODE_PREFIX_REGIONS.get(prefix, f"Zone {prefix}xx")


def detect_duplicate_order_24h(
    session: Session,
    phone: str,
    address_raw: str,
    exclude_order_id: str | None = None,
) -> bool:
    """Return True if an order with same phone or normalized address exists in last 24h."""
    cutoff = utcnow() - timedelta(hours=24)
    norm_phone = normalize_phone(phone)
    norm_addr = normalize_address(address_raw)

    stmt = select(Order).where(Order.created_at >= cutoff)
    recent_orders = session.exec(stmt).all()
    for existing in recent_orders:
        if exclude_order_id and existing.id == exclude_order_id:
            continue
        if norm_phone and normalize_phone(existing.phone) == norm_phone:
            return True
        if (
            len(norm_addr) >= 8
            and normalize_address(existing.address_raw) == norm_addr
        ):
            return True
    return False


def score_cod_order(
    phone: str,
    address_raw: str,
    pincode: str,
    cod_amount_inr: int,
    is_duplicate_24h: bool = False,
) -> tuple[int, str, list[str], bool]:
    """Score a COD order (0-100) and return (score, tier, reasons, needs_landmark)."""
    score = 0
    reasons: list[str] = []
    addr = (address_raw or "").strip()
    pin = (pincode or "").strip()

    # 1. Pincode validation / high-RTO corridor check
    if not re.fullmatch(r"[1-9]\d{5}", pin):
        score += 35
        reasons.append("Invalid 6-digit pincode (+35)")
    elif pin[:2] in HIGH_RTO_PINCODE_PREFIXES:
        score += 30
        reasons.append(f"High-RTO Tier-2/3 pincode prefix {pin[:2]}xx (+30)")

    # 2. Address completeness check
    addr_analysis = analyze_address_completeness(addr)
    missing_len = len(addr) < 22
    missing_digit = not addr_analysis["has_house_or_flat"]
    missing_landmark = not addr_analysis["has_landmark"]
    missing_street = not addr_analysis["has_street_or_area"]
    needs_landmark = missing_len or missing_digit or missing_landmark
    if needs_landmark:
        score += 25
        detail_parts: list[str] = []
        if missing_digit:
            detail_parts.append("Missing house/flat number")
        if missing_landmark:
            detail_parts.append("Missing landmark")
        if missing_street:
            detail_parts.append("Missing street/area")
        if missing_len:
            detail_parts.append("short address")
        reasons.append(f"Incomplete address: {', '.join(detail_parts)} (+25)")

    # 3. Order value exposure check
    if cod_amount_inr >= 1500:
        score += 20
        reasons.append(f"High COD exposure ₹{cod_amount_inr} >= ₹1,500 (+20)")
    elif cod_amount_inr >= 999:
        score += 10
        reasons.append(f"Elevated COD value ₹{cod_amount_inr} >= ₹999 (+10)")

    # 4. Repeat-RTO phone history check
    if normalize_phone(phone) in HISTORICAL_RTO_PHONES:
        score += 25
        reasons.append("Repeat-RTO phone history (+25)")

    # 5. Phase 3 Feature 1: Duplicate & Prank COD Velocity Check
    if is_duplicate_24h:
        score += 30
        reasons.append("Duplicate COD order within 24h (+30)")

    capped = min(score, 100)
    if capped >= 65:
        tier = "HIGH"
    elif capped >= 35:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    return capped, tier, reasons, needs_landmark
