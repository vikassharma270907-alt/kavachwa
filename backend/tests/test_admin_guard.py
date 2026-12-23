from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def test_dashboard_writes_need_token_only_when_configured(monkeypatch):
    url = "/api/v1/dashboard/reset"
    with TestClient(app) as client:
        monkeypatch.setattr(settings, "KAVACH_ADMIN_TOKEN", "s3cret")
        assert client.post(url).status_code == 401
        assert client.post(url, headers={"X-Admin-Token": "wrong"}).status_code == 401
        assert client.post(url, headers={"X-Admin-Token": "s3cret"}).status_code == 200
