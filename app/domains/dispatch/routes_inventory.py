from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional, Dict, Any
from uuid import UUID
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import InventoryItem, PurchaseOrder, ChemicalApplicationLog, Job, Technician
from app.schemas.inventory import InventoryItemCreate, InventoryItem as InventoryItemSchema

router = APIRouter()

def get_current_tenant_id():
    return current_tenant_id()

@router.get("/items", response_model=List[InventoryItemSchema])
@in_async_session
def read_inventory_items(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    items = db.query(InventoryItem).offset(skip).limit(limit).all()
    return items

@router.post("/items", response_model=InventoryItemSchema, status_code=201)
@in_async_session
def create_inventory_item(item: InventoryItemCreate, db: Session = Depends(get_db)):
    db_item = InventoryItem(**item.dict(), tenant_id=get_current_tenant_id())
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item

@router.patch("/items/{id}/quantity")
@in_async_session
def update_inventory_quantity(id: UUID, payload: dict, db: Session = Depends(get_db)):
    delta = int(payload.get("quantityDelta", 0))
    item = db.query(InventoryItem).filter(InventoryItem.id == id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    item.quantity += delta
    db.commit()
    db.refresh(item)
    return item

@router.get("/orders")
@router.get("/purchase-orders")
@in_async_session
def get_purchase_orders(db: Session = Depends(get_db)):
    return db.query(PurchaseOrder).order_by(PurchaseOrder.created_at.desc()).all()

@router.post("/orders", status_code=201)
@router.post("/purchase-orders", status_code=201)
@in_async_session
def create_purchase_order(payload: dict, db: Session = Depends(get_db)):
    po = PurchaseOrder(
        tenant_id=get_current_tenant_id(),
        item_id=payload["itemId"],
        quantity=int(payload["quantity"]),
        status=payload.get("status", "draft")
    )
    db.add(po)
    db.commit()
    db.refresh(po)
    return po

def _chemical_log_out(log) -> Dict[str, Any]:
    return {
        "id": str(log.id),
        "jobId": str(log.job_id),
        "technicianId": str(log.technician_id),
        "inventoryItemId": str(log.inventory_item_id) if log.inventory_item_id else None,
        "chemicalName": log.chemical_name,
        "epaRegistrationNo": log.epa_registration_no,
        "quantityUsed": float(log.quantity_used) if log.quantity_used is not None else None,
        "unit": log.unit,
        "targetPests": log.target_pests,
        "weatherConditions": log.weather_conditions,
        "photoUrl": log.photo_url,
        "appliedAt": log.applied_at.isoformat() if log.applied_at else None,
    }

@router.get("/chemical-logs")
@in_async_session
def list_chemical_logs(
    jobId: Optional[UUID] = Query(None),
    technicianId: Optional[UUID] = Query(None),
    db: Session = Depends(get_db),
):
    """Chemical applications of the caller's tenant (a log belongs to the tenant of its job)."""
    query = db.query(ChemicalApplicationLog).filter(
        ChemicalApplicationLog.job.has(Job.tenant_id == get_current_tenant_id())
    )
    if jobId:
        query = query.filter(ChemicalApplicationLog.job_id == jobId)
    if technicianId:
        query = query.filter(ChemicalApplicationLog.technician_id == technicianId)
    return [_chemical_log_out(log) for log in query.order_by(ChemicalApplicationLog.applied_at.desc()).all()]

# Chemical Application Tracking & Inventory Deduction
@router.post("/chemical-logs", status_code=201)
@in_async_session
def record_chemical_application(payload: dict, db: Session = Depends(get_db)):
    try:
        job_id = payload.get("jobId")
        technician_id = payload.get("technicianId")
        chemical_name = payload.get("chemicalName")
        quantity_used = float(payload.get("quantityUsed", 0))
        unit = payload.get("unit")
        target_pests = payload.get("targetPests", [])
        weather_conditions = payload.get("weatherConditions")
        photo_url = payload.get("photoUrl")
        inventory_item_id = payload.get("inventoryItemId")
        epa_registration_no = payload.get("epaRegistrationNo")

        if not job_id or not technician_id or not chemical_name or not unit:
            raise HTTPException(status_code=400, detail="Missing required chemical log fields")

        chem_log = ChemicalApplicationLog(
            job_id=job_id,
            technician_id=technician_id,
            chemical_name=chemical_name,
            quantity_used=Decimal(str(quantity_used)),
            unit=unit,
            target_pests=target_pests,
            weather_conditions=weather_conditions,
            photo_url=photo_url,
            inventory_item_id=inventory_item_id if inventory_item_id else None,
            epa_registration_no=epa_registration_no,
            applied_at=datetime.utcnow()
        )
        db.add(chem_log)

        # Auto-Deduct Inventory
        target_item = None
        if inventory_item_id:
            target_item = db.query(InventoryItem).filter(InventoryItem.id == inventory_item_id).first()
        elif chemical_name:
            target_item = db.query(InventoryItem).filter(InventoryItem.name.ilike(chemical_name)).first()

        auto_po_created = False
        updated_inventory = None

        if target_item:
            deduct_amount = max(1, round(quantity_used))
            target_item.quantity -= deduct_amount
            updated_inventory = {
                "id": str(target_item.id),
                "name": target_item.name,
                "quantity": target_item.quantity,
                "minimumThreshold": target_item.minimum_threshold
            }

            # Check low-stock threshold
            if target_item.quantity <= target_item.minimum_threshold:
                existing_draft = db.query(PurchaseOrder).filter(
                    PurchaseOrder.item_id == target_item.id,
                    PurchaseOrder.status == 'draft'
                ).first()

                if not existing_draft:
                    reorder_qty = max(target_item.minimum_threshold * 2, 20)
                    auto_po = PurchaseOrder(
                        tenant_id=target_item.tenant_id,
                        item_id=target_item.id,
                        quantity=reorder_qty,
                        status='draft',
                        expected_delivery_date=(datetime.utcnow() + timedelta(days=7)).date()
                    )
                    db.add(auto_po)
                    auto_po_created = True

        db.commit()
        db.refresh(chem_log)

        return {
            "chemicalLog": {
                "id": str(chem_log.id),
                "jobId": str(chem_log.job_id),
                "chemicalName": chem_log.chemical_name,
                "quantityUsed": float(chem_log.quantity_used),
                "unit": chem_log.unit,
                "epaRegistrationNo": chem_log.epa_registration_no,
                "appliedAt": chem_log.applied_at.isoformat() if chem_log.applied_at else None
            },
            "updatedInventory": updated_inventory,
            "autoPoCreated": auto_po_created
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

# EPA Compliance Report
@router.get("/epa-report")
@in_async_session
def get_epa_compliance_report(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    try:
        query = db.query(ChemicalApplicationLog).options(
            joinedload(ChemicalApplicationLog.job),
            joinedload(ChemicalApplicationLog.technician),
            joinedload(ChemicalApplicationLog.inventory_item)
        )

        if start_date:
            query = query.filter(ChemicalApplicationLog.applied_at >= datetime.fromisoformat(start_date))
        if end_date:
            query = query.filter(ChemicalApplicationLog.applied_at <= datetime.fromisoformat(end_date))

        logs = query.order_by(ChemicalApplicationLog.applied_at.desc()).all()

        summary_map: Dict[str, Dict[str, Any]] = {}
        log_items = []

        for log in logs:
            key = f"{log.chemical_name}__{log.epa_registration_no or 'N/A'}"
            if key not in summary_map:
                summary_map[key] = {
                    "chemicalName": log.chemical_name,
                    "epaRegistrationNo": log.epa_registration_no or "N/A",
                    "totalQuantityUsed": 0.0,
                    "unit": log.unit,
                    "applicationCount": 0,
                    "targetPests": set()
                }

            summary_map[key]["totalQuantityUsed"] += float(log.quantity_used)
            summary_map[key]["applicationCount"] += 1

            if isinstance(log.target_pests, list):
                for pest in log.target_pests:
                    summary_map[key]["targetPests"].add(str(pest))

            log_items.append({
                "id": str(log.id),
                "jobId": str(log.job_id),
                "technicianId": str(log.technician_id),
                "chemicalName": log.chemical_name,
                "quantityUsed": float(log.quantity_used),
                "unit": log.unit,
                "targetPests": log.target_pests,
                "epaRegistrationNo": log.epa_registration_no,
                "appliedAt": log.applied_at.isoformat() if log.applied_at else None,
                "photoUrl": log.photo_url
            })

        summary = [
            {
                "chemicalName": s["chemicalName"],
                "epaRegistrationNo": s["epaRegistrationNo"],
                "totalQuantityUsed": round(s["totalQuantityUsed"], 2),
                "unit": s["unit"],
                "applicationCount": s["applicationCount"],
                "targetPests": list(s["targetPests"])
            }
            for s in summary_map.values()
        ]

        return {
            "reportPeriod": {"startDate": start_date, "endDate": end_date},
            "totalApplications": len(logs),
            "chemicalSummary": summary,
            "logs": log_items
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
