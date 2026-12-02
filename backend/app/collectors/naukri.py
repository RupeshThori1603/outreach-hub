"""Naukri public job listings collector via Search-Dork (Serper / Tavily / Brave / SerpAPI)."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import httpx

from .base import CollectorContext, NormalizedLead, keyword_hit
from .careers import (
    ENTERPRISE_SEARCH_COMPANIES,
    EXCLUDE_TITLE_RE,
    HIGH_YOE_RE,
    INDIA_LOC_RE,
    SDE_ROLE_RE,
)
from .search_dork import SearchDorkCollector

NAUKRI_URL_RE = re.compile(r"naukri\.com/(?:job-listings|jobs-in-)", re.I)


class NaukriSearchCollector(SearchDorkCollector):
    key = "naukri"
    name = "Naukri Jobs (Search)"
    kind = "api"
    default_config = {
        "companies": list(ENTERPRISE_SEARCH_COMPANIES),
        "queries": [
            'site:naukri.com/job-listings ("Software Engineer" OR "Software Developer" OR "SDE" OR "Full Stack" OR "Backend") ("0-2" OR "0-1" OR "1-2" OR "Fresher" OR "Junior")',
            'site:naukri.com/job-listings ("Angular" OR "Next.js" OR "TypeScript" OR "JavaScript") ("0-2" OR "Fresher" OR "Junior" OR "Bengaluru" OR "Hyderabad" OR "Pune" OR "Gurgaon" OR "Noida")',
            'site:naukri.com/job-listings ("C#" OR ".NET" OR "ASP.NET" OR "SQL Server") ("0-2" OR "Fresher" OR "Junior" OR "India")',
            'site:naukri.com/job-listings ("Node.js" OR "Java" OR "FastAPI" OR "PostgreSQL") ("0-2" OR "Fresher" OR "Junior" OR "India")',
        ],
        "keywords": [
            "full stack", "fullstack", "angular", "next.js", "nextjs", "typescript", "javascript",
            "c#", "asp.net", ".net", "java", "node.js", "fastapi", "sql server", "postgresql",
            "docker", "kubernetes", "aws", "microservices", "rest api", "sde",
            "software engineer", "backend", "frontend", "junior", "entry-level", "0-2 years", "remote",
        ],
        "pages": 3,
        "tbs": "qdr:m",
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
                "Set SERPER_API_KEY, TAVILY_API_KEY, BRAVE_API_KEY, or SERPAPI_KEY in .env to fetch Naukri jobs."
            )
        provider, api_key = provider_creds

        queries = [str(q).strip() for q in (ctx.config.get("queries") or []) if str(q).strip()]
        companies = [str(c).strip() for c in (ctx.config.get("companies") or []) if str(c).strip()]
        keywords = [str(k).lower().strip() for k in (ctx.config.get("keywords") or []) if str(k).strip()]
        freshness = str(ctx.config.get("freshness") or "pm")
        tbs = str(ctx.config.get("tbs") or "qdr:m")
        pages = max(1, min(int(ctx.config.get("pages", 3)), 5))

        leads: list[NormalizedLead] = []
        seen_urls: set[str] = set()

        with httpx.Client(timeout=12.0, transport=ctx.transport) as client:
            for q in queries:
                max_pages = pages if provider == "serper" else 1
                for page in range(1, max_pages + 1):
                    rows = self._search_query(
                        client, provider, api_key, q, tbs=tbs, freshness=freshness, page=page, num=10
                    )
                    for row in rows:
                        lead = self._to_naukri_lead(
                            title=row["title"],
                            url=row["url"],
                            desc=row["desc"],
                            keywords=keywords,
                        )
                        if lead and lead.url not in seen_urls:
                            seen_urls.add(lead.url)
                            leads.append(lead)
                    if len(rows) < 10:
                        break

        if companies:
            company_leads = self._fetch_company_listings(
                companies=companies,
                keywords=keywords,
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

    def _fetch_company_listings(
        self,
        *,
        companies: list[str],
        keywords: list[str],
        provider: str,
        api_key: str,
        tbs: str,
        freshness: str,
        transport=None,
    ) -> list[NormalizedLead]:
        clean_names: list[str] = []
        seen: set[str] = set()
        for entry in companies:
            slug = entry.split(":", 1)[1].strip() if ":" in entry else entry.strip()
            name = slug.replace("-", " ").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                clean_names.append(name)

        batches = [clean_names[i : i + 6] for i in range(0, len(clean_names), 6)]
        results: list[NormalizedLead] = []
        use_parallel = transport is None and len(batches) > 1

        def run_batch(client: httpx.Client, batch: list[str]) -> list[NormalizedLead]:
            company_clause = " OR ".join(f'"{name}"' for name in batch)
            query = (
                f"site:naukri.com/job-listings ({company_clause}) "
                '("Software Engineer" OR "Software Developer" OR "SDE" OR "Full Stack" OR "Backend") '
                '("0-2" OR "0-1" OR "1-2" OR "Fresher" OR "Junior" OR "India")'
            )
            rows = self._search_query(
                client, provider, api_key, query, tbs=tbs, freshness=freshness, page=1, num=10
            )
            out: list[NormalizedLead] = []
            for row in rows:
                lead = self._to_naukri_lead(
                    title=row["title"],
                    url=row["url"],
                    desc=row["desc"],
                    keywords=keywords,
                    company_candidates=batch,
                )
                if lead:
                    out.append(lead)
            return out

        with httpx.Client(timeout=10.0, transport=transport) as client:
            if not use_parallel:
                for batch in batches:
                    results.extend(run_batch(client, batch))
                return results

            with ThreadPoolExecutor(max_workers=10) as pool:
                futures = [pool.submit(run_batch, client, batch) for batch in batches]
                for fut in as_completed(futures):
                    try:
                        results.extend(fut.result())
                    except Exception:
                        continue
        return results

    def _to_naukri_lead(
        self,
        *,
        title: str,
        url: str,
        desc: str,
        keywords: list[str],
        company_candidates: list[str] | None = None,
    ) -> NormalizedLead | None:
        if not url or not title or not NAUKRI_URL_RE.search(url):
            return None
        if EXCLUDE_TITLE_RE.search(title) or not SDE_ROLE_RE.search(title):
            return None
        if HIGH_YOE_RE.search(f"{title} {desc}"):
            return None

        blob = f"{title} {desc}"
        low_blob = blob.lower()
        if keywords and not keyword_hit(low_blob, keywords):
            return None

        loc_match = INDIA_LOC_RE.search(blob)
        location = loc_match.group(0).title() if loc_match else "India"
        clean_title = re.sub(r"\s*\|\s*Naukri\.com.*$", "", title, flags=re.I).strip()

        return NormalizedLead(
            source="naukri",
            title=clean_title[:255],
            company=self._extract_company(clean_title, url, desc, company_candidates),
            url=url,
            description=desc,
            location=location,
            remote="remote" in low_blob or "work from home" in low_blob or "wfh" in low_blob,
            posted_at=datetime.now(timezone.utc),
            raw_text=f"{title}\n{desc}",
        )

    @staticmethod
    def _extract_company(
        clean_title: str,
        url: str = "",
        desc: str = "",
        company_candidates: list[str] | None = None,
    ) -> str:
        if company_candidates:
            blob = f"{clean_title} {desc} {url}".lower()
            for name in company_candidates:
                if re.search(rf"\b{re.escape(name.lower())}\b", blob):
                    return name.title()[:80]
        parts = [p.strip() for p in clean_title.split(" - ") if p.strip()]
        if len(parts) >= 2:
            candidate = parts[1]
            if not INDIA_LOC_RE.search(candidate) and not re.search(r"\d+\s*(?:to|-)\s*\d+\s*yrs?", candidate, re.I):
                return candidate[:80]
        return ""
