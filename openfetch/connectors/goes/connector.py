import os
import re
import httpx
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async


class GOESConnector(BaseConnector):
    """Connector for downloading GOES-16/17/18/19 Satellite NetCDF imagery from Amazon S3."""

    @property
    def name(self) -> str:
        return "GOES"

    @property
    def description(self) -> str:
        return "GOES-16/17/18/19 Satellite Real-time Multi-Channel Imagery (NetCDF format)."

    @property
    def category(self) -> str:
        return "Radar / Satellite"

    @property
    def aliases(self) -> List[str]:
        return ["goes", "satellite"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        return {
            "goes16_cmi": {
                "label": "GOES-16 CONUS Multi-Channel (Latest)",
                "params": {
                    "satellite": "GOES-16",
                    "product": "ABI-L2-MCMIPC",
                    "date": "latest",
                    "cycle": "latest",
                },
            },
            "goes18_cmi": {
                "label": "GOES-18 CONUS Multi-Channel (Latest)",
                "params": {
                    "satellite": "GOES-18",
                    "product": "ABI-L2-MCMIPC",
                    "date": "latest",
                    "cycle": "latest",
                },
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        return {
            "satellite": {
                "type": "str",
                "default": "GOES-16",
                "description": "GOES Satellite mission.",
                "options": ["GOES-16", "GOES-17", "GOES-18", "GOES-19"],
            },
            "product": {
                "type": "str",
                "default": "ABI-L2-MCMIPC",
                "description": "GOES ABI instrument product code.",
                "example": "ABI-L2-MCMIPC or ABI-L2-CMIPC",
            },
            "date": {
                "type": "str",
                "default": "latest",
                "description": "Date in YYYYMMDD format. Use 'latest' for the most recent run.",
                "example": "latest or 20250101",
            },
            "cycle": {
                "type": "str",
                "default": "latest",
                "description": "Cycle hour (00-23) in UTC. Use 'latest' for the newest run.",
                "example": "latest, 00, 12, or 18",
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        """Resolves the latest parameters for the GOES connector."""
        return {
            "satellite": "GOES-16",
            "product": "ABI-L2-MCMIPC",
            "date": "latest",
            "cycle": "latest",
        }

    def _resolve_datetime(self, date_str: str, cycle_str: str) -> tuple[str, str, str]:
        """Converts YYYYMMDD date and HH cycle into (year, day_of_year, hour) for S3 prefix pathing."""
        if date_str == "latest" or cycle_str == "latest":
            # Real-time defaults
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
            day_of_year = f"{ref_time.timetuple().tm_yday:03d}"
            return year, day_of_year, hour
        else:
            try:
                dt = datetime.strptime(date_str, "%Y%m%d")
                year = dt.strftime("%Y")
                day_of_year = f"{dt.timetuple().tm_yday:03d}"
            except ValueError:
                # Fallback to current year / day
                now_utc = datetime.now(timezone.utc)
                year = now_utc.strftime("%Y")
                day_of_year = f"{now_utc.timetuple().tm_yday:03d}"

            try:
                hour = f"{int(cycle_str):02d}"
            except ValueError:
                hour = "12"

            return year, day_of_year, hour

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        satellite = params.get("satellite", "GOES-16").strip().lower().replace("-", "")
        product = params.get("product", "ABI-L2-MCMIPC").strip()
        date_str = params.get("date", "latest")
        cycle_str = params.get("cycle", "latest")

        year, day_of_year, hour = self._resolve_datetime(date_str, cycle_str)
        prefix = f"{product}/{year}/{day_of_year}/{hour}/"

        return {
            "url": f"https://noaa-{satellite}.s3.amazonaws.com",
            "params": {"prefix": prefix},
            "resolved_satellite": satellite,
            "resolved_product": product,
            "resolved_year": year,
            "resolved_day": day_of_year,
            "resolved_hour": hour,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        return (
            f"Fetch GOES Satellite NetCDF imagery (Product: {req['resolved_product']})\n"
            f"Satellite: {req['resolved_satellite'].upper()} | Year: {req['resolved_year']} | Day: {req['resolved_day']} | Hour: {req['resolved_hour']} UTC\n"
            f"AWS S3 Directory Query: {req['url']}?prefix={req['params']['prefix']}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        sat = req["resolved_satellite"]
        prod = req["resolved_product"]
        yr = req["resolved_year"]
        day = req["resolved_day"]
        hr = req["resolved_hour"]
        # Use simple parameters for cache matching
        return f"goes_{sat}_{prod.lower()}_{yr}_{day}_{hr}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        satellite = params.get("satellite", "GOES-16")
        product = params.get("product", "ABI-L2-MCMIPC")
        cli_command = (
            f"openfetch fetch goes --satellite {satellite} --product {product} "
            f"--date {params.get('date', 'latest')} --cycle {params.get('cycle', 'latest')}"
        )

        req_info = self.build_request(params)
        s3_url = req_info["url"]

        # Step 1: List files in S3 prefix using standard list objects REST API
        keys: List[str] = []
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                res = await client.get(s3_url, params=req_info["params"])
                if res.status_code == 200:
                    keys = re.findall(r"<Key>(.*?)</Key>", res.text)
        except Exception:
            # If request fails, we'll try fallback loop if "latest" was requested
            pass

        # Fallback logic for "latest" requests: search backward in hours up to 6 hours
        is_latest_req = params.get("date", "latest") == "latest" or params.get("cycle", "latest") == "latest"
        if not keys and is_latest_req:
            # Let's search back hour by hour
            now_utc = datetime.now(timezone.utc)
            for offset in range(1, 7):
                past_time = now_utc - timedelta(hours=offset)
                year = past_time.strftime("%Y")
                day_of_year = f"{past_time.timetuple().tm_yday:03d}"
                hour = f"{past_time.hour:02d}"
                prefix = f"{product}/{year}/{day_of_year}/{hour}/"
                try:
                    async with httpx.AsyncClient(timeout=15.0) as client:
                        res = await client.get(s3_url, params={"prefix": prefix})
                        if res.status_code == 200:
                            keys = re.findall(r"<Key>(.*?)</Key>", res.text)
                            if keys:
                                # Found files! Update request info for logs
                                req_info["resolved_year"] = year
                                req_info["resolved_day"] = day_of_year
                                req_info["resolved_hour"] = hour
                                break
                except Exception:
                    continue

        if not keys:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"No GOES satellite imagery files found for path {product}/{req_info['resolved_year']}/{req_info['resolved_day']}/{req_info['resolved_hour']}/ on {satellite}.",
                command_copied=cli_command,
            )

        # S3 listings are lexicographic, so the last key is the newest scan in the resolved prefix.
        target_key = keys[-1]
        download_url = f"{s3_url}/{target_key}"
        filename = os.path.basename(target_key)
        ckey = f"goes_{req_info['resolved_satellite']}_{req_info['resolved_product'].lower()}_{filename}"
        cached_entry = cache_store.get(ckey)
        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message=f"Cache hit! Loaded satellite file: {os.path.basename(file_path)}",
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

            # Validate magic bytes of the NetCDF file: NetCDF-4/HDF5 starts with b"\x89HDF\r\n\x1a\n"
            # or NetCDF Classic starts with b"CDF\x01" or b"CDF\x02"
            with open(dest_file, "rb") as f:
                head = f.read(8)

            is_valid = head.startswith(b"\x89HDF\r\n\x1a") or head.startswith(b"CDF\x01") or head.startswith(b"CDF\x02")
            if not is_valid:
                # Remove corrupted file
                if os.path.exists(dest_file):
                    os.remove(dest_file)
                return FetchResult(
                    connector=self.name,
                    success=False,
                    message=f"Downloaded file failed validation. Expected NetCDF headers but got: {head!r}",
                    command_copied=cli_command,
                )

            # Save to Cache Store (TTL: 2 hours for satellite imagery)
            cache_store.set(
                connector=self.name,
                query_key=ckey,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                params=params,
                ttl_seconds=7200,
            )

            preview_data = self.format_result(str(dest_file))
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                message="Successfully downloaded and cached GOES satellite image.",
                command_copied=cli_command,
                data_preview=preview_data,
            )
        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to download GOES satellite file: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        if not os.path.exists(file_path):
            return "File not found."

        filename = os.path.basename(file_path)
        size_mb = os.path.getsize(file_path) / (1024 * 1024)

        # Parse basic metadata from standard GOES filename conventions:
        # e.g., OR_ABI-L2-MCMIPC-M6_G16_s20250011201173_e20250011203546_c20250011204071.nc
        match = re.search(r"OR_(?P<prod>[A-Za-z0-9\-]+)_(?P<sat>G\d+)_s(?P<start>\d{13,14})", filename)

        lines = []
        lines.append("=== GOES Satellite Imagery File ===")
        lines.append(f"Filename: {filename}")
        lines.append(f"File Size: {size_mb:.2f} MB")
        lines.append("Format: NetCDF4 / HDF5 Grid")

        if match:
            sat_map = {"G16": "GOES-16 (East)", "G17": "GOES-17 (West)", "G18": "GOES-18 (West)", "G19": "GOES-19 (East)"}
            sat_id = match.group("sat")
            sat_name = sat_map.get(sat_id, sat_id)

            start_str = match.group("start")
            # Parse start time: YYYYJJJHHMMSS (J = day of year)
            try:
                year = int(start_str[:4])
                doy = int(start_str[4:7])
                hour = int(start_str[7:9])
                minute = int(start_str[9:11])

                # Convert day of year to calendar date
                cal_date = datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=doy - 1, hours=hour, minutes=minute)
                obs_time_str = cal_date.strftime("%Y-%m-%d %H:%M UTC")
            except Exception:
                obs_time_str = "N/A"

            lines.append(f"Satellite Source: {sat_name}")
            lines.append(f"Product: {match.group('prod')}")
            lines.append(f"Observation Time: {obs_time_str}")
        else:
            lines.append("Observation Metadata: Unrecognized filename structure.")

        lines.append("")
        lines.append("Data Preview: Available for ingestion via NetCDF4/xarray API.")
        return "\n".join(lines)
