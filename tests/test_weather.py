from __future__ import annotations

import unittest
from pathlib import Path

from todo_sync.artifacts import render_weather_xth
from todo_sync.weather import build_request_url, normalize_weather
from todo_sync.weather_render import HEIGHT, WIDTH, _build_timeline, render_weather_page
from todo_sync.xth import decode_xth, read_header


def fixture() -> dict:
    times = [f"2026-08-12T{hour:02d}:00" for hour in range(24)] + [
        f"2026-08-13T{hour:02d}:00" for hour in range(11)
    ]
    return {
        "timezone": "Asia/Shanghai",
        "current": {
            "time": times[10],
            "temperature_2m": 32.2,
            "apparent_temperature": 35.1,
            "relative_humidity_2m": 67,
            "weather_code": 2,
            "is_day": 1,
        },
        "hourly": {
            "time": times,
            "temperature_2m": [26 + index / 3 for index in range(35)],
            "weather_code": [2] * 35,
            "precipitation_probability": [0] * 35,
        },
        "daily": {
            "temperature_2m_max": [34.1, 35.0],
            "temperature_2m_min": [25.6, 26.2],
            "sunrise": ["2026-08-12T06:04", "2026-08-13T06:05"],
            "sunset": ["2026-08-12T19:01", "2026-08-13T19:00"],
        },
    }


class WeatherTests(unittest.TestCase):
    def test_forecast_request_contains_every_rendered_weather_field(self):
        url = build_request_url()
        self.assertIn("forecast_hours=48", url)
        self.assertIn("apparent_temperature", url)
        self.assertIn("relative_humidity_2m", url)
        self.assertIn("sunrise", url)

    def test_weather_fetch_path_has_no_air_quality_request(self):
        root = Path(__file__).resolve().parents[1]
        app_source = (root / "src/todo_sync/app.py").read_text(encoding="utf-8")
        weather_source = (root / "src/todo_sync/weather.py").read_text(encoding="utf-8")

        self.assertNotIn("fetch_air_quality_raw", app_source)
        self.assertNotIn("AIR_QUALITY_API_URL", weather_source)

    def test_packaged_renderer_keeps_14_row_hourly_contract(self):
        weather = normalize_weather(fixture())
        weather["fetched_at"] = "2026-08-12T10:37:12+08:00"
        image, report = render_weather_page(weather)
        self.assertEqual(image.size, (WIDTH, HEIGHT))
        self.assertEqual(len(_build_timeline(weather)), 14)
        self.assertEqual(report["layout"], "weather-hourly-14-row-v2.3.2")
        self.assertEqual(report["icon_assets"], "epaper-bold-line-art-v2.2.2")
        self.assertEqual(report["precipitation_font_size"], 14)
        self.assertEqual(report["temperature_right"], 214)
        self.assertEqual(report["timeline_rows_rendered"], 14)
        self.assertEqual(report["updated_at_text"], "更新于：2026.08.12 10:37")
        self.assertEqual(report["section_title"], "未来逐小时")
        self.assertEqual(report["update_font_size"], 18)
        self.assertEqual(report["updated_at_right_x"], WIDTH - 24)
        self.assertEqual(report["updated_at_y"], 248)
        self.assertEqual(report["event_center_x"], 138)
        self.assertEqual(report["summary_temperature_range"], "26~34°")
        self.assertEqual(report["summary_humidity"], "湿度 67%")
        self.assertEqual(report["summary_apparent_temperature"], "体感 35°")
        self.assertNotIn("summary_air_quality", report)
        self.assertEqual(report["summary_meta_left_x"], 368)
        self.assertEqual(report["summary_meta_font_size"], 24)
        self.assertEqual(report["summary_apparent_y"], 101)
        self.assertEqual(report["summary_humidity_y"], 157)
        self.assertEqual(report["row_height"], 65)
        self.assertEqual(report["table_bottom"], 773)
        self.assertEqual(report["bottom_margin"], 19)
        self.assertTrue(report["center_divider_matches_last_separator"])

    def test_timeline_starts_at_next_whole_hour_without_update_row(self):
        weather = normalize_weather(fixture())
        weather["fetched_at"] = "2026-08-12T10:37:00+08:00"

        timeline = _build_timeline(weather)

        self.assertEqual(timeline[0]["timeline_type"], "weather")
        self.assertEqual(timeline[0]["time"], "2026-08-12T11:00:00+08:00")
        self.assertNotIn("update", {row.get("kind") for row in timeline})

    def test_timeline_uses_events_within_first_fourteen_slots(self):
        weather = normalize_weather(fixture())

        timeline = _build_timeline(weather)

        self.assertEqual(len(timeline), 14)
        event_count = sum(row.get("timeline_type") == "event" for row in timeline)
        hour_count = sum(row.get("timeline_type") == "weather" for row in timeline)
        self.assertEqual((hour_count, event_count), (13, 1))

    def test_weather_xth_round_trip_is_x3_four_gray_format(self):
        data = render_weather_xth(normalize_weather(fixture()), None)
        header = read_header(data)
        self.assertEqual((header.width, header.height, header.color_mode, header.compression, header.data_size), (528, 792, 1, 0, 104544))
        self.assertEqual(decode_xth(data).size, (528, 792))


if __name__ == "__main__":
    unittest.main()
