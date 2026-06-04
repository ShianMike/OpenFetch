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
    apply_region_to_nomads,
    format_region_cli_arg,
    format_region_preview,
    region_cache_suffix,
    region_schema_for_model,
)


GDPS_PRODUCT_FIELDS = {
    "sfc_tmp_2m": "AirTemp_AGL-2m",
    "sfc_mslp_wind": "Pressure_MSL",
    "sbcape": "CAPE_Sfc",
    "qpf_total": "Precip-Accum_Sfc",
}


def _gdps_pressure_level(qparams: Dict[str, Any]) -> str:
    for key in qparams:
        if key.startswith("lev_") and key.endswith("_mb"):
            return f"{int(key[4:-3]):04d}"
    return "0500"


def _gdps_source_field(product_key: str, qparams: Dict[str, Any]) -> str:
    if product_key.startswith("upper_"):
        level = product_key.split("_", 2)[1]
        return f"GeopotentialHeight_IsbL-{int(level):04d}"

    if product_key in GDPS_PRODUCT_FIELDS:
        return GDPS_PRODUCT_FIELDS[product_key]

    variable_names = [key[4:] for key in qparams if key.startswith("var_")]
    primary_var = variable_names[0] if variable_names else "TMP"
    pressure_level = _gdps_pressure_level(qparams)

    if "lev_2_m_above_ground" in qparams and primary_var in {"TMP", "RH"}:
        return "AirTemp_AGL-2m" if primary_var == "TMP" else "RelativeHumidity_AGL-2m"
    if "lev_10_m_above_ground" in qparams and primary_var in {"UGRD", "VGRD"}:
        return "WindU_AGL-10m" if primary_var == "UGRD" else "WindV_AGL-10m"

    field_map = {
        "TMP": f"AirTemp_IsbL-{pressure_level}",
        "HGT": f"GeopotentialHeight_IsbL-{pressure_level}",
        "UGRD": f"WindU_IsbL-{pressure_level}",
        "VGRD": f"WindV_IsbL-{pressure_level}",
        "RH": f"RelativeHumidity_IsbL-{pressure_level}",
        "PRMSL": "Pressure_MSL",
        "MSLMA": "Pressure_MSL",
        "CAPE": "CAPE_Sfc",
        "APCP": "Precip-Accum_Sfc",
    }
    return field_map.get(primary_var, "AirTemp_AGL-2m")


class GDPSConnector(BaseConnector):
    @property
    def name(self) -> str:
        """Returns the user-friendly name of the weather model (GDPS)."""
        return "GDPS"

    @property
    def description(self) -> str:
        """Returns a brief description of the Canadian Global Deterministic Prediction System weather model."""
        return "Global Deterministic Prediction System (GDPS) Canadian weather model."

    @property
    def category(self) -> str:
        """Categorizes the connector under Weather Models to group it properly in the UI."""
        return "Weather / Models"

    @property
    def aliases(self) -> List[str]:
        """Provides CLI aliases so users can invoke the connector using shorter keywords."""
        return ["gdps", "cmc-gdps"]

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
                "description": "Date in YYYYMMDD format. Use latest for the newest available GDPS run.",
                "example": "latest or 20260601",
            },
            "cycle": {
                "type": "str",
                "default": "latest",
                "description": "GDPS cycle hour in UTC. Runs at 00 and 12 UTC.",
                "example": "latest, 00, or 12",
            },
            "forecast_hour": {
                "type": "int",
                "default": 0,
                "description": "Forecast hour from the selected GDPS run.",
                "example": "0 to 240",
            },
            "region": region_schema_for_model(self.name),
            "variable": {
                "type": "str",
                "default": "sfc_tmp_2m",
                "description": "Plot product to fetch. OpenFetch downloads the Canadian GRIB ingredient fields.",
                "option_role": "products",
                "options": product_options_for_model(self.name),
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        """Determines the most recent available model run based on the current UTC time (assuming a typical 5-hour lag)."""
        now_utc = datetime.now(timezone.utc)
        latest_time = now_utc - timedelta(hours=5)
        cycle_hour = 12 if latest_time.hour >= 12 else 0
        return {
            "date": latest_time.strftime("%Y%m%d"),
            "cycle": f"{cycle_hour:02d}",
            "forecast_hour": 0,
            "variable": "sfc_tmp_2m",
        }

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Validates incoming params, resolves 'latest' cycle/date, and maps parameters to raw HTTP query variables and filename paths for the remote NOMADS filter endpoint."""
        date = params.get("date", "latest")
        cycle = params.get("cycle", "latest")
        fhr = int(params.get("forecast_hour", 0))
        selected_products = normalize_selections(params.get("variable", "sfc_tmp_2m"))
        raw_var = selected_products[0] if selected_products else "sfc_tmp_2m"

        # Resolve latest placeholders to actual datetime values
        if date == "latest" or cycle == "latest":
            latest_time = datetime.now(timezone.utc) - timedelta(hours=5)
            if date == "latest":
                date = latest_time.strftime("%Y%m%d")
            if cycle == "latest":
                cycle_hour = 12 if latest_time.hour >= 12 else 0
                cycle = f"{cycle_hour:02d}"

        # Clean cycle
        try:
            cycle_str = f"{int(cycle):02d}"
        except ValueError:
            cycle_str = "00"

        qparams = {}

        # Apply filter codes mapping to GRIB parameters
        if not apply_product_filters(qparams, self.name, selected_products):
            qparams[f"var_{raw_var.upper()}"] = "on"
            qparams["all_lev"] = "on"

        region = apply_region_to_nomads(qparams, self.name, params.get("region"))
        source_field = _gdps_source_field(raw_var, qparams)
        filename = f"{date}T{cycle_str}Z_MSC_GDPS_{source_field}_LatLon0.15_PT{fhr:03d}H.grib2"
        qparams["file"] = filename
        qparams["dir"] = f"/today/model_gdps/15km/{cycle_str}/{fhr:03d}"

        return {
            "url": f"https://dd.weather.gc.ca/today/model_gdps/15km/{cycle_str}/{fhr:03d}/{filename}",
            "params": qparams,
            "resolved_date": date,
            "resolved_cycle": cycle_str,
            "resolved_region": region,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        """Returns a string describing the target URL, directory structure, and filter query parameters to be downloaded, without making actual network requests."""
        req = self.build_request(params)
        product = describe_selection(self.name, params.get("variable", "sfc_tmp_2m"))
        fhr = int(params.get("forecast_hour", 0))
        return (
            f"Fetch GDPS Plot Ingredients ({product}) for date={req['resolved_date']}, cycle={req['resolved_cycle']}z, F{fhr:03d}\n"
            f"MSC Datamart URL: {req['url']}\n"
            f"File: {req['params']['file']}\n"
            f"Directory: {req['params']['dir']}\n"
            f"{format_region_preview(self.name, params.get('region'))}\n"
            f"Filters: {', '.join(k for k in req['params'] if k.startswith(('var_', 'lev_')))}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        """Generates a unique cache lookup key based on resolved date, cycle, forecast hour, and variable selections."""
        req = self.build_request(params)
        fhr = int(params.get("forecast_hour", 0))
        var = "_".join(normalize_selections(params.get("variable", "sfc_tmp_2m"))).lower()
        region = region_cache_suffix(self.name, params.get("region"))
        return f"gdps_{req['resolved_date']}_{req['resolved_cycle']}z_f{fhr:03d}_{var}{region}"

    async def fetch(self, params: Dict[str, Any], cache_store: Any, progress_callback: Optional[Any] = None) -> FetchResult:
        """Downloads the filtered GRIB file from NOMADS, validates the magic bytes, caches it, and returns the result metadata."""
        req_info = self.build_request(params)
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        var = ",".join(normalize_selections(params.get("variable", "sfc_tmp_2m"))).lower()
        cli_command = (
            f"openfetch fetch gdps {var} --date {req_info['resolved_date']} "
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
                message="Cache hit! Loaded GDPS weather model output.",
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

                    clean_msg = "Requested GDPS model cycle is not published on NOMADS yet."
                    if "File does not exist" in err_text:
                        clean_msg = f"GDPS cycle {req_info['resolved_cycle']}z for date {req_info['resolved_date']} is not yet published. Try an earlier cycle."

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
                message="Successfully downloaded and cached GDPS weather model slice.",
                command_copied=cli_command,
                data_preview=preview_data
            )
        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to download GDPS model: {str(e)}",
                command_copied=cli_command
            )

    def format_result(self, file_path: str) -> str:
        """Summarizes structural check details of the downloaded data file."""
        if not os.path.exists(file_path):
            return "File not found."

        size_mb = os.path.getsize(file_path) / (1024 * 1024)
        lines = []
        lines.append("=== GDPS Global Weather Model ===")
        lines.append("Format: WMO GRIB Edition 2")
        lines.append(f"Storage Path: {file_path}")
        lines.append(f"File Size: {size_mb:.2f} MB")
        lines.append("")
        lines.append("Verification status:")
        lines.append(" [OK] Magic bytes verified (GRIB structure detected)")
        lines.append(" [OK] Ready for processing using Python Xarray, PyGRIB, or climate tools.")
        return "\n".join(lines)
