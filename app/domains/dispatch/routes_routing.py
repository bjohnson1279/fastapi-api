"""POST /api/v1/routing/optimize: order a technician's stops with the OSRM trip service (same contract as Express)."""
from typing import Any, Dict

from fastapi import APIRouter, Body, HTTPException

from app.domains.dispatch.routing_service import RoutingService

router = APIRouter()
MAX_STOPS = 100


def _valid(coordinates: Any) -> bool:
    if not isinstance(coordinates, list) or not 2 <= len(coordinates) <= MAX_STOPS:
        return False
    for pair in coordinates:
        if not isinstance(pair, list) or len(pair) != 2:
            return False
        lng, lat = pair
        if isinstance(lng, bool) or isinstance(lat, bool) or not isinstance(lng, (int, float)) or not isinstance(lat, (int, float)):
            return False
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            return False
    return True


@router.post("/optimize")
async def optimize_route(payload: Dict[str, Any] = Body(...)):
    coordinates = payload.get("coordinates")
    if not _valid(coordinates):
        raise HTTPException(status_code=400, detail=f"Coordinates array required: 2 to {MAX_STOPS} [longitude, latitude] pairs")
    try:
        return await RoutingService().optimize_route(coordinates)
    except Exception:
        raise HTTPException(status_code=502, detail="Route optimization is unavailable")
