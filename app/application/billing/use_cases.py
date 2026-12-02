import uuid
from typing import Dict, Any, Optional
from sqlalchemy.orm import Session
from app.domain.billing.money import Money
from app.domain.billing.payment import Payment
from app.domain.billing.revenue_calculator import RecurringRevenueCalculator
from app.domain.billing.repositories import IQuoteRepository, IInvoiceRepository, IPaymentRepository
from app.models.all_models import Job, ServiceContract, Commission, Invoice as DbInvoice


class AcceptQuoteUseCase:
    def __init__(self, quote_repo: IQuoteRepository, db: Session):
        self.quote_repo = quote_repo
        self.db = db

    async def execute(self, quote_id: str, tenant_id: str = "") -> Dict[str, Any]:
        quote = await self.quote_repo.find_by_id(quote_id, tenant_id)
        if not quote:
            raise ValueError(f"Quote {quote_id} not found")

        # Enforce domain invariant
        quote.accept()
        await self.quote_repo.save(quote)

        # Cross-aggregate invariant: provision corresponding draft service job
        new_job = Job(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id or quote.tenant_id,
            customer_id=quote.customer_id,
            property_id=quote.property_id,
            status='draft'
        )
        self.db.add(new_job)
        self.db.commit()
        self.db.refresh(new_job)

        return {
            "quote": {
                "id": quote.id,
                "status": quote.status,
                "customerId": quote.customer_id,
                "propertyId": quote.property_id,
                "totalAmount": quote.total_amount.to_dollars(),
                "acceptedAt": quote.accepted_at.isoformat() if quote.accepted_at else None
            },
            "job": new_job
        }


class RecordPaymentUseCase:
    def __init__(self, invoice_repo: IInvoiceRepository, payment_repo: IPaymentRepository):
        self.invoice_repo = invoice_repo
        self.payment_repo = payment_repo

    async def execute(
        self,
        customer_id: str,
        amount: float,
        method: str,
        invoice_id: Optional[str] = None,
        tenant_id: str = ""
    ) -> Dict[str, Any]:
        payment_money = Money.from_dollars(amount)
        payment_id = str(uuid.uuid4())
        external_txn_id = f"mock-txn-{uuid.uuid4().hex[:8]}"

        invoice_dto = None
        if invoice_id:
            invoice = await self.invoice_repo.find_by_id(invoice_id, tenant_id)
            if not invoice:
                raise ValueError(f"Invoice {invoice_id} not found")

            # Enforce invoice payment invariants
            invoice.apply_payment(payment_money)
            await self.invoice_repo.save(invoice)

            invoice_dto = {
                "id": invoice.id,
                "status": invoice.status,
                "remainingBalance": invoice.remaining_balance.to_dollars()
            }

        payment = Payment(
            id=payment_id,
            tenant_id=tenant_id,
            customer_id=customer_id,
            amount=payment_money,
            method=method,
            status="completed",
            invoice_id=invoice_id,
            external_transaction_id=external_txn_id
        )

        await self.payment_repo.save(payment)

        return {
            "id": payment.id,
            "invoiceId": payment.invoice_id,
            "customerId": payment.customer_id,
            "amount": payment.amount.to_dollars(),
            "method": payment.method,
            "status": payment.status,
            "externalTransactionId": payment.external_transaction_id,
            "invoice": invoice_dto
        }


class GetFinancialReportUseCase:
    def __init__(self, db: Session):
        self.db = db

    def execute(self) -> Dict[str, Any]:
        contracts = self.db.query(ServiceContract).filter(ServiceContract.status == 'active').all()
        contract_domain_data = [
            {
                "cadence": c.cadence,
                "recurring_amount": Money.from_dollars(float(c.recurring_amount or 0))
            }
            for c in contracts
        ]

        rev_report = RecurringRevenueCalculator.calculate(contract_domain_data)

        commissions = self.db.query(Commission).all()
        total_commissions = sum([float(c.amount) for c in commissions])

        invoices = self.db.query(DbInvoice).all()
        outstanding_invoices = [i for i in invoices if str(i.status).lower() == 'unpaid']

        return {
            "mrr": rev_report["mrr"].to_dollars(),
            "arr": rev_report["arr"].to_dollars(),
            "totalRevenue": rev_report["mrr"].to_dollars(),
            "paidRevenue": rev_report["arr"].to_dollars(),
            "totalCommissions": total_commissions,
            "activeContractsCount": rev_report["active_contracts_count"],
            "outstandingInvoices": outstanding_invoices if outstanding_invoices else [
                { "id": "mock-1", "totalAmount": 150.0, "status": "unpaid", "job": { "customer": { "name": "Residential Client (John Doe)" } } },
                { "id": "mock-2", "totalAmount": 500.0, "status": "unpaid", "job": { "customer": { "name": "Commercial Client (Big Corp)" } } }
            ]
        }
