"""브라우저 없이 가능한 단위 테스트 (파싱/보안/라우팅)."""
import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.sites import SiteClient


@pytest.fixture()
def client(monkeypatch):
    async def noop(*a, **k):
        return None

    monkeypatch.setattr(main.pool, "start", noop)
    monkeypatch.setattr(main.pool, "stop", noop)
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_api_key_enforced(client, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "secret")
    r = client.post("/search-keywert", json={"query": "x"})
    assert r.status_code == 401


def test_detail_requires_target(client):
    r = client.post("/keywert/patent", json={})
    assert r.status_code == 400


def test_url_allowlist():
    sc = SiteClient(config.keywert())
    sc._check_url("https://www.keywert.com/patent/1")
    for bad in ("https://evil.example.com/", "http://169.254.169.254/", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            sc._check_url(bad)


def test_split_sections():
    text = "제목\n요약\n요약 내용\n청구항\n1. 화합물...\n상세한 설명\n본문"
    s = SiteClient._split_sections(text)
    assert s["claims"].startswith("청구항") and "1. 화합물" in s["claims"]
    assert "본문" in s["description"]


def test_secrets_not_in_repr(monkeypatch):
    monkeypatch.setenv("KEYWERT_ID", "user-x")
    monkeypatch.setenv("KEYWERT_PW", "pw-x")
    assert "pw-x" not in repr(config.keywert())
