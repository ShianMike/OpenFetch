import os
import json
import hashlib
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async


OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


class OSMConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "OpenStreetMap"

    @property
    def description(self) -> str:
        return (
            "OpenStreetMap POI extract search utilizing the Overpass interpreter API."
        )

    @property
    def category(self) -> str:
        return "General"

    @property
    def aliases(self) -> List[str]:
        return ["osm", "map", "openstreetmap"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        return {
            "sf_dining": {
                "label": "Restaurants in SF (5km)",
                "params": {
                    "amenity": "restaurant",
                    "latitude": 37.7749,
                    "longitude": -122.4194,
                    "radius_km": 5,
                },
            },
            "nyc_cafes": {
                "label": "Cafes in NYC (3km)",
                "params": {
                    "amenity": "cafe",
                    "latitude": 40.7128,
                    "longitude": -74.0060,
                    "radius_km": 3,
                },
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        return {
            "amenity": {
                "type": "str",
                "default": "restaurant",
                "description": "OpenStreetMap amenity type.",
                "example": "restaurant, cafe, school, hospital",
            },
            "latitude": {
                "type": "float",
                "default": 37.7749,
                "description": "Center latitude for the search.",
                "example": "37.7749",
            },
            "longitude": {
                "type": "float",
                "default": -122.4194,
                "description": "Center longitude for the search.",
                "example": "-122.4194",
            },
            "radius_km": {
                "type": "float",
                "default": 5.0,
                "description": "Search radius in kilometers.",
                "example": "1, 3, 5, or 10",
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        return {
            "amenity": "restaurant",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "radius_km": 5,
        }

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            lat = float(params.get("latitude", 37.7749))
            lon = float(params.get("longitude", -122.4194))
            rad_meters = float(params.get("radius_km", 5.0)) * 1000
        except ValueError:
            lat, lon, rad_meters = 37.7749, -122.4194, 5000

        amenity = params.get("amenity", "restaurant").strip().lower()

        # Build Overpass QL Query
        query = (
            f"[out:json][timeout:25];"
            f'node(around:{rad_meters},{lat},{lon})["amenity"="{amenity}"];'
            f"out body 50;"
        )

        return {
            "url": OVERPASS_ENDPOINTS[0],
            "params": {"data": query},
            "resolved_lat": lat,
            "resolved_lon": lon,
            "resolved_amenity": amenity,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        return (
            f"Query OpenStreetMap POIs (Amenity: {req['resolved_amenity']}) near lat={req['resolved_lat']}, lon={req['resolved_lon']}\n"
            f"Radius: {params.get('radius_km', 5.0)} km\n"
            f"Overpass API Endpoint: {req['url']}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        req = self.build_request(params)
        amenity = req["resolved_amenity"]
        lat = req["resolved_lat"]
        lon = req["resolved_lon"]
        rad = params.get("radius_km", 5.0)
        # 1-day cache for POIs
        import time

        day_bucket = int(time.time() / 86400)
        hash_val = hashlib.md5(
            f"{amenity}_{lat}_{lon}_{rad}_{day_bucket}".encode("utf-8")
        ).hexdigest()[:10]
        return f"osm_{amenity}_{hash_val}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        req_info = self.build_request(params)
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        amenity = req_info["resolved_amenity"]
        cli_command = (
            f"openfetch fetch osm {amenity} --latitude {req_info['resolved_lat']} "
            f"--longitude {req_info['resolved_lon']} --radius-km {params.get('radius_km', 5.0)}"
        )

        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message="Cache hit! Loaded OpenStreetMap extracts.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        dest_file = cache_store.cache_dir / f"{ckey}.json"

        bytes_written = 0
        last_error = ""
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                bytes_written = await download_file_async(
                    url=endpoint,
                    dest_path=str(dest_file),
                    params=req_info["params"],
                    progress_callback=progress_callback,
                )
                with open(dest_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or "elements" not in data:
                    raise ValueError("Overpass response did not contain JSON elements.")
                break
            except Exception as e:
                last_error = str(e)
                if os.path.exists(dest_file):
                    try:
                        os.remove(dest_file)
                    except OSError:
                        pass
        else:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to fetch OSM data: {last_error}",
                command_copied=cli_command,
            )

        cache_store.set(
            connector=self.name,
            query_key=ckey,
            file_path=str(dest_file),
            size_bytes=bytes_written,
            params=params,
            ttl_seconds=86400,  # 1 day
        )

        preview_data = self.format_result(str(dest_file))
        return FetchResult(
            connector=self.name,
            success=True,
            file_path=str(dest_file),
            size_bytes=bytes_written,
            message="Successfully queried and cached OpenStreetMap nodes.",
            command_copied=cli_command,
            data_preview=preview_data,
        )

    def format_result(self, file_path: str) -> str:
        if not os.path.exists(file_path):
            return "File not found."

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            elements = data.get("elements", [])
            total = len(elements)

            if total == 0:
                return "No matching POI amenities found in the selected radius."

            lines = []
            lines.append("=== OpenStreetMap POI Extract ===")
            lines.append(f"Total Matches Found: {total}")
            lines.append("\nTop 10 Matches:")

            for idx, elem in enumerate(elements[:10], 1):
                tags = elem.get("tags", {})
                name = tags.get("name", "Unnamed Location")
                lat = elem.get("lat")
                lon = elem.get("lon")

                # Show key identifiers (like cuisine or street if available)
                extra = ""
                if "cuisine" in tags:
                    extra = f" (Cuisine: {tags['cuisine']})"
                elif "operator" in tags:
                    extra = f" (Operator: {tags['operator']})"

                lines.append(f" {idx}. {name}{extra} [lat={lat}, lon={lon}]")

            if total > 10:
                lines.append(
                    f"\n... and {total - 10} more items stored in the cached JSON file."
                )

            return "\n".join(lines)
        except Exception as e:
            return f"Error reading results: {str(e)}"
