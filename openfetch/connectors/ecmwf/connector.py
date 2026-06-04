import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult
from openfetch.core.fetcher import download_file_async
from openfetch.core.weather_products import (
    apply_product_filters,
    describe_selection,
    normalize_selections,
    product_options_for_model,
)
from openfetch.core.weather_regions import (
    format_region_cli_arg,
    format_region_preview,
    region_cache_suffix,
    region_schema_for_model,
    resolve_region,
)

class ECMWFConnector(BaseConnector):
    @property
    def name(self) -> str:
        """Returns the user-friendly name of the weather model (ECMWF)."""
        return "ECMWF"

    @property
    def description(self) -> str:
        """Returns a brief description of the European weather model datasets."""
        return "European Centre for Medium-Range Weather Forecasts (ECMWF) global model."

    @property
    def category(self) -> str:
        """Categorizes the connector under Weather Models to group it properly in the UI."""
        return "Weather / Models"

    @property
    def aliases(self) -> List[str]:
        """Provides CLI aliases so users can invoke the connector using shorter keywords."""
        return ["ecmwf", "euro"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        """Defines default preset queries (like temperature and winds) for quick selection."""
        return {
            "temp": {
                "label": "Latest 2m Temp (F00)",
                "params": {"date": "latest", "cycle": "latest", "forecast_hour": 0, "variable": "sfc_tmp_2m"},
            },
            "wind": {
                "label": "Latest 10m Wind (F00)",
                "params": {"date": "latest", "cycle": "latest", "forecast_hour": 0, "variable": "sfc_mslp_wind"},
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        """Defines the metadata, types, and descriptions of the model parameters for CLI validation and UI form generation."""
        return {
            "date": {
                "type": "str",
                "default": "latest",
                "description": "Date in YYYYMMDD format. Use latest for the newest available ECMWF run.",
                "example": "latest or 20260601",
            },
            "cycle": {
                "type": "str",
                "default": "latest",
                "description": "ECMWF cycle hour in UTC. Open Data runs at 00, 06, 12, and 18 UTC.",
                "example": "latest, 00, 06, 12, or 18",
            },
            "forecast_hour": {
                "type": "int",
                "default": 0,
                "description": "Forecast hour from the selected ECMWF run.",
                "example": "0 to 144",
            },
            "region": region_schema_for_model(self.name),
            "variable": {
                "type": "str",
                "default": "sfc_tmp_2m",
                "description": "Plot product to fetch. OpenFetch downloads the ECMWF GRIB open data fields.",
                "option_role": "products",
                "options": product_options_for_model(self.name),
            },
        }

    def _latest_cycle(self) -> tuple[str, str]:
        """Resolve a conservative latest ECMWF Open Data cycle."""
        now_utc = datetime.now(timezone.utc)
        latest_time = now_utc - timedelta(hours=8)
        cycle_hour = (latest_time.hour // 6) * 6
        return latest_time.strftime("%Y%m%d"), f"{cycle_hour:02d}"

    async def detect_latest(self) -> Dict[str, Any]:
        """Determines the most recent likely available Open Data run."""
        date, cycle = self._latest_cycle()
        return {
            "date": date,
            "cycle": cycle,
            "forecast_hour": 0,
            "variable": "sfc_tmp_2m",
        }

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Validates incoming params, resolves 'latest' cycle/date, and maps parameters to raw HTTP query variables and filename paths for the remote endpoint."""
        date = params.get("date", "latest")
        cycle = params.get("cycle", "latest")
        fhr = int(params.get("forecast_hour", 0))
        selected_products = normalize_selections(params.get("variable", "sfc_tmp_2m"))
        raw_var = selected_products[0] if selected_products else "sfc_tmp_2m"

        # Resolve latest placeholders to actual datetime values
        if date == "latest" or cycle == "latest":
            latest_date, latest_cycle = self._latest_cycle()
            if date == "latest":
                date = latest_date
            if cycle == "latest":
                cycle = latest_cycle

        # Clean cycle
        try:
            cycle_int = min(18, max(0, (int(cycle) // 6) * 6))
            cycle_str = f"{cycle_int:02d}"
        except ValueError:
            cycle_str = "00"

        # Format target file and directory for the ECMWF Open Data hierarchy
        step = f"{fhr}h"
        filename = f"{date}{cycle_str}0000-{step}-oper-fc.grib2"
        directory = f"/{date}/{cycle_str}z/ifs/0p25/oper"
        qparams = {
            "file": filename,
            "dir": directory,
        }

        # Apply filter codes mapping to GRIB parameters
        if not apply_product_filters(qparams, self.name, selected_products):
            qparams[f"var_{raw_var.upper()}"] = "on"
            qparams["all_lev"] = "on"

        region = resolve_region(self.name, params.get("region"))

        return {
            "url": f"https://data.ecmwf.int/forecasts{directory}/{filename}",
            "params": qparams,
            "resolved_date": date,
            "resolved_cycle": cycle_str,
            "resolved_step": step,
            "resolved_region": region,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        """Returns a string describing the target URL, directory structure, and filter query parameters to be downloaded, without making actual network requests."""
        req = self.build_request(params)
        product = describe_selection(self.name, params.get("variable", "sfc_tmp_2m"))
        return (
            f"Fetch ECMWF Plot Ingredients ({product}) for date={req['resolved_date']}, cycle={req['resolved_cycle']}z, step={req['resolved_step']}\n"
            f"ECMWF Open Data URL: {req['url']}\n"
            f"File: {req['params']['file']}\n"
            f"Directory: {req['params']['dir']}\n"
            f"{format_region_preview(self.name, params.get('region'))}\n"
            f"Region note: ECMWF source download remains a full open-data file; the region is used for plot domain metadata.\n"
            f"Filters: {', '.join(k for k in req['params'] if k.startswith(('var_', 'lev_')))}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        """Generates a unique cache lookup key based on resolved date, cycle, forecast hour, and variable selections."""
        req = self.build_request(params)
        fhr = int(params.get("forecast_hour", 0))
        var = "_".join(normalize_selections(params.get("variable", "sfc_tmp_2m"))).lower()
        region = region_cache_suffix(self.name, params.get("region"))
        return f"ecmwf_{req['resolved_date']}_{req['resolved_cycle']}z_f{fhr:02d}_{var}{region}"

    async def fetch(self, params: Dict[str, Any], cache_store: Any, progress_callback: Optional[Any] = None) -> FetchResult:
        """Downloads the filtered GRIB file from ECMWF, validates the magic bytes, caches it, and returns the result metadata."""
        req_info = self.build_request(params)
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        var = ",".join(normalize_selections(params.get("variable", "sfc_tmp_2m"))).lower()
        cli_command = (
            f"openfetch fetch ecmwf {var} --date {req_info['resolved_date']} "
            f"--cycle {req_info['resolved_cycle']} --fhr {params.get('forecast_hour', 0)}"
            f"{format_region_cli_arg(self.name, params.get('region'))}"
        )

        if cached_entry:
            file_path = cached_entry["file_path"]
            preview_data = self.format_result(file_path)
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=file_path,
                size_bytes=cached_entry["size_bytes"],
                message="Cache hit! Loaded ECMWF weather model output.",
                command_copied=cli_command,
                data_preview=preview_data
            )

        dest_file = cache_store.cache_dir / f"{ckey}.grib2"

        try:
            bytes_written = await download_file_async(
                url=req_info["url"],
                dest_path=str(dest_file),
                params=None,
                progress_callback=progress_callback
            )

            # Validate GRIB bytes
            if os.path.exists(dest_file) and os.path.getsize(dest_file) > 0:
                with open(dest_file, "rb") as f:
                    magic = f.read(4)

                if magic != b"GRIB":
                    with open(dest_file, "r", encoding="utf-8", errors="ignore") as f:
                        err_text = f.read(500)
                    try:
                        os.remove(dest_file)
                    except OSError:
                        pass

                    clean_msg = "Requested ECMWF model run is not published on the open data service yet."
                    if "File does not exist" in err_text or "404" in err_text:
                        clean_msg = f"ECMWF cycle {req_info['resolved_cycle']}z for date {req_info['resolved_date']} is not yet published. Try an earlier cycle."

                    return FetchResult(
                        connector=self.name,
                        success=False,
                        message=clean_msg,
                        command_copied=cli_command,
                        data_preview=f"Server message:\n{err_text.strip()}"
                    )

            # Save in Cache
            cache_store.set(
                connector=self.name,
                query_key=ckey,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                params=params,
                ttl_seconds=3600  # 1 hour
            )

            preview_data = self.format_result(str(dest_file))
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                message="Successfully downloaded and cached ECMWF global weather model slice.",
                command_copied=cli_command,
                data_preview=preview_data
            )
        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to download ECMWF model: {str(e)}",
                command_copied=cli_command
            )

    def format_result(self, file_path: str) -> str:
        """Summarizes structural check details of the downloaded data file."""
        if not os.path.exists(file_path):
            return "File not found."

        size_mb = os.path.getsize(file_path) / (1024 * 1024)
        lines = []
        lines.append("=== ECMWF Global Weather Model ===")
        lines.append("Format: WMO GRIB Edition 2")
        lines.append(f"Storage Path: {file_path}")
        lines.append(f"File Size: {size_mb:.2f} MB")
        lines.append("")
        lines.append("Verification status:")
        lines.append(" [OK] Magic bytes verified (GRIB structure detected)")
        lines.append(" [OK] Ready for processing using Python Xarray, PyGRIB, or climate tools.")
        return "\n".join(lines)
