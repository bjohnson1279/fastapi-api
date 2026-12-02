from typing import List, Union, Tuple, Dict, Any
from app.domain.sales.geo_coordinate import GeoCoordinate


class TerritoryPolygon:
    def __init__(self, coordinates: List[Union[GeoCoordinate, Tuple[float, float], List[float], Dict[str, Any]]]):
        if not coordinates or not isinstance(coordinates, (list, tuple)) or len(coordinates) < 3:
            raise ValueError(f"Territory polygon must contain at least 3 coordinates. Received: {len(coordinates) if coordinates else 0}")

        parsed: List[GeoCoordinate] = []
        for coord in coordinates:
            if isinstance(coord, GeoCoordinate):
                parsed.append(coord)
            elif isinstance(coord, (list, tuple)) and len(coord) >= 2:
                parsed.append(GeoCoordinate(coord[0], coord[1]))
            elif isinstance(coord, dict) and 'lat' in coord and 'lng' in coord:
                parsed.append(GeoCoordinate(float(coord['lat']), float(coord['lng'])))
            else:
                raise ValueError(f"Malformed coordinate in polygon: {coord}")

        self.coordinates: Tuple[GeoCoordinate, ...] = tuple(parsed)

    def contains_point(self, point: GeoCoordinate) -> bool:
        inside = False
        n = len(self.coordinates)
        j = n - 1
        for i in range(n):
            xi = self.coordinates[i].lng
            yi = self.coordinates[i].lat
            xj = self.coordinates[j].lng
            yj = self.coordinates[j].lat

            intersect = ((yi > point.lat) != (yj > point.lat)) and (
                point.lng < (xj - xi) * (point.lat - yi) / (yj - yi) + xi
            )
            if intersect:
                inside = not inside
            j = i
        return inside
