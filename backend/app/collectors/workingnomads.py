"""Working Nomads - public JSON feed (bare array, no key, no pagination)."""
from __future__ import annotations

from datetime import datetime

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html


class WorkingNomadsCollector(BaseCollector):
    key = "workingnomads"
    name = "Working Nomads"
    kind = "api"
    default_config = {
        "endpoint": "https://www.workingnomads.com/api/exposed_jobs/",
        "keywords": [
            "python", "ai", "llm", "machine learning", "langchain", "rag", "engineer", "backend",
        ],
        "min_interval_seconds": 600,
        "inter_request_pause": 1.0,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        data = ctx.get_json(ctx.config["endpoint"])
        if not isinstance(data, list):
            raise ValueError("Unexpected Working Nomads payload (expected a JSON array)")
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        seen: set[str] = set()
        for row in data:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url") or "").strip()
            title = strip_html(str(row.get("title") or ""))
            if not url or not title or url in seen:
                continue
            description = strip_html(str(row.get("description") or ""))
            tags = str(row.get("tags") or "")
            category = str(row.get("category_name") or "")
            haystack = f"{title} {description} {tags} {category}".lower()
            if not keyword_hit(haystack, keywords):
                continue
            seen.add(url)
            posted_at = None
            pub_date = row.get("pub_date")
            if pub_date:
                try:
                    # Offsets are preserved (-04:00 etc); never slice to a bare date.
                    posted_at = datetime.fromisoformat(str(pub_date))
                except ValueError:
                    posted_at = None
            leads.append(
                NormalizedLead(
                    source="workingnomads",
                    title=title[:255],
                    company=strip_html(str(row.get("company_name") or ""))[:255],
                    url=url[:1024],
                    description=description,
                    location=strip_html(str(row.get("location") or "")) or "Remote",
                    remote=True,
                    employment_type="",
                    posted_at=posted_at,
                    raw_text=f"{title}\n{description}",
                )
            )
        return leads
