import time
from typing import Dict, Any
import httpx


_climate_cache: Dict[str, Dict[str, Any]] = {}
CACHE_TTL_SEC = 30 * 60  # 30 minutes


class ClimateService:
    @staticmethod
    def get_weather_description(code: int) -> str:
        if code == 0:
            return "Clear Sky"
        elif code == 1:
            return "Mainly Clear"
        elif code == 2:
            return "Partly Cloudy"
        elif code == 3:
            return "Overcast"
        elif 45 <= code <= 48:
            return "Fog / Deposition Fog"
        elif 51 <= code <= 55:
            return "Drizzle"
        elif 61 <= code <= 65:
            return "Rain (Sustained)"
        elif 71 <= code <= 77:
            return "Snow / Freezing Precipitation"
        elif 80 <= code <= 82:
            return "Rain Showers"
        elif 95 <= code <= 99:
            return "Thunderstorm"
        return "Ambient Weather"

    @classmethod
    def evaluate_pest_impact(cls, temp: float, humidity: float, rain: float, wind: float) -> str:
        notes = []
        if temp >= 85:
            notes.append(f"Excessive heat ({temp:.1f}°F) forces subterranean termites, fire ants, and wasps into active swarming")
        elif temp <= 50:
            notes.append(f"Low ambient temperature ({temp:.1f}°F) drives rodents and cockroaches to seek warmth and harborage indoors")
        else:
            notes.append(f"Optimal temperature range ({temp:.1f}°F) supports aggressive surface foraging")

        if humidity >= 70:
            notes.append(f"High relative humidity ({humidity:.0f}%) accelerates spore/fungal growth and shortens pest reproductive cycles")
        elif humidity <= 35:
            notes.append(f"Low humidity ({humidity:.0f}%) triggers pest searches for indoor plumbing and structural moisture")

        if rain >= 0.25:
            notes.append(f"Recent precipitation ({rain:.2f} in) degrades perimeter chemical barriers and saturates nesting burrows")

        if wind >= 15:
            notes.append(f"High winds ({wind:.1f} mph) limit flying pest dispersal and cause clustering at foundation wall bases")

        return ". ".join(notes) + "."

    @classmethod
    def get_fallback_climate(cls, lat: float, lng: float) -> Dict[str, Any]:
        from datetime import datetime
        month = datetime.now().month
        base_temp = 72.0
        base_humidity = 55.0

        if 6 <= month <= 8:
            base_temp = 86.0
            base_humidity = 65.0
        elif month in [12, 1, 2]:
            base_temp = 42.0
            base_humidity = 45.0

        cond = cls.get_weather_description(1)
        impact = cls.evaluate_pest_impact(base_temp, base_humidity, 0.0, 6.0)

        return {
            "latitude": round(lat, 3),
            "longitude": round(lng, 3),
            "temperature": base_temp,
            "temperatureUnit": "fahrenheit",
            "relativeHumidity": base_humidity,
            "precipitation": 0.0,
            "windSpeed": 6.0,
            "weatherCode": 1,
            "conditionSummary": cond,
            "pestActivityImpact": impact,
            "source": "offline-ambient-fallback",
            "cached": False,
        }

    @classmethod
    async def get_climate_data(cls, lat: float, lng: float) -> Dict[str, Any]:
        rounded_lat = round(lat, 3)
        rounded_lng = round(lng, 3)
        cache_key = f"{rounded_lat},{rounded_lng}"

        now_sec = time.time()
        cached = _climate_cache.get(cache_key)
        if cached and cached.get("expires_at", 0) > now_sec:
            res = dict(cached["data"])
            res["cached"] = True
            return res

        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={rounded_lat}&longitude={rounded_lng}"
            "&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,weather_code"
            "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch"
        )

        try:
            async with httpx.AsyncClient(timeout=3.5) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    curr = data.get("current", {})
                    temp = float(curr.get("temperature_2m", 72.0))
                    hum = float(curr.get("relative_humidity_2m", 50.0))
                    precip = float(curr.get("precipitation", 0.0))
                    wind = float(curr.get("wind_speed_10m", 5.0))
                    code = int(curr.get("weather_code", 0))

                    cond = cls.get_weather_description(code)
                    impact = cls.evaluate_pest_impact(temp, hum, precip, wind)

                    result = {
                        "latitude": rounded_lat,
                        "longitude": rounded_lng,
                        "temperature": temp,
                        "temperatureUnit": "fahrenheit",
                        "relativeHumidity": hum,
                        "precipitation": precip,
                        "windSpeed": wind,
                        "weatherCode": code,
                        "conditionSummary": cond,
                        "pestActivityImpact": impact,
                        "source": "open-meteo",
                        "cached": False,
                    }

                    _climate_cache[cache_key] = {
                        "data": result,
                        "expires_at": now_sec + CACHE_TTL_SEC,
                    }
                    return result
        except Exception:
            pass

        return cls.get_fallback_climate(rounded_lat, rounded_lng)
