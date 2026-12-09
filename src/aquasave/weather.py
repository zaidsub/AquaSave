
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from aquasave import validators
from aquasave.models import RAIN_THRESHOLD_MM

API_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 10
STEP_HOURS = 3                       
DEFAULT_LAT, DEFAULT_LON = 40.42, -3.70  # Madrid


def fetch_hourly_rain(lat: float, lon: float) -> list[tuple[datetime, float]]:
    """Ask the API for hourly rain (mm) for yesterday, today and tomorrow."""
    lat = validators.validate_number(lat, "latitude", -90, 90)
    lon = validators.validate_number(lon, "longitude", -180, 180)
    query = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "hourly": "precipitation",
        "past_days": 1,
        "forecast_days": 2,
        "timezone": "auto",
    })
    try:
        with urllib.request.urlopen(f"{API_URL}?{query}", timeout=TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError):
        raise ConnectionError("could not reach the weather service, check your internet connection") from None
    except json.JSONDecodeError:
        raise ConnectionError("the weather service sent an unreadable answer") from None

    try:
        times = payload["hourly"]["time"]
        amounts = payload["hourly"]["precipitation"]
    except (KeyError, TypeError):
        raise ConnectionError("unexpected answer from the weather service") from None
    return [(validators.parse_timestamp(t), float(mm or 0.0)) for t, mm in zip(times, amounts)]


def rain_summary(hourly: list[tuple[datetime, float]], now: datetime | None = None) -> dict:
    """Rain in the last 24 h and the next 24 h, and whether that means skipping watering."""
    now = now or datetime.now()
    past = sum(mm for moment, mm in hourly if now - timedelta(hours=24) < moment <= now)
    upcoming = sum(mm for moment, mm in hourly if now < moment <= now + timedelta(hours=24))
    if past >= RAIN_THRESHOLD_MM:
        advice = "SKIP watering: it already rained enough"
    elif upcoming >= RAIN_THRESHOLD_MM:
        advice = "SKIP watering: rain is expected in the next 24 h"
    else:
        advice = "No useful rain: follow the recommend report"
    return {"rain_last_24h_mm": round(past, 1), "rain_next_24h_mm": round(upcoming, 1), "advice": advice}


def to_readings(hourly: list[tuple[datetime, float]], sensor_id: str,
                now: datetime | None = None) -> list[dict]:
    """Turn the last 24 h of hourly rain into 3-hour weather-station readings."""
    now = now or datetime.now()
    slots = {}                                      # slot start -> mm (accumulation pattern)
    for moment, mm in hourly:
        if now - timedelta(hours=24) < moment <= now:
            slot = moment.replace(hour=moment.hour - moment.hour % STEP_HOURS)
            slots[slot] = slots.get(slot, 0.0) + mm
    return [
        {"sensor_id": sensor_id, "timestamp": validators.format_timestamp(slot), "value": round(mm, 1)}
        for slot, mm in sorted(slots.items())
    ]