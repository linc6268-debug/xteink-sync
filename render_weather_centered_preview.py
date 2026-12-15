from __future__ import annotations

import json
from pathlib import Path

from todo_sync.artifacts import render_weather_xth
from todo_sync.weather import normalize_weather
from todo_sync.weather_render import render_weather_page
from todo_sync.xth import decode_xth, read_header


def main() -> None:
    root = Path(__file__).resolve().parent
    output = root / "preview-v2.3.6-weather"
    output.mkdir(exist_ok=True)
    raw = json.loads((root / "fixtures/weather-example.json").read_text(encoding="utf-8"))
    raw["current"]["time"] = "2026-08-12T18:08:12+08:00"
    raw["current"]["temperature_2m"] = 32
    raw["current"]["apparent_temperature"] = 33
    raw["current"]["relative_humidity_2m"] = 67
    raw["daily"]["temperature_2m_min"][0] = 26
    raw["daily"]["temperature_2m_max"][0] = 34
    weather = normalize_weather(raw)
    # Fixed preview timestamp so the placement and exact display format can be reviewed.
    weather["fetched_at"] = "2026-08-12T18:08:12+08:00"
    image, report = render_weather_page(weather)
    data = render_weather_xth(weather, None)
    header = read_header(data)
    image.save(output / "Weather.png")
    (output / "Weather.xth").write_bytes(data)
    decode_xth(data).save(output / "Weather.decoded.png")
    report["xth"] = {
        "width": header.width,
        "height": header.height,
        "color_mode": header.color_mode,
        "compression": header.compression,
        "data_size": header.data_size,
        "file_size": len(data),
    }
    (output / "build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
