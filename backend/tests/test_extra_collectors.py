"""Step-4 collector tests - recorded fixtures only, no network, ever."""
from __future__ import annotations

import pytest

from app.collectors import REGISTRY, all_collectors, get_collector
from app.collectors.base import CollectorContext, RobotsChecker

from .conftest import fixture_json, fixture_text, make_transport

STEP4_KEYS = ("workingnomads", "yc", "reddit", "lobsters", "devto")


def ctx_for(key: str, mapping: dict, tmp_path, **overrides):
    collector = get_collector(key)
    assert collector is not None, f"collector {key} not registered"
    config = {**collector.default_config, **overrides}
    return CollectorContext(
        config=config,
        transport=make_transport(mapping),
        cache_dir=tmp_path / "cache",
        robots=RobotsChecker(tmp_path / "cache" / "robots", transport=make_transport({})),
    )


# --- registry ----------------------------------------------------------------
def test_step4_sources_are_registered():
    for key in STEP4_KEYS:
        assert key in REGISTRY
        assert REGISTRY[key].key == key
    keys = [c.key for c in all_collectors()]
    assert len(keys) == len(set(keys)), "duplicate collector keys would silently shadow"


# --- Working Nomads ----------------------------------------------------------
def test_workingnomads_filters_dedupes_and_keeps_utc_offset(tmp_path):
    ctx = ctx_for(
        "workingnomads",
        {"workingnomads.com/api/exposed_jobs": (200, fixture_json("workingnomads.json"))},
        tmp_path,
    )
    leads = get_collector("workingnomads").fetch(ctx)
    assert len(leads) == 1  # designer filtered out, duplicate URL skipped
    lead = leads[0]
    assert lead.source == "workingnomads"
    assert lead.title == "AI Content Reviewer, Video Annotation"
    assert lead.company == "iMerit Technology"
    assert lead.remote is True
    assert lead.url.startswith("https://www.workingnomads.com/job/go/")
    assert "<p>" not in lead.description and "<strong>" not in lead.description
    assert lead.posted_at is not None
    assert lead.posted_at.utcoffset() is not None
    assert lead.posted_at.utcoffset().total_seconds() == -4 * 3600  # -04:00 preserved


def test_workingnomads_rejects_non_array_payload(tmp_path):
    ctx = ctx_for(
        "workingnomads",
        {"workingnomads.com/api/exposed_jobs": (200, {"jobs": []})},
        tmp_path,
    )
    with pytest.raises(ValueError):
        get_collector("workingnomads").fetch(ctx)


# --- YC (Work at a Startup) --------------------------------------------------
def test_yc_parses_inertia_data_page(tmp_path):
    ctx = ctx_for(
        "yc",
        {"workatastartup.com/jobs": (200, fixture_text("yc_jobs.html"))},
        tmp_path,
        pages=["https://www.workatastartup.com/jobs?role=eng"],
    )
    leads = get_collector("yc").fetch(ctx)
    assert len(leads) == 2  # marketing intern has no matching keyword

    first = next(l for l in leads if l.title.startswith("Robotics"))
    assert first.url == "https://www.workatastartup.com/jobs/81975"
    assert first.company == "Instawork"
    assert first.remote is True
    assert first.employment_type == "Contract"
    assert "YC batch S15" in first.description
    assert "Salary: $50 - $300 / hourly" in first.description

    second = next(l for l in leads if "Data Science" in l.title)
    assert second.url == "https://www.workatastartup.com/jobs/70802"
    assert second.remote is False
    assert second.employment_type == "Full-time"
    assert second.posted_at is None  # YC publishes no absolute post date


def test_yc_raises_when_data_page_missing(tmp_path):
    ctx = ctx_for(
        "yc",
        {"workatastartup.com/jobs": (200, "<html><body>maintenance</body></html>")},
        tmp_path,
        pages=["https://www.workatastartup.com/jobs?role=eng"],
    )
    with pytest.raises(ValueError):
        get_collector("yc").fetch(ctx)


# --- Reddit (PullPush) -------------------------------------------------------
def test_reddit_keeps_hiring_excludes_seeking_and_offers(tmp_path):
    ctx = ctx_for(
        "reddit",
        {"pullpush.io": (200, fixture_json("reddit_pullpush.json"))},
        tmp_path,
        subreddits=["forhire"],
    )
    leads = get_collector("reddit").fetch(ctx)
    assert len(leads) == 1  # seeking post and non-tech hiring post filtered

    lead = leads[0]
    assert lead.title == "Senior Python Engineer for RAG app"  # flair stripped
    assert "[Hiring]" not in lead.title
    assert lead.company == "Loopstack"  # from **Company:** line, stops before Budget
    assert lead.url == "https://www.reddit.com/r/forhire/comments/1abcxyz/hiring_remote_senior_python_engineer/"
    assert lead.remote is True
    assert lead.posted_at is not None and lead.posted_at.tzinfo is not None
    assert lead.contact == {"subreddit": "forhire"}
    assert "RAG assistant" in lead.description


def test_reddit_rejects_unexpected_payload(tmp_path):
    ctx = ctx_for("reddit", {"pullpush.io": (200, {"data": "nope"})}, tmp_path, subreddits=["forhire"])
    with pytest.raises(ValueError):
        get_collector("reddit").fetch(ctx)


# --- Lobsters ----------------------------------------------------------------
def test_lobsters_tag_feed_parses_hiring_posts(tmp_path):
    ctx = ctx_for(
        "lobsters",
        {"lobste.rs/t/hiring.rss": (200, fixture_text("lobsters_hiring.rss"))},
        tmp_path,
        feeds=["https://lobste.rs/t/hiring.rss"],
    )
    leads = get_collector("lobsters").fetch(ctx)
    assert len(leads) == 1  # illustrator has no matching keyword
    lead = leads[0]
    assert lead.company == "Loopstack"
    assert lead.url == "https://loopstack.example/jobs/backend"
    assert "Comments" not in lead.description
    assert "Python" in lead.description
    assert lead.posted_at is not None and lead.posted_at.year == 2026


def test_lobsters_hottest_feed_keeps_only_hiring_tag(tmp_path):
    ctx = ctx_for(
        "lobsters",
        {"lobste.rs/rss": (200, fixture_text("lobsters_hottest.rss"))},
        tmp_path,
        feeds=["https://lobste.rs/rss"],
    )
    leads = get_collector("lobsters").fetch(ctx)
    assert [l.company for l in leads] == ["Acme Labs"]
    assert all("adventofcode" not in l.url for l in leads)


def test_lobsters_survives_one_dead_feed(tmp_path):
    # Default feeds: tag feed 500s/404s (no fixture), hottest still answers.
    ctx = ctx_for("lobsters", {"lobste.rs/rss": (200, fixture_text("lobsters_hottest.rss"))}, tmp_path)
    leads = get_collector("lobsters").fetch(ctx)
    assert len(leads) == 1


def test_lobsters_raises_when_every_feed_fails(tmp_path):
    ctx = ctx_for("lobsters", {}, tmp_path)  # every feed 404s
    with pytest.raises(RuntimeError):
        get_collector("lobsters").fetch(ctx)


# --- DEV Community -----------------------------------------------------------
def test_devto_parses_jobs_listings(tmp_path):
    ctx = ctx_for("devto", {"dev.to/api/listings": (200, fixture_json("devto_listings.json"))}, tmp_path)
    leads = get_collector("devto").fetch(ctx)
    assert len(leads) == 1  # graphic designer filtered by keywords
    lead = leads[0]
    assert lead.url == "https://dev.to/listings/jobs/senior-python-engineer-remote-nimbus-ai"
    assert lead.remote is True
    assert lead.posted_at is not None and lead.posted_at.tzinfo is not None
    assert "<p>" not in lead.description


def test_devto_handles_empty_board(tmp_path):
    ctx = ctx_for("devto", {"dev.to/api/listings": (200, [])}, tmp_path)
    assert get_collector("devto").fetch(ctx) == []


# --- LinkedIn & Naukri (Search-Dork) ----------------------------------------
def test_linkedin_collects_jobs_and_hiring_posts(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "serper_api_key", "test-serper-key")
    payload = {
        "organic": [
            {
                "title": "Software Engineer - Razorpay | LinkedIn",
                "link": "https://www.linkedin.com/jobs/view/software-engineer-at-razorpay-12345",
                "snippet": "Bengaluru, India. Full stack TypeScript and Node.js role for 0-2 years.",
            },
            {
                "title": "Acme Corp hiring Full Stack Developer in India | LinkedIn",
                "link": "https://www.linkedin.com/posts/acme-corp_hiring-angular-activity-999",
                "snippet": "We are hiring a Full Stack Developer (Angular, .NET) in Pune. DM me your resume!",
            },
            {
                "title": "Senior Staff Engineer - BigCo | LinkedIn",
                "link": "https://www.linkedin.com/jobs/view/senior-staff-999",
                "snippet": "Bengaluru, India. 8+ years experience.",
            },
            {
                "title": "Weekend thoughts on coffee | LinkedIn",
                "link": "https://www.linkedin.com/posts/someone_coffee-activity-111",
                "snippet": "Enjoying my weekend in India!",
            },
        ]
    }
    ctx = ctx_for(
        "linkedin",
        {"google.serper.dev/search": (200, payload)},
        tmp_path,
        queries=['site:linkedin.com/jobs/view "Software Engineer" "India"'],
        pages=1,
    )
    leads = get_collector("linkedin").fetch(ctx)
    assert len(leads) == 2
    assert leads[0].source == "linkedin"
    assert leads[0].company == "Razorpay"
    assert leads[1].company == "Acme Corp"


def test_naukri_collects_matching_listings(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "serper_api_key", "test-serper-key")
    payload = {
        "organic": [
            {
                "title": "Full Stack Developer - Empower Tech - Bengaluru | Naukri.com",
                "link": "https://www.naukri.com/job-listings-full-stack-developer-empower-tech-bengaluru-0-to-2-years-123",
                "snippet": "Skills: Angular, C#, .NET, SQL Server. 0-2 years experience in Bengaluru.",
            },
            {
                "title": "Lead Architect - BigBank - Mumbai | Naukri.com",
                "link": "https://www.naukri.com/job-listings-lead-architect-bigbank-456",
                "snippet": "10+ years experience required.",
            },
        ]
    }
    ctx = ctx_for(
        "naukri",
        {"google.serper.dev/search": (200, payload)},
        tmp_path,
        queries=['site:naukri.com/job-listings "Full Stack" "0-2"'],
        pages=1,
    )
    leads = get_collector("naukri").fetch(ctx)
    assert len(leads) == 1
    assert leads[0].source == "naukri"
    assert leads[0].company == "Empower Tech"
    assert leads[0].location == "Bengaluru"

