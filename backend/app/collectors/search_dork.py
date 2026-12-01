"""Search-Dork collector using Serper.dev (Google Search), Tavily, Brave, or SerpAPI across company career sites."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import httpx

from .base import BaseCollector, CollectorContext, NormalizedLead, strip_html
from .careers import EXCLUDE_TITLE_RE, HIGH_YOE_RE, INDIA_LOC_RE, SDE_ROLE_RE


class SearchDorkCollector(BaseCollector):
    key = "search_dork"
    name = "Company Career Search (Google / Serper / Tavily)"
    kind = "api"
    default_config = {
        "queries": [
            'site:careers.google.com/jobs/results ("Software Engineer" OR "Solutions Engineer" OR "Application Engineer") "India"',
            'site:amazon.jobs/en/jobs ("Software Development Engineer" OR "SDE") "India"',
            'site:careers.microsoft.com ("Software Engineer" OR "Full Stack") "India"',
            'site:uber.com/careers ("Software Engineer" OR "Backend") "India"',
            'site:flipkartcareers.com ("Software Development Engineer" OR "SDE" OR "Backend" OR "Full Stack")',
            'site:atlassian.com/company/careers ("Software Engineer" OR "Backend" OR "Full Stack") "India"',
            'site:careers.adobe.com ("Software Engineer" OR "Member of Technical Staff") "India"',
            'site:jobs.intuit.com ("Software Engineer" OR "Backend" OR "Full Stack") "India"',
            'site:boards.greenhouse.io ("Software Engineer" OR "Backend" OR "Full Stack") ("Bengaluru" OR "Bangalore" OR "Hyderabad" OR "Pune" OR "India")',
            'site:jobs.lever.co ("Software Engineer" OR "Backend" OR "Full Stack") ("Bengaluru" OR "Bangalore" OR "Hyderabad" OR "Pune" OR "India")',
            'site:jobs.ashbyhq.com ("Software Engineer" OR "Backend" OR "Full Stack") ("Bengaluru" OR "Bangalore" OR "Hyderabad" OR "Pune" OR "India")',
            'site:jobs.smartrecruiters.com ("Software Engineer" OR "Backend" OR "Full Stack") ("India" OR "Bengaluru" OR "Hyderabad")',
            '("Razorpay" OR "Swiggy" OR "Zomato" OR "PhonePe" OR "CRED" OR "Meesho" OR "Groww" OR "Postman") ("Software Engineer" OR "SDE-1" OR "Backend" OR "Full Stack") ("Bengaluru" OR "Bangalore" OR "Gurgaon" OR "India")',
            '(site:boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com) ("SDE-1" OR "SDE 1" OR "Graduate" OR "Junior" OR "Associate Software Engineer") ("India" OR "Bengaluru" OR "Hyderabad" OR "Pune" OR "Gurgaon")',
            '(site:careers.google.com/jobs/results OR site:amazon.jobs/en/jobs OR site:careers.microsoft.com) ("University" OR "Graduate" OR "SDE I" OR "SDE-1" OR "Software Engineer I") "India"',
        ],
        "keywords": [
            "sde", "software engineer", "backend", "full stack", "fullstack", "developer",
            "angular", "next.js", "typescript", "javascript", "c#", ".net", "java", "node.js", "fastapi",
        ],
        "pages": 3,
        "tbs": "qdr:m",  # past month for Google Search index
        "freshness": "pm",
        "max_age_days": 30,
        "min_interval_seconds": 900,
        "inter_request_pause": 0.2,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        from ..config import settings

        serper_key = (settings.serper_api_key or "").strip()
        tavily_key = (settings.tavily_api_key or "").strip()
        brave_key = (settings.brave_api_key or "").strip()
        serp_key = (settings.serpapi_key or "").strip()
        if not any((serper_key, tavily_key, brave_key, serp_key)):
            raise ValueError(
                "Set SERPER_API_KEY (free, no card), TAVILY_API_KEY (free, no card), BRAVE_API_KEY, or SERPAPI_KEY in .env."
            )

        queries = [str(q).strip() for q in (ctx.config.get("queries") or []) if str(q).strip()]
        freshness = str(ctx.config.get("freshness") or "pm")
        tbs = str(ctx.config.get("tbs") or "qdr:m")
        pages = max(1, min(int(ctx.config.get("pages", 3)), 5))

        # Prefer Serper (true Google Search index) first
        if serper_key:
            return self._fetch_serper(serper_key, queries, tbs=tbs, pages=pages, transport=ctx.transport)
        if tavily_key:
            return self._fetch_tavily(tavily_key, queries, transport=ctx.transport)
        if brave_key:
            return self._fetch_brave(brave_key, queries, freshness, transport=ctx.transport)
        return self._fetch_serpapi(serp_key, queries, tbs=tbs, transport=ctx.transport)

    def _fetch_serper(
        self, api_key: str, queries: list[str], *, tbs: str = "qdr:m", pages: int = 3, transport=None
    ) -> list[NormalizedLead]:
        leads: list[NormalizedLead] = []
        headers = {"X-API-KEY": api_key, "Content-Type": "application/json"}
        with httpx.Client(timeout=12.0, headers=headers, transport=transport) as client:
            for q in queries:
                for page in range(1, pages + 1):
                    try:
                        resp = client.post(
                            "https://google.serper.dev/search",
                            json={"q": q, "num": 10, "page": page, "gl": "in", "tbs": tbs},
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        organic = data.get("organic") or []
                        for row in organic:
                            lead = self._to_lead(
                                title=strip_html(str(row.get("title") or "")),
                                url=str(row.get("link") or ""),
                                desc=strip_html(str(row.get("snippet") or "")),
                            )
                            if lead:
                                leads.append(lead)
                        if len(organic) < 10:
                            break
                    except Exception:
                        break
        return leads

    def _fetch_tavily(self, api_key: str, queries: list[str], *, transport=None) -> list[NormalizedLead]:
        leads: list[NormalizedLead] = []
        with httpx.Client(timeout=12.0, transport=transport) as client:
            for q in queries:
                resp = client.post(
                    "https://api.tavily.com/search",
                    json={"api_key": api_key, "query": q, "max_results": 20, "days": 14},
                )
                resp.raise_for_status()
                data = resp.json()
                for row in (data.get("results") or []):
                    lead = self._to_lead(
                        title=strip_html(str(row.get("title") or "")),
                        url=str(row.get("url") or ""),
                        desc=strip_html(str(row.get("content") or "")),
                    )
                    if lead:
                        leads.append(lead)
        return leads

    def _fetch_brave(
        self, api_key: str, queries: list[str], freshness: str, *, transport=None
    ) -> list[NormalizedLead]:
        leads: list[NormalizedLead] = []
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": api_key,
            "User-Agent": "OutreachHub/1.0",
        }
        with httpx.Client(timeout=10.0, headers=headers, transport=transport) as client:
            for q in queries:
                resp = client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params={"q": q, "count": 20, "freshness": freshness},
                )
                resp.raise_for_status()
                data = resp.json()
                results = ((data.get("web") or {}).get("results") or []) if isinstance(data, dict) else []
                for row in results:
                    lead = self._to_lead(
                        title=strip_html(str(row.get("title") or "")),
                        url=str(row.get("url") or ""),
                        desc=strip_html(str(row.get("description") or "")),
                    )
                    if lead:
                        leads.append(lead)
        return leads

    def _fetch_serpapi(
        self, api_key: str, queries: list[str], *, tbs: str = "qdr:m", transport=None
    ) -> list[NormalizedLead]:
        leads: list[NormalizedLead] = []
        with httpx.Client(timeout=10.0, transport=transport) as client:
            for q in queries:
                resp = client.get(
                    "https://serpapi.com/search.json",
                    params={"q": q, "api_key": api_key, "num": 20, "tbs": tbs},
                )
                resp.raise_for_status()
                data = resp.json()
                for row in (data.get("organic_results") or []):
                    lead = self._to_lead(
                        title=strip_html(str(row.get("title") or "")),
                        url=str(row.get("link") or ""),
                        desc=strip_html(str(row.get("snippet") or "")),
                    )
                    if lead:
                        leads.append(lead)
        return leads

    def _to_lead(self, *, title: str, url: str, desc: str) -> NormalizedLead | None:
        if not url or not title:
            return None
        if EXCLUDE_TITLE_RE.search(title) or not SDE_ROLE_RE.search(title):
            return None
        if HIGH_YOE_RE.search(f"{title} {desc}"):
            return None
        blob = f"{title} {desc}"
        if not INDIA_LOC_RE.search(blob):
            return None
        return NormalizedLead(
            source="search_dork",
            title=title[:255],
            company=self._company_from_url(url, title),
            url=url,
            description=desc,
            location="India",
            remote="remote" in blob.lower(),
            posted_at=datetime.now(timezone.utc),
            raw_text=f"{title}\n{desc}",
        )

    @staticmethod
    def _company_from_url(url: str, title: str) -> str:
        blob = f"{url} {title}".lower()
        for name in (
            "google", "amazon", "microsoft", "flipkart", "uber", "atlassian",
            "razorpay", "swiggy", "zomato", "adobe", "intuit", "phonepe", "cred", "meesho", "groww", "postman",
        ):
            if name in blob:
                return name.title()
        return ""
