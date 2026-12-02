"""Reddit hiring posts via the PullPush mirror.

Reddit's own JSON endpoints (``/r/<sub>/.json``) now return 403 to every
unauthenticated server-side client regardless of User-Agent, so we read the
public PullPush archive (Pushshift successor) instead: same submission
fields, no key. Data can lag a few weeks behind Reddit itself.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html

# "[Hiring] (Remote) Title" / "[Hiring]" leading flair and location tags.
FLAIR_RE = re.compile(r"^\s*\[[^\]]+\]\s*(?:\([^)]*\)\s*)?")
# People offering their services, not employers hiring.
SEEKING_RE = re.compile(r"(?i)\[(seeking|for hire|available|freelanc\w*|both)\]")
# r/forhire bodies often carry "Company: Acme Labs" on its own line.
COMPANY_RE = re.compile(r"(?i)\bcompany\s*[:\-]\s*([^\n]{2,60})")
# Trailing fields that sometimes share the company's line.
COMPANY_STOPS = (" budget", " rate", " pay", " salary", " url", " website", " budget:")


class RedditCollector(BaseCollector):
    key = "reddit"
    name = "Reddit (r/forhire etc. via PullPush)"
    kind = "api"
    default_config = {
        "endpoint": "https://api.pullpush.io/reddit/search/submission/",
        "subreddits": ["forhire", "remotedevjobs"],
        "keywords": [
            "python", "ai", "llm", "machine learning", "engineer", "backend", "full stack",
            "developer", "software",
        ],
        "min_interval_seconds": 900,
        "inter_request_pause": 2.0,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        keywords = [k.lower() for k in ctx.config.get("keywords", [])]
        leads: list[NormalizedLead] = []
        seen: set[str] = set()
        for sub in ctx.config.get("subreddits", []):
            data = ctx.get_json(
                ctx.config["endpoint"],
                params={
                    "subreddit": str(sub),
                    "size": 50,
                    "sort_type": "created_utc",
                    "sort": "desc",
                },
            )
            rows = data.get("data") if isinstance(data, dict) else data
            if not isinstance(rows, list):
                raise ValueError("Unexpected PullPush payload")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                lead = self._to_lead(row, keywords)
                if lead is None or lead.url in seen:
                    continue
                seen.add(lead.url)
                leads.append(lead)
        return leads

    @staticmethod
    def _to_lead(row: dict, keywords: list[str]) -> NormalizedLead | None:
        title_raw = strip_html(str(row.get("title") or ""))
        body = strip_html(str(row.get("selftext") or ""))
        if not title_raw:
            return None
        flair = str(row.get("link_flair_text") or "")
        # [Seeking]/[For Hire] posts are people offering work, not employers.
        if SEEKING_RE.search(title_raw) or SEEKING_RE.search(flair):
            return None
        # Keyword match is the inclusion bar, as in every other collector:
        # it is what keeps "[Hiring] illustrator" out of an AI/SWE pipeline.
        if not keyword_hit(f"{title_raw} {body}".lower(), keywords):
            return None

        title = FLAIR_RE.sub("", title_raw).strip() or title_raw
        company = ""
        # Search the RAW body: strip_html() flattens newlines, which the
        # "Company: X" line pattern depends on.
        plain = str(row.get("selftext") or "").replace("*", "").replace("#", "")
        m = COMPANY_RE.search(plain)
        if m:
            company = m.group(1).strip()
            low = company.lower()
            for stop in COMPANY_STOPS:
                if stop in low:
                    company = company[: low.index(stop)].strip()
                    break
        permalink = str(row.get("permalink") or "")
        url = (
            f"https://www.reddit.com{permalink}"
            if permalink.startswith("/")
            else str(row.get("url") or "")
        )
        if not url:
            return None
        posted_at = None
        created = row.get("created_utc")
        if isinstance(created, (int, float)):
            posted_at = datetime.fromtimestamp(float(created), tz=timezone.utc)
        blob = f"{title_raw} {plain}".lower()  # raw title keeps "(Remote)"
        return NormalizedLead(
            source="reddit",
            title=title[:255],
            company=company[:255],
            url=url[:1024],
            description=body,
            location="",
            remote="remote" in blob,
            employment_type="",
            posted_at=posted_at,
            contact={"subreddit": str(row.get("subreddit") or "")},
            raw_text=f"{title_raw}\n{body}",
        )
