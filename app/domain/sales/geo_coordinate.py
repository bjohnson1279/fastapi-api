class GeoCoordinate:
    def __init__(self, lat: float, lng: float):
        if not isinstance(lat, (int, float)) or lat < -90 or lat > 90:
            raise ValueError(f"Invalid latitude '{lat}': must be between -90 and 90.")
        if not isinstance(lng, (int, float)) or lng < -180 or lng > 180:
            raise ValueError(f"Invalid longitude '{lng}': must be between -180 and 180.")

        self.lat = float(lat)
        self.lng = float(lng)

    def equals(self, other: object) -> bool:
        if not isinstance(other, GeoCoordinate):
            return False
        return abs(self.lat - other.lat) < 1e-7 and abs(self.lng - other.lng) < 1e-7

    def __eq__(self, other: object) -> bool:
        return self.equals(other)

    def __str__(self) -> str:
        return f"({self.lat}, {self.lng})"

    def __repr__(self) -> str:
        return f"GeoCoordinate({self.lat}, {self.lng})"
