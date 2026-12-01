"""Jobicy - public remote jobs JSON API."""
from __future__ import annotations

from datetime import datetime, timezone

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html


class JobicyCollector(BaseCollector):
    key = "jobicy"
    name = "Jobicy"
    kind = "api"
    default_config = {
        "endpoint": "https://jobicy.com/api/v2/remote-jobs?count=50",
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
            raise ValueError("Unexpected Jobicy payload")
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        for row in jobs:
            if not isinstance(row, dict):
                continue
            title = strip_html(str(row.get("jobTitle") or ""))
            description = strip_html(str(row.get("jobDescription") or row.get("jobExcerpt") or ""))
            haystack = f"{title} {description} {' '.join(row.get('jobIndustry') or [])}".lower()
            if not keyword_hit(haystack, keywords):
                continue
            posted_at = None
            pub_date = row.get("pubDate")
            if pub_date:
                try:
                    posted_at = datetime.fromisoformat(str(pub_date).replace("Z", "+00:00"))
                except ValueError:
                    posted_at = None
            leads.append(
                NormalizedLead(
                    source="jobicy",
                    title=title,
                    company=strip_html(str(row.get("companyName") or "")),
                    url=str(row.get("url") or ""),
                    description=description,
                    location=strip_html(str(row.get("jobGeo") or "Remote")),
                    remote=True,
                    employment_type=", ".join(row.get("jobType") or []) if isinstance(row.get("jobType"), list) else str(row.get("jobType") or ""),
                    posted_at=posted_at,
                    raw_text=f"{title}\n{description}",
                )
            )
        return leads
