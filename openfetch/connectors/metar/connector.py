import json
import os
import hashlib
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async


class METARConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "METAR"

    @property
    def description(self) -> str:
        return "Aviation weather observations (METAR) for global airport stations."

    @property
    def category(self) -> str:
        return "Observations"

    @property
    def aliases(self) -> List[str]:
        return ["metar", "weather"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        return {
            "kord": {
                "label": "Chicago O'Hare (KORD)",
                "params": {"station": "KORD", "hours": 2},
            },
            "kjfk": {
                "label": "New York JFK (KJFK)",
                "params": {"station": "KJFK", "hours": 2},
            },
            "egll": {
                "label": "London Heathrow (EGLL)",
                "params": {"station": "EGLL", "hours": 2},
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        return {
            "station": {
                "type": "str",
                "default": "KORD",
                "description": "ICAO airport station code.",
                "example": "KLAX, KJFK, KORD, or EGLL",
            },
            "hours": {
                "type": "int",
                "default": 2,
                "description": "Historical observation window in hours.",
                "example": "2, 6, 12, or 24",
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        return {"station": "KORD", "hours": 2}

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        station = params.get("station", "KORD").strip().upper()
        hours = int(params.get("hours", 2))

        return {
            "url": "https://aviationweather.gov/api/data/metar",
            "params": {"ids": station, "format": "json", "hours": hours},
        }

    def preview(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        station = req["params"]["ids"]
        hours = req["params"]["hours"]
        return f"Fetch METAR reports for {station} over the last {hours} hours.\nRequest URL: {req['url']}?ids={station}&format=json&hours={hours}"

    def cache_key(self, params: Dict[str, Any]) -> str:
        station = params.get("station", "KORD").strip().upper()
        hours = int(params.get("hours", 2))
        # Cache updates every 10 minutes (METARs are hourly or special updates)
        # Using station code and dynamic time bucket
        import time

        time_bucket = int(time.time() / 600)  # 10-minute bucket
        hash_val = hashlib.md5(
            f"{station}_{hours}_{time_bucket}".encode("utf-8")
        ).hexdigest()[:10]
        return f"metar_{station.lower()}_{hash_val}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        station = params.get("station", "KORD").strip().upper()
        cli_command = f"openfetch fetch metar {station.lower()}"

        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message=f"Cache hit! Loaded weather reports for {station}.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        req_info = self.build_request(params)
        dest_file = cache_store.cache_dir / f"{ckey}.json"

        try:
            bytes_written = await download_file_async(
                url=req_info["url"],
                dest_path=str(dest_file),
                params=req_info["params"],
                progress_callback=progress_callback,
            )

            # Cache metadata (TTL: 10 minutes)
            cache_store.set(
                connector=self.name,
                query_key=ckey,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                params=params,
                ttl_seconds=600,  # 10 mins
            )

            preview_data = self.format_result(str(dest_file))
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                message=f"Successfully downloaded METAR reports for {station}.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to fetch METAR observations: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        if not os.path.exists(file_path):
            return "File not found."

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, list) or len(data) == 0:
                return "No METAR data returned for this station. Check that the airport ICAO code is valid."

            lines = []
            lines.append("=== METAR Weather Observations ===")

            # Show the most recent report (usually the first one)
            latest = data[0]
            station_id = latest.get("icaoId", "Unknown")
            name = latest.get("name", "Unknown Airport")
            obs_time = latest.get("obsTime", "N/A")
            raw_ob = latest.get("rawOb", "N/A")

            temp = latest.get("temp")
            dewp = latest.get("dewp")
            wspd = latest.get("wspd")
            wdir = latest.get("wdir")
            visib = latest.get("visib")
            altim = latest.get("altim")

            lines.append(f"Airport: {name} ({station_id})")
            lines.append(f"Observation Time: {obs_time}")
            lines.append(f"Raw METAR: {raw_ob}")
            lines.append("")

            lines.append("Current Metrics:")
            if temp is not None:
                lines.append(f" - Temperature: {temp}°C ({int(temp * 9 / 5 + 32)}°F)")
            if dewp is not None:
                lines.append(f" - Dewpoint: {dewp}°C ({int(dewp * 9 / 5 + 32)}°F)")
            if wspd is not None:
                wind_dir_str = f"{wdir}°" if wdir else "variable"
                lines.append(f" - Wind: {wspd} knots from {wind_dir_str}")
            if visib is not None:
                lines.append(f" - Visibility: {visib} statute miles")
            if altim is not None:
                lines.append(f" - Altimeter (Pressure): {altim} inHg")

            # If multiple reports, display standard logs overview
            if len(data) > 1:
                lines.append(
                    f"\nHistorical cycle log ({len(data)} observations loaded):"
                )
                for item in data[1:5]:  # Limit history to 4 older ones
                    lines.append(f" * {item.get('obsTime')}: {item.get('rawOb')}")

            return "\n".join(lines)
        except Exception as e:
            return f"Error reading results: {str(e)}"
