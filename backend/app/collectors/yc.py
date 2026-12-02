"""Y Combinator "Work at a Startup" - Inertia ``data-page`` HTML.

YC publishes no public jobs API; every page embeds its server-side props as
JSON in a ``data-page`` attribute on the root element. We read that attribute
(no browser, no login) and map ``props.jobs``.
"""
from __future__ import annotations

import json
import re
from html import unescape

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html

DATA_PAGE_RE = re.compile(r'data-page="([^"]+)"')
JOB_PAGE = "https://www.workatastartup.com/jobs"


class YCCollector(BaseCollector):
    key = "yc"
    name = "Y Combinator (Work at a Startup)"
    kind = "api"
    default_config = {
        # One page per role category; each embeds its own props.jobs list.
        "pages": [
            "https://www.workatastartup.com/jobs?role=eng",
            "https://www.workatastartup.com/jobs?role=product",
        ],
        "keywords": [
            "python", "ai", "llm", "machine learning", "engineer", "backend", "full stack",
            "data", "software",
        ],
        "min_interval_seconds": 900,
        "inter_request_pause": 2.0,
        "cache_ttl_seconds": 3600,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        seen: set[str] = set()
        for page in ctx.config.get("pages", []):
            html = ctx.get_text(str(page))
            jobs = self._parse_page(html)
            if jobs is None:
                raise ValueError(f"No Inertia data-page payload on {page}")
            for row in jobs:
                if not isinstance(row, dict):
                    continue
                job_id = row.get("id")
                url = f"{JOB_PAGE}/{job_id}" if job_id else str(row.get("applyUrl") or "")
                if not url or url in seen:
                    continue
                title = strip_html(str(row.get("title") or ""))
                company = strip_html(str(row.get("companyName") or ""))
                if not title:
                    continue
                description = self._describe(row)
                haystack = f"{title} {description}".lower()
                if not keyword_hit(haystack, keywords):
                    continue
                seen.add(url)
                location = strip_html(str(row.get("location") or ""))
                leads.append(
                    NormalizedLead(
                        source="yc",
                        title=title[:255],
                        company=company[:255],
                        url=url[:1024],
                        description=description,
                        location=location,
                        remote="remote" in location.lower(),
                        employment_type=str(row.get("jobType") or ""),
                        posted_at=None,  # YC does not publish an absolute post date
                        raw_text=f"{title}\n{description}",
                    )
                )
        return leads

    @staticmethod
    def _parse_page(html: str) -> list | None:
        match = DATA_PAGE_RE.search(html or "")
        if not match:
            return None
        try:
            payload = json.loads(unescape(match.group(1)))
        except ValueError:
            return None
        jobs = (payload.get("props") or {}).get("jobs")
        return jobs if isinstance(jobs, list) else None

    @staticmethod
    def _describe(row: dict) -> str:
        parts: list[str] = []
        one_liner = strip_html(str(row.get("companyOneLiner") or ""))
        if one_liner:
            parts.append(one_liner)
        batch = str(row.get("companyBatch") or "")
        if batch:
            parts.append(f"YC batch {batch}")
        role = str(row.get("roleType") or "")
        if role:
            parts.append(f"Role: {role}")
        salary = row.get("salary")
        if salary:
            parts.append(f"Salary: {salary}")
        return ". ".join(parts)
