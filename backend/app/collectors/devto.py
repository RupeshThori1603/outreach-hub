"""DEV Community classified listings (the old /api/jobs board was removed).

DEV's public ``/api/listings`` endpoint still serves the ``jobs`` category;
it is often empty, in which case the collector simply returns nothing.
"""
from __future__ import annotations

from datetime import datetime

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html


class DevToCollector(BaseCollector):
    key = "devto"
    name = "DEV Community (jobs)"
    kind = "api"
    default_config = {
        "endpoint": "https://dev.to/api/listings",
        "category": "jobs",
        "per_page": 30,
        "keywords": [
            "python", "ai", "llm", "machine learning", "engineer", "backend", "full stack",
            "developer", "software",
        ],
        "min_interval_seconds": 900,
        "inter_request_pause": 1.0,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        category = str(ctx.config.get("category") or "jobs")
        rows = ctx.get_json(
            ctx.config["endpoint"],
            params={"category": category, "per_page": int(ctx.config.get("per_page", 30))},
        )
        if not isinstance(rows, list):
            raise ValueError("Unexpected DEV listings payload")
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = strip_html(str(row.get("title") or ""))
            description = strip_html(str(row.get("description") or ""))
            tags = _tags_of(row)
            haystack = f"{title} {description} {' '.join(tags)}".lower()
            if not keyword_hit(haystack, keywords):
                continue
            slug = str(row.get("slug") or "")
            if slug:
                url = f"https://dev.to/listings/{row.get('category') or category}/{slug}"
            elif row.get("id"):
                url = f"https://dev.to/listings/{row['id']}"
            else:
                continue
            posted_at = None
            published = row.get("published_at") or row.get("created_at")
            if published:
                try:
                    posted_at = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
                except ValueError:
                    posted_at = None
            leads.append(
                NormalizedLead(
                    source="devto",
                    title=title[:255],
                    company="",
                    url=url[:1024],
                    description=description,
                    location="",
                    remote="remote" in f"{title} {description} {' '.join(tags)}".lower(),
                    employment_type="",
                    posted_at=posted_at,
                    raw_text=f"{title}\n{description}",
                )
            )
        return leads


def _tags_of(row: dict) -> list[str]:
    tags = row.get("tags")
    if isinstance(tags, list):
        return [str(t) for t in tags]
    if isinstance(tags, str) and tags.strip():
        return [t.strip() for t in tags.split(",") if t.strip()]
    tag_list = row.get("tag_list")
    if isinstance(tag_list, str):
        return [t.strip() for t in tag_list.split(",") if t.strip()]
    return []
