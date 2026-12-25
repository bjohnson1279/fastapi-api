import asyncio
import json
import os
import time


class EventBus:
    def __init__(self):
        self._queues = {}
        self._dynamo = None
        self._apigw = None

    def configure_for_test(self, dynamo_client=None, apigw_client=None):
        self._dynamo = dynamo_client
        self._apigw = apigw_client

    def _get_dynamo(self):
        if self._dynamo is None:
            import boto3
            self._dynamo = boto3.client("dynamodb", region_name=os.getenv("AWS_REGION", "us-east-1"))
        return self._dynamo

    def _get_apigw(self):
        endpoint = os.getenv("WS_API_ENDPOINT")
        if not endpoint:
            raise RuntimeError("WS_API_ENDPOINT is required when EVENT_BUS_DRIVER=apigw-ws")
        if self._apigw is None:
            import boto3
            self._apigw = boto3.client(
                "apigatewaymanagementapi",
                region_name=os.getenv("AWS_REGION", "us-east-1"),
                endpoint_url=endpoint,
            )
        return self._apigw

    def subscribe(self, tenant_id):
        if not tenant_id:
            raise ValueError('A verified tenant is required')
        q = asyncio.Queue(maxsize=100)
        self._queues[q] = tenant_id
        return q

    def unsubscribe(self, q):
        self._queues.pop(q, None)

    def register_ws_connection(self, connection_id: str, tenant_id: str, user_id: str = None):
        table = os.getenv("WS_CONNECTIONS_TABLE")
        if not table:
            raise RuntimeError("WS_CONNECTIONS_TABLE is required")
        item = {
            "tenantId": {"S": str(tenant_id)},
            "connectionId": {"S": str(connection_id)},
            "ttl": {"N": str(int(time.time()) + 60 * 60 * 12)},
        }
        if user_id:
            item["userId"] = {"S": str(user_id)}
        self._get_dynamo().put_item(TableName=table, Item=item)

    def unregister_ws_connection(self, connection_id: str, tenant_id: str):
        table = os.getenv("WS_CONNECTIONS_TABLE")
        if not table:
            return
        self._get_dynamo().delete_item(
            TableName=table,
            Key={"tenantId": {"S": str(tenant_id)}, "connectionId": {"S": str(connection_id)}},
        )

    async def broadcast(self, event_type, payload, tenant_id=None):
        self.broadcast_sync(event_type, payload, tenant_id)

    def broadcast_sync(self, event_type, payload, tenant_id=None):
        if not tenant_id:
            return
        if os.getenv("EVENT_BUS_DRIVER", "memory").lower() == "apigw-ws":
            self._broadcast_websocket(str(tenant_id), json.dumps({"type": event_type, "payload": payload}))
            return
        message = f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"
        for q, tenant in list(self._queues.items()):
            if tenant == tenant_id and not q.full():
                q.put_nowait(message)

    def _broadcast_websocket(self, tenant_id: str, serialized: str):
        table = os.getenv("WS_CONNECTIONS_TABLE")
        if not table:
            return
        dynamo = self._get_dynamo()
        apigw = self._get_apigw()
        res = dynamo.query(
            TableName=table,
            KeyConditionExpression="tenantId = :t",
            ExpressionAttributeValues={":t": {"S": tenant_id}},
        )
        for item in res.get("Items", []):
            conn_id = item.get("connectionId", {}).get("S")
            if not conn_id:
                continue
            try:
                apigw.post_to_connection(ConnectionId=conn_id, Data=serialized.encode("utf-8"))
            except Exception as exc:
                status = getattr(exc, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
                if status == 410 or exc.__class__.__name__ == "GoneException":
                    try:
                        self.unregister_ws_connection(conn_id, tenant_id)
                    except Exception:
                        pass


event_bus = EventBus()
