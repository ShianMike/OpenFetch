import os
import csv
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async


class SPCConnector(BaseConnector):
    """Connector for downloading and parsing NOAA Storm Prediction Center severe weather reports."""

    @property
    def name(self) -> str:
        return "SPC Storm Reports"

    @property
    def description(self) -> str:
        return "SPC Severe Storm Reports (Tornado, Wind, Hail observations in CSV format)."

    @property
    def category(self) -> str:
        return "Observations"

    @property
    def aliases(self) -> List[str]:
        return ["spc", "reports", "storms"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        return {
            "today": {
                "label": "Today's Severe Reports",
                "params": {"date": "today"},
            },
            "yesterday": {
                "label": "Yesterday's Severe Reports",
                "params": {"date": "yesterday"},
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        return {
            "date": {
                "type": "str",
                "default": "today",
                "description": "Date of reports. Use 'today', 'yesterday', or a specific YYYYMMDD date.",
                "example": "today, yesterday, or 20250520",
            }
        }

    async def detect_latest(self) -> Dict[str, Any]:
        return {"date": "today"}

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        date_str = params.get("date", "today").strip().lower()

        if date_str in ("today", "latest"):
            url = "https://www.spc.noaa.gov/climo/reports/today_filtered.csv"
            resolved_date = "today"
        elif date_str == "yesterday":
            url = "https://www.spc.noaa.gov/climo/reports/yesterday_filtered.csv"
            resolved_date = "yesterday"
        else:
            # Reconstruct YYMMDD from YYYYMMDD or YYMMDD format
            cleaned = "".join(c for c in date_str if c.isdigit())
            if len(cleaned) == 8:
                # YYYYMMDD -> YYMMDD
                yy = cleaned[2:4]
                mm = cleaned[4:6]
                dd = cleaned[6:8]
                resolved_date = f"{yy}{mm}{dd}"
            elif len(cleaned) == 6:
                resolved_date = cleaned
            else:
                # Fallback to today
                resolved_date = "today"

            if resolved_date == "today":
                url = "https://www.spc.noaa.gov/climo/reports/today_filtered.csv"
            else:
                url = f"https://www.spc.noaa.gov/climo/reports/{resolved_date}_rpts_filtered.csv"

        return {
            "url": url,
            "params": {},
            "resolved_date": resolved_date,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        return (
            f"Fetch SPC Severe Weather Storm Reports (Tornado, Wind, Hail)\n"
            f"Target Date: {req['resolved_date'].upper()}\n"
            f"CSV Source URL: {req['url']}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        date_val = req["resolved_date"]

        # Real-time report URLs change dynamically throughout the day, so we bucket the cache
        if date_val in ("today", "yesterday"):
            import time
            time_bucket = int(time.time() / 600)  # 10-minute cache window
            return f"spc_{date_val}_{time_bucket}"
        else:
            return f"spc_{date_val}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        date_param = params.get("date", "today").strip().lower()
        cli_command = f"openfetch fetch spc --date {date_param}"

        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message=f"Cache hit! Loaded severe weather reports for date: {date_param}.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        req_info = self.build_request(params)
        dest_file = cache_store.cache_dir / f"{ckey}.csv"

        try:
            bytes_written = await download_file_async(
                url=req_info["url"],
                dest_path=str(dest_file),
                progress_callback=progress_callback,
            )

            # Validate that download contains CSV headers (must not be an HTML 404 page)
            with open(dest_file, "r", encoding="utf-8", errors="ignore") as f:
                header_line = f.readline().strip()

            is_valid = "Time" in header_line or "F_Scale" in header_line or "Speed" in header_line
            if not is_valid:
                if os.path.exists(dest_file):
                    os.remove(dest_file)
                return FetchResult(
                    connector=self.name,
                    success=False,
                    message="Downloaded file failed validation. The CSV page does not exist or returned an error page.",
                    command_copied=cli_command,
                )

            # TTL: 10 minutes for active real-time today/yesterday reports, otherwise permanent for history
            ttl = 600 if date_param in ("today", "yesterday", "latest") else 86400 * 30  # 30 days for historical

            cache_store.set(
                connector=self.name,
                query_key=ckey,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                params=params,
                ttl_seconds=ttl,
            )

            preview_data = self.format_result(str(dest_file))
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                message="Successfully fetched SPC severe storm reports.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to download SPC storm reports: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        if not os.path.exists(file_path):
            return "File not found."

        tornadoes = []
        winds = []
        hails = []

        current_section = None

        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                for row in reader:
                    if not row:
                        continue
                    # Check for section header change
                    row_str = ",".join(row).lower()
                    if "f_scale" in row_str:
                        current_section = "tornado"
                        continue
                    elif "speed" in row_str:
                        current_section = "wind"
                        continue
                    elif "size" in row_str:
                        current_section = "hail"
                        continue

                    # Validate that it is a data row
                    if len(row) < 8 or not row[0].isdigit():
                        continue

                    report = {
                        "time": row[0],
                        "intensity": row[1],
                        "location": row[2],
                        "county": row[3],
                        "state": row[4],
                        "lat": row[5],
                        "lon": row[6],
                        "comments": row[7] if len(row) > 7 else "",
                    }

                    if current_section == "tornado":
                        tornadoes.append(report)
                    elif current_section == "wind":
                        winds.append(report)
                    elif current_section == "hail":
                        hails.append(report)
        except Exception as e:
            return f"Error reading results: {str(e)}"

        lines = []
        lines.append("=== NOAA SPC Severe Weather Storm Reports ===")
        lines.append(f"Tornado Reports: {len(tornadoes)}")
        lines.append(f"Wind damage/gust Reports: {len(winds)}")
        lines.append(f"Hail Reports: {len(hails)}")
        lines.append("")

        if tornadoes:
            lines.append("--- Recent Tornado Reports (Top 3) ---")
            for item in tornadoes[:3]:
                lines.append(
                    f" [{item['time']} UTC] F-Scale: {item['intensity']} | Location: {item['location']}, {item['state']} | Comment: {item['comments']}"
                )
            lines.append("")

        if winds:
            lines.append("--- Recent Wind Reports (Top 3) ---")
            for item in winds[:3]:
                lines.append(
                    f" [{item['time']} UTC] Speed: {item['intensity']} kt | Location: {item['location']}, {item['state']} | Comment: {item['comments']}"
                )
            lines.append("")

        if hails:
            lines.append("--- Recent Hail Reports (Top 3) ---")
            for item in hails[:3]:
                lines.append(
                    f" [{item['time']} UTC] Size: {int(item['intensity'])/100:.2f} in | Location: {item['location']}, {item['state']} | Comment: {item['comments']}"
                )
            lines.append("")

        if not tornadoes and not winds and not hails:
            lines.append("No storm reports active or listed in the retrieved period.")

        return "\n".join(lines)
