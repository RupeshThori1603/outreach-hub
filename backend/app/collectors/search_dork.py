"""Search-Dork collector using Serper.dev (Google Search), Tavily, Brave, or SerpAPI across company career sites."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import httpx

from .base import BaseCollector, CollectorContext, NormalizedLead, strip_html
from .careers import (
    EXCLUDE_TITLE_RE,
    HIGH_YOE_RE,
    INDIA_LOC_RE,
    SDE_ROLE_RE,
    CompanyCareersCollector,
)


class SearchDorkCollector(BaseCollector):
    key = "search_dork"
    name = "Company Career Search (Google / Serper / Tavily)"
    kind = "api"
    default_config = {
        "companies": list(CompanyCareersCollector.default_config["companies"]),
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
            '(site:paypal.eightfold.ai OR site:jobs.cisco.com OR site:nvidia.wd5.myworkdayjobs.com OR site:jpmc.fa.oraclecloud.com) ("Software Engineer" OR "SDE" OR "Developer" OR "Full Stack" OR "Backend") "India"',
            '(site:myworkdayjobs.com OR site:eightfold.ai OR site:oraclecloud.com) ("Goldman Sachs" OR "Morgan Stanley" OR "Ericsson" OR "PayPal" OR "Visa" OR "Walmart") ("Software Engineer" OR "Analyst" OR "Developer" OR "SDE") "India"',
        ],
        "keywords": [
            "sde", "software engineer", "backend", "full stack", "fullstack", "developer",
            "angular", "next.js", "typescript", "javascript", "c#", ".net", "java", "node.js", "fastapi",
        ],
        "per_company_limit": 2,
        "pages": 5,
        "tbs": "qdr:y",  # past year so open career postings are not missed
        "freshness": "pm",
        "max_age_days": 30,
        "min_interval_seconds": 900,
        "inter_request_pause": 0.2,
        "cache_ttl_seconds": 1800,
    }

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        from ..config import settings

        provider_creds = self._resolve_provider(settings)
        if provider_creds is None:
            raise ValueError(
                "Set SERPER_API_KEY (free, no card), TAVILY_API_KEY (free, no card), BRAVE_API_KEY, or SERPAPI_KEY in .env."
            )
        provider, api_key = provider_creds

        queries = [str(q).strip() for q in (ctx.config.get("queries") or []) if str(q).strip()]
        companies = [str(c).strip() for c in (ctx.config.get("companies") or []) if str(c).strip()]
        keywords = [str(k).lower().strip() for k in (ctx.config.get("keywords") or []) if str(k).strip()]
        per_company_limit = max(1, int(ctx.config.get("per_company_limit", 1)))
        freshness = str(ctx.config.get("freshness") or "pm")
        tbs = str(ctx.config.get("tbs") or "qdr:m")
        pages = max(1, min(int(ctx.config.get("pages", 3)), 5))

        leads: list[NormalizedLead] = []
        seen_urls: set[str] = set()

        # 1. Run configured broad/dork queries
        with httpx.Client(timeout=12.0, transport=ctx.transport) as client:
            for q in queries:
                max_pages = pages if provider == "serper" else 1
                for page in range(1, max_pages + 1):
                    rows = self._search_query(
                        client, provider, api_key, q, tbs=tbs, freshness=freshness, page=page, num=10
                    )
                    for row in rows:
                        lead = self._to_lead(
                            title=row["title"],
                            url=row["url"],
                            desc=row["desc"],
                        )
                        if lead and lead.url not in seen_urls:
                            seen_urls.add(lead.url)
                            leads.append(lead)
                    if len(rows) < 10:
                        break

        # 2. Search each target company's careers site and pick the best compatible job(s)
        if companies:
            company_leads = self._fetch_companies(
                companies=companies,
                keywords=keywords,
                per_company_limit=per_company_limit,
                provider=provider,
                api_key=api_key,
                tbs=tbs,
                freshness=freshness,
                transport=ctx.transport,
            )
            for lead in company_leads:
                if lead.url not in seen_urls:
                    seen_urls.add(lead.url)
                    leads.append(lead)

        return leads

    @staticmethod
    def _resolve_provider(settings) -> tuple[str, str] | None:
        for name, attr in (
            ("serper", "serper_api_key"),
            ("tavily", "tavily_api_key"),
            ("brave", "brave_api_key"),
            ("serpapi", "serpapi_key"),
        ):
            val = (getattr(settings, attr, "") or "").strip()
            if val:
                return name, val
        return None

    def _fetch_companies(
        self,
        *,
        companies: list[str],
        keywords: list[str],
        per_company_limit: int,
        provider: str,
        api_key: str,
        tbs: str,
        freshness: str,
        transport=None,
    ) -> list[NormalizedLead]:
        results: list[NormalizedLead] = []
        use_parallel = transport is None and len(companies) > 1
        with httpx.Client(timeout=10.0, transport=transport) as client:
            if not use_parallel:
                for entry in companies:
                    results.extend(
                        self._fetch_single_company(
                            client, entry, keywords, per_company_limit, provider, api_key, tbs, freshness
                        )
                    )
                return results

            with ThreadPoolExecutor(max_workers=10) as pool:
                futures = [
                    pool.submit(
                        self._fetch_single_company,
                        client,
                        entry,
                        keywords,
                        per_company_limit,
                        provider,
                        api_key,
                        tbs,
                        freshness,
                    )
                    for entry in companies
                ]
                for fut in as_completed(futures):
                    try:
                        results.extend(fut.result())
                    except Exception:
                        continue
        return results

    def _fetch_single_company(
        self,
        client: httpx.Client,
        entry: str,
        keywords: list[str],
        per_company_limit: int,
        provider: str,
        api_key: str,
        tbs: str,
        freshness: str,
    ) -> list[NormalizedLead]:
        slug = entry.split(":", 1)[1].strip() if ":" in entry else entry.strip()
        company_term = slug.replace("-", " ")
        query = (
            f'"{company_term}" (careers OR jobs) '
            '("Software Engineer" OR "SDE" OR "Full Stack" OR "Backend" OR "Developer") '
            '("India" OR "Bengaluru" OR "Hyderabad" OR "Pune" OR "Remote")'
        )
        rows = self._search_query(
            client, provider, api_key, query, tbs=tbs, freshness=freshness, page=1, num=10
        )
        candidates: list[tuple[int, int, NormalizedLead]] = []
        for idx, row in enumerate(rows):
            lead = self._to_lead(
                title=row["title"],
                url=row["url"],
                desc=row["desc"],
                company_hint=company_term.title(),
            )
            if lead is None:
                continue
            score = self._compatibility_score(lead, keywords)
            candidates.append((score, -idx, lead))

        if not candidates:
            return []
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in candidates[:per_company_limit]]

    @staticmethod
    def _compatibility_score(lead: NormalizedLead, keywords: list[str]) -> int:
        blob = f"{lead.title} {lead.description}".lower()
        score = sum(2 for kw in keywords if kw in blob)
        if any(term in lead.title.lower() for term in ("sde-1", "sde 1", "sde i", "junior", "graduate", "full stack", "fullstack")):
            score += 3
        return score

    def _search_query(
        self,
        client: httpx.Client,
        provider: str,
        api_key: str,
        query: str,
        *,
        tbs: str,
        freshness: str,
        page: int,
        num: int,
    ) -> list[dict[str, str]]:
        try:
            if provider == "serper":
                payload: dict[str, object] = {"q": query, "num": num, "page": page, "gl": "in"}
                if tbs:
                    payload["tbs"] = tbs
                resp = client.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                raw_rows = (resp.json() or {}).get("organic") or []
                return [
                    {
                        "title": strip_html(str(r.get("title") or "")),
                        "url": str(r.get("link") or ""),
                        "desc": strip_html(str(r.get("snippet") or "")),
                    }
                    for r in raw_rows
                ]
            if provider == "tavily":
                resp = client.post(
                    "https://api.tavily.com/search",
                    json={"api_key": api_key, "query": query, "max_results": num, "days": 14},
                )
                resp.raise_for_status()
                raw_rows = (resp.json() or {}).get("results") or []
                return [
                    {
                        "title": strip_html(str(r.get("title") or "")),
                        "url": str(r.get("url") or ""),
                        "desc": strip_html(str(r.get("content") or "")),
                    }
                    for r in raw_rows
                ]
            if provider == "brave":
                resp = client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    headers={
                        "Accept": "application/json",
                        "X-Subscription-Token": api_key,
                        "User-Agent": "OutreachHub/1.0",
                    },
                    params={"q": query, "count": num, "freshness": freshness},
                )
                resp.raise_for_status()
                data = resp.json()
                raw_rows = ((data.get("web") or {}).get("results") or []) if isinstance(data, dict) else []
                return [
                    {
                        "title": strip_html(str(r.get("title") or "")),
                        "url": str(r.get("url") or ""),
                        "desc": strip_html(str(r.get("description") or "")),
                    }
                    for r in raw_rows
                ]
            resp = client.get(
                "https://serpapi.com/search.json",
                params={"q": query, "api_key": api_key, "num": num, "tbs": tbs},
            )
            resp.raise_for_status()
            raw_rows = (resp.json() or {}).get("organic_results") or []
            return [
                {
                    "title": strip_html(str(r.get("title") or "")),
                    "url": str(r.get("link") or ""),
                    "desc": strip_html(str(r.get("snippet") or "")),
                }
                for r in raw_rows
            ]
        except Exception:
            return []

    def _to_lead(
        self, *, title: str, url: str, desc: str, company_hint: str = ""
    ) -> NormalizedLead | None:
        if not url or not title:
            return None
        if EXCLUDE_TITLE_RE.search(title) or not SDE_ROLE_RE.search(title):
            return None
        if HIGH_YOE_RE.search(f"{title} {desc}"):
            return None
        blob = f"{title} {desc}"
        low_blob = blob.lower()
        is_remote = any(t in low_blob for t in ("remote", "worldwide", "anywhere"))
        if not INDIA_LOC_RE.search(blob) and not is_remote:
            return None
        return NormalizedLead(
            source="search_dork",
            title=title[:255],
            company=self._company_from_url(url, title) or company_hint,
            url=url,
            description=desc,
            location="India" if INDIA_LOC_RE.search(blob) else "Remote",
            remote=is_remote,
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
