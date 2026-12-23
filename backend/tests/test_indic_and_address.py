"""TDD tests for Tamil/Telugu intent routing and address completeness intelligence."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app import database
from app.config import settings
from app.main import app
from app.services.intent_router import detect_language, route_reply
from app.services.risk_engine import analyze_address_completeness, score_cod_order


# ---------------------------------------------------------------------------
# Tamil & Telugu language detection and intent routing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected_lang"),
    [
        ("ஆமாம், ஆர்டர் சரி", "ta"),
        ("யாரும் வரவில்லை, கால் வரல", "ta"),
        ("aama sari, naalai anuppunga", "ta"),
        ("yaarum varala, call pannala", "ta"),
        ("అవును, ఆర్డర్ సరే", "te"),
        ("ఎవరూ రాలేదు, కాల్ రాలేదు", "te"),
        ("avunu sare, repu pampandi", "te"),
        ("evaru raledu, call cheyaledu", "te"),
        ("Yes, confirm my order", "en"),
        ("Haan bhaiya, kal ghar pe rahunga", "hinglish"),
        ("मुझे यह ऑर्डर नहीं चाहिए", "hi"),
    ],
)
def test_detect_language_tamil_and_telugu(text: str, expected_lang: str) -> None:
    assert detect_language(text) == expected_lang


@pytest.mark.parametrize(
    ("text", "intent", "language"),
    [
        # Tamil (Unicode + Tanglish)
        ("ஆமாம், ஆர்டர் கன்ஃபார்ம்", "CONFIRM", "ta"),
        ("aama sari confirm pannunga", "CONFIRM", "ta"),
        ("ஆர்டர் வேண்டாம் ரத்து பண்ணுங்க", "CANCEL", "ta"),
        ("order vendam cancel pannunga", "CANCEL", "ta"),
        ("நிறுத்துங்க, மெசேஜ் வேண்டாம்", "STOP", "ta"),
        ("niruthunga message anupadheenga", "STOP", "ta"),
        ("நிறுத்து, ஆர்டர் சரி", "STOP", "ta"),
        ("niruthu aama sari", "STOP", "ta"),
        ("கோவில் பக்கத்தில் வீடு முகவரி", "ADDRESS_UPDATE", "ta"),
        ("kovil pakkathula veedu irukku", "ADDRESS_UPDATE", "ta"),
        ("யாரும் வரவில்லை கால் வரல", "FAKE_ATTEMPT", "ta"),
        ("yaarum varala call pannala", "FAKE_ATTEMPT", "ta"),
        ("எனக்கு மேனேஜர் கிட்ட பேசணும்", "HUMAN", "ta"),
        ("enaku agent pesanum call pannunga", "HUMAN", "ta"),
        # Telugu (Unicode + Tenglish)
        ("అవును, ఆర్డర్ కన్ఫర్మ్ చేయండి", "CONFIRM", "te"),
        ("avunu sare confirm cheyandi", "CONFIRM", "te"),
        ("ఆర్డర్ వద్దు రద్దు చేయండి", "CANCEL", "te"),
        ("order vaddu cancel cheyandi", "CANCEL", "te"),
        ("ఆపండి మెసేజ్ పంపకండి", "STOP", "te"),
        ("aapandi message pampakandi", "STOP", "te"),
        ("ఆపండి, అవును సరే", "STOP", "te"),
        ("aapu avunu sare", "STOP", "te"),
        ("గుడి దగ్గర ఇల్లు చిరునామా", "ADDRESS_UPDATE", "te"),
        ("gudi daggara illu chirunama", "ADDRESS_UPDATE", "te"),
        ("ఎవరూ రాలేదు కాల్ చేయలేదు", "FAKE_ATTEMPT", "te"),
        ("evaru raledu call cheyaledu", "FAKE_ATTEMPT", "te"),
        ("నాకు మేనేజర్ తో మాట్లాడాలి", "HUMAN", "te"),
        ("naaku agent matladali call cheyandi", "HUMAN", "te"),
    ],
)
def test_route_reply_tamil_and_telugu(text: str, intent: str, language: str) -> None:
    routed = route_reply(text)
    assert set(routed.keys()) == {
        "intent",
        "language",
        "route",
        "next_action",
        "requires_escalation",
        "escalation_category",
    }
    assert routed["intent"] == intent
    assert routed["language"] == language


# ---------------------------------------------------------------------------
# Address completeness intelligence
# ---------------------------------------------------------------------------


def test_analyze_address_complete() -> None:
    result = analyze_address_completeness(
        "Flat 402, Sunshine Towers, Near Metro Station, Bandra West"
    )
    assert result["has_house_or_flat"] is True
    assert result["has_landmark"] is True
    assert result["has_street_or_area"] is True
    assert result["missing_parts"] == []
    assert result["prompt_hint"] == ""


def test_analyze_address_missing_house_and_landmark() -> None:
    result = analyze_address_completeness("Gomti Nagar Lucknow")
    assert result["has_house_or_flat"] is False
    assert result["has_landmark"] is False
    assert result["has_street_or_area"] is True
    assert "house/flat number" in result["missing_parts"]
    assert "landmark" in result["missing_parts"]
    assert "street/area" not in result["missing_parts"]
    assert "house/flat number" in result["prompt_hint"]
    assert "landmark" in result["prompt_hint"]


def test_analyze_address_missing_street_or_area() -> None:
    result = analyze_address_completeness("Flat 12, Near Temple")
    assert result["has_house_or_flat"] is True
    assert result["has_landmark"] is True
    assert result["has_street_or_area"] is False
    assert result["missing_parts"] == ["street/area"]
    assert "street/area" in result["prompt_hint"]


def test_analyze_address_ignores_pincode_as_house_number() -> None:
    result = analyze_address_completeness("Gomti Nagar Lucknow 226010")
    assert result["has_house_or_flat"] is False
    assert "house/flat number" in result["missing_parts"]


def test_score_cod_order_emits_specific_missing_address_reasons() -> None:
    score, tier, reasons, needs_landmark = score_cod_order(
        phone="+919811104200",
        address_raw="Gomti Nagar Lucknow",
        pincode="226010",
        cod_amount_inr=1899,
    )
    assert score == 75
    assert tier == "HIGH"
    assert needs_landmark is True
    assert len(reasons) == 3
    addr_reason = next(r for r in reasons if r.startswith("Incomplete address:"))
    assert "Missing house/flat number" in addr_reason
    assert "Missing landmark" in addr_reason


def test_order_created_replay_does_not_regress_status(tmp_path: Path) -> None:
    """Replaying /order-created for an already-processed order preserves its status."""
    database.configure_engine(f"sqlite:///{tmp_path / 'replay.db'}")
    database.create_db_and_tables()
    payload = {
        "order_id": "KW-REPLAY-1",
        "customer_name": "Kavya Nair",
        "phone": "+919811101234",
        "item_summary": "Cotton Kurta",
        "cod_amount_inr": 1899,
        "address_raw": "Gomti Nagar Lucknow",
        "pincode": "226010",
    }
    with TestClient(app) as client:
        first = client.post("/api/v1/webhooks/order-created", json=payload)
        assert first.status_code == 200
        assert first.json()["status"] == "HOLD_PENDING_VERIFY"

        confirm = client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-REPLAY-1"})
        assert confirm.status_code == 200
        assert confirm.json()["status"] == "CONFIRMED_COD"

        replay = client.post("/api/v1/webhooks/order-created", json=payload)
        assert replay.status_code == 200
        body = replay.json()
        assert body["duplicate"] is True
        assert body["status"] == "CONFIRMED_COD"


def test_courier_webhook_uses_constant_time_key_compare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-empty COURIER_WEBHOOK_API_KEY must be checked without NameError."""
    database.configure_engine(f"sqlite:///{tmp_path / 'courier_key.db'}")
    database.create_db_and_tables()
    monkeypatch.setattr(settings, "COURIER_WEBHOOK_API_KEY", "test-courier-key-123")
    with TestClient(app) as client:
        bad = client.post(
            "/api/v1/webhooks/courier-ndr",
            json={"order_id": "KW-NONE", "attempt_count": 1},
            headers={"x-api-key": "wrong-key"},
        )
        assert bad.status_code == 200
        assert bad.json() == {"ok": False, "reason": "INVALID_API_KEY"}

