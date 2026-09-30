from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.core.database import get_db
from app.models.all_models import ServiceContract, ContractCadence, Commission, Job, JobStatus, Technician, User, Invoice, Payment

router = APIRouter()

CADENCE_MULTIPLIERS = {
    ContractCadence.MONTHLY: 1,
    ContractCadence.BI_MONTHLY: 0.5,
    ContractCadence.QUARTERLY: 1/3,
    ContractCadence.SEMI_ANNUALLY: 1/6,
    ContractCadence.ANNUALLY: 1/12,
    ContractCadence.ONE_TIME: 0,
}


@router.get("/dashboard")
async def get_dashboard_analytics(db: AsyncSession = Depends(get_db)):
    # MRR & ARR
    contracts_result = await db.execute(
        select(ServiceContract).where(ServiceContract.status == 'active')
    )
    contracts = contracts_result.scalars().all()
    mrr = sum(
        float(c.recurring_amount or 0) * CADENCE_MULTIPLIERS.get(c.cadence, 0)
        for c in contracts
    )
    arr = mrr * 12

    # Total Commissions
    comm_result = await db.execute(
        select(func.coalesce(func.sum(Commission.amount), 0)).where(Commission.is_clawed_back == False)
    )
    total_commissions = float(comm_result.scalar() or 0)

    # Paid Revenue
    paid_result = await db.execute(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(Invoice.status == 'paid')
    )
    paid_revenue = float(paid_result.scalar() or 0)

    # Tech Leaderboard (top 5 by completed jobs)
    tech_result = await db.execute(
        select(
            Technician.id,
            User.email,
            func.count(Job.id).label('completed_jobs')
        ).join(User, Technician.user_id == User.id)
        .outerjoin(Job, (Job.technician_id == Technician.id) & (Job.status == JobStatus.completed))
        .group_by(Technician.id, User.email)
        .order_by(func.count(Job.id).desc())
        .limit(5)
    )
    tech_leaderboard = [
        {"technicianId": str(r[0]), "email": r[1], "completedJobs": r[2]}
        for r in tech_result.all()
    ]

    # Sales Leaderboard (top 5 by commission revenue)
    sales_result = await db.execute(
        select(
            User.id,
            User.email,
            func.coalesce(func.sum(Commission.amount), 0).label('total_revenue')
        ).join(Commission, Commission.sales_rep_id == User.id)
        .where(Commission.is_clawed_back == False)
        .group_by(User.id, User.email)
        .order_by(func.sum(Commission.amount).desc())
        .limit(5)
    )
    sales_leaderboard = [
        {"salesRepId": str(r[0]), "email": r[1], "totalRevenue": float(r[2])}
        for r in sales_result.all()
    ]

    return {
        "mrr": round(mrr, 2),
        "arr": round(arr, 2),
        "activeContracts": len(contracts),
        "totalCommissions": round(total_commissions, 2),
        "paidRevenue": round(paid_revenue, 2),
        "techLeaderboard": tech_leaderboard,
        "salesLeaderboard": sales_leaderboard,
    }


from app.domains.analytics.pest_risk_service import PestRiskService
from app.domains.analytics.climate_service import ClimateService
import uuid


@router.get("/pest-risk/climate")
async def get_pest_risk_climate(lat: float = 39.7817, lng: float = -89.6501):
    climate = await ClimateService.get_climate_data(lat, lng)
    return climate


@router.get("/pest-risk/heatmap")
async def get_pest_risk_heatmap(db: AsyncSession = Depends(get_db)):
    default_tenant_id = uuid.UUID("3fa85f64-5717-4562-b3fc-2c963f66afa6")
    points = await PestRiskService.get_heatmap_data(default_tenant_id, db)
    return points


@router.get("/pest-risk/{property_id}")
async def get_property_pest_risk(property_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    default_tenant_id = uuid.UUID("3fa85f64-5717-4562-b3fc-2c963f66afa6")
    prediction = await PestRiskService.calculate_property_risk(property_id, default_tenant_id, db)
    return prediction


@router.post("/pest-risk/recalculate")
async def recalculate_pest_risks(db: AsyncSession = Depends(get_db)):
    default_tenant_id = uuid.UUID("3fa85f64-5717-4562-b3fc-2c963f66afa6")
    points = await PestRiskService.get_heatmap_data(default_tenant_id, db)
    return {"success": True, "count": len(points), "records": points}

