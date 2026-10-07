from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.core.database import get_db
from app.models.all_models import ServiceContract, ContractCadence, Commission, Job, JobStatus, Technician, User, Invoice, Payment, Customer
from fastapi.responses import StreamingResponse
import io
import csv
from reportlab.pdfgen import canvas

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


@router.get("/labor-costs")
async def get_labor_costs(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(
            Technician.id,
            User.email,
            func.sum(Job.on_site_time_minutes).label("total_on_site_minutes"),
            func.sum(Job.drive_time_minutes).label("total_drive_minutes"),
            func.count(Job.id).label("jobs_count")
        )
        .join(User, Technician.user_id == User.id)
        .join(Job, Job.technician_id == Technician.id)
        .where(Job.status == JobStatus.completed)
        .where(Job.on_site_time_minutes.isnot(None))
        .group_by(Technician.id, User.email)
    )
    
    labor_analytics = []
    for row in result.all():
        labor_analytics.append({
            "technician": row[1],
            "totalOnSiteMinutes": int(row[2] or 0),
            "totalDriveMinutes": int(row[3] or 0),
            "jobsCount": int(row[4] or 0)
        })
    return labor_analytics


@router.get("/reports/export")
async def export_report(format: str = 'csv', type: str = 'revenue', db: AsyncSession = Depends(get_db)):
    from app.models.all_models import ChemicalApplicationLog, InventoryItem
    data = []
    
    if type == 'productivity':
        result = await db.execute(
            select(Job, Technician, User)
            .join(Technician, Job.technician_id == Technician.id)
            .join(User, Technician.user_id == User.id)
            .where(Job.status == JobStatus.completed)
        )
        stats = {}
        for row in result.all():
            job, tech, user = row
            email = user.email
            if email not in stats:
                stats[email] = {"Technician": email, "Completed": 0, "TotalOnSiteMinutes": 0}
            stats[email]["Completed"] += 1
            stats[email]["TotalOnSiteMinutes"] += job.on_site_time_minutes or 0
        data = list(stats.values())

    elif type == 'revenue':
        result = await db.execute(
            select(Invoice, Job, Customer)
            .outerjoin(Job, Invoice.job_id == Job.id)
            .outerjoin(Customer, Job.customer_id == Customer.id)
        )
        for row in result.all():
            inv, job, cust = row
            data.append({
                "InvoiceID": str(inv.id),
                "Status": inv.status,
                "Customer": cust.name if cust else 'Unknown',
                "Amount": float(inv.total_amount)
            })

    elif type == 'chemicals':
        result = await db.execute(
            select(ChemicalApplicationLog, InventoryItem, Job, Customer)
            .outerjoin(InventoryItem, ChemicalApplicationLog.inventory_item_id == InventoryItem.id)
            .outerjoin(Job, ChemicalApplicationLog.job_id == Job.id)
            .outerjoin(Customer, Job.customer_id == Customer.id)
        )
        for row in result.all():
            log, item, job, cust = row
            data.append({
                "Chemical": item.name if item else log.chemical_name,
                "Quantity": float(log.quantity_used),
                "Unit": log.unit,
                "Customer": cust.name if cust else 'Unknown'
            })
    else:
        return {"error": "Unsupported report type. Use revenue, productivity, or chemicals."}

    if not data:
        data = [{"Message": "No data available for this report type."}]

    if format == 'csv':
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)
        
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={type}-report.csv"}
        )
        
    elif format == 'pdf':
        output = io.BytesIO()
        p = canvas.Canvas(output)
        p.setFont("Helvetica-Bold", 20)
        p.drawString(100, 800, f"{type.upper()} REPORT")
        
        p.setFont("Helvetica", 10)
        y = 750
        for item in data:
            import json
            text = json.dumps(item)
            p.drawString(100, y, text[:120])
            y -= 20
            if y < 50:
                p.showPage()
                p.setFont("Helvetica", 10)
                y = 800
                
        p.save()
        output.seek(0)
        return StreamingResponse(
            output,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={type}-report.pdf"}
        )
    
    return {"error": "Unsupported format"}
