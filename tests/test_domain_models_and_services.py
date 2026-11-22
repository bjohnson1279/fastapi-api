from app.domain.billing.money import Money
from app.domain.crm.health_calculator import CustomerHealthScoreCalculator
from app.domain.sales.territory_calculator import TerritoryPerformanceCalculator


def test_customer_health_score_calculator_tiers():
    healthy = CustomerHealthScoreCalculator.calculate(
        unpaid_invoices_count=0,
        has_active_contract=True,
        has_recent_contact=True,
        months_since_last_job=1.0,
    )
    assert healthy.score == 100
    assert healthy.risk_level == "low"

    medium = CustomerHealthScoreCalculator.calculate(
        unpaid_invoices_count=1,
        has_active_contract=True,
        has_recent_contact=False,
        months_since_last_job=8.0,
    )
    assert medium.score == 70
    assert medium.risk_level == "medium"

    high = CustomerHealthScoreCalculator.calculate(
        unpaid_invoices_count=3,
        has_active_contract=False,
        has_recent_contact=False,
        months_since_last_job=15.0,
    )
    assert high.score == 5
    assert high.risk_level == "high"

    no_jobs = CustomerHealthScoreCalculator.calculate(
        unpaid_invoices_count=0,
        has_active_contract=True,
        has_recent_contact=False,
        months_since_last_job=None,
    )
    assert no_jobs.score == 90
    assert no_jobs.factors["serviceInactivity"]["reason"] == "no_completed_service_visits"


def test_territory_performance_calculator_rates_and_quota():
    stats = TerritoryPerformanceCalculator.calculate(
        total_pins=50,
        pitched=20,
        sold=5,
        not_home=15,
        not_interested=8,
        dnk_count=2,
        quota_target=Money.from_dollars(10000),
        actual_revenue=Money.from_dollars(7500),
    )
    assert stats["conversionRate"] == 25
    assert stats["penetrationRate"] == 10
    assert stats["quotaAttainmentRate"] == 75

    zero_stats = TerritoryPerformanceCalculator.calculate(
        total_pins=0, pitched=0, sold=0, not_home=0, not_interested=0, dnk_count=0
    )
    assert zero_stats["conversionRate"] == 0
    assert zero_stats["penetrationRate"] == 0
    assert zero_stats["quotaAttainmentRate"] == 0
