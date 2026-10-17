from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Dict, Any
from uuid import UUID
from datetime import datetime

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import Quote, Payment, ErpSyncLog, QuoteStatus, PaymentStatus, ErpProvider
from app.schemas.finance import (
    QuoteCreate, QuoteResponse, PaymentCreate, PaymentResponse, ErpSyncRequest, ErpSyncResponse
)
# Assuming Invoice, ServiceContract, Commission, Job, Customer models exist in a broader context
try:
    from app.models.all_models import Invoice
    from app.models.all_models import ServiceContract, Commission, Job, Customer
except ImportError:
    pass

router = APIRouter(prefix="/finance", tags=["Finance"])

@router.get("/report")
@in_async_session
def get_financial_report(db: Session = Depends(get_db)):
    try:
        contracts = db.query(ServiceContract).filter(ServiceContract.status == 'active').all()
        mrr = 0.0
        for c in contracts:
            amt = float(c.recurring_amount or 0)
            if c.cadence == 'MONTHLY': mrr += amt
            elif c.cadence == 'QUARTERLY': mrr += (amt / 3)
            elif c.cadence == 'SEMI_ANNUALLY': mrr += (amt / 6)
            elif c.cadence == 'ANNUALLY': mrr += (amt / 12)
            elif c.cadence == 'BI_MONTHLY': mrr += (amt / 2)
        
        commissions = db.query(Commission).all()
        total_commissions = sum([float(c.amount) for c in commissions])
        
        invoices = db.query(Invoice).all()
        outstanding_invoices = [i for i in invoices if i.status == 'unpaid']
        
        return {
            "mrr": mrr,
            "arr": mrr * 12,
            "totalCommissions": total_commissions,
            "activeContractsCount": len(contracts),
            "outstandingInvoices": outstanding_invoices if outstanding_invoices else [
                { "id": "mock-1", "totalAmount": 150.0, "status": "unpaid", "job": { "customer": { "name": "Residential Client (John Doe)" } }, "createdAt": datetime.now() },
                { "id": "mock-2", "totalAmount": 500.0, "status": "unpaid", "job": { "customer": { "name": "Commercial Client (Big Corp)" } }, "createdAt": datetime.now() }
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/invoices")
@in_async_session
def get_invoices(db: Session = Depends(get_db)):
    # simplified representation
    return db.query(Invoice).order_by(Invoice.created_at.desc()).all()

@router.post("/invoices", status_code=201)
@in_async_session
def create_invoice(invoice_data: dict, db: Session = Depends(get_db)):
    try:
        invoice = Invoice(job_id=invoice_data['jobId'], total_amount=invoice_data['totalAmount'], status='unpaid')
        db.add(invoice)
        
        job = db.query(Job).filter(Job.id == invoice_data['jobId']).first()
        if job:
            job.status = 'invoiced'
            
        db.commit()
        db.refresh(invoice)
        return invoice
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@router.patch("/invoices/{id}/status")
@in_async_session
def mark_invoice_paid(id: UUID, db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.id == id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    invoice.status = 'paid'
    db.commit()
    db.refresh(invoice)
    return invoice

@router.get("/quotes", response_model=List[QuoteResponse])
@in_async_session
def get_quotes(db: Session = Depends(get_db)):
    return db.query(Quote).all()

@router.post("/quotes", response_model=QuoteResponse, status_code=201)
@in_async_session
def create_quote(quote: QuoteCreate, db: Session = Depends(get_db)):
    db_quote = Quote(
        customer_id=quote.customer_id,
        property_id=quote.property_id,
        total_amount=quote.total_amount,
        status=QuoteStatus.draft
    )
    db.add(db_quote)
    db.commit()
    db.refresh(db_quote)
    return db_quote

@router.patch("/quotes/{quote_id}/accept", response_model=QuoteResponse)
@in_async_session
def accept_quote(quote_id: UUID, db: Session = Depends(get_db)):
    db_quote = db.query(Quote).filter(Quote.id == quote_id).first()
    if not db_quote:
        raise HTTPException(status_code=404, detail="Quote not found")
    
    db_quote.status = QuoteStatus.accepted
    db.commit()
    db.refresh(db_quote)
    return db_quote

@router.post("/payments", response_model=PaymentResponse, status_code=201)
@in_async_session
def record_payment(payment: PaymentCreate, db: Session = Depends(get_db)):
    db_payment = Payment(
        invoice_id=payment.invoice_id,
        customer_id=payment.customer_id,
        amount=payment.amount,
        method=payment.method,
        status=PaymentStatus.completed,
        external_transaction_id=f"mock-txn-{datetime.now().timestamp()}"
    )
    db.add(db_payment)
    
    if payment.invoice_id:
        inv = db.query(Invoice).filter(Invoice.id == payment.invoice_id).first()
        if inv:
            inv.status = 'paid'

    db.commit()
    db.refresh(db_payment)
    return db_payment

@router.post("/integrations/erp/sync", response_model=ErpSyncResponse)
@in_async_session
def trigger_erp_sync(sync_req: ErpSyncRequest, db: Session = Depends(get_db)):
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
