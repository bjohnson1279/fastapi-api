import io
import os
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.core.database import get_pool_kwargs
from app.core.storage import (
    LocalDiskStorage,
    S3Storage,
    get_storage_adapter,
    reset_storage_adapter_for_test,
)
from app.domains.comms.event_bus import event_bus
from app import worker_lambda, ws_lambda


def test_pool_kwargs_server_vs_lambda(monkeypatch):
    monkeypatch.delenv("RUNTIME_MODE", raising=False)
    monkeypatch.delenv("DB_POOL_MAX", raising=False)
    assert get_pool_kwargs()["pool_size"] == 10
    assert get_pool_kwargs()["max_overflow"] == 10

    monkeypatch.setenv("RUNTIME_MODE", "lambda")
    assert get_pool_kwargs()["pool_size"] == 2
    assert get_pool_kwargs()["max_overflow"] == 0

    monkeypatch.setenv("DB_POOL_MAX", "4")
    assert get_pool_kwargs()["pool_size"] == 4


def test_local_disk_storage_roundtrip_and_traversal_guard():
    with tempfile.TemporaryDirectory() as tmp:
        storage = LocalDiskStorage(tmp)
        saved = storage.put_object("photos/p1.jpg", b"img-bytes", "image/jpeg")
        assert "p1.jpg" in saved
        assert storage.get_object_bytes("photos/p1.jpg") == b"img-bytes"
        assert storage.get_signed_download_url("photos/p1.jpg") == "/uploads/photos/p1.jpg"
        storage.delete_object("photos/p1.jpg")
        assert storage.get_object_bytes("photos/p1.jpg") is None
        with pytest.raises(ValueError):
            storage.put_object("../escape.txt", b"bad")


def test_s3_storage_operations(monkeypatch):
    reset_storage_adapter_for_test()
    fake_client = MagicMock()
    fake_client.get_object.return_value = {"Body": io.BytesIO(b"pdf-bytes")}
    fake_client.generate_presigned_url.return_value = "https://signed.example.test/obj"

    s3 = S3Storage(bucket="crm-docs", prefix="prod", client=fake_client)
    uri = s3.put_object("agreements/a1.pdf", b"pdf-bytes", "application/pdf")
    assert uri == "s3://crm-docs/prod/agreements/a1.pdf"
    assert s3.get_object_bytes(uri) == b"pdf-bytes"
    assert s3.get_signed_download_url(uri) == "https://signed.example.test/obj"
    assert s3.get_signed_upload_url("photos/p1.jpg", "image/jpeg") == "https://signed.example.test/obj"
    s3.delete_object(uri)
    fake_client.delete_object.assert_called_once()

    monkeypatch.setenv("STORAGE_DRIVER", "local")
    assert get_storage_adapter().driver == "local"
    reset_storage_adapter_for_test()


def test_worker_lambda_dispatches_all_7_jobs_and_rejects_unknown():
    worker_lambda.reset_worker_state_for_test()
    mocks = {name: AsyncMock(return_value=f"{name}-ok") for name in worker_lambda.WORKER_JOBS}
    with patch.dict(worker_lambda.WORKER_JOBS, mocks), \
         patch("app.worker_lambda.verify_database_roles", new=AsyncMock()):
        for name in list(mocks.keys()):
            res = worker_lambda.handler({"job": name})
            assert res["ok"] is True
            assert res["job"] == name
            assert res["result"] == f"{name}-ok"
        with pytest.raises(ValueError, match="Unknown worker job"):
            worker_lambda.handler({"job": "unknown_job"})


def test_event_bus_and_ws_lambda_in_serverless_mode(monkeypatch):
    monkeypatch.setenv("EVENT_BUS_DRIVER", "apigw-ws")
    monkeypatch.setenv("WS_CONNECTIONS_TABLE", "ws-connections")
    monkeypatch.setenv("WS_API_ENDPOINT", "https://ws.example.test/prod")

    class GoneException(Exception):
        pass

    dynamo = MagicMock()
    dynamo.query.return_value = {
        "Items": [{"connectionId": {"S": "c-ok"}}, {"connectionId": {"S": "c-gone"}}]
    }
    apigw = MagicMock()

    def _post(ConnectionId, Data):
        if ConnectionId == "c-gone":
            raise GoneException("stale")

    apigw.post_to_connection.side_effect = _post
    event_bus.configure_for_test(dynamo_client=dynamo, apigw_client=apigw)

    event_bus.broadcast_sync("JOB_UPDATED", {"id": "j1"}, tenant_id="t-1")
    assert apigw.post_to_connection.call_count == 2
    dynamo.delete_item.assert_called_once()

    with patch("app.ws_lambda.authenticate", new=AsyncMock(return_value={"id": "u1", "tenantId": "t-1"})):
        res = ws_lambda.handler({
            "requestContext": {"routeKey": "$connect", "connectionId": "c-new"},
            "queryStringParameters": {"token": "jwt-123"},
        })
        assert res["statusCode"] == 200
        dynamo.put_item.assert_called_once()

    with patch("app.ws_lambda.authenticate", new=AsyncMock(side_effect=Exception("bad"))):
        res_bad = ws_lambda.handler({
            "requestContext": {"routeKey": "$connect", "connectionId": "c-bad"},
        })
        assert res_bad["statusCode"] == 401

    res_disc = ws_lambda.handler({
        "requestContext": {"routeKey": "$disconnect", "connectionId": "c-new"},
        "queryStringParameters": {"tenantId": "t-1"},
    })
    assert res_disc["statusCode"] == 200
    assert ws_lambda.handler({"requestContext": {}})["statusCode"] == 400
    assert ws_lambda.handler({"requestContext": {"routeKey": "$default", "connectionId": "c-1"}})["statusCode"] == 200
    event_bus.configure_for_test(dynamo_client=None, apigw_client=None)


def test_serverless_edge_cases_and_lambda_handler_import(monkeypatch):
    import importlib
    import sys

    # 1. lambda_handler import with stubbed mangum
    fake_mangum = MagicMock()
    fake_mangum.Mangum.return_value = lambda event, ctx: {"statusCode": 200}
    with patch.dict(sys.modules, {"mangum": fake_mangum}):
        sys.modules.pop("app.lambda_handler", None)
        mod = importlib.import_module("app.lambda_handler")
        assert callable(mod.handler)
        sys.modules.pop("app.lambda_handler", None)

    # 2. Storage edge cases: missing bucket, NoSuchKey, cached s3 adapter, local upload url
    with pytest.raises(ValueError, match="STORAGE_S3_BUCKET"):
        S3Storage(bucket="")

    class NotFoundErr(Exception):
        response = {"Error": {"Code": "NoSuchKey"}}

    class BoomErr(Exception):
        response = {"Error": {"Code": "AccessDenied"}}

    fake_s3 = MagicMock()
    fake_s3.get_object.side_effect = NotFoundErr()
    s3 = S3Storage(bucket="b", client=fake_s3)
    assert s3.get_object_bytes("missing.pdf") is None
    fake_s3.get_object.side_effect = BoomErr()
    with pytest.raises(BoomErr):
        s3.get_object_bytes("denied.pdf")

    with tempfile.TemporaryDirectory() as tmp:
        local = LocalDiskStorage(tmp)
        assert local.get_signed_upload_url("a.txt", "text/plain") is None
        local.delete_object("does-not-exist.txt")

    reset_storage_adapter_for_test()
    monkeypatch.setenv("STORAGE_DRIVER", "s3")
    monkeypatch.setenv("STORAGE_S3_BUCKET", "b")
    with patch("app.core.storage.S3Storage", return_value=s3):
        assert get_storage_adapter() is s3
        assert get_storage_adapter() is s3  # cached hit
    reset_storage_adapter_for_test()

    # 3. EventBus missing env guards & non-410 error
    monkeypatch.delenv("WS_CONNECTIONS_TABLE", raising=False)
    monkeypatch.delenv("WS_API_ENDPOINT", raising=False)
    with pytest.raises(RuntimeError, match="WS_CONNECTIONS_TABLE"):
        event_bus.register_ws_connection("c1", "t1")
    event_bus.unregister_ws_connection("c1", "t1")  # no-op when table unset
    event_bus._broadcast_websocket("t1", "{}")  # no-op when table unset
    with pytest.raises(RuntimeError, match="WS_API_ENDPOINT"):
        event_bus._get_apigw()


def test_s3_upload_and_download_paths_in_routes(client, mock_db_session, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    fake_storage = MagicMock()
    fake_storage.put_object.return_value = "s3://crm-docs/onboarding/doc.pdf"
    fake_storage.get_object_bytes.return_value = b"%PDF-1.4"

    monkeypatch.setenv("STORAGE_DRIVER", "s3")
    with patch("app.core.storage.get_storage_adapter", return_value=fake_storage), \
         patch("app.domains.crm.routes_properties.get_storage_adapter", return_value=fake_storage):
        # Property photo upload via S3
        r_photo = client.post(
            f"/api/v1/properties/{uuid4()}/photos",
            files={"photo": ("yard.jpg", b"jpg-bytes", "image/jpeg")},
        )
        assert r_photo.status_code == 200
        assert r_photo.json()["url"] == "s3://crm-docs/onboarding/doc.pdf"

        # HR document download via S3 (hit + 404 miss)
        doc_id = str(uuid4())
        mock_db_session.set_results([SimpleNamespace(id=doc_id, file_path="s3://crm-docs/onboarding/doc.pdf")])
        r_dl = client.get(f"/api/v1/hr/documents/{doc_id}/download")
        assert r_dl.status_code == 200
        assert r_dl.content == b"%PDF-1.4"

        fake_storage.get_object_bytes.return_value = None
        mock_db_session.set_results([SimpleNamespace(id=doc_id, file_path="s3://crm-docs/onboarding/missing.pdf")])
        r_miss = client.get(f"/api/v1/hr/documents/{doc_id}/download")
        assert r_miss.status_code == 404


