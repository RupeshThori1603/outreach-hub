"""Leads API: filterable table, lead drawer, bulk actions, manual import."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import Draft, Lead, Message, utcnow
from ..services import dedupe as dedupe_service
from ..services.leads import mark_suppressed, upsert_lead

router = APIRouter(prefix="/api/leads", tags=["leads"], dependencies=[Depends(get_current_user)])


class LeadOut(BaseModel):
    id: int
    source: str
    title: str
    company: str
    company_domain: str
    url: str
    location: str
    remote: bool
    employment_type: str
    posted_at: datetime | None
    status: str
    stage: str
    score: int | None
    score_reason: str
    channel: str
    hook: str
    contact: dict
    duplicate_of: int | None
    opted_out: bool
    created_at: datetime
    updated_at: datetime


class LeadDetailOut(LeadOut):
    description: str
    raw_text: str
    enrichment: dict
    stage_notes: str
    contacted_at: datetime | None
    replied_at: datetime | None


class PageOut(BaseModel):
    items: list[LeadOut]
    total: int
    page: int
    page_size: int
    facets: dict = {}


class BulkAction(BaseModel):
    ids: list[int] = Field(default_factory=list)
    action: str  # never_contact | suppress | mark_duplicate | rescore | draft | delete


class ManualLeadIn(BaseModel):
    title: str = ""
    company: str = ""
    url: str = ""
    description: str = ""
    location: str = ""
    remote: bool = True
    employment_type: str = ""
    source: str = "manual"
    contact: dict = Field(default_factory=dict)


class LeadPatch(BaseModel):
    stage: str | None = None
    stage_notes: str | None = None
    status: str | None = None
    score: int | None = None


SORTABLE = {
    "score": Lead.score,
    "created_at": Lead.created_at,
    "posted_at": Lead.posted_at,
    "company": Lead.company,
}


@router.get("", response_model=PageOut)
def list_leads(
    q: str | None = None,
    source: str | None = None,
    status: str | None = None,
    stage: str | None = None,
    channel: str | None = None,
    location: str | None = None,
    min_score: int | None = None,
    remote: bool | None = None,
    employment_type: str | None = None,
    sort: str = "created_at",
    order: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> PageOut:
    query = db.query(Lead).filter(Lead.duplicate_of.is_(None))
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                Lead.title.ilike(like),
                Lead.company.ilike(like),
                Lead.location.ilike(like),
                Lead.description.ilike(like),
                Lead.hook.ilike(like),
            )
        )
    if location:
        loc_low = location.strip().lower()
        if loc_low == "india":
            india_terms = (
                "india", "bengaluru", "bangalore", "hyderabad", "pune",
                "gurgaon", "gurugram", "noida", "delhi", "ncr", "mumbai", "chennai", "kolkata",
            )
            query = query.filter(or_(*(Lead.location.ilike(f"%{t}%") for t in india_terms)))
        elif loc_low == "remote":
            query = query.filter(or_(Lead.remote.is_(True), Lead.location.ilike("%remote%")))
        else:
            query = query.filter(Lead.location.ilike(f"%{location.strip()}%"))
    if source:
        query = query.filter(Lead.source == source)
    if status:
        query = query.filter(Lead.status == status)
    if stage:
        query = query.filter(Lead.stage == stage)
    if channel:
        query = query.filter(Lead.channel == channel)
    if min_score is not None:
        query = query.filter(Lead.score >= min_score)
    if remote is not None:
        query = query.filter(Lead.remote.is_(remote))
    if employment_type:
        query = query.filter(Lead.employment_type == employment_type)

    total = query.count()
    column = SORTABLE.get(sort, Lead.created_at)
    query = query.order_by(desc(column) if order == "desc" else column)
    rows = query.offset((page - 1) * page_size).limit(page_size).all()

    facets = {
        "sources": [r[0] for r in db.query(Lead.source).distinct().order_by(Lead.source)],
        "statuses": [r[0] for r in db.query(Lead.status).distinct().order_by(Lead.status)],
        "stages": [r[0] for r in db.query(Lead.stage).distinct().order_by(Lead.stage)],
        "channels": [r[0] for r in db.query(Lead.channel).distinct().order_by(Lead.channel)],
    }
    return PageOut(
        items=[LeadOut.model_validate(r, from_attributes=True) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        facets=facets,
    )


@router.get("/{lead_id}", response_model=LeadDetailOut)
def lead_detail(lead_id: int, db: Session = Depends(get_db)) -> LeadDetailOut:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return LeadDetailOut.model_validate(lead, from_attributes=True)


@router.get("/{lead_id}/history")
def lead_history(lead_id: int, db: Session = Depends(get_db)) -> dict:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    drafts = db.query(Draft).filter(Draft.lead_id == lead_id).order_by(Draft.id).all()
    messages = db.query(Message).filter(Message.lead_id == lead_id).order_by(Message.id).all()
    from ..models import SendEvent

    sends = db.query(SendEvent).filter(SendEvent.lead_id == lead_id).order_by(SendEvent.id).all()
    return {
        "drafts": [
            {
                "id": d.id,
                "variant": d.variant,
                "channel": d.channel,
                "subject": d.subject,
                "body": d.body,
                "status": d.status,
                "model": d.model,
                "checks": d.checks,
                "fail_reason": d.fail_reason,
                "created_at": d.created_at,
                "reviewed_at": d.reviewed_at,
            }
            for d in drafts
        ],
        "messages": [
            {
                "id": m.id,
                "direction": m.direction,
                "channel": m.channel,
                "body": m.body[:2000],
                "sender": m.sender,
                "received_at": m.received_at,
            }
            for m in messages
        ],
        "sends": [
            {
                "id": s.id,
                "channel": s.channel,
                "status": s.status,
                "sent_at": s.sent_at,
                "error": s.error,
                "note": s.note,
            }
            for s in sends
        ],
    }


@router.patch("/{lead_id}", response_model=LeadDetailOut)
def patch_lead(lead_id: int, body: LeadPatch, db: Session = Depends(get_db)) -> LeadDetailOut:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    if body.stage is not None:
        lead.stage = body.stage
        lead.stage_updated_at = utcnow()
    if body.stage_notes is not None:
        lead.stage_notes = body.stage_notes
    if body.status is not None:
        lead.status = body.status
    if body.score is not None:
        lead.score = body.score
    lead.updated_at = utcnow()
    db.commit()
    db.refresh(lead)
    return LeadDetailOut.model_validate(lead, from_attributes=True)


@router.post("/bulk")
def bulk(body: BulkAction, db: Session = Depends(get_db)) -> dict:
    leads = db.query(Lead).filter(Lead.id.in_(body.ids)).all()
    if not leads:
        raise HTTPException(status_code=400, detail="No leads selected")
    changed = 0
    for lead in leads:
        if body.action == "never_contact":
            mark_suppressed(db, lead, reason="bulk never-contact", kind="person")
            changed += 1
        elif body.action == "suppress":
            mark_suppressed(db, lead, reason="bulk suppress", kind="domain")
            changed += 1
        elif body.action == "mark_duplicate" and lead.duplicate_of is None:
            lead.status = "duplicate"
            changed += 1
        elif body.action == "rescore":
            lead.status = "new"
            lead.score = None
            changed += 1
        elif body.action == "draft":
            if lead.status in ("qualified", "enriched"):
                lead.status = "enriched" if lead.status == "enriched" else lead.status
                changed += 1
    db.commit()
    if body.action == "rescore":
        from ..services import scoring

        scoring.score_new_leads(db)
    if body.action == "draft":
        from ..services import pipeline

        pipeline.run(db, stages=("draft", "self_check"))
    return {"changed": changed, "action": body.action}


@router.post("/dedupe")
def run_dedupe(db: Session = Depends(get_db)) -> dict:
    return dedupe_service.run_dedupe(db)


@router.post("", response_model=LeadDetailOut)
def manual_create(body: ManualLeadIn, db: Session = Depends(get_db)) -> LeadDetailOut:
    lead, outcome = upsert_lead(
        db,
        {
            "source": body.source,
            "title": body.title,
            "company": body.company,
            "url": body.url,
            "description": body.description,
            "raw_text": body.description,
            "location": body.location,
            "remote": body.remote,
            "employment_type": body.employment_type,
            "contact": body.contact,
        },
    )
    if outcome == "suppressed":
        raise HTTPException(status_code=409, detail="Contact is on the suppression list")
    if lead is None:
        raise HTTPException(status_code=400, detail="Could not create lead")
    return LeadDetailOut.model_validate(lead, from_attributes=True)


@router.post("/{lead_id}/tailor-resume")
def tailor_resume(lead_id: int, db: Session = Depends(get_db)) -> dict:
    """Rewrite/tailor the candidate's resume summary, skills, and bullets to match this JD."""
    from ..models import Profile
    from ..services import llm, resume as resume_service

    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    profile = db.get(Profile, 1)
    profile_skills = list(profile.skills or []) if profile else []
    about_me = (profile.about_me or "").strip() if profile else ""
    name = (profile.display_name or "Candidate").strip() if profile else "Candidate"

    jd_text = f"{lead.title}\n{lead.description}\n{lead.raw_text}".strip()
    jd_low = jd_text.lower()

    jd_tech = [t for t in resume_service.TECH_DICTIONARY if t.lower() in jd_low]
    profile_low = {s.lower() for s in profile_skills}
    matched_skills = [t for t in jd_tech if t.lower() in profile_low]
    missing_skills = [t for t in jd_tech if t.lower() not in profile_low]

    ready, _ = llm.provider_ready()
    if ready:
        try:
            system = (
                "You are an expert AI career coach performing a 4-part analysis for an SDE-1 / Full Stack Developer:\n"
                "1) Act as a senior recruiter with 10+ years of experience. Analyze the candidate's resume against the target Job Description (JD). "
                "Give a match_score out of 100, list the top 5 missing_keywords needed to pass the ATS filter, and list any red_flags.\n"
                "2) Rewrite the resume summary, prioritized skills_line, and 4-5 experience/project bullets to naturally include the JD keywords "
                "and remove red flags. Use the Google XYZ formula for EVERY bullet point: 'Accomplished [X] as measured by [Y] by doing [Z]'. "
                "Use ONLY factual companies, projects, and metrics from the candidate's profile (never invent employers or fake numbers).\n"
                "3) Act as an Applicant Tracking System (ATS) filter. Scan the rewritten resume and list ats_warnings (sections or formatting a bot "
                "could struggle to read and what to fix for 100% ATS compatibility).\n"
                "4) Act as the Hiring Manager for this SDE-1 role. Generate the 3 hardest technical interview_questions you would ask for this JD, "
                "each with an ideal_answer grounded in the candidate's actual technical background.\n\n"
                "Return strict JSON only matching this exact schema:\n"
                "{\n"
                '  "match_score": <integer 0-100>,\n'
                '  "top_missing_keywords": ["kw1", "kw2", "kw3", "kw4", "kw5"],\n'
                '  "red_flags": ["flag1", ...],\n'
                '  "summary": "<3-4 sentence tailored summary>",\n'
                '  "skills_line": "<comma-separated prioritized skills>",\n'
                '  "bullets": ["Accomplished ... as measured by ... by doing ...", ...],\n'
                '  "ats_audit": ["check1", "check2", ...],\n'
                '  "interview_qa": [{"question": "...", "ideal_answer": "..."}, ...]\n'
                "}"
            )
            user = (
                f"CANDIDATE ({name}):\n{about_me}\nSkills: {', '.join(profile_skills)}\n\n"
                f"TARGET JOB: {lead.title} at {lead.company}\nJD:\n{jd_text[:5500]}"
            )
            data, res = llm.complete_json(
                db, system=system, user=user, purpose="draft", model=None, max_tokens=2200, temperature=0.2
            )
            return {
                "lead_id": lead.id,
                "title": lead.title,
                "company": lead.company,
                "model": res.model,
                "match_score": int(data.get("match_score") or lead.score or 70),
                "matched_skills": matched_skills,
                "missing_skills": list(data.get("top_missing_keywords") or missing_skills)[:5],
                "red_flags": [str(r) for r in (data.get("red_flags") or [])],
                "summary": str(data.get("summary") or ""),
                "skills_line": str(data.get("skills_line") or ", ".join(matched_skills + profile_skills[:8])),
                "bullets": [str(b) for b in (data.get("bullets") or [])],
                "ats_audit": [str(a) for a in (data.get("ats_audit") or [])],
                "interview_qa": list(data.get("interview_qa") or [])[:3],
            }
        except Exception:
            pass

    # Deterministic, clean ATS-friendly fallback using Google XYZ structure
    prioritized = matched_skills + [s for s in profile_skills if s.lower() not in {m.lower() for m in matched_skills}]
    top_stack = ", ".join((matched_skills or prioritized)[:6])
    role_label = lead.title or "SDE-1"
    comp_label = lead.company or "your engineering team"
    top_missing = missing_skills[:5]
    summary = (
        f"Results-driven {role_label} candidate targeting {comp_label}. "
        f"Production experience delivering scalable web applications and REST APIs with {top_stack}. "
        "Accomplished 60% reduction in manual HR workflows and 40% faster SQL execution in enterprise systems."
    )
    bullets = [
        f"Accomplished a 60% reduction in HR processing effort across 3+ departments by engineering 4 HRMS modules (Exit, Payroll, Travel, Onboarding) using {top_stack}.",
        "Accomplished a 40% reduction in average SQL query execution time across transactional workflows by redesigning relational schemas, indexes, and stored procedures.",
        "Accomplished a 30% faster feature development cycle across enterprise modules by building a reusable component library of 10+ UI components and 15+ RESTful API integrations.",
        "Accomplished 5,000+ orders/min real-time throughput with zero data loss by architecting 5 Dockerized microservices with Kafka, PostgreSQL, and AWS EKS CI/CD pipelines.",
    ]
    ats_audit = [
        "Use single-column plain text without tables, text boxes, or multi-column layouts so ATS parsers read sections in order.",
        "Keep standard section headings: Summary, Technical Skills, Experience, Projects, Education.",
        "Avoid special bullet symbols or icons inside contact headers; separate phone, email, LinkedIn, and GitHub with plain pipes (|).",
        f"Mirror exact JD keywords ({', '.join(top_missing) if top_missing else top_stack}) naturally in Skills and Experience bullets.",
    ]
    interview_qa = [
        {
            "question": f"How did you achieve the 40% SQL query optimization in production, and how would you diagnose a slow query for {comp_label}?",
            "ideal_answer": "I analyzed execution plans to spot full-table scans on high-frequency payroll/vendor queries, added composite covering indexes on join/filter columns, and refactored N+1 queries into indexed stored procedures, cutting average latency by 40%.",
        },
        {
            "question": "Walk through how your ShopSmart microservices handled 5,000+ orders/min with zero data loss.",
            "ideal_answer": "I decoupled order, inventory, and notification services using Kafka topics with idempotent consumers, transactional outbox/ack guarantees, and containerized deployments on AWS EKS via Docker and Terraform.",
        },
        {
            "question": f"What trade-offs did you make when building reusable frontend components and integrating 15+ REST APIs for {role_label}-scale reliability?",
            "ideal_answer": "I standardized reactive form validation, typed API contracts, and shared UI primitives to cut cross-layer debugging by 25% and feature delivery time by 30%, while keeping state decoupled from presentation.",
        },
    ]
    return {
        "lead_id": lead.id,
        "title": lead.title,
        "company": lead.company,
        "model": "heuristic-xyz (add GEMINI_API_KEY or GROQ_API_KEY in .env for live AI)",
        "match_score": lead.score or 65,
        "matched_skills": matched_skills,
        "missing_skills": top_missing,
        "red_flags": [
            "Ensure experience dates and internship-to-FTE conversion are clearly formatted (YYYY-MM) for ATS parsers.",
            f"Include missing JD terms where truthful: {', '.join(top_missing)}" if top_missing else "Strong keyword overlap with JD.",
        ],
        "summary": summary,
        "skills_line": ", ".join(prioritized[:16]),
        "bullets": bullets,
        "ats_audit": ats_audit,
        "interview_qa": interview_qa,
    }
