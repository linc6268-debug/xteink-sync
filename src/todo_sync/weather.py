"""Fetch and normalize the weather fields needed by the Xteink 24-hour page."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


API_URL = "https://api.open-meteo.com/v1/forecast"
# Example location. Set the city and coordinates together before deployment.
DEFAULT_LOCATION = {
    "name": "北京",
    "name_en": "Beijing",
    "latitude": 39.9042,
    "longitude": 116.4074,
    "timezone": "Asia/Shanghai",
}

CURRENT_FIELDS = (
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "weather_code",
    "is_day",
)
HOURLY_FIELDS = ("temperature_2m", "weather_code", "precipitation_probability")
DAILY_FIELDS = ("temperature_2m_max", "temperature_2m_min", "sunrise", "sunset")


def _condition(code: int, is_day: bool) -> tuple[str, str]:
    """Map Open-Meteo WMO weather codes to a compact Chinese label and icon key."""
    if code == 0:
        return ("晴", "sun" if is_day else "moon")
    if code == 1:
        return ("晴间多云", "partly" if is_day else "cloud")
    if code == 2:
        return ("多云", "partly" if is_day else "cloud")
    if code == 3:
        return ("阴", "cloud")
    if code in (45, 48):
        return ("雾", "fog")
    if code in (51, 53, 55, 56, 57):
        return ("毛毛雨", "drizzle")
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return ("雨", "rain")
    if code in (71, 73, 75, 77, 85, 86):
        return ("雪", "snow")
    if code in (95, 96, 99):
        return ("雷暴", "storm")
    return ("未知", "cloud")


def _as_float(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"天气接口字段 {field} 不是数字")
    return float(value)


def _as_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"天气接口字段 {field} 不是数字")
    return int(value)


def _required(mapping: dict[str, Any], field: str) -> Any:
    if field not in mapping:
        raise ValueError(f"天气接口缺少字段：{field}")
    return mapping[field]


def _parse_local_timestamp(value: Any, field: str, zone: ZoneInfo) -> datetime:
    """Parse an API timestamp, preserving explicit offsets and normalizing to its page zone."""
    try:
        timestamp = datetime.fromisoformat(str(value))
    except (TypeError, ValueError) as error:
        raise ValueError(f"天气接口字段 {field} 不是有效时间") from error
    return timestamp.astimezone(zone) if timestamp.tzinfo else timestamp.replace(tzinfo=zone)


def build_request_url(location: dict[str, Any] = DEFAULT_LOCATION) -> str:
    """Return a deterministic one-request URL for the full display payload."""
    query = {
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "timezone": location["timezone"],
        "forecast_hours": 48,
        "current": ",".join(CURRENT_FIELDS),
        "hourly": ",".join(HOURLY_FIELDS),
        "daily": ",".join(DAILY_FIELDS),
    }
    return f"{API_URL}?{urlencode(query)}"


def fetch_weather_raw(location: dict[str, Any] = DEFAULT_LOCATION, *, timeout: int = 15) -> dict[str, Any]:
    """Fetch Open-Meteo once. No cached or substitute values are generated on failure."""
    request = Request(
        build_request_url(location),
        headers={"Accept": "application/json", "User-Agent": "xteink-weather-preview/0.1"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"天气接口 HTTP {response.status}")
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise RuntimeError(f"天气接口 HTTP {error.code}") from error
    except URLError as error:
        raise RuntimeError(f"天气接口连接失败：{error.reason}") from error
    except TimeoutError as error:
        raise RuntimeError("天气接口请求超时") from error
    except json.JSONDecodeError as error:
        raise RuntimeError("天气接口返回的不是有效 JSON") from error
    if not isinstance(payload, dict):
        raise RuntimeError("天气接口返回的顶层数据不是对象")
    if payload.get("error"):
        raise RuntimeError(f"天气接口错误：{payload.get('reason', '未知错误')}")
    return payload


def normalize_weather(payload: dict[str, Any], location: dict[str, Any] = DEFAULT_LOCATION) -> dict[str, Any]:
    """Validate the API response and expose only the renderer's display contract."""
    current = _required(payload, "current")
    hourly = _required(payload, "hourly")
    daily = _required(payload, "daily")
    if not all(isinstance(section, dict) for section in (current, hourly, daily)):
        raise ValueError("天气接口响应结构不正确")

    hourly_times = _required(hourly, "time")
    hourly_temps = _required(hourly, "temperature_2m")
    hourly_codes = _required(hourly, "weather_code")
    hourly_rain = _required(hourly, "precipitation_probability")
    arrays = (hourly_times, hourly_temps, hourly_codes, hourly_rain)
    if not all(isinstance(values, list) for values in arrays) or len(hourly_times) < 24:
        raise ValueError("天气接口未返回足够的逐小时预报")
    if len({len(values) for values in arrays}) != 1:
        raise ValueError("天气接口逐小时数组长度不一致")

    timezone = str(payload.get("timezone") or location["timezone"])
    try:
        zone = ZoneInfo(timezone)
    except Exception as error:
        raise ValueError(f"天气接口时区无效：{timezone}") from error

    current_code = _as_int(_required(current, "weather_code"), "current.weather_code")
    relative_humidity = _as_int(
        _required(current, "relative_humidity_2m"),
        "current.relative_humidity_2m",
    )
    if not 0 <= relative_humidity <= 100:
        raise ValueError("天气接口字段 current.relative_humidity_2m 超出 0~100%")
    is_day = bool(_as_int(_required(current, "is_day"), "current.is_day"))
    condition, icon = _condition(current_code, is_day)
    observed = _parse_local_timestamp(_required(current, "time"), "current.time", zone)
    parsed_hourly_times = [
        _parse_local_timestamp(value, f"hourly.time[{index}]", zone)
        for index, value in enumerate(hourly_times)
    ]
    if parsed_hourly_times != sorted(parsed_hourly_times) or len(set(parsed_hourly_times)) != len(parsed_hourly_times):
        raise ValueError("天气接口逐小时时间必须严格递增且不可重复")

    for key in DAILY_FIELDS:
        values = _required(daily, key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"天气接口未返回 {key}")

    daily_times: dict[str, dict[str, datetime]] = {}
    daily_arrays = (daily["sunrise"], daily["sunset"])
    if not all(isinstance(values, list) for values in daily_arrays) or len(daily["sunrise"]) != len(daily["sunset"]):
        raise ValueError("天气接口日出日落数组不一致")
    for index, (sunrise, sunset) in enumerate(zip(daily["sunrise"], daily["sunset"])):
        sunrise_time = _parse_local_timestamp(sunrise, f"daily.sunrise[{index}]", zone)
        sunset_time = _parse_local_timestamp(sunset, f"daily.sunset[{index}]", zone)
        if sunrise_time >= sunset_time:
            raise ValueError("天气接口日出时间必须早于日落时间")
        daily_times[sunrise_time.date().isoformat()] = {"sunrise": sunrise_time, "sunset": sunset_time}

    rows = []
    for index, timestamp in enumerate(parsed_hourly_times):
        if timestamp <= observed:
            continue
        code = _as_int(hourly_codes[index], f"hourly.weather_code[{index}]")
        daylight = daily_times.get(timestamp.date().isoformat())
        is_daylight = bool(daylight and daylight["sunrise"] <= timestamp < daylight["sunset"])
        label, row_icon = _condition(code, is_daylight)
        probability = _as_int(hourly_rain[index], f"hourly.precipitation_probability[{index}]")
        rows.append(
            {
                "time": timestamp.isoformat(),
                "hour": timestamp.strftime("%H:%M"),
                "temperature_c": _as_float(hourly_temps[index], f"hourly.temperature_2m[{index}]"),
                "weather_code": code,
                "condition": label,
                "icon": row_icon,
                "precipitation_probability": probability,
            }
        )
        if len(rows) == 23:
            break
    if len(rows) != 23:
        raise ValueError("天气接口中没有 23 条晚于更新时间的整点预报")

    astronomy_events = []
    for events in daily_times.values():
        for kind, event_time in events.items():
            if event_time > observed:
                astronomy_events.append({"time": event_time.isoformat(), "kind": kind, "label": "日出" if kind == "sunrise" else "日落"})
    astronomy_events.sort(key=lambda event: (event["time"], event["kind"]))
    if len({(event["time"], event["kind"]) for event in astronomy_events}) != len(astronomy_events):
        raise ValueError("天气接口未来日出日落事件重复")
    if len(astronomy_events) < 2:
        raise ValueError("天气接口未返回两次未来日出或日落事件")
    return {
        "source": "Open-Meteo",
        "location": {**location, "timezone": timezone},
        "updated_at": observed.isoformat(),
        "current": {
            "temperature_c": _as_float(_required(current, "temperature_2m"), "current.temperature_2m"),
            "apparent_temperature_c": _as_float(_required(current, "apparent_temperature"), "current.apparent_temperature"),
            "relative_humidity_percent": relative_humidity,
            "weather_code": current_code,
            "condition": condition,
            "icon": icon,
            "is_day": is_day,
        },
        "today": {
            "max_c": _as_float(daily["temperature_2m_max"][0], "daily.temperature_2m_max[0]"),
            "min_c": _as_float(daily["temperature_2m_min"][0], "daily.temperature_2m_min[0]"),
            "sunrise": str(daily["sunrise"][0]),
            "sunset": str(daily["sunset"][0]),
        },
        "hours": rows,
        "astronomy_events": astronomy_events[:2],
    }
