from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from app.core.database import get_db
import json
from datetime import datetime, timedelta

router = APIRouter()

@router.get("/")
async def list_surveys(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("""
        SELECT s.id, s.customer_id, s.job_id, s.technician_id, s.status, s.sent_at, s.expires_at,
               sr.nps_score, sr.comments, sr.responded_at,
               c.name as customer_name
        FROM surveys s
        LEFT JOIN survey_responses sr ON sr.survey_id = s.id
        LEFT JOIN customers c ON c.id = s.customer_id
        ORDER BY s.sent_at DESC LIMIT 100
    """))
    rows = result.mappings().all()
    return [dict(r) for r in rows]

@router.get("/nps-dashboard")
async def nps_dashboard(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("SELECT nps_score FROM survey_responses WHERE nps_score IS NOT NULL"))
    scores = [row[0] for row in result.fetchall()]
    total = len(scores)
    promoters = len([s for s in scores if s >= 9])
    passives = len([s for s in scores if 7 <= s <= 8])
    detractors = len([s for s in scores if s <= 6])
    nps = round(((promoters - detractors) / total) * 100) if total > 0 else 0
    avg = round(sum(scores) / total, 1) if total > 0 else 0.0
    return {"npsScore": nps, "avgScore": avg, "total": total, "promoters": promoters, "passives": passives, "detractors": detractors}

@router.get("/{survey_id}")
async def get_survey(survey_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("SELECT s.*, sr.nps_score, sr.comments, sr.responded_at FROM surveys s LEFT JOIN survey_responses sr ON sr.survey_id = s.id WHERE s.id = :sid"), {"sid": survey_id})
    row = result.mappings().first()
    if not row:
        return {"error": "Survey not found"}, 404
    return dict(row)

@router.post("/")
async def create_survey(data: dict, db: AsyncSession = Depends(get_db)):
    expires = datetime.utcnow() + timedelta(days=7)
    await db.execute(text("""
        INSERT INTO surveys (id, tenant_id, customer_id, job_id, technician_id, status, expires_at)
        VALUES (gen_random_uuid(), :tenant_id, :customer_id, :job_id, :tech_id, 'sent', :expires)
    """), {"tenant_id": data["tenantId"], "customer_id": data["customerId"], "job_id": data.get("jobId"), "tech_id": data.get("technicianId"), "expires": expires})
    await db.commit()
    return {"status": "created"}

@router.post("/{survey_id}/respond")
async def submit_response(survey_id: str, data: dict, db: AsyncSession = Depends(get_db)):
    nps = data.get("npsScore")
    comments = data.get("comments", "")
    if nps is None or nps < 0 or nps > 10:
        return {"error": "NPS score must be between 0 and 10"}, 400
    await db.execute(text("""
        INSERT INTO survey_responses (id, survey_id, nps_score, comments)
        VALUES (gen_random_uuid(), :sid, :nps, :comments)
    """), {"sid": survey_id, "nps": nps, "comments": comments})
    await db.execute(text("UPDATE surveys SET status = 'completed' WHERE id = :sid"), {"sid": survey_id})
    await db.commit()
    return {"status": "submitted"}
