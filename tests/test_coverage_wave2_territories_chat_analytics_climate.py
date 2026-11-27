import asyncio
import uuid
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.core.database import request_actor
from app.domains.sales import routes_territories as terr_mod
from app.domains.comms import routes_chat as chat_mod
from app.domains.analytics import routes as analytics_mod
from app.domains.analytics import climate_service as climate_mod


class SyncFakeQuery:
    def __init__(self, db):
        self._db = db

    def filter(self, *a, **kw):
        return self

    def options(self, *a, **kw):
        return self

    def order_by(self, *a, **kw):
        return self

    def update(self, *a, **kw):
        return 1

    def all(self):
        return self._db._pop()

    def first(self):
        val = self._db._pop()
        if isinstance(val, list):
            return val[0] if val else None
        return val


class SyncFakeDB:
    def __init__(self, results=None):
        self.results = list(results or [])
        self.added = []
        self.deleted = []
        self.committed = False
        self.flushed = False

    def _pop(self):
        return self.results.pop(0) if self.results else []

    def query(self, *a, **kw):
        return SyncFakeQuery(self)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self.added.append(obj)

    def delete(self, obj):
        self.deleted.append(obj)

    def flush(self):
        self.flushed = True

    def commit(self):
        self.committed = True

    def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()

    async def run_sync(self, fn, *a, **kw):
        return fn(self, *a, **kw)


def _run(coro):
    return asyncio.run(coro)


def test_territories_routes_full_coverage():
    tid = uuid.UUID("22222222-2222-4222-8222-222222222222")
    tok = request_actor.set({"id": str(uuid.uuid4()), "tenantId": str(tid), "role": "MANAGER"})
    try:
        rep = SimpleNamespace(id=uuid.uuid4(), email="rep@example.com")
        pins = [
            SimpleNamespace(id=uuid.uuid4(), lat=39.7, lng=-89.6, status="SOLD", is_do_not_knock=False),
            SimpleNamespace(id=uuid.uuid4(), lat=39.8, lng=-89.5, status="PITCHED", is_do_not_knock=False),
            SimpleNamespace(id=uuid.uuid4(), lat=39.9, lng=-89.4, status="NOT_HOME", is_do_not_knock=True),
            SimpleNamespace(id=uuid.uuid4(), lat=39.9, lng=-89.3, status="NOT_INTERESTED", is_do_not_knock=False),
        ]
        dnk_rec = SimpleNamespace(
            id=uuid.uuid4(),
            address="123 Oak St",
            lat=Decimal("39.7"),
            lng=Decimal("-89.6"),
            reason="Dog",
            territory_id=uuid.uuid4(),
            territory=SimpleNamespace(id=uuid.uuid4(), name="North"),
            expires_at=datetime(2026, 12, 31),
            created_at=datetime(2026, 1, 1),
        )
        t_obj = SimpleNamespace(
            id=uuid.uuid4(),
            name="North",
            description="North Zone",
            assigned_rep_id=rep.id,
            assigned_rep=rep,
            color="#3b82f6",
            polygon_coordinates=[[0, 0], [0, 1], [1, 1]],
            quota_target=Decimal("4"),
            is_active=True,
            created_at=datetime(2026, 1, 1),
            updated_at=datetime(2026, 1, 2),
            canvass_pins=pins,
            do_not_knock_records=[dnk_rec],
        )

        # GET /territories
        lst = _run(terr_mod.get_territories(db=SyncFakeDB([[t_obj]])))
        assert lst[0]["stats"]["sold"] == 1
        assert lst[0]["stats"]["dnkCount"] == 2

        # GET / POST / DELETE do-not-knock
        dnk_list = _run(terr_mod.get_do_not_knock(db=SyncFakeDB([[dnk_rec]])))
        assert dnk_list[0]["address"] == "123 Oak St"

        dnk_new = _run(
            terr_mod.create_do_not_knock(
                terr_mod.DoNotKnockCreate(address="456 Elm", lat=39.7, lng=-89.6, reason="Sign"),
                db=SyncFakeDB(),
            )
        )
        assert dnk_new.address == "456 Elm"

        with pytest.raises(HTTPException) as e404:
            _run(terr_mod.delete_do_not_knock(uuid.uuid4(), db=SyncFakeDB([None])))
        assert e404.value.status_code == 404
        assert _run(terr_mod.delete_do_not_knock(dnk_rec.id, db=SyncFakeDB([dnk_rec])))["success"] is True

        # GET /{id} 404 + 200
        with pytest.raises(HTTPException) as e_t404:
            _run(terr_mod.get_territory(uuid.uuid4(), db=SyncFakeDB([None])))
        assert e_t404.value.status_code == 404
        detail = _run(terr_mod.get_territory(t_obj.id, db=SyncFakeDB([t_obj])))
        assert detail["name"] == "North"

        # POST ""
        created = _run(
            terr_mod.create_territory(
                terr_mod.TerritoryCreate(name="South", polygon_coordinates=[[0, 0], [0, 1], [1, 1]], quota_target=10),
                db=SyncFakeDB(),
            )
        )
        assert created.name == "South"

        # PUT /{id} 404 + all fields
        with pytest.raises(HTTPException) as e_u404:
            _run(terr_mod.update_territory(uuid.uuid4(), terr_mod.TerritoryUpdate(name="X"), db=SyncFakeDB([None])))
        assert e_u404.value.status_code == 404
        updated = _run(
            terr_mod.update_territory(
                t_obj.id,
                terr_mod.TerritoryUpdate(
                    name="North Updated",
                    description="Updated",
                    assigned_rep_id=rep.id,
                    color="#fff",
                    polygon_coordinates=[[1, 1], [2, 2], [3, 1]],
                    quota_target=20,
                    is_active=False,
                ),
                db=SyncFakeDB([t_obj]),
            )
        )
        assert updated.name == "North Updated"
        assert updated.is_active is False

        # DELETE /{id} 404 + 200
        with pytest.raises(HTTPException) as e_d404:
            _run(terr_mod.delete_territory(uuid.uuid4(), db=SyncFakeDB([None])))
        assert e_d404.value.status_code == 404
        assert _run(terr_mod.delete_territory(t_obj.id, db=SyncFakeDB([t_obj])))["success"] is True

        # GET /{id}/analytics 404 + 200
        with pytest.raises(HTTPException) as e_a404:
            _run(terr_mod.get_territory_analytics(uuid.uuid4(), db=SyncFakeDB([None])))
        assert e_a404.value.status_code == 404
        an = _run(terr_mod.get_territory_analytics(t_obj.id, db=SyncFakeDB([t_obj])))
        assert an["dealsClosed"] == 1
        assert an["doNotKnockCount"] == 1
    finally:
        request_actor.reset(tok)


def test_chat_routes_get_and_create_conversation():
    tid = uuid.UUID("22222222-2222-4222-8222-222222222222")
    req = SimpleNamespace(state=SimpleNamespace(tenant_id=str(tid)))

    # get_conversation: 404 + 200
    with pytest.raises(HTTPException) as e404:
        _run(chat_mod.get_conversation(uuid.uuid4(), request=req, db=SyncFakeDB([None])))
    assert e404.value.status_code == 404

    conv_obj = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id=tid,
        customer_id=uuid.uuid4(),
        customer=SimpleNamespace(id=uuid.uuid4(), name="Alice"),
        assigned_csr_id=uuid.uuid4(),
        assigned_csr=SimpleNamespace(id=uuid.uuid4(), email="csr@example.com"),
        status="OPEN",
        subject="Ants",
        last_message_at=datetime(2026, 5, 1, 10, 0),
        messages=[
            SimpleNamespace(
                id=uuid.uuid4(),
                conversation_id=uuid.uuid4(),
                sender_type="CUSTOMER",
                sender_id=None,
                sender_name="Alice",
                message_text="Help!",
                is_read=False,
                created_at=datetime(2026, 5, 1, 10, 0),
            )
        ],
    )
    got = _run(chat_mod.get_conversation(conv_obj.id, request=req, db=SyncFakeDB([conv_obj])))
    assert got["subject"] == "Ants"
    assert len(got["messages"]) == 1

    # create_conversation: 404 customer + 200 with initial_message
    create_req = chat_mod.CreateConversationRequest(
        customer_id=uuid.uuid4(),
        subject="Quote Question",
        initial_message="When can you visit?",
        sender_type="CUSTOMER",
    )
    with pytest.raises(HTTPException) as e_c404:
        _run(chat_mod.create_conversation(create_req, request=req, db=SyncFakeDB([None])))
    assert e_c404.value.status_code == 404

    cust = SimpleNamespace(id=create_req.customer_id, name="Alice")
    with patch.object(chat_mod.event_bus, "broadcast_sync") as mock_bcast:
        created = _run(chat_mod.create_conversation(create_req, request=req, db=SyncFakeDB([cust])))
        assert created["subject"] == "Quote Question"
        assert created["initialMessage"]["messageText"] == "When can you visit?"
        assert mock_bcast.call_count == 2


def test_analytics_routes_and_climate_service_full_coverage():
    # ClimateService: all weather codes + pest impact branches + seasons + HTTP 200/cache/error
    for code in [0, 1, 2, 3, 45, 51, 61, 71, 80, 95, 999]:
        assert isinstance(climate_mod.ClimateService.get_weather_description(code), str)

    impact_cold = climate_mod.ClimateService.evaluate_pest_impact(40.0, 30.0, 0.5, 20.0)
    assert "Low ambient" in impact_cold and "Low humidity" in impact_cold and "precipitation" in impact_cold and "High winds" in impact_cold
    impact_hot = climate_mod.ClimateService.evaluate_pest_impact(90.0, 80.0, 0.0, 5.0)
    assert "Excessive heat" in impact_hot and "High relative humidity" in impact_hot

    # get_fallback_climate summer & winter
    with patch("datetime.datetime") as mock_dt:
        mock_dt.now.return_value = SimpleNamespace(month=7)
        assert climate_mod.ClimateService.get_fallback_climate(35.0, -90.0)["temperature"] == 86.0
        mock_dt.now.return_value = SimpleNamespace(month=1)
        assert climate_mod.ClimateService.get_fallback_climate(35.0, -90.0)["temperature"] == 42.0

    # get_climate_data HTTP 200 + cache hit + error fallback
    climate_mod._climate_cache.clear()
    fake_resp = SimpleNamespace(
        status_code=200,
        json=lambda: {"current": {"temperature_2m": 77, "relative_humidity_2m": 55, "precipitation": 0.0, "wind_speed_10m": 4, "weather_code": 2}},
    )
    fake_client = AsyncMock()
    fake_client.__aenter__.return_value.get = AsyncMock(return_value=fake_resp)
    with patch("httpx.AsyncClient", return_value=fake_client):
        d1 = _run(climate_mod.ClimateService.get_climate_data(39.111, -89.222))
        assert d1["source"] == "open-meteo" and d1["cached"] is False
        d2 = _run(climate_mod.ClimateService.get_climate_data(39.111, -89.222))
        assert d2["cached"] is True

    err_client = AsyncMock()
    err_client.__aenter__.return_value.get = AsyncMock(side_effect=RuntimeError("offline"))
    with patch("httpx.AsyncClient", return_value=err_client):
        d3 = _run(climate_mod.ClimateService.get_climate_data(11.111, 22.222))
        assert d3["source"] == "offline-ambient-fallback"

    # Analytics routes: dashboard error catch, pest-risk endpoints, labor-costs, export_report
    class FakeAsyncDB:
        def __init__(self, rows=None, fail=None):
            self._rows = rows if rows is not None else []
            self._fail = fail
            self.rolled_back = False

        async def execute(self, *a, **kw):
            if self._fail:
                raise self._fail
            res = MagicMock()
            res.all.return_value = self._rows
            res.scalar_one.return_value = self._rows
            return res

        async def rollback(self):
            self.rolled_back = True

    with patch("app.domains.analytics.routes.callback_actor", return_value=(str(uuid.uuid4()), str(uuid.uuid4()))):
        err = Exception("denied")
        err.sqlstate = "P0403"
        db_err = FakeAsyncDB(fail=err)
        with pytest.raises(HTTPException) as e_dash:
            _run(analytics_mod.get_dashboard_analytics(SimpleNamespace(headers={}), SimpleNamespace(headers={}), db=db_err))
        assert e_dash.value.status_code == 403
        assert db_err.rolled_back

    with patch.object(analytics_mod.ClimateService, "get_climate_data", AsyncMock(return_value={"temperature": 72})):
        assert _run(analytics_mod.get_pest_risk_climate(39.7, -89.6))["temperature"] == 72

    with patch.object(analytics_mod.PestRiskService, "get_heatmap_data", AsyncMock(return_value=[{"propertyId": "p1"}])):
        assert len(_run(analytics_mod.get_pest_risk_heatmap(db=FakeAsyncDB()))) == 1
        rec = _run(analytics_mod.recalculate_pest_risks(db=FakeAsyncDB()))
        assert rec["success"] is True and rec["count"] == 1

    with patch.object(analytics_mod.PestRiskService, "calculate_property_risk", AsyncMock(return_value={"score": 70})):
        assert _run(analytics_mod.get_property_pest_risk(uuid.uuid4(), db=FakeAsyncDB()))["score"] == 70

    labor = _run(analytics_mod.get_labor_costs(db=FakeAsyncDB(rows=[(uuid.uuid4(), "tech@example.com", 90, 30, 2)])))
    assert labor == [{"technician": "tech@example.com", "totalOnSiteMinutes": 90, "totalDriveMinutes": 30, "jobsCount": 2}]

    # export_report: productivity csv, revenue multi-page pdf, chemicals csv, empty fallback, bad type, bad format
    r_prod = _run(
        analytics_mod.export_report(
            format="csv",
            type="productivity",
            db=FakeAsyncDB(rows=[(SimpleNamespace(on_site_time_minutes=45), SimpleNamespace(), SimpleNamespace(email="t@e.com"))]),
        )
    )
    assert r_prod.media_type == "text/csv"

    many_invoices = [
        (SimpleNamespace(id=uuid.uuid4(), status="paid", total_amount=Decimal("99.0")), SimpleNamespace(), SimpleNamespace(name=f"Cust {i}"))
        for i in range(45)
    ]
    r_pdf = _run(analytics_mod.export_report(format="pdf", type="revenue", db=FakeAsyncDB(rows=many_invoices)))
    assert r_pdf.media_type == "application/pdf"

    r_chem = _run(
        analytics_mod.export_report(
            format="csv",
            type="chemicals",
            db=FakeAsyncDB(
                rows=[(SimpleNamespace(chemical_name="Spray", quantity_used=Decimal("2.5"), unit="oz"), None, None, None)]
            ),
        )
    )
    assert r_chem.media_type == "text/csv"

    r_empty = _run(analytics_mod.export_report(format="csv", type="revenue", db=FakeAsyncDB(rows=[])))
    assert r_empty.media_type == "text/csv"

    assert "error" in _run(analytics_mod.export_report(format="csv", type="invalid", db=FakeAsyncDB()))
    assert "error" in _run(analytics_mod.export_report(format="xlsx", type="revenue", db=FakeAsyncDB(rows=[])))
