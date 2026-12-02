"""Lobsters hiring threads - tag RSS with a hottest-feed fallback.

The tag feed (``/t/hiring.rss``) is the direct source; it has been returning
500s at times, so the collector also reads the always-available hottest feed
and keeps only items tagged ``hiring``. Per-feed failures are logged and
skipped; only an all-feeds failure raises, so the pipeline records a real
outage instead of a silent 0.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import feedparser

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html


class LobstersCollector(BaseCollector):
    key = "lobsters"
    name = "Lobsters (hiring)"
    kind = "rss"
    default_config = {
        "feeds": [
            "https://lobste.rs/t/hiring.rss",
            "https://lobste.rs/rss",
        ],
        "keywords": [
            "python", "ai", "llm", "engineer", "backend", "full stack", "developer", "software",
        ],
        "inter_request_pause": 2.0,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        seen: set[str] = set()
        errors: list[str] = []
        feeds_ok = 0
        for feed_url in ctx.config.get("feeds", []):
            try:
                xml = ctx.get_text(str(feed_url))
            except Exception as exc:  # noqa: BLE001 - one dead feed must not kill the run
                errors.append(f"{feed_url}: {exc}")
                ctx.log(f"lobsters: skipping feed ({exc})")
                continue
            feeds_ok += 1
            for entry in feedparser.parse(xml).entries:
                if not _has_hiring_tag(entry):
                    continue  # hottest feed mixes in every other tag
                title = strip_html(entry.get("title", ""))
                url = entry.get("link") or entry.get("id") or ""
                if not title or not url or url in seen:
                    continue
                haystack = f"{title} {strip_html(entry.get('summary', ''))}".lower()
                if not keyword_hit(haystack, keywords):
                    continue
                seen.add(url)
                posted_at = None
                published = entry.get("published_parsed") or entry.get("updated_parsed")
                if published:
                    posted_at = datetime(*published[:6], tzinfo=timezone.utc)
                description = _entry_body(entry)
                leads.append(
                    NormalizedLead(
                        source="lobsters",
                        title=title[:255],
                        company=_company_from_title(title)[:255],
                        url=str(url)[:1024],
                        description=description,
                        location="",
                        remote="remote" in f"{title} {description}".lower(),
                        employment_type="",
                        posted_at=posted_at,
                        raw_text=f"{title}\n{description}",
                    )
                )
        if feeds_ok == 0 and errors:
            raise RuntimeError("; ".join(errors))
        return leads


def _has_hiring_tag(entry) -> bool:
    terms = []
    for tag in entry.get("tags") or []:
        term = tag.get("term") if isinstance(tag, dict) else getattr(tag, "term", "")
        if term:
            terms.append(str(term).lower())
    return "hiring" in terms


def _entry_body(entry) -> str:
    text = strip_html(entry.get("summary", "") or entry.get("description", ""))
    # Link-only stories render as "<a>Comments</a>" - not a real description.
    if text.rstrip().endswith("Comments"):
        text = text.rstrip()[: -len("Comments")].strip()
    return text


def _company_from_title(title: str) -> str:
    m = re.match(r"^(.*?)\s+(?:is\s+)?hiring\b", title, re.IGNORECASE)
    if m and m.group(1).strip():
        return m.group(1).strip(" -–—:·")
    return ""
