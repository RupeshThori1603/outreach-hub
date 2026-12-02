"""Company Careers - official public ATS JSON APIs (Greenhouse, Lever, Ashby)."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import httpx

from .base import BaseCollector, CollectorContext, NormalizedLead, keyword_hit, strip_html

INDIA_LOC_RE = re.compile(
    r"\b(india|bengaluru|bangalore|hyderabad|pune|gurgaon|gurugram|noida|delhi|ncr|"
    r"mumbai|chennai|kolkata|ahmedabad)\b",
    re.I,
)
WORLDWIDE_REMOTE_RE = re.compile(
    r"\b(worldwide|anywhere|work\s*from\s*anywhere|wfa|global|fully\s*distributed)\b",
    re.I,
)
NON_INDIA_LOCATION_RE = re.compile(
    r"\b(us|u\.s\.|usa|united\s+states|north\s+america|canada|uk|united\s+kingdom|"
    r"eu|europe|emea|latam|south\s+america|germany|france|spain|netherlands|"
    r"australia|new\s+zealand|brazil|mexico|singapore|ireland|poland|sweden|"
    r"switzerland|pst|est|cst|mst|cet)\b",
    re.I,
)
RESTRICTED_REMOTE_TEXT_RE = re.compile(
    r"\b(?:"
    r"(?:us|u\.s\.|usa|united\s+states|north\s+america|canada|uk|united\s+kingdom|eu|europe|emea|latam|australia)\s+"
    r"(?:only|residents?\s+only|citizens?\s+only|based\s+only)"
    r"|must\s+(?:be\s+)?(?:located|reside|live|based)\s+in\s+(?:the\s+)?"
    r"(?:us|u\.s\.|usa|united\s+states|north\s+america|canada|uk|europe|eu|emea|latam|australia)"
    r"|authorized\s+to\s+work\s+in\s+(?:the\s+)?(?:us|u\.s\.|usa|united\s+states|uk|canada|eu|europe)"
    r"|work\s+authorization\s+(?:in|for)\s+(?:the\s+)?(?:us|u\.s\.|usa|united\s+states|uk|canada|eu)"
    r"|remote\s*[-–(/,]\s*(?:us|u\.s\.|usa|united\s+states|north\s+america|canada|uk|eu|europe|emea|latam)"
    r"|(?:us|u\.s\.|usa|united\s+states|north\s+america|canada|uk|eu|europe|emea|latam)\s+remote"
    r"|(?:dallas,\s*tx|austin,\s*tx|seattle,\s*wa|san\s+francisco,\s*ca|new\s+york,\s*ny|boston,\s*ma|chicago,\s*il)"
    r")\b",
    re.I,
)
SDE_ROLE_RE = re.compile(
    r"\b(sde|swe|mts|sre|member\s+(?:of\s+)?technical(?:\s+staff)?|"
    r"(?:associate|junior|trainee|graduate|entry[\s-]?level)\s+(?:software\s+)?(?:dev|developer|engineer|programmer|trainee)|"
    r"software\s+(?:development\s+)?(?:dev|engineer|developer|trainee)|"
    r"graduate\s+(?:engineer\s+)?trainee|"
    r"backend|back-end|back\s+end|full\s*stack|fullstack|full-stack|frontend|front-end|"
    r"web\s+(?:developer|engineer)|ui\s+engineer|product\s+engineer|founding\s+engineer|"
    r"application\s+(?:developer|engineer)|solutions\s+engineer|"
    r"systems\s+engineer|platform\s+engineer|api\s+engineer|cloud\s+engineer|devops\s+engineer|"
    r"associate\s+engineer|graduate\s+engineer|engineer\s*[1i]|"
    r"(?:\.net|c#|angular|next\.?js|node\.?js|java|typescript|python|fastapi)\s+(?:developer|engineer)|"
    r"programmer|developer)\b",
    re.I,
)
EXCLUDE_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|architect|director|head\s+of|vp|manager|"
    r"intermediate|mid[\s-]?level|ii|iii|iv|l[4-9]|level\s*[2-9]|"
    r"(?:sde|swe|engineer|developer)\s*[-–]?\s*(?:ii|iii|iv|v|[2-9])|"
    r"account|sales|recruiter|marketing|support|specialist|analyst|"
    r"designer|moderator|moderation|economist|researcher|qa|sdet|test)\b",
    re.I,
)
HIGH_YOE_RE = re.compile(
    r"(?:"
    r"\b([3-9]|\d{2,})\+?\s*(?:-\s*\d+)?\s*(?:years?|yrs?)"
    r"|\b2\+\s*(?:years?|yrs?)"
    r"|\b2\s*[-–]\s*[3-9]\s*(?:years?|yrs?)"
    r"|\b(?:minimum|at\s+least|min\.?)\s+2\+?\s*(?:years?|yrs?)"
    r")(?:\s+of)?(?:\s+(?:experience|exp))?\b",
    re.I,
)


ENTERPRISE_SEARCH_COMPANIES = [
    "paypal", "goldman-sachs", "jpmorgan", "morgan-stanley", "ericsson",
    "cisco", "nvidia", "qualcomm", "nutanix", "booking", "airtel",
    "walmart", "intel", "amd", "dell", "broadcom", "adobe", "intuit",
    "autodesk", "workday", "salesforce", "mastercard", "american-express",
    "barclays", "wells-fargo", "expedia", "zoom", "slack", "box", "udemy",
    "crowdstrike", "anduril", "oracle", "visa", "sap", "ibm",
    "deutsche-bank", "siemens", "honeywell",
]


class CompanyCareersCollector(BaseCollector):
    key = "careers"
    name = "Company Careers (ATS)"
    kind = "api"
    default_config = {
        "companies": [
            "stripe", "vercel", "linear", "databricks", "figma", "postman", "atlassian", "razorpay",
            "coinbase", "google", "amazon", "microsoft", "salesforce", "servicenow", "singlestore",
            "zomato", "eternal", "swiggy", "uber", "cloudflare", "notion", "meta", "netflix",
            "arcesium", "samsung", "optum", "oracle", "flipkart", "myntra",
            "anthropic", "openai", "supabase", "airtable", "gitlab", "discord", "shopify", "square",
            "block", "plaid", "brex", "ramp", "mercury", "rippling", "gusto", "deel",
            "remote", "oyster", "lattice", "cultureamp", "asana", "monday", "clickup", "miro",
            "loom", "calendly", "typeform", "webflow", "framer", "retool", "replit", "cursor",
            "cognition", "perplexity", "cohere", "mistral", "huggingface", "scale", "weights-biases", "wandb",
            "anyscale", "modal", "together", "fireworks", "groq", "cerebras", "pinecone", "weaviate",
            "qdrant", "chroma", "langchain", "llamaindex", "elevenlabs", "runway", "midjourney", "stability",
            "datadog", "grafana", "sentry", "launchdarkly", "harness", "circleci", "buildkite", "hashicorp",
            "pulumi", "tailscale", "render", "fly", "railway", "neon", "planetscale", "turso",
            "cockroachlabs", "timescale", "clickhouse", "snowflake", "confluent", "dbt", "fivetran", "airbyte",
            "mongodb", "redis", "elastic", "algolia", "meilisearch", "twilio", "sendgrid", "resend",
            "posthog", "amplitude", "mixpanel", "segment", "heap", "fullstory", "hotjar", "intercom",
            "zendesk", "freshworks", "zoho", "chargebee", "browserstack", "lambdatest", "hasura", "appsmith",
            "tooljet", "postman", "cred", "groww", "zerodha", "phonepe", "paytm", "meesho",
            "nykaa", "urbancompany", "ola", "makemytrip", "goibibo", "cleartrip", "ixigo", "oyo",
            "lenskart", "cars24", "spinny", "acko", "digit", "policybazaar", "slice", "jupiter",
            "fi", "niyo", "smallcase", "indmoney", "upstox", "angelone", "khatabook", "okcredit",
            "udaan", "moglix", "infra-market", "zetwerk", "delhivery", "shiprocket", "porter", "blackbuck",
            "browserbase", "vapi", "livekit", "deepgram", "assemblyai", "temporal", "inngest", "trigger",
            "clerk", "workos", "stytch", "auth0", "okta", "snyk", "wiz", "crowdstrike",
            "palantir", "verkada", "samsara", "flexport", "airbnb", "lyft", "doordash",
            "instacart", "roblox", "unity", "epicgames", "spotify", "pinterest", "reddit", "snap",
            "duolingo", "coursera", "khanacademy", "dropbox",
            "dream11", "inmobi", "sharechat", "druva", "rubrik", "cohesity",
        ],
        "keywords": [
            "full stack", "fullstack", "angular", "next.js", "nextjs", "typescript", "javascript",
            "c#", "asp.net", ".net", "java", "node.js", "fastapi", "sql server", "postgresql",
            "mysql", "mongodb", "kafka", "docker", "kubernetes", "aws", "terraform",
            "microservices", "rest api", "frontend", "backend", "junior", "entry-level",
            "0-2 years", "remote", "contract", "part-time", "freelance",
        ],
        "india_only": True,
        "require_keywords": False,
        "max_age_days": 30,
        "min_interval_seconds": 900,
        "inter_request_pause": 0.1,
        "cache_ttl_seconds": 1800,
    }

    def _matches_target(self, title: str, desc: str, loc: str, keywords: list[str], india_only: bool) -> bool:
        if EXCLUDE_TITLE_RE.search(title) or not SDE_ROLE_RE.search(title):
            return False
        if HIGH_YOE_RE.search(f"{title} {desc}"):
            return False
        if india_only:
            loc_title = f"{loc} {title}"
            is_india = bool(INDIA_LOC_RE.search(loc_title))
            is_worldwide = bool(WORLDWIDE_REMOTE_RE.search(loc_title))
            if not is_india and not is_worldwide:
                return False
            if is_worldwide and not is_india:
                if NON_INDIA_LOCATION_RE.search(loc) or RESTRICTED_REMOTE_TEXT_RE.search(f"{title} {desc}"):
                    return False
        haystack = f"{title} {desc} {loc}".lower()
        return not keywords or keyword_hit(haystack, keywords)

    def fetch(self, ctx: CollectorContext) -> list[NormalizedLead]:
        companies = [str(c).strip() for c in (ctx.config.get("companies") or []) if str(c).strip()]
        require_keywords = bool(ctx.config.get("require_keywords", False))
        keywords = [k.lower() for k in (ctx.config.get("keywords") or [])] if require_keywords else []
        india_only = bool(ctx.config.get("india_only", True))
        leads: list[NormalizedLead] = []

        # Use concurrent requests for live runs (20x faster across 200+ boards)
        use_parallel = ctx.transport is None and len(companies) > 1
        if not use_parallel:
            for entry in companies:
                leads.extend(self._fetch_entry(ctx.get_json, entry, keywords, india_only))
            return leads

        headers = {"User-Agent": "OutreachHub/1.0 (+https://github.com/outreachhub)"}
        with httpx.Client(timeout=4.5, headers=headers, follow_redirects=True) as client:
            def get_json_fast(url: str):
                resp = client.get(url)
                if resp.status_code != 200:
                    raise ValueError(f"HTTP {resp.status_code}")
                return resp.json()

            with ThreadPoolExecutor(max_workers=20) as pool:
                futures = [pool.submit(self._fetch_entry, get_json_fast, entry, keywords, india_only) for entry in companies]
                for fut in as_completed(futures):
                    try:
                        leads.extend(fut.result())
                    except Exception:
                        continue
        return leads

    def _fetch_entry(self, get_json_fn, entry: str, keywords: list[str], india_only: bool) -> list[NormalizedLead]:
        if ":" in entry:
            provider, slug = entry.split(":", 1)
            providers = [provider.strip().lower()]
            slug = slug.strip().lower()
        else:
            slug = entry.lower()
            if slug == "amazon":
                providers = ["amazon"]
            else:
                providers = ["greenhouse", "lever", "ashby", "smartrecruiters", "workable"]

        for prov in providers:
            fetched = self._fetch_provider(get_json_fn, prov, slug, keywords, india_only)
            if fetched is not None:
                return fetched
        return []

    def _fetch_provider(
        self, get_json_fn, provider: str, slug: str, keywords: list[str], india_only: bool
    ) -> list[NormalizedLead] | None:
        if provider == "greenhouse":
            url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
            try:
                data = get_json_fn(url)
            except Exception:
                return None
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                return None
            out: list[NormalizedLead] = []
            for row in jobs:
                if not isinstance(row, dict):
                    continue
                title = strip_html(str(row.get("title") or ""))
                desc = strip_html(str(row.get("content") or ""))
                loc = strip_html(str((row.get("location") or {}).get("name") or ""))
                if not self._matches_target(title, desc, loc, keywords, india_only):
                    continue
                haystack = f"{title} {desc} {loc}".lower()
                posted_at = None
                if row.get("updated_at"):
                    try:
                        posted_at = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
                    except ValueError:
                        posted_at = None
                out.append(
                    NormalizedLead(
                        source="careers",
                        title=title,
                        company=slug.title(),
                        url=str(row.get("absolute_url") or ""),
                        description=desc,
                        location=loc,
                        remote="remote" in haystack,
                        employment_type="",
                        posted_at=posted_at,
                        raw_text=f"{title}\n{desc}",
                    )
                )
            return out

        if provider == "lever":
            url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
            try:
                data = get_json_fn(url)
            except Exception:
                return None
            if not isinstance(data, list):
                return None
            out = []
            for row in data:
                if not isinstance(row, dict):
                    continue
                title = strip_html(str(row.get("text") or ""))
                desc = strip_html(str(row.get("descriptionPlain") or row.get("description") or ""))
                cats = row.get("categories") or {}
                loc = strip_html(str(cats.get("location") or ""))
                commitment = strip_html(str(cats.get("commitment") or ""))
                if not self._matches_target(title, desc, loc, keywords, india_only):
                    continue
                haystack = f"{title} {desc} {loc} {commitment}".lower()
                posted_at = None
                if isinstance(row.get("createdAt"), (int, float)):
                    try:
                        posted_at = datetime.fromtimestamp(row["createdAt"] / 1000, tz=timezone.utc)
                    except (ValueError, OSError):
                        posted_at = None
                out.append(
                    NormalizedLead(
                        source="careers",
                        title=title,
                        company=slug.title(),
                        url=str(row.get("hostedUrl") or ""),
                        description=desc,
                        location=loc,
                        remote="remote" in haystack,
                        employment_type=commitment,
                        posted_at=posted_at,
                        raw_text=f"{title}\n{desc}",
                    )
                )
            return out

        if provider == "ashby":
            url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
            try:
                data = get_json_fn(url)
            except Exception:
                return None
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                return None
            out = []
            for row in jobs:
                if not isinstance(row, dict):
                    continue
                title = strip_html(str(row.get("title") or ""))
                desc = strip_html(str(row.get("descriptionPlain") or row.get("descriptionHtml") or ""))
                loc = strip_html(str(row.get("location") or ""))
                emp = strip_html(str(row.get("employmentType") or ""))
                if not self._matches_target(title, desc, loc, keywords, india_only):
                    continue
                haystack = f"{title} {desc} {loc} {emp}".lower()
                posted_at = None
                if row.get("publishedAt"):
                    try:
                        posted_at = datetime.fromisoformat(str(row["publishedAt"]).replace("Z", "+00:00"))
                    except ValueError:
                        posted_at = None
                out.append(
                    NormalizedLead(
                        source="careers",
                        title=title,
                        company=slug.title(),
                        url=str(row.get("jobUrl") or row.get("applyUrl") or ""),
                        description=desc,
                        location=loc,
                        remote=bool(row.get("isRemote")) or "remote" in haystack,
                        employment_type=emp,
                        posted_at=posted_at,
                        raw_text=f"{title}\n{desc}",
                    )
                )
            return out

        if provider == "smartrecruiters":
            url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
            try:
                data = get_json_fn(url)
            except Exception:
                return None
            jobs = data.get("content") if isinstance(data, dict) else None
            if not isinstance(jobs, list) or not jobs:
                return None
            out = []
            for row in jobs:
                if not isinstance(row, dict):
                    continue
                title = strip_html(str(row.get("name") or ""))
                loc_obj = row.get("location") or {}
                loc = ", ".join(str(x) for x in (loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")) if x)
                desc = title
                if not self._matches_target(title, desc, loc, keywords, india_only):
                    continue
                posted_at = None
                if row.get("releasedDate"):
                    try:
                        posted_at = datetime.fromisoformat(str(row["releasedDate"]).replace("Z", "+00:00"))
                    except ValueError:
                        posted_at = None
                job_id = row.get("id") or ""
                out.append(
                    NormalizedLead(
                        source="careers",
                        title=title,
                        company=slug.title(),
                        url=f"https://jobs.smartrecruiters.com/{slug}/{job_id}" if job_id else "",
                        description=desc,
                        location=loc,
                        remote=bool(loc_obj.get("remote")) or "remote" in loc.lower(),
                        employment_type=str((row.get("typeOfEmployment") or {}).get("label") or ""),
                        posted_at=posted_at,
                        raw_text=f"{title}\n{loc}",
                    )
                )
            return out

        if provider == "workable":
            url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}"
            try:
                data = get_json_fn(url)
            except Exception:
                return None
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list) or not jobs:
                return None
            out = []
            for row in jobs:
                if not isinstance(row, dict):
                    continue
                title = strip_html(str(row.get("title") or ""))
                loc = strip_html(str(row.get("location") or row.get("city") or ""))
                if not self._matches_target(title, title, loc, keywords, india_only):
                    continue
                out.append(
                    NormalizedLead(
                        source="careers",
                        title=title,
                        company=slug.title(),
                        url=str(row.get("url") or row.get("shortlink") or ""),
                        description=title,
                        location=loc,
                        remote=bool(row.get("telecommuting")) or "remote" in loc.lower(),
                        employment_type=str(row.get("employment_type") or ""),
                        posted_at=None,
                        raw_text=f"{title}\n{loc}",
                    )
                )
            return out

        if provider == "amazon":
            url = "https://www.amazon.jobs/en/search.json?base_query=software+development+engineer&country=IND&result_limit=50"
            try:
                data = get_json_fn(url)
            except Exception:
                return None
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                return None
            out = []
            for row in jobs:
                if not isinstance(row, dict):
                    continue
                title = strip_html(str(row.get("title") or ""))
                desc = strip_html(str(row.get("description_short") or row.get("basic_qualifications") or ""))
                loc = strip_html(str(row.get("normalized_location") or row.get("location") or "India"))
                if not self._matches_target(title, desc, loc, keywords, india_only):
                    continue
                job_path = str(row.get("job_path") or "")
                out.append(
                    NormalizedLead(
                        source="careers",
                        title=title,
                        company="Amazon",
                        url=f"https://www.amazon.jobs{job_path}" if job_path.startswith("/") else job_path,
                        description=desc,
                        location=loc,
                        remote="remote" in loc.lower(),
                        employment_type=str(row.get("job_schedule_type") or ""),
                        posted_at=None,
                        raw_text=f"{title}\n{desc}",
                    )
                )
            return out

        return None
