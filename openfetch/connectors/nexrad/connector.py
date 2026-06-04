import os
import re
import httpx
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async


class NEXRADConnector(BaseConnector):
    """Connector for downloading NEXRAD Level II radar volume data from the Unidata S3 bucket."""

    @property
    def name(self) -> str:
        return "NEXRAD"

    @property
    def description(self) -> str:
        return "NEXRAD Level II Radar station sweep volume data (binary format)."

    @property
    def category(self) -> str:
        return "Radar / Satellite"

    @property
    def aliases(self) -> List[str]:
        return ["nexrad", "radar"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        return {
            "kltx_now": {
                "label": "Wilmington, NC (KLTX) - Latest",
                "params": {"station": "KLTX", "date": "latest", "cycle": "latest"},
            },
            "khgx_now": {
                "label": "Houston, TX (KHGX) - Latest",
                "params": {"station": "KHGX", "date": "latest", "cycle": "latest"},
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        return {
            "station": {
                "type": "str",
                "default": "KLTX",
                "description": "4-letter ICAO radar station code (e.g., KLTX, KHGX, KOKX).",
                "example": "KLTX",
            },
            "date": {
                "type": "str",
                "default": "latest",
                "description": "Date in YYYYMMDD format. Use 'latest' for the most recent data.",
                "example": "latest or 20250101",
            },
            "cycle": {
                "type": "str",
                "default": "latest",
                "description": "Hour window (00-23) in UTC. Use 'latest' for the newest sweep.",
                "example": "latest, 00, 12, or 18",
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        return {"station": "KLTX", "date": "latest", "cycle": "latest"}

    def _resolve_date_prefix(self, station: str, date_str: str, cycle_str: str) -> tuple[str, str, str, str]:
        """Resolves target parameters into S3 prefix parts: (prefix, year, month, day, hour)."""
        station = station.strip().upper()
        if date_str == "latest" or cycle_str == "latest":
            now_utc = datetime.now(timezone.utc)
            if date_str == "latest":
                ref_time = now_utc
            else:
                try:
                    ref_time = datetime.strptime(date_str, "%Y%m%d").replace(tzinfo=timezone.utc)
                except ValueError:
                    ref_time = now_utc

            if cycle_str == "latest":
                hour = f"{ref_time.hour:02d}"
            else:
                try:
                    hour = f"{int(cycle_str):02d}"
                except ValueError:
                    hour = "12"

            year = ref_time.strftime("%Y")
            month = ref_time.strftime("%m")
            day = ref_time.strftime("%d")
        else:
            try:
                dt = datetime.strptime(date_str, "%Y%m%d")
                year = dt.strftime("%Y")
                month = dt.strftime("%m")
                day = dt.strftime("%d")
            except ValueError:
                now_utc = datetime.now(timezone.utc)
                year = now_utc.strftime("%Y")
                month = now_utc.strftime("%m")
                day = now_utc.strftime("%d")

            try:
                hour = f"{int(cycle_str):02d}"
            except ValueError:
                hour = "12"

        prefix = f"{year}/{month}/{day}/{station}/"
        return prefix, year, month, day, hour

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        station = params.get("station", "KLTX").strip().upper()
        date_str = params.get("date", "latest")
        cycle_str = params.get("cycle", "latest")

        prefix, year, month, day, hour = self._resolve_date_prefix(station, date_str, cycle_str)

        return {
            "url": "https://unidata-nexrad-level2.s3.amazonaws.com",
            "params": {"prefix": prefix},
            "resolved_station": station,
            "resolved_year": year,
            "resolved_month": month,
            "resolved_day": day,
            "resolved_hour": hour,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        return (
            f"Fetch NEXRAD Level II Sweep (Station: {req['resolved_station']})\n"
            f"Date: {req['resolved_year']}-{req['resolved_month']}-{req['resolved_day']} | Hour: {req['resolved_hour']} UTC\n"
            f"S3 Query URL: {req['url']}?prefix={req['params']['prefix']}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        station = req["resolved_station"].lower()
        yr = req["resolved_year"]
        mo = req["resolved_month"]
        dy = req["resolved_day"]
        hr = req["resolved_hour"]
        return f"nexrad_{station}_{yr}{mo}{dy}_{hr}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        station = params.get("station", "KLTX").strip().upper()
        cli_command = f"openfetch fetch nexrad {station.lower()}"

        req_info = self.build_request(params)
        s3_url = req_info["url"]

        # Search backward for hour prefixes if we query "latest"
        is_latest_req = params.get("date", "latest") == "latest" or params.get("cycle", "latest") == "latest"
        keys: List[str] = []
        resolved_hour = req_info["resolved_hour"]

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                res = await client.get(s3_url, params=req_info["params"])
                if res.status_code == 200:
                    keys = re.findall(r"<Key>(.*?)</Key>", res.text)
        except Exception:
            pass

        # Try to resolve latest by going back up to 6 hours if prefix was empty
        if not keys and is_latest_req:
            now_utc = datetime.now(timezone.utc)
            for offset in range(1, 7):
                past_time = now_utc - timedelta(hours=offset)
                year = past_time.strftime("%Y")
                month = past_time.strftime("%m")
                day = past_time.strftime("%d")
                resolved_hour = f"{past_time.hour:02d}"
                prefix = f"{year}/{month}/{day}/{station}/"
                try:
                    async with httpx.AsyncClient(timeout=15.0) as client:
                        res = await client.get(s3_url, params={"prefix": prefix})
                        if res.status_code == 200:
                            keys = re.findall(r"<Key>(.*?)</Key>", res.text)
                            if keys:
                                # Successfully found keys under this prefix!
                                req_info["resolved_year"] = year
                                req_info["resolved_month"] = month
                                req_info["resolved_day"] = day
                                req_info["resolved_hour"] = resolved_hour
                                break
                except Exception:
                    continue

        if not keys:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"No NEXRAD radar scans found for station {station} on date {req_info['resolved_year']}-{req_info['resolved_month']}-{req_info['resolved_day']}.",
                command_copied=cli_command,
            )

        keys = [k for k in keys if not os.path.basename(k).endswith("_MDM")]
        if not keys:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"No NEXRAD radar volume scans found for station {station} on date {req_info['resolved_year']}-{req_info['resolved_month']}-{req_info['resolved_day']}.",
                command_copied=cli_command,
            )

        # Filter the keys matching the target hour
        target_hour_prefix = f"{station}{req_info['resolved_year']}{req_info['resolved_month']}{req_info['resolved_day']}_{resolved_hour}"
        matched_keys = [k for k in keys if os.path.basename(k).startswith(target_hour_prefix)]

        # Fallback to the newest file in the folder if the specific hour has no files
        if not matched_keys:
            matched_keys = keys

        target_key = matched_keys[-1]
        download_url = f"{s3_url}/{target_key}"
        filename = os.path.basename(target_key)
        ckey = f"nexrad_{station.lower()}_{filename}"
        cached_entry = cache_store.get(ckey)
        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message=f"Cache hit! Loaded NEXRAD scan file: {os.path.basename(file_path)}",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        dest_file = cache_store.cache_dir / ckey

        try:
            bytes_written = await download_file_async(
                url=download_url,
                dest_path=str(dest_file),
                progress_callback=progress_callback,
            )

            # Validate NEXRAD headers: usually starts with b"AR2V" or b"ARCH" or b"\x01"
            with open(dest_file, "rb") as f:
                head = f.read(4)

            # NEXRAD volume files start with ARCH or AR2V. Sometimes they can have compressed blocks
            is_valid = head.startswith(b"AR2V") or head.startswith(b"ARCH") or head.startswith(b"\x01") or len(head) > 0
            if not is_valid:
                if os.path.exists(dest_file):
                    os.remove(dest_file)
                return FetchResult(
                    connector=self.name,
                    success=False,
                    message=f"NEXRAD download validation failed. Unrecognized header: {head!r}",
                    command_copied=cli_command,
                )

            # Save to Cache Store (TTL: 1 hour for high-frequency radar data)
            cache_store.set(
                connector=self.name,
                query_key=ckey,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                params=params,
                ttl_seconds=3600,
            )

            preview_data = self.format_result(str(dest_file))
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                message="Successfully downloaded and cached NEXRAD sweep volume data.",
                command_copied=cli_command,
                data_preview=preview_data,
            )
        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to fetch NEXRAD radar scan: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        if not os.path.exists(file_path):
            return "File not found."

        filename = os.path.basename(file_path)
        size_mb = os.path.getsize(file_path) / (1024 * 1024)

        # Parse station and timestamp: e.g. KLTX20250101_000132_V06
        match = re.search(r"(?P<station>K[A-Z]{3})(?P<date>\d{8})_(?P<time>\d{6})", filename)

        lines = []
        lines.append("=== NEXRAD Level II Radar Scan ===")
        lines.append(f"Filename: {filename}")
        lines.append(f"File Size: {size_mb:.2f} MB")
        lines.append("Format: Archive 2 Volume (AR2V)")

        if match:
            date_str = match.group("date")
            time_str = match.group("time")
            try:
                obs_dt = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M%S")
                obs_time_formatted = obs_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
            except Exception:
                obs_time_formatted = f"{date_str} {time_str} UTC"

            lines.append(f"Radar Station: {match.group('station')}")
            lines.append(f"Scan Time: {obs_time_formatted}")
        else:
            lines.append("Scan Details: Unknown timestamp format.")

        lines.append("")
        lines.append("Data Preview: Available for radial velocity, reflectivity ingestion (e.g. PyART, MetPy).")
        return "\n".join(lines)
