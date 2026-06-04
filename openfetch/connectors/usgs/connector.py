import json
import os
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async


class USGSConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "USGS Earthquakes"

    @property
    def description(self) -> str:
        return "Real-time global earthquake feeds and catalog search (GeoJSON format)."

    @property
    def category(self) -> str:
        return "General"

    @property
    def aliases(self) -> List[str]:
        return ["quakes", "usgs"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        return {
            "recent": {
                "label": "Recent M2.5+ (24h)",
                "params": {"minmagnitude": 2.5, "hours": 24},
            },
            "large": {
                "label": "Large M5.0+ (7d)",
                "params": {"minmagnitude": 5.0, "hours": 168},
            },
            "nearby": {
                "label": "Near SF M1.0+ (3d)",
                "params": {
                    "minmagnitude": 1.0,
                    "latitude": 37.7749,
                    "longitude": -122.4194,
                    "maxradiuskm": 500,
                    "hours": 72,
                },
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        return {
            "minmagnitude": {
                "type": "float",
                "default": 2.5,
                "description": "Minimum earthquake magnitude.",
                "example": "1.0, 2.5, 5.0",
            },
            "hours": {
                "type": "int",
                "default": 24,
                "description": "Time window in hours.",
                "example": "2, 24, 72, or 168",
            },
            "latitude": {
                "type": "float",
                "default": "",
                "description": "Optional center latitude for a radius search.",
                "example": "37.7749",
            },
            "longitude": {
                "type": "float",
                "default": "",
                "description": "Optional center longitude for a radius search.",
                "example": "-122.4194",
            },
            "maxradiuskm": {
                "type": "float",
                "default": "",
                "description": "Optional radius search in kilometers.",
                "example": "100, 250, or 500",
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        # Earthquakes happen dynamically, latest default is past 2 hours
        return {"minmagnitude": 1.5, "hours": 2}

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        hours = int(params.get("hours", 24))
        endtime = datetime.now(timezone.utc)
        starttime = endtime - timedelta(hours=hours)

        query_params = {
            "format": "geojson",
            "starttime": starttime.strftime("%Y-%m-%dT%H:%M:%S"),
            "endtime": endtime.strftime("%Y-%m-%dT%H:%M:%S"),
            "minmagnitude": float(params.get("minmagnitude", 2.5)),
        }

        # Bounding circular region if provided
        lat = params.get("latitude")
        lon = params.get("longitude")
        radius = params.get("maxradiuskm")

        if (
            lat != ""
            and lon != ""
            and radius != ""
            and lat is not None
            and lon is not None
            and radius is not None
        ):
            try:
                query_params["latitude"] = float(lat)
                query_params["longitude"] = float(lon)
                query_params["maxradiuskm"] = float(radius)
            except ValueError:
                pass

        return {
            "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
            "params": query_params,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        qp = req["params"]
        desc = f"Fetch Earthquakes (M >= {qp['minmagnitude']}) between {qp['starttime']} and {qp['endtime']}"
        if "latitude" in qp:
            desc += f"\nWithin {qp['maxradiuskm']} km of lat={qp['latitude']}, lon={qp['longitude']}"
        return f"{desc}\nRequest URL: {req['url']}"

    def cache_key(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        qp = req["params"]
        # Create a stable key from parameters
        param_str = f"{qp.get('minmagnitude')}_{params.get('hours')}_{params.get('latitude')}_{params.get('longitude')}_{qp.get('maxradiuskm')}"
        # Bucket by hours or round down current time to prevent continuous cache misses hourly
        bucket_time = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H")
        hash_val = hashlib.md5(
            f"{param_str}_{bucket_time}".encode("utf-8")
        ).hexdigest()[:10]
        return f"usgs_{hash_val}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        # Determine CLI command equivalent
        cli_command = "openfetch fetch usgs"
        if "minmagnitude" in params:
            # Reconstruct basic parameters for CLI convenience
            cli_command += f" --minmagnitude {params['minmagnitude']}"
        if "hours" in params:
            cli_command += f" --hours {params['hours']}"
        if (
            "latitude" in params
            and "longitude" in params
            and "maxradiuskm" in params
        ):
            cli_command += (
                f" --latitude {params['latitude']} --longitude {params['longitude']}"
                f" --maxradiuskm {params['maxradiuskm']}"
            )

        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message="Cache hit! Retrieved from local storage.",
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

            # Save to Cache Store (TTL: 10 minutes for earthquake data)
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
                message="Successfully fetched and cached earthquake events.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to fetch earthquake data: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        if not os.path.exists(file_path):
            return "File not found."

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            features = data.get("features", [])
            total = len(features)

            if total == 0:
                return "No earthquakes found matching the query criteria."

            lines = []
            lines.append("=== USGS Earthquakes Summary ===")
            lines.append(f"Total Events Found: {total}")

            # Get top 5 largest earthquakes in this window
            sorted_events = sorted(
                features, key=lambda x: x["properties"].get("mag") or 0.0, reverse=True
            )

            lines.append("\nTop 5 Largest Events in this Fetch:")
            for idx, feat in enumerate(sorted_events[:5], 1):
                prop = feat["properties"]
                mag = prop.get("mag")
                place = prop.get("place")
                time_epoch = prop.get("time", 0) / 1000.0
                time_str = datetime.fromtimestamp(time_epoch, tz=timezone.utc).strftime(
                    "%Y-%m-%d %H:%M:%S UTC"
                )
                lines.append(f" {idx}. [M {mag:.1f}] - {place} ({time_str})")

            return "\n".join(lines)
        except Exception as e:
            return f"Error reading results: {str(e)}"
