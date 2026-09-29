import os
import httpx


class RoutingService:
    def __init__(self):
        self.osrm_base_url = os.environ.get('OSRM_BASE_URL', 'http://router.project-osrm.org')

    async def optimize_route(self, coordinates: list[list[float]]) -> dict:
        """
        Calculates optimal route for a list of [longitude, latitude] pairs using OSRM Trip service (TSP solver).
        First coordinate = start, last = end.
        """
        coords_string = ';'.join(f"{c[0]},{c[1]}" for c in coordinates)
        url = f"{self.osrm_base_url}/trip/v1/driving/{coords_string}?source=first&destination=last&roundtrip=false"

        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=30.0)
            response.raise_for_status()
            data = response.json()

        if data.get('code') != 'Ok':
            raise Exception(f"OSRM routing failed: {data.get('code')}")

        trip = data['trips'][0]
        waypoints = sorted(data['waypoints'], key=lambda w: w['waypoint_index'])

        return {
            "success": True,
            "sequence": waypoints,
            "duration": trip['duration'],
            "distance": trip['distance'],
            "geometry": trip.get('geometry'),
        }
