from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import select
from datetime import datetime, timezone
import uuid
import os
from reportlab.pdfgen import canvas

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import ServiceAgreement, ServiceContract, Job, ContractCadence, JobStatus

router = APIRouter(prefix="/agreements", tags=["Agreements"])

@router.post("/")
@in_async_session
def generate_agreement(tenant_id: uuid.UUID, customer_id: uuid.UUID, property_id: uuid.UUID, cadence: str, start_date: datetime, recurring_amount: float, db: Session = Depends(get_db)):
    agreement = ServiceAgreement(
        tenant_id=uuid.UUID(current_tenant_id()),
        customer_id=customer_id,
        property_id=property_id,
        cadence=cadence,
        start_date=start_date,
        recurring_amount=recurring_amount,
        status='draft'
    )
    db.add(agreement)
    db.commit()
    db.refresh(agreement)
    return agreement

@router.post("/{agreement_id}/sign")
@in_async_session
def sign_agreement(agreement_id: uuid.UUID, signature_data: dict, db: Session = Depends(get_db)):
    agreement = db.query(ServiceAgreement).filter(ServiceAgreement.id == agreement_id).first()
    if not agreement:
        raise HTTPException(status_code=404, detail="Agreement not found")
    
    agreement.signature_data = signature_data
    agreement.status = 'signed'
    agreement.signed_at = datetime.now(timezone.utc)
    
    # Generate PDF
    os.makedirs("storage/pdfs", exist_ok=True)
    pdf_path = f"storage/pdfs/{agreement.id}.pdf"
    c = canvas.Canvas(pdf_path)
    c.drawString(100, 750, f"Service Agreement: {agreement.id}")
    c.drawString(100, 730, f"Customer ID: {agreement.customer_id}")
    c.drawString(100, 710, f"Signed By: {signature_data.get('name', 'Unknown')}")
    c.save()
    agreement.pdf_path = pdf_path
    
    # Auto-create contract
    contract = ServiceContract(
        tenant_id=agreement.tenant_id,
        customer_id=agreement.customer_id,
        property_id=agreement.property_id,
        cadence=agreement.cadence,
        start_date=agreement.start_date,
        recurring_amount=agreement.recurring_amount,
        status='active'
    )
    db.add(contract)
    db.flush()
    
    # Auto-create first job
    job = Job(
        tenant_id=agreement.tenant_id,
        customer_id=agreement.customer_id,
        property_id=agreement.property_id,
        contract_id=contract.id,
        status=JobStatus.draft
    )
    db.add(job)
    
    db.commit()
    db.refresh(agreement)
    return {"message": "Agreement signed and processed", "agreement_id": agreement.id}

@router.get("/{agreement_id}/download")
@in_async_session
def download_agreement(agreement_id: uuid.UUID, db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse
    agreement = db.query(ServiceAgreement).filter(ServiceAgreement.id == agreement_id).first()
    if not agreement or not agreement.pdf_path or not os.path.exists(agreement.pdf_path):
        raise HTTPException(status_code=404, detail="PDF not found")
    return FileResponse(agreement.pdf_path, media_type='application/pdf', filename=f"agreement_{agreement_id}.pdf")
