"""Himalayas - public remote jobs JSON API."""
from __future__ import annotations

from datetime import datetime, timezone

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html


class HimalayasCollector(BaseCollector):
    key = "himalayas"
    name = "Himalayas"
    kind = "api"
    default_config = {
        "endpoint": "https://himalayas.app/jobs/api?limit=50",
        "keywords": [
            "python", "ai", "llm", "machine learning", "langchain", "rag", "engineer", "backend",
        ],
        "min_interval_seconds": 600,
        "inter_request_pause": 1.0,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        data = ctx.get_json(ctx.config["endpoint"])
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise ValueError("Unexpected Himalayas payload")
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        for row in jobs:
            if not isinstance(row, dict):
                continue
            title = strip_html(str(row.get("title") or ""))
            description = strip_html(str(row.get("description") or row.get("excerpt") or ""))
            categories = " ".join(str(c) for c in (row.get("categories") or []))
            haystack = f"{title} {description} {categories}".lower()
            if not keyword_hit(haystack, keywords):
                continue
            job_url = str(row.get("applicationLink") or row.get("guid") or "")
            posted_at = None
            pub_date = row.get("pubDate")
            if isinstance(pub_date, (int, float)):
                try:
                    posted_at = datetime.fromtimestamp(pub_date, tz=timezone.utc)
                except (ValueError, OSError):
                    posted_at = None
            elif pub_date:
                try:
                    posted_at = datetime.fromisoformat(str(pub_date).replace("Z", "+00:00"))
                except ValueError:
                    posted_at = None
            leads.append(
                NormalizedLead(
                    source="himalayas",
                    title=title,
                    company=strip_html(str(row.get("companyName") or "")),
                    url=job_url,
                    description=description,
                    location=", ".join(row.get("locationRestrictions") or []) or "Remote",
                    remote=True,
                    employment_type=str(row.get("employmentType") or ""),
                    posted_at=posted_at,
                    raw_text=f"{title}\n{description}",
                )
            )
        return leads
