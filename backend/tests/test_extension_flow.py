from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import ApiToken


@pytest.fixture()
def ext(authed: TestClient, db: Session):
    """A fresh client talking to the API with a Bearer token, like the extension does."""
    created = authed.post("/api/tokens", json={"name": "ext-flow-test"}).json()
    fresh = TestClient(authed.app)
    headers = {"Authorization": f"Bearer {created['raw_token']}"}
    try:
        yield fresh, headers
    finally:
        # DELETE only revokes; drop the row so other tests see a clean token list.
        db.query(ApiToken).filter(ApiToken.id == created["token"]["id"]).delete()
        db.commit()


def test_every_extension_endpoint_requires_a_token(
    authed: TestClient, db: Session
) -> None:
    """status/pending/fill-log/warning used to be reachable without any auth."""
    # A browser tab with neither session cookie nor Bearer token.
    stranger = TestClient(authed.app)
    assert stranger.get("/api/extension/status?platform=linkedin").status_code == 401
    assert stranger.get("/api/extension/pending?platform=linkedin").status_code == 401
    assert (
        stranger.post(
            "/api/extension/fill-log", json={"platform": "linkedin"}
        ).status_code
        == 401
    )
    assert (
        stranger.post(
            "/api/extension/warning", json={"platform": "linkedin", "kind": "captcha"}
        ).status_code
        == 401
    )

    raw = authed.post("/api/tokens", json={"name": "temp-auth"}).json()
    headers = {"Authorization": f"Bearer {raw['raw_token']}"}
    fresh = TestClient(authed.app)
    try:
        assert (
            fresh.get("/api/extension/status?platform=linkedin", headers=headers).status_code
            == 200
        )
    finally:
        db.query(ApiToken).filter(ApiToken.id == raw["token"]["id"]).delete()
        db.commit()


def test_status_reports_cap_pace_and_pause(ext) -> None:
    fresh, headers = ext
    r = fresh.get("/api/extension/status?platform=linkedin", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["platform"] == "linkedin"
    assert body["min_fill_interval_seconds"] == 20
    assert body["cap"] >= 1
    assert body["used"] >= 0
    assert body["remaining"] == max(0, body["cap"] - body["used"])
    assert body["seconds_until_next_fill"] == 0  # no fill logged yet
    assert body["paused_until"] is None


def test_fill_log_enforces_the_20_second_human_pace(ext) -> None:
    fresh, headers = ext
    first = fresh.post(
        "/api/extension/fill-log",
        json={"platform": "x", "draft_id": None},
        headers=headers,
    )
    assert first.status_code == 200
    assert first.json()["ok"] is True

    second = fresh.post(
        "/api/extension/fill-log",
        json={"platform": "x", "draft_id": None},
        headers=headers,
    )
    assert second.status_code == 429
    assert "Wait" in second.json()["detail"]

    st = fresh.get("/api/extension/status?platform=x", headers=headers).json()
    assert st["seconds_until_next_fill"] > 0


def test_warning_pauses_the_platform_for_24h(ext) -> None:
    fresh, headers = ext
    r = fresh.post(
        "/api/extension/warning",
        json={"platform": "wellfound", "kind": "captcha"},
        headers=headers,
    )
    assert r.status_code == 200
    paused_until = r.json()["paused_until"]
    assert paused_until

    st = fresh.get("/api/extension/status?platform=wellfound", headers=headers).json()
    assert st["paused_until"] == paused_until

    blocked = fresh.post(
        "/api/extension/fill-log",
        json={"platform": "wellfound", "draft_id": None},
        headers=headers,
    )
    assert blocked.status_code == 429
    assert "restriction notice" in blocked.json()["detail"]


def test_pending_and_capture_roundtrip(ext) -> None:
    fresh, headers = ext

    # Nothing approved yet for this page.
    pending = fresh.get(
        "/api/extension/pending?platform=other&url=", headers=headers
    )
    assert pending.status_code == 200
    assert pending.json()["ok"] is False

    # Capture a page the user opened themselves.
    cap = fresh.post(
        "/api/extension/capture",
        json={
            "platform": "other",
            "url": "https://extflow.example/jobs/1",
            "headline": "Agentic Tooling Engineer",
            "company": "Extflow",
            "post_text": "Building internal agent tooling, part-time, remote.",
        },
        headers=headers,
    )
    assert cap.status_code == 200
    body = cap.json()
    assert body["ok"] is True
    assert body["outcome"] == "created"
    assert body["lead_id"]

    # Capturing the same page again dedupes instead of duplicating.
    again = fresh.post(
        "/api/extension/capture",
        json={
            "platform": "other",
            "url": "https://extflow.example/jobs/1",
            "headline": "Agentic Tooling Engineer",
            "post_text": "Building internal agent tooling, part-time, remote.",
        },
        headers=headers,
    )
    assert again.json()["outcome"] == "duplicate"
    assert again.json()["lead_id"] == body["lead_id"]
