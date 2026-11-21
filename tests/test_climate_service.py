import pytest
from app.domains.analytics.climate_service import ClimateService


@pytest.mark.asyncio
async def test_climate_service_weather_descriptions_and_fallback():
    assert ClimateService.get_weather_description(0) == "Clear Sky"
    assert ClimateService.get_weather_description(61) == "Rain (Sustained)"
    assert ClimateService.get_weather_description(95) == "Thunderstorm"

    impact = ClimateService.evaluate_pest_impact(90.0, 75.0, 0.5, 20.0)
    assert "Excessive heat" in impact
    assert "High relative humidity" in impact

    fallback = ClimateService.get_fallback_climate(34.05, -118.24)
    assert fallback["source"] == "offline-ambient-fallback"
    assert fallback["cached"] is False
