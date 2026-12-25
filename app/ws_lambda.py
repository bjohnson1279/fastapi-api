import asyncio
from app.core.auth import authenticate
from app.domains.comms.event_bus import event_bus


async def _handle(event: dict):
    rc = (event or {}).get("requestContext") or {}
    route_key = rc.get("routeKey")
    connection_id = rc.get("connectionId")
    if not connection_id:
        return {"statusCode": 400, "body": "Missing connectionId"}

    headers = (event or {}).get("headers") or {}
    qs = (event or {}).get("queryStringParameters") or {}

    if route_key == "$connect":
        token = headers.get("Authorization") or headers.get("authorization")
        if not token and qs.get("token"):
            token = f"Bearer {qs['token']}"
        try:
            actor = await authenticate(token)
            event_bus.register_ws_connection(connection_id, actor["tenantId"], actor.get("id"))
            return {"statusCode": 200, "body": "Connected"}
        except Exception:
            return {"statusCode": 401, "body": "Unauthorized"}

    if route_key == "$disconnect":
        tenant_id = (rc.get("authorizer") or {}).get("tenantId") or qs.get("tenantId")
        if tenant_id:
            event_bus.unregister_ws_connection(connection_id, tenant_id)
        return {"statusCode": 200, "body": "Disconnected"}

    return {"statusCode": 200, "body": "OK"}


def handler(event, context=None):
    return asyncio.run(_handle(event))
