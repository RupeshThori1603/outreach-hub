from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Suppression


def test_text_import_parses_formats_and_dedupes(authed: TestClient) -> None:
    text = "\n".join(
        [
            "# a comment line",
            "Senior AI Engineer | Acme Labs | https://jobs.example.com/acme/1234",
            "https://boards.example.com/role/99",
            "",
        ]
    )
    r = authed.post("/api/import/text", json={"text": text})
    assert r.status_code == 200
    body = r.json()
    assert body["created"] == 2
    assert body["duplicates"] == 0
    assert body["failed"] == 0

    # Same lines again -> everything dedupes on URL.
    again = authed.post("/api/import/text", json={"text": text}).json()
    assert again["created"] == 0
    assert again["duplicates"] == 2

    leads = authed.get("/api/leads?q=Acme").json()
    assert leads["total"] >= 1


def test_text_import_accepts_raw_posting_text(authed: TestClient) -> None:
    # A line with no URL and no separators is kept as a raw posting (title = the line).
    raw = "Looking for a contract GenAI engineer, part-time, remote"
    r = authed.post("/api/import/text", json={"text": raw})
    assert r.status_code == 200
    body = r.json()
    assert body["created"] == 1
    assert body["failed"] == 0

    leads = authed.get("/api/leads", params={"q": "contract GenAI"}).json()
    assert leads["total"] >= 1
    assert leads["items"][0]["source"] == "manual"

    # Re-pasting the same URL-less line dedupes on company|title, not on the
    # (constant) hash of an empty URL.
    again = authed.post("/api/import/text", json={"text": raw}).json()
    assert again["created"] == 0
    assert again["duplicates"] == 1


def test_distinct_urlless_lines_are_not_swallowed(authed: TestClient) -> None:
    """Regression: every lead without a URL used to collide with the first one."""
    text = "\n".join(
        [
            "Need an LLM evaluation specialist for a 3-month contract, remote",
            "Hiring a prompt engineer to maintain a library of tested prompts",
        ]
    )
    r = authed.post("/api/import/text", json={"text": text})
    assert r.status_code == 200
    assert r.json()["created"] == 2
    assert r.json()["duplicates"] == 0


def test_csv_import_and_dedupe(authed: TestClient) -> None:
    csv_text = (
        "title,company,url,location,email\n"
        "ML Engineer,Zeta Labs,https://zeta.example/jobs/7,Bengaluru,founder@zeta.example\n"
    )
    r = authed.post("/api/import/csv", json={"csv": csv_text})
    assert r.status_code == 200
    assert r.json()["created"] == 1

    again = authed.post("/api/import/csv", json={"csv": csv_text}).json()
    assert again["created"] == 0
    assert again["duplicates"] == 1


def test_csv_requires_a_header_row(authed: TestClient) -> None:
    assert authed.post("/api/import/csv", json={"csv": ""}).status_code == 422


def test_suppressed_domain_is_skipped(authed: TestClient, db: Session) -> None:
    db.add(
        Suppression(
            kind="domain",
            value="blocked.example",
            reason="test suppression",
            source="test",
        )
    )
    db.commit()

    r = authed.post(
        "/api/import/text",
        json={"text": "Role | Co | https://blocked.example/jobs/1"},
    )
    assert r.status_code == 200
    assert r.json()["suppressed"] == 1
    assert r.json()["created"] == 0


def test_dashboard_stats_shape_and_funnel(authed: TestClient) -> None:
    # Make sure at least one lead exists so the funnel is non-empty.
    authed.post(
        "/api/import/text",
        json={"text": "Dashboard Probe | Probe Co | https://probe.example/jobs/1"},
    )

    r = authed.get("/api/stats/dashboard")
    assert r.status_code == 200
    body = r.json()

    for key in (
        "date",
        "counts",
        "targets",
        "funnel",
        "reply_rate_by_source",
        "followups_due",
        "warmup",
        "platform_warmup",
        "review_queue",
        "llm",
    ):
        assert key in body, f"missing {key}"

    assert {"collected", "qualified", "drafted", "sent", "replied"} <= set(body["counts"])
    assert {"collected", "qualified", "drafts", "sent"} <= set(body["targets"])
    assert body["counts"]["collected"] >= 1

    labels = [f["label"] for f in body["funnel"]]
    assert labels == ["Collected", "Qualified", "Drafted", "Sent", "Replied"]
    assert body["funnel"][0]["value"] >= 1

    assert body["warmup"]["cap"] >= 1
    assert body["warmup"]["remaining"] >= 0
    assert isinstance(body["platform_warmup"], dict)
    assert body["platform_warmup"], "expected per-platform caps"
    for status in body["platform_warmup"].values():
        assert {"cap", "used", "remaining"} <= set(status)

    assert isinstance(body["reply_rate_by_source"], list)
    assert {"pending", "needs_manual"} <= set(body["review_queue"])
