from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone
import uuid
import os
import asyncio
from reportlab.pdfgen import canvas

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import ServiceAgreement
from app.application.sales.use_cases import GenerateAgreementUseCase, SignAgreementUseCase

router = APIRouter(prefix="/agreements", tags=["Agreements"])


@router.post("/")
@in_async_session
async def generate_agreement(
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    property_id: uuid.UUID,
    cadence: str,
    start_date: datetime,
    recurring_amount: float,
    db: Session = Depends(get_db)
):
    use_case = GenerateAgreementUseCase(db)
    tenant = str(tenant_id) if tenant_id else current_tenant_id()
    agreement = await use_case.execute(
        tenant_id=tenant,
        customer_id=str(customer_id),
        property_id=str(property_id),
        cadence=cadence,
        recurring_amount=recurring_amount,
        start_date=start_date
    )
    return db.query(ServiceAgreement).filter(ServiceAgreement.id == agreement.id).first()


@router.post("/{agreement_id}/sign")
@in_async_session
async def sign_agreement(agreement_id: uuid.UUID, signature_data: dict, db: Session = Depends(get_db)):
    use_case = SignAgreementUseCase(db)
    try:
        sig_str = signature_data.get("signatureSvg", signature_data.get("data", str(signature_data)))
        name = signature_data.get("name")
        res = await use_case.execute(str(agreement_id), sig_str, name)
        
        # PDF generation
        os.makedirs("storage/pdfs", exist_ok=True)
        pdf_path = f"storage/pdfs/{agreement_id}.pdf"
        c = canvas.Canvas(pdf_path)
        c.drawString(100, 750, f"Service Agreement: {agreement_id}")
        c.drawString(100, 710, f"Signed By: {name or 'Unknown'}")
        c.save()

        db_ag = db.query(ServiceAgreement).filter(ServiceAgreement.id == agreement_id).first()
        if db_ag:
            db_ag.pdf_path = pdf_path
            db.commit()

        return {"message": "Agreement signed and processed", "agreement_id": str(agreement_id), "contract_id": res["contractId"]}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{agreement_id}/download")
@in_async_session
def download_agreement(agreement_id: uuid.UUID, db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse
    agreement = db.query(ServiceAgreement).filter(ServiceAgreement.id == agreement_id).first()
    if not agreement or not agreement.pdf_path or not os.path.exists(agreement.pdf_path):
        raise HTTPException(status_code=404, detail="PDF not found")
    return FileResponse(agreement.pdf_path, media_type='application/pdf', filename=f"agreement_{agreement_id}.pdf")
