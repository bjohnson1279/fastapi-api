import pytest
from app.domain.crm import (
    EmailAddress,
    PhoneNumber,
    Address,
    CommunicationPreferences,
    HealthScore,
    Customer,
    Property,
    CustomerHealthScoreCalculator,
)


class TestEmailAddress:
    def test_normalizes_valid_emails(self):
        email = EmailAddress("  John.Doe@Example.COM  ")
        assert email.value == "john.doe@example.com"
        assert str(email) == "john.doe@example.com"

    def test_rejects_invalid_email_formats(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            EmailAddress("")
        with pytest.raises(ValueError, match="Invalid email address format"):
            EmailAddress("invalid-email")
        with pytest.raises(ValueError, match="Invalid email address format"):
            EmailAddress("@missing-user.com")

    def test_compares_equality(self):
        a = EmailAddress("user@test.com")
        b = EmailAddress("USER@test.com")
        c = EmailAddress("other@test.com")
        assert a.equals(b)
        assert a == b
        assert not a.equals(c)
        assert a != c


class TestPhoneNumber:
    def test_cleans_and_normalizes_phone(self):
        phone = PhoneNumber("+1 (555) 123-4567")
        assert phone.value == "+15551234567"
        assert str(phone) == "+15551234567"

    def test_rejects_fewer_than_10_digits(self):
        with pytest.raises(ValueError, match="must contain at least 10 digits"):
            PhoneNumber("12345")


class TestAddress:
    def test_formats_full_address(self):
        addr = Address("123 Main St", "Salt Lake City", "UT", "84101")
        assert addr.street == "123 Main St"
        assert addr.full_address == "123 Main St, Salt Lake City, UT 84101"

    def test_rejects_empty_street(self):
        with pytest.raises(ValueError, match="Street address cannot be empty"):
            Address("")

    def test_verifies_equality(self):
        a = Address("123 Main St", "SLC", "UT", "84101")
        b = Address("123 main st", "slc", "ut", "84101")
        assert a.equals(b)
        assert a == b


class TestCommunicationPreferences:
    def test_default_preferences(self):
        prefs = CommunicationPreferences()
        assert prefs.sms_enabled is True
        assert prefs.email_enabled is True
        assert prefs.is_fully_opted_out() is False
        assert prefs.opt_out_timestamp is None

    def test_enforces_opt_out_timestamp_invariant(self):
        prefs = CommunicationPreferences(sms_enabled=False, email_enabled=False)
        assert prefs.is_fully_opted_out() is True
        assert prefs.opt_out_timestamp is not None

    def test_re_enabling_clears_opt_out_timestamp(self):
        opted_out = CommunicationPreferences(sms_enabled=False, email_enabled=False)
        re_enabled = opted_out.with_updated_channels(sms=True, email=False)
        assert re_enabled.is_fully_opted_out() is False
        assert re_enabled.opt_out_timestamp is None


class TestCustomerAggregateRoot:
    def test_creates_customer_with_properties(self):
        prop = Property("prop-1", "cust-1", Address("456 Elm St", "Provo", "UT", "84601"))
        customer = Customer(
            id="cust-1",
            tenant_id="tenant-1",
            name="Jane Smith",
            email=EmailAddress("jane@example.com"),
            phone=PhoneNumber("801-555-9876"),
            properties=[prop],
        )
        assert customer.id == "cust-1"
        assert customer.name == "Jane Smith"
        assert customer.email.value == "jane@example.com"
        assert len(customer.properties) == 1
        assert customer.preferences.sms_enabled is True

    def test_enforces_non_empty_name(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            Customer(id="c1", tenant_id="t1", name="")
        customer = Customer(id="c1", tenant_id="t1", name="Valid Name")
        with pytest.raises(ValueError, match="cannot be empty"):
            customer.update_name("")

    def test_enforces_unique_properties(self):
        prop = Property("prop-1", "cust-1", Address("123 First St"))
        customer = Customer(id="cust-1", tenant_id="t1", name="Acme Corp", properties=[prop])
        with pytest.raises(ValueError, match="already linked"):
            customer.add_property(prop)

    def test_emits_event_when_preferences_updated(self):
        customer = Customer(id="cust-1", tenant_id="tenant-1", name="John Doe")
        new_prefs = CommunicationPreferences(sms_enabled=False, email_enabled=False)
        event = customer.update_preferences(new_prefs)

        assert customer.preferences.is_fully_opted_out() is True
        assert event.customer_id == "cust-1"
        assert event.preferences.opt_out_timestamp is not None
        assert len(customer.domain_events) == 1


class TestCustomerHealthScoreCalculator:
    def test_calculates_score_with_penalties(self):
        score = CustomerHealthScoreCalculator.calculate(
            unpaid_invoices_count=2,  # -30
            has_active_contract=True,  # 0
            has_recent_contact=False,  # 0
            months_since_last_job=8,  # -15
        )
        assert score.score == 55
        assert score.risk_level == "medium"

    def test_high_risk_churn_scenario(self):
        score = CustomerHealthScoreCalculator.calculate(
            unpaid_invoices_count=3,  # -45 (max)
            has_active_contract=False,  # -20
            has_recent_contact=False,  # 0
            months_since_last_job=15,  # -30
        )
        assert score.score == 5
        assert score.risk_level == "high"
        assert score.is_high_risk() is True

    def test_engagement_bonus(self):
        score = CustomerHealthScoreCalculator.calculate(
            unpaid_invoices_count=0,
            has_active_contract=True,
            has_recent_contact=True,
            months_since_last_job=1,
        )
        assert score.score == 100
        assert score.risk_level == "low"
