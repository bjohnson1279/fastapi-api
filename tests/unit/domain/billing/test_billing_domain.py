import pytest
from app.domain.billing import (
    Money,
    BillingCadence,
    monthly_multiplier_for_cadence,
    Quote,
    Invoice,
    RecurringRevenueCalculator
)


class TestBillingDomain:
    def test_money_value_object(self):
        m1 = Money.from_dollars(100.50)
        assert m1.amount_in_cents == 10050
        assert m1.to_dollars() == 100.50
        assert m1.currency == "USD"

        m2 = Money.from_cents(2500)
        assert m2.amount_in_cents == 2500
        assert m2.to_dollars() == 25.0

        # Exact addition and subtraction
        a = Money.from_dollars(150.25)
        b = Money.from_dollars(49.75)
        total = a.add(b)
        assert total.amount_in_cents == 20000
        assert total.to_dollars() == 200.0

        diff = a.subtract(b)
        assert diff.amount_in_cents == 10050
        assert diff.to_dollars() == 100.50

        # Multiplications
        mult = a.multiply(2)
        assert mult.to_dollars() == 300.50

        # Comparisons
        assert a.is_greater_than(b)
        assert not b.is_greater_than(a)
        assert b.is_less_than_or_equal(a)

        # Currency mismatch validation
        usd = Money.from_dollars(100, "USD")
        eur = Money.from_dollars(100, "EUR")
        with pytest.raises(ValueError, match="Currency mismatch"):
            usd.add(eur)

    def test_cadence_multipliers(self):
        assert monthly_multiplier_for_cadence(BillingCadence.MONTHLY) == 1.0
        assert monthly_multiplier_for_cadence(BillingCadence.BI_MONTHLY) == 0.5
        assert monthly_multiplier_for_cadence(BillingCadence.QUARTERLY) == pytest.approx(1.0 / 3.0)
        assert monthly_multiplier_for_cadence(BillingCadence.SEMI_ANNUALLY) == pytest.approx(1.0 / 6.0)
        assert monthly_multiplier_for_cadence(BillingCadence.ANNUALLY) == pytest.approx(1.0 / 12.0)
        assert monthly_multiplier_for_cadence(BillingCadence.ONE_TIME) == 0.0

    def test_quote_aggregate_root(self):
        quote = Quote(
            id="quote-1",
            tenant_id="tenant-1",
            customer_id="customer-1",
            property_id="property-1",
            total_amount=Money.from_dollars(250.0),
        )

        assert quote.status == "draft"
        assert quote.total_amount.to_dollars() == 250.0

        event = quote.accept()
        assert quote.status == "accepted"
        assert quote.accepted_at is not None
        assert event.quote_id == "quote-1"
        assert event.total_amount.to_dollars() == 250.0
        assert len(quote.domain_events) == 1

        # Enforce invariants: cannot accept twice or accept rejected quote
        with pytest.raises(ValueError, match="already accepted"):
            quote.accept()

        quote2 = Quote(
            id="quote-2",
            tenant_id="tenant-1",
            customer_id="customer-1",
            property_id="property-1",
            total_amount=Money.from_dollars(100.0),
        )
        quote2.reject()
        assert quote2.status == "rejected"
        with pytest.raises(ValueError, match="Cannot accept rejected quote"):
            quote2.accept()

    def test_invoice_aggregate_root(self):
        with pytest.raises(ValueError, match="must be positive"):
            Invoice(
                id="inv-0",
                tenant_id="tenant-1",
                customer_id="customer-1",
                job_id="job-1",
                total_amount=Money.from_cents(0),
            )

        invoice = Invoice(
            id="inv-1",
            tenant_id="tenant-1",
            customer_id="customer-1",
            job_id="job-1",
            total_amount=Money.from_dollars(200.0),
        )

        assert invoice.status == "unpaid"
        assert invoice.remaining_balance.to_dollars() == 200.0

        # Partial payment
        event1 = invoice.apply_payment(Money.from_dollars(75.0))
        assert event1 is None
        assert invoice.status == "partially_paid"
        assert invoice.paid_amount.to_dollars() == 75.0
        assert invoice.remaining_balance.to_dollars() == 125.0

        # Reject overpayment
        with pytest.raises(ValueError, match="exceeds remaining balance"):
            invoice.apply_payment(Money.from_dollars(150.0))

        # Full payment
        event2 = invoice.apply_payment(Money.from_dollars(125.0))
        assert event2 is not None
        assert event2.invoice_id == "inv-1"
        assert invoice.status == "paid"
        assert invoice.remaining_balance.to_dollars() == 0.0

        # Reject payment on paid invoice
        with pytest.raises(ValueError, match="already fully paid"):
            invoice.apply_payment(Money.from_dollars(10.0))

    def test_invoice_voiding(self):
        invoice = Invoice(
            id="inv-2",
            tenant_id="tenant-1",
            customer_id="customer-1",
            job_id="job-1",
            total_amount=Money.from_dollars(100.0),
        )
        invoice.void()
        assert invoice.status == "void"

        with pytest.raises(ValueError, match="Cannot apply payment to voided invoice"):
            invoice.apply_payment(Money.from_dollars(50.0))

        invoice_with_payment = Invoice(
            id="inv-3",
            tenant_id="tenant-1",
            customer_id="customer-1",
            job_id="job-1",
            total_amount=Money.from_dollars(100.0),
        )
        invoice_with_payment.apply_payment(Money.from_dollars(20.0))
        with pytest.raises(ValueError, match="Cannot void an invoice that has payments applied"):
            invoice_with_payment.void()

    def test_revenue_calculator(self):
        contracts = [
            {"cadence": BillingCadence.MONTHLY, "recurring_amount": Money.from_dollars(100.0)},
            {"cadence": BillingCadence.QUARTERLY, "recurring_amount": Money.from_dollars(300.0)},
            {"cadence": BillingCadence.SEMI_ANNUALLY, "recurring_amount": Money.from_dollars(600.0)},
            {"cadence": BillingCadence.ANNUALLY, "recurring_amount": Money.from_dollars(1200.0)},
            {"cadence": BillingCadence.BI_MONTHLY, "recurring_amount": Money.from_dollars(200.0)},
            {"cadence": BillingCadence.ONE_TIME, "recurring_amount": Money.from_dollars(500.0)},
        ]

        report = RecurringRevenueCalculator.calculate(contracts)
        assert report["active_contracts_count"] == 6
        assert report["mrr"].to_dollars() == 500.0
        assert report["arr"].to_dollars() == 6000.0
