"""Arbeitnow - public job board JSON API."""
from __future__ import annotations

from datetime import datetime, timezone

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html


class ArbeitnowCollector(BaseCollector):
    key = "arbeitnow"
    name = "Arbeitnow"
    kind = "api"
    default_config = {
        "endpoint": "https://www.arbeitnow.com/api/job-board-api",
        "keywords": [
            "python", "ai", "llm", "machine learning", "langchain", "rag", "engineer", "backend",
        ],
        "min_interval_seconds": 600,
        "inter_request_pause": 1.0,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        data = ctx.get_json(ctx.config["endpoint"])
        jobs = data.get("data") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise ValueError("Unexpected Arbeitnow payload")
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        for row in jobs:
            if not isinstance(row, dict):
                continue
            title = strip_html(str(row.get("title") or ""))
            description = strip_html(str(row.get("description") or ""))
            tags = " ".join(str(t) for t in (row.get("tags") or []))
            haystack = f"{title} {description} {tags}".lower()
            if not keyword_hit(haystack, keywords):
                continue
            posted_at = None
            created = row.get("created_at")
            if isinstance(created, (int, float)):
                try:
                    posted_at = datetime.fromtimestamp(created, tz=timezone.utc)
                except (ValueError, OSError):
                    posted_at = None
            leads.append(
                NormalizedLead(
                    source="arbeitnow",
                    title=title,
                    company=strip_html(str(row.get("company_name") or "")),
                    url=str(row.get("url") or ""),
                    description=description,
                    location=strip_html(str(row.get("location") or "")),
                    remote=bool(row.get("remote")),
                    employment_type=", ".join(row.get("job_types") or []),
                    posted_at=posted_at,
                    raw_text=f"{title}\n{description}",
                )
            )
        return leads
