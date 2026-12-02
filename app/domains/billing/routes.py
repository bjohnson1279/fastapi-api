from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Dict, Any
from uuid import UUID
from datetime import datetime

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import Quote as DbQuote, Payment as DbPayment, ErpSyncLog, QuoteStatus, PaymentStatus, ErpProvider, Invoice as DbInvoice
from app.schemas.finance import (
    QuoteCreate, QuoteResponse, PaymentCreate, PaymentResponse, ErpSyncRequest, ErpSyncResponse
)
from app.infrastructure.billing.sqlalchemy_repositories import (
    SqlAlchemyQuoteRepository,
    SqlAlchemyInvoiceRepository,
    SqlAlchemyPaymentRepository
)
from app.application.billing.use_cases import (
    AcceptQuoteUseCase,
    RecordPaymentUseCase,
    GetFinancialReportUseCase
)

router = APIRouter(prefix="/finance", tags=["Finance"])

@router.get("/report")
@in_async_session
def get_financial_report(db: Session = Depends(get_db)):
    try:
        use_case = GetFinancialReportUseCase(db)
        return use_case.execute()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/invoices")
@in_async_session
def get_invoices(db: Session = Depends(get_db)):
    return db.query(DbInvoice).order_by(DbInvoice.created_at.desc()).all()

@router.post("/invoices", status_code=201)
@in_async_session
def create_invoice(invoice_data: dict, db: Session = Depends(get_db)):
    try:
        invoice = DbInvoice(job_id=invoice_data['jobId'], total_amount=invoice_data['totalAmount'], status='unpaid')
        db.add(invoice)
        from app.models.all_models import Job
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
    invoice = db.query(DbInvoice).filter(DbInvoice.id == id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    invoice.status = 'paid'
    db.commit()
    db.refresh(invoice)
    return invoice

@router.get("/quotes", response_model=List[QuoteResponse])
@in_async_session
def get_quotes(db: Session = Depends(get_db)):
    return db.query(DbQuote).all()

@router.post("/quotes", response_model=QuoteResponse, status_code=201)
@in_async_session
def create_quote(quote: QuoteCreate, db: Session = Depends(get_db)):
    db_quote = DbQuote(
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
async def accept_quote(quote_id: UUID, db: Session = Depends(get_db)):
    try:
        quote_repo = SqlAlchemyQuoteRepository(db)
        use_case = AcceptQuoteUseCase(quote_repo, db)
        result = await use_case.execute(str(quote_id))
        return db.query(DbQuote).filter(DbQuote.id == quote_id).first()
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/payments", response_model=PaymentResponse, status_code=201)
@in_async_session
async def record_payment(payment: PaymentCreate, db: Session = Depends(get_db)):
    try:
        invoice_repo = SqlAlchemyInvoiceRepository(db)
        payment_repo = SqlAlchemyPaymentRepository(db)
        use_case = RecordPaymentUseCase(invoice_repo, payment_repo)
        payment_dto = await use_case.execute(
            customer_id=str(payment.customer_id),
            amount=payment.amount,
            method=payment.method,
            invoice_id=str(payment.invoice_id) if payment.invoice_id else None
        )
        return db.query(DbPayment).filter(DbPayment.id == payment_dto["id"]).first()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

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
