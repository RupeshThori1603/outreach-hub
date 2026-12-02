"""LinkedIn public jobs & hiring posts collector via Search-Dork (Serper / Tavily / Brave / SerpAPI).

Uses public search engine results only (never scrapes behind logins or automates LinkedIn).
"""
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

HIRING_POST_RE = re.compile(
    r"\b(hiring|we(?:'re| are)\s+hiring|looking\s+for|openings?|open\s+role|"
    r"apply\s+now|dm\s+me|send\s+(?:your\s+)?(?:resume|cv)|referrals?)\b",
    re.I,
)
LINKEDIN_JOB_OR_POST_RE = re.compile(
    r"linkedin\.com/(?:jobs/view|jobs/collections|posts/|feed/update/|pulse/)",
    re.I,
)
BAD_COMPANY_PREFIX_RE = re.compile(r"^(?:immediate|urgent|we(?:'re| are)|now)\b", re.I)


class LinkedInSearchCollector(SearchDorkCollector):
    key = "linkedin"
    name = "LinkedIn Jobs & Hiring Posts (Search)"
    kind = "api"
    default_config = {
        "companies": list(ENTERPRISE_SEARCH_COMPANIES),
        "queries": [
            'site:linkedin.com/jobs/view ("Software Engineer" OR "SDE" OR "Full Stack" OR "Backend" OR "Developer") ("India" OR "Bengaluru" OR "Hyderabad" OR "Pune" OR "Remote")',
            'site:linkedin.com/jobs/view ("Angular" OR "Next.js" OR "TypeScript" OR "C#" OR ".NET" OR "Node.js" OR "Java" OR "FastAPI") ("India" OR "Remote")',
            'site:linkedin.com/posts ("hiring" OR "we are hiring" OR "looking for") ("Software Engineer" OR "SDE" OR "Full Stack" OR "Backend" OR "Frontend" OR "Developer") ("India" OR "Remote" OR "Bengaluru" OR "Hyderabad" OR "Pune")',
            'site:linkedin.com/posts ("hiring" OR "opening") ("Angular" OR "Next.js" OR "TypeScript" OR "C#" OR ".NET" OR "Node.js" OR "FastAPI") ("India" OR "Remote")',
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
                "Set SERPER_API_KEY, TAVILY_API_KEY, BRAVE_API_KEY, or SERPAPI_KEY in .env to fetch LinkedIn jobs & posts."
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
                        lead = self._to_linkedin_lead(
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
            company_leads = self._fetch_company_results(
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

    def _fetch_company_results(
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
        # Batch 6 companies per OR query across both LinkedIn Jobs and LinkedIn Posts
        clean_names: list[str] = []
        seen: set[str] = set()
        for entry in companies:
            slug = entry.split(":", 1)[1].strip() if ":" in entry else entry.strip()
            name = slug.replace("-", " ").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                clean_names.append(name)

        batches = [clean_names[i : i + 6] for i in range(0, len(clean_names), 6)]
        tasks: list[tuple[str, list[str]]] = []
        for batch in batches:
            company_clause = " OR ".join(f'"{name}"' for name in batch)
            jobs_q = (
                f"site:linkedin.com/jobs/view ({company_clause}) "
                '("Software Engineer" OR "SDE" OR "Full Stack" OR "Backend" OR "Developer") '
                '("India" OR "Bengaluru" OR "Hyderabad" OR "Pune" OR "Remote")'
            )
            posts_q = (
                f"site:linkedin.com/posts ({company_clause}) "
                '("hiring" OR "we are hiring" OR "looking for") '
                '("Software Engineer" OR "SDE" OR "Full Stack" OR "Backend" OR "Developer") '
                '("India" OR "Bengaluru" OR "Hyderabad" OR "Pune" OR "Remote")'
            )
            tasks.append((jobs_q, batch))
            tasks.append((posts_q, batch))

        results: list[NormalizedLead] = []
        use_parallel = transport is None and len(tasks) > 1

        def run_task(client: httpx.Client, query: str, batch: list[str]) -> list[NormalizedLead]:
            rows = self._search_query(
                client, provider, api_key, query, tbs=tbs, freshness=freshness, page=1, num=10
            )
            out: list[NormalizedLead] = []
            for row in rows:
                lead = self._to_linkedin_lead(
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
                for query, batch in tasks:
                    results.extend(run_task(client, query, batch))
                return results

            with ThreadPoolExecutor(max_workers=10) as pool:
                futures = [pool.submit(run_task, client, query, batch) for query, batch in tasks]
                for fut in as_completed(futures):
                    try:
                        results.extend(fut.result())
                    except Exception:
                        continue
        return results

    def _to_linkedin_lead(
        self,
        *,
        title: str,
        url: str,
        desc: str,
        keywords: list[str],
        company_candidates: list[str] | None = None,
    ) -> NormalizedLead | None:
        if not url or not title or not LINKEDIN_JOB_OR_POST_RE.search(url):
            return None
        if EXCLUDE_TITLE_RE.search(title):
            return None
        if HIGH_YOE_RE.search(f"{title} {desc}"):
            return None

        blob = f"{title} {desc}"
        low_blob = blob.lower()
        is_post = "/posts/" in url.lower() or "/feed/update/" in url.lower() or "/pulse/" in url.lower()

        if is_post:
            if not HIRING_POST_RE.search(blob):
                return None
            if not SDE_ROLE_RE.search(blob) and not (keywords and keyword_hit(low_blob, keywords)):
                return None
        else:
            if not SDE_ROLE_RE.search(title):
                return None

        is_remote = any(t in low_blob for t in ("remote", "worldwide", "anywhere"))
        if not INDIA_LOC_RE.search(blob) and not is_remote:
            return None

        return NormalizedLead(
            source="linkedin",
            title=title.replace(" | LinkedIn", "").strip()[:255],
            company=self._extract_company(title, url, desc, company_candidates),
            url=url,
            description=desc,
            location="India" if INDIA_LOC_RE.search(blob) else "Remote",
            remote=is_remote,
            posted_at=datetime.now(timezone.utc),
            raw_text=f"{title}\n{desc}",
        )

    @staticmethod
    def _extract_company(
        title: str, url: str = "", desc: str = "", company_candidates: list[str] | None = None
    ) -> str:
        # 1. Check matched target company candidates first
        if company_candidates:
            blob = f"{title} {desc} {url}".lower()
            for name in company_candidates:
                if re.search(rf"\b{re.escape(name.lower())}\b", blob):
                    return name.title()[:80]

        # 2. Check LinkedIn job URL slug: ...-at-<company>-<id>
        m_url = re.search(r"-at-([a-z0-9-]+)-\d+(?:[/?#]|$)", url.lower())
        if m_url:
            return m_url.group(1).replace("-", " ").title()[:80]

        clean = re.sub(r"^[^\w]+", "", title.replace(" | LinkedIn", "")).strip()
        clean = re.sub(r"\s*-\s*Jobs$", "", clean, flags=re.I).strip()

        # 3. e.g. "Razorpay hiring Software Engineer in Bengaluru"
        m = re.match(r"^(.+?)\s+hiring\b", clean, re.I)
        if m:
            candidate = m.group(1).strip()
            if candidate and not BAD_COMPANY_PREFIX_RE.search(candidate):
                return candidate[:80]

        # 4. e.g. "Software Engineer - Stripe" or "Software Engineer at Stripe"
        for sep in (" at ", " - ", " – "):
            if sep in clean:
                parts = [p.strip() for p in clean.split(sep) if p.strip()]
                if len(parts) >= 2:
                    candidate = re.sub(r"\s*-\s*Jobs$", "", parts[-1], flags=re.I).strip()
                    if not SDE_ROLE_RE.search(candidate) and not INDIA_LOC_RE.search(candidate):
                        return candidate[:80]
        return ""
