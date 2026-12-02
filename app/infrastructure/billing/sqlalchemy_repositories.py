from typing import List, Optional
from sqlalchemy.orm import Session
from app.domain.billing.money import Money
from app.domain.billing.quote import Quote
from app.domain.billing.invoice import Invoice
from app.domain.billing.payment import Payment
from app.domain.billing.repositories import IQuoteRepository, IInvoiceRepository, IPaymentRepository
from app.models.all_models import Quote as DbQuote, Invoice as DbInvoice, Payment as DbPayment


class SqlAlchemyQuoteRepository(IQuoteRepository):
    def __init__(self, db: Session):
        self.db = db

    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Quote]:
        query = self.db.query(DbQuote).filter(DbQuote.id == id)
        row = query.first()
        if not row:
            return None
        return Quote(
            id=str(row.id),
            tenant_id=tenant_id or "",
            customer_id=str(row.customer_id),
            property_id=str(row.property_id),
            total_amount=Money.from_dollars(float(row.total_amount or 0)),
            status=row.status.value if hasattr(row.status, 'value') else str(row.status),
            created_at=row.created_at
        )

    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[Quote]:
        query = self.db.query(DbQuote)
        if customer_id:
            query = query.filter(DbQuote.customer_id == customer_id)
        rows = query.all()
        return [
            Quote(
                id=str(row.id),
                tenant_id=tenant_id or "",
                customer_id=str(row.customer_id),
                property_id=str(row.property_id),
                total_amount=Money.from_dollars(float(row.total_amount or 0)),
                status=row.status.value if hasattr(row.status, 'value') else str(row.status),
                created_at=row.created_at
            )
            for row in rows
        ]

    async def save(self, quote: Quote) -> None:
        db_quote = self.db.query(DbQuote).filter(DbQuote.id == quote.id).first()
        if db_quote:
            db_quote.status = quote.status
            db_quote.total_amount = quote.total_amount.to_dollars()
        else:
            db_quote = DbQuote(
                id=quote.id,
                customer_id=quote.customer_id,
                property_id=quote.property_id,
                total_amount=quote.total_amount.to_dollars(),
                status=quote.status
            )
            self.db.add(db_quote)
        self.db.commit()


class SqlAlchemyInvoiceRepository(IInvoiceRepository):
    def __init__(self, db: Session):
        self.db = db

    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Invoice]:
        row = self.db.query(DbInvoice).filter(DbInvoice.id == id).first()
        if not row:
            return None
        paid_dollars = sum([float(p.amount) for p in (row.payments or []) if p.status == 'completed'])
        return Invoice(
            id=str(row.id),
            tenant_id=tenant_id or "",
            customer_id="",
            job_id=str(row.job_id),
            total_amount=Money.from_dollars(float(row.total_amount or 0)),
            paid_amount=Money.from_dollars(paid_dollars),
            status=str(row.status).lower()
        )

    async def find_by_job_id(self, job_id: str, tenant_id: Optional[str] = None) -> Optional[Invoice]:
        row = self.db.query(DbInvoice).filter(DbInvoice.job_id == job_id).first()
        if not row:
            return None
        return Invoice(
            id=str(row.id),
            tenant_id=tenant_id or "",
            customer_id="",
            job_id=str(row.job_id),
            total_amount=Money.from_dollars(float(row.total_amount or 0)),
            status=str(row.status).lower()
        )

    async def find_outstanding(self, tenant_id: Optional[str] = None) -> List[Invoice]:
        rows = self.db.query(DbInvoice).filter(DbInvoice.status.in_(['unpaid', 'UNPAID', 'partially_paid'])).all()
        return [
            Invoice(
                id=str(row.id),
                tenant_id=tenant_id or "",
                customer_id="",
                job_id=str(row.job_id),
                total_amount=Money.from_dollars(float(row.total_amount or 0)),
                status=str(row.status).lower()
            )
            for row in rows
        ]

    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[Invoice]:
        rows = self.db.query(DbInvoice).order_by(DbInvoice.created_at.desc()).all()
        return [
            Invoice(
                id=str(row.id),
                tenant_id=tenant_id or "",
                customer_id="",
                job_id=str(row.job_id),
                total_amount=Money.from_dollars(float(row.total_amount or 0)),
                status=str(row.status).lower()
            )
            for row in rows
        ]

    async def save(self, invoice: Invoice) -> None:
        db_inv = self.db.query(DbInvoice).filter(DbInvoice.id == invoice.id).first()
        if db_inv:
            db_inv.status = invoice.status
            db_inv.total_amount = invoice.total_amount.to_dollars()
        else:
            db_inv = DbInvoice(
                id=invoice.id,
                job_id=invoice.job_id,
                total_amount=invoice.total_amount.to_dollars(),
                status=invoice.status
            )
            self.db.add(db_inv)
        self.db.commit()


class SqlAlchemyPaymentRepository(IPaymentRepository):
    def __init__(self, db: Session):
        self.db = db

    async def save(self, payment: Payment) -> None:
        db_pmt = DbPayment(
            id=payment.id,
            invoice_id=payment.invoice_id,
            customer_id=payment.customer_id,
            amount=payment.amount.to_dollars(),
            method=payment.method,
            status=payment.status,
            external_transaction_id=payment.external_transaction_id
        )
        self.db.add(db_pmt)
        self.db.commit()

    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[Payment]:
        query = self.db.query(DbPayment)
        if customer_id:
            query = query.filter(DbPayment.customer_id == customer_id)
        rows = query.all()
        return [
            Payment(
                id=str(r.id),
                tenant_id=tenant_id or "",
                customer_id=str(r.customer_id),
                amount=Money.from_dollars(float(r.amount or 0)),
                method=str(r.method),
                status=str(r.status),
                invoice_id=str(r.invoice_id) if r.invoice_id else None,
                external_transaction_id=r.external_transaction_id
            )
            for r in rows
        ]
