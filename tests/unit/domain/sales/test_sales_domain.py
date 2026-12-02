import pytest
from datetime import datetime, timezone
from app.domain.sales import (
    GeoCoordinate,
    TerritoryPolygon,
    AgreementSignature,
    ServiceAgreement,
    Territory,
    SalesCampaign,
    TerritoryPerformanceCalculator,
)
from app.domain.billing.money import Money


class TestGeoCoordinate:
    def test_creates_valid_coordinate(self):
        coord = GeoCoordinate(40.7608, -111.8910)
        assert coord.lat == 40.7608
        assert coord.lng == -111.8910
        assert str(coord) == "(40.7608, -111.891)"

    def test_rejects_out_of_bounds_lat(self):
        with pytest.raises(ValueError, match="must be between -90 and 90"):
            GeoCoordinate(91.0, 0)
        with pytest.raises(ValueError, match="must be between -90 and 90"):
            GeoCoordinate(-90.5, 0)

    def test_rejects_out_of_bounds_lng(self):
        with pytest.raises(ValueError, match="must be between -180 and 180"):
            GeoCoordinate(0, 181.0)
        with pytest.raises(ValueError, match="must be between -180 and 180"):
            GeoCoordinate(0, -180.1)

    def test_equality(self):
        a = GeoCoordinate(40.7608, -111.8910)
        b = GeoCoordinate(40.7608, -111.8910)
        c = GeoCoordinate(40.7609, -111.8910)
        assert a.equals(b)
        assert a == b
        assert not a.equals(c)
        assert a != c


class TestTerritoryPolygon:
    def test_creates_valid_polygon(self):
        poly = TerritoryPolygon([(0, 0), (0, 10), (10, 10), (10, 0)])
        assert len(poly.coordinates) == 4

    def test_rejects_fewer_than_3_coordinates(self):
        with pytest.raises(ValueError, match="must contain at least 3 coordinates"):
            TerritoryPolygon([(0, 0), (1, 1)])

    def test_contains_point_ray_casting(self):
        poly = TerritoryPolygon([(0, 0), (0, 10), (10, 10), (10, 0)])
        inside = GeoCoordinate(5, 5)
        outside = GeoCoordinate(15, 15)
        assert poly.contains_point(inside) is True
        assert poly.contains_point(outside) is False


class TestServiceAgreement:
    def _make_agreement(self):
        return ServiceAgreement(
            id="agree-1",
            tenant_id="tenant-1",
            customer_id="cust-1",
            property_id="prop-1",
            cadence="monthly",
            recurring_amount=Money.from_dollars(150.0),
            start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )

    def test_initial_state(self):
        ag = self._make_agreement()
        assert ag.status == "draft"
        assert ag.signature is None
        assert len(ag.domain_events) == 0

    def test_send_transition(self):
        ag = self._make_agreement()
        ag.send()
        assert ag.status == "sent"

    def test_sign_records_signature_and_event(self):
        ag = self._make_agreement()
        ag.send()
        event = ag.sign("<svg>signature</svg>", "Jane Customer")

        assert ag.status == "signed"
        assert ag.signature.signer_name == "Jane Customer"
        assert ag.signature.signature_svg == "<svg>signature</svg>"
        assert len(ag.domain_events) == 1
        assert event.agreement_id == "agree-1"
        assert event.recurring_amount.to_dollars() == 150.0

    def test_cannot_sign_already_signed_or_cancelled(self):
        ag = self._make_agreement()
        ag.sign("<svg>sig1</svg>")
        with pytest.raises(ValueError, match="is already signed"):
            ag.sign("<svg>sig2</svg>")

        cancelled = self._make_agreement()
        cancelled.cancel("Declined")
        with pytest.raises(ValueError, match="Cannot sign cancelled agreement"):
            cancelled.sign("<svg>sig3</svg>")

    def test_cancel_records_event(self):
        ag = self._make_agreement()
        event = ag.cancel("Budget cuts")
        assert ag.status == "cancelled"
        assert event.reason == "Budget cuts"
        assert len(ag.domain_events) == 1


class TestTerritory:
    def test_creates_territory_and_updates(self):
        poly = TerritoryPolygon([(40, -111), (40, -112), (41, -112)])
        territory = Territory(
            id="terr-1",
            tenant_id="t1",
            name="Downtown Salt Lake",
            polygon=poly,
            quota_target=Money.from_dollars(50000),
        )
        assert territory.name == "Downtown Salt Lake"
        assert territory.is_active is True
        assert territory.quota_target.to_dollars() == 50000

        territory.assign_rep("rep-123")
        assert territory.assigned_rep_id == "rep-123"

        territory.deactivate()
        assert territory.is_active is False

    def test_rejects_empty_name(self):
        poly = TerritoryPolygon([(0, 0), (0, 1), (1, 1)])
        with pytest.raises(ValueError, match="cannot be empty"):
            Territory(id="t1", tenant_id="t1", name="", polygon=poly)


class TestSalesCampaign:
    def test_rejects_end_date_before_start_date(self):
        with pytest.raises(ValueError, match="cannot precede start date"):
            SalesCampaign(
                id="c1",
                tenant_id="t1",
                name="Fall Promo",
                start_date=datetime(2026, 10, 15, tzinfo=timezone.utc),
                end_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
            )

    def test_lifecycle_transitions(self):
        campaign = SalesCampaign(
            id="c1",
            tenant_id="t1",
            name="Spring Launch",
            budget=Money.from_dollars(10000),
        )
        assert campaign.status == "draft"
        campaign.activate()
        assert campaign.status == "active"
        campaign.pause()
        assert campaign.status == "paused"
        campaign.complete()
        assert campaign.status == "completed"


class TestTerritoryPerformanceCalculator:
    def test_calculates_metrics(self):
        metrics = TerritoryPerformanceCalculator.calculate(
            total_pins=200,
            pitched=80,
            sold=20,
            not_home=70,
            not_interested=30,
            dnk_count=15,
            quota_target=Money.from_dollars(10000),
            actual_revenue=Money.from_dollars(7500),
        )
        assert metrics["conversionRate"] == 25
        assert metrics["penetrationRate"] == 10
        assert metrics["quotaAttainmentRate"] == 75

    def test_handles_zero_division(self):
        metrics = TerritoryPerformanceCalculator.calculate(
            total_pins=0,
            pitched=0,
            sold=0,
            not_home=0,
            not_interested=0,
            dnk_count=0,
        )
        assert metrics["conversionRate"] == 0
        assert metrics["penetrationRate"] == 0
        assert metrics["quotaAttainmentRate"] == 0
