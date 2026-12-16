"""Feature #20: post-service survey trigger and the NPS factor in the health score."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.domains.crm import post_service_survey as nps
from app.domains.crm.health_score_service import HealthScoreService
from app.domains.dispatch import routes_jobs

pytestmark = pytest.mark.asyncio

JOB = "00000000-0000-0000-0000-000000000010"
DETRACTOR = {"score": 3, "category": "detractor", "adjustment": -20, "respondedAt": "2026-12-01T00:00:00", "surveyId": "s-1"}


def scalar(value):
    res = MagicMock()
    res.scalar_one.return_value = value
    res.scalar_one_or_none.return_value = value
    return res


def fake_db(*results):
    db = AsyncMock()
    db.execute = AsyncMock(side_effect=list(results))
    db.begin_nested = MagicMock(return_value=AsyncMock())
    db.add = MagicMock()
    return db


@pytest.fixture(autouse=True)
def portal(monkeypatch):
    monkeypatch.setenv("CUSTOMER_PORTAL_URL", "https://portal.example.test")


async def test_queue_calls_shared_sql_with_job_and_portal():
    db = fake_db(scalar("survey-1"))
    assert await nps.queue_post_service_survey(db, JOB) == "survey-1"
    sql, params = db.execute.call_args[0]
    assert "queue_post_service_survey(" in str(sql)
    assert params == {"job": JOB, "portal": "https://portal.example.test"}
    db.commit.assert_awaited_once()


async def test_queue_returns_none_when_nothing_was_queued():
    assert await nps.queue_post_service_survey(fake_db(scalar(None)), JOB) is None


async def test_queue_skips_without_portal_url(monkeypatch):
    monkeypatch.delenv("CUSTOMER_PORTAL_URL")
    db = fake_db()
    assert await nps.queue_post_service_survey(db, JOB) is None
    db.execute.assert_not_called()


async def test_queue_never_raises_and_rolls_back():
    db = fake_db(RuntimeError("function does not exist"))
    assert await nps.queue_post_service_survey(db, JOB) is None
    db.rollback.assert_awaited_once()


@pytest.mark.parametrize("action", ["update", "clock_out"])
async def test_job_command_queues_survey_when_job_completes(action):
    db = fake_db(scalar({"id": JOB, "status": "completed"}), scalar("survey-1"))
    req = SimpleNamespace(headers={"authorization": "Bearer tok"})
    with patch.object(routes_jobs, "callback_actor", return_value=(str(uuid4()), str(uuid4()))):
        assert await routes_jobs.job_command(req, db, action, {"id": JOB}) == {"id": JOB, "status": "completed"}
    assert db.execute.await_count == 2
    assert "queue_post_service_survey(" in str(db.execute.call_args_list[1][0][0])


async def test_job_command_ignores_other_statuses_and_actions():
    req = SimpleNamespace(headers={"authorization": "Bearer tok"})
    with patch.object(routes_jobs, "callback_actor", return_value=(str(uuid4()), str(uuid4()))):
        db = fake_db(scalar({"id": JOB, "status": "in_progress"}))
        await routes_jobs.job_command(req, db, "clock_in", {"id": JOB})
        assert db.execute.await_count == 1
        db = fake_db(scalar({"id": JOB, "status": "completed"}))
        await routes_jobs.job_command(req, db, "record_signature", {"id": JOB})
        assert db.execute.await_count == 1


async def test_job_command_returns_job_when_survey_fails():
    db = fake_db(scalar({"id": JOB, "status": "completed"}), RuntimeError("boom"))
    req = SimpleNamespace(headers={"authorization": "Bearer tok"})
    with patch.object(routes_jobs, "callback_actor", return_value=(str(uuid4()), str(uuid4()))):
        assert await routes_jobs.job_command(req, db, "clock_out", {"id": JOB}) == {"id": JOB, "status": "completed"}


async def test_job_command_errors_still_map_to_http_status():
    err = Exception("denied")
    err.sqlstate = "P0403"
    db = fake_db(err)
    req = SimpleNamespace(headers={"authorization": "Bearer tok"})
    with patch.object(routes_jobs, "callback_actor", return_value=(str(uuid4()), str(uuid4()))):
        with pytest.raises(HTTPException) as exc:
            await routes_jobs.job_command(req, db, "update", {"id": JOB})
    assert exc.value.status_code == 403


async def test_nps_signal_reads_shared_sql_and_accepts_json_text():
    db = fake_db(scalar(DETRACTOR), scalar('{"score": 9, "category": "promoter", "adjustment": 10}'), scalar(None))
    assert await nps.customer_nps_signal(db, "c-1") == DETRACTOR
    assert "customer_nps_signal(" in str(db.execute.call_args_list[0][0][0])
    assert (await nps.customer_nps_signal(db, "c-1"))["adjustment"] == 10
    assert await nps.customer_nps_signal(db, "c-1") is None


async def test_nps_signal_never_raises():
    assert await nps.customer_nps_signal(fake_db(RuntimeError("missing")), "c-1") is None
    assert await nps.customer_nps_signal(fake_db(scalar("not json")), "c-1") is None


def _health_db(signal_result):
    customer = SimpleNamespace(id=uuid4())
    customers = MagicMock()
    customers.scalars.return_value.all.return_value = [customer]
    contracts = MagicMock()
    contracts.scalars.return_value.all.return_value = [SimpleNamespace(id=uuid4())]
    contacts = MagicMock()
    contacts.scalars.return_value.first.return_value = SimpleNamespace(chronological_timestamp=datetime.now(timezone.utc))
    existing = MagicMock()
    existing.scalars.return_value.first.return_value = None
    return fake_db(customers, contracts, contacts, signal_result, existing)


async def test_detractor_lowers_health_score_and_is_recorded():
    db = _health_db(scalar(DETRACTOR))
    await HealthScoreService().calculate_for_all_customers(db)
    created = db.add.call_args[0][0]
    assert created.score == 80
    assert created.risk_level == "Low"
    assert created.factors["nps"] == DETRACTOR


async def test_detractor_moves_average_customer_to_higher_risk():
    customer = SimpleNamespace(id=uuid4())
    customers = MagicMock()
    customers.scalars.return_value.all.return_value = [customer]
    none = MagicMock()
    none.scalars.return_value.all.return_value = []
    none.scalars.return_value.first.return_value = None
    db = fake_db(customers, none, none, scalar(DETRACTOR), none)
    await HealthScoreService().calculate_for_all_customers(db)
    created = db.add.call_args[0][0]
    assert created.score == 30
    assert created.risk_level == "High"


async def test_promoter_bonus_is_capped_and_missing_signal_changes_nothing():
    db = _health_db(scalar({**DETRACTOR, "score": 10, "category": "promoter", "adjustment": 10}))
    await HealthScoreService().calculate_for_all_customers(db)
    assert db.add.call_args[0][0].score == 100
    db = _health_db(RuntimeError("missing"))
    await HealthScoreService().calculate_for_all_customers(db)
    created = db.add.call_args[0][0]
    assert created.score == 100
    assert "nps" not in created.factors
