from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from uuid import UUID

from app.core.database import get_db
from app.models.finance import Quote, Payment, ErpSyncLog, QuoteStatus, PaymentStatus, ErpProvider
from app.schemas.finance import (
    QuoteCreate, QuoteResponse, PaymentCreate, PaymentResponse, ErpSyncRequest, ErpSyncResponse
)

router = APIRouter(prefix="/finance", tags=["Finance"])

@router.get("/quotes", response_model=List[QuoteResponse])
def get_quotes(db: Session = Depends(get_db)):
    return db.query(Quote).all()

@router.post("/quotes", response_model=QuoteResponse, status_code=201)
def create_quote(quote: QuoteCreate, db: Session = Depends(get_db)):
    db_quote = Quote(
        customer_id=quote.customer_id,
        property_id=quote.property_id,
        total_amount=quote.total_amount
    )
    db.add(db_quote)
    db.commit()
    db.refresh(db_quote)
    return db_quote

@router.patch("/quotes/{quote_id}/accept", response_model=QuoteResponse)
def accept_quote(quote_id: UUID, db: Session = Depends(get_db)):
    db_quote = db.query(Quote).filter(Quote.id == quote_id).first()
    if not db_quote:
        raise HTTPException(status_code=404, detail="Quote not found")
    
    db_quote.status = QuoteStatus.accepted
    db.commit()
    db.refresh(db_quote)
    return db_quote

@router.post("/payments", response_model=PaymentResponse, status_code=201)
def record_payment(payment: PaymentCreate, db: Session = Depends(get_db)):
    db_payment = Payment(
        invoice_id=payment.invoice_id,
        customer_id=payment.customer_id,
        amount=payment.amount,
        method=payment.method,
        status=PaymentStatus.completed,
        external_transaction_id="mock_tx_123"
    )
    db.add(db_payment)
    db.commit()
    db.refresh(db_payment)
    return db_payment

@router.post("/integrations/erp/sync", response_model=ErpSyncResponse)
def trigger_erp_sync(sync_req: ErpSyncRequest, db: Session = Depends(get_db)):
    # Mock Quickbooks Sync Logic
    db_log = ErpSyncLog(
        provider=ErpProvider[sync_req.provider],
        resource_type=sync_req.resource_type,
        resource_id=sync_req.resource_id,
        status="success"
    )
    db.add(db_log)
    db.commit()
    db.refresh(db_log)
    return db_log
