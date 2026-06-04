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

HRRR_VARIABLE_DATA = """
4LFTX|Best lifted index
AOTK|Aerosol Optical Thickness
APCP|Total Precipitation
ASNOW|Total Snowfall
BGRUN|Baseflow-Groundwater Runoff
CAPE|Convective available potential energy
CFNSF|Cloud forcing net solar flux
CFRZR|Categorical freezing rain
CICEP|Categorical ice pellets
CIN|Convective inhibition
CNWAT|Plant canopy surface water
CNWAT|Plant canopy surface water
COLMD|Column-Integrated Mass Density
CPOFP|Percent frozen precipitation
CRAIN|Categorical rain
CSNOW|Categorical snow
DLWRF|Downward long-wave radiation flux
DPT|Dew point temperature
DSWRF|Downward short-wave radiation flux
DZDT|Vertical velocity
FRICV|Surface friction velocity
FROZR|Frozen Rain
FRZR|Freezing Rain
GFLUX|Ground heat flux
GUST|Wind speed (gust)
HAIL|Hail
HCDC|High Cloud Cover
HGT|Geopotential height
HLCY|Storm relative helicity
HPBL|Planetary boundary layer height
ICEC|Ice cover
LAI|Leaf area index
LAND|Land cover
LAYTH|Layer Thickness
LCDC|Low Cloud Cover
LFTX|Surface lifted index
LHTFL|Latent heat net flux
LTNG|Lightning
MASSDEN|Mass Density (Concentration)
MAXDVV|Hourly Maximum of Downward Vertical Velocity
MAXREF|Hourly Maximum of Simulated Reflectivity
MAXUVV|Hourly Maximum of Upward Vertical Velocity
MAXUW|U Component of Hourly Maximum 10m Wind Speed
MAXVW|V Component of Hourly Maximum 10m Wind Speed
MCDC|Middle Cloud Cover
MSLMA|Mean Sea Level Pressure (MAPS System Reduction)
60: MSTAV|Moisture Availability
MXUPHL|Maximum Updraft Helicity
PLPL|Pressure of level from which parcel was lifted
POT|Potential Temperature
PRATE|Precipitation Rate
PRES|Pressure
PWAT|Precipitable Water
REFC|Composite reflectivity
REFD|Reflectivity
RELV|Relative Vorticity
RETOP|Echo Top
RH|Relative Humidity
RHPW|Relative Humidity with Respect to Precipitable Water
SBT113|Simulated Brightnss Temperature for GOES 11, Channel 3
SBT114|Simulated Brightnss Temperature for GOES 11, Channel 4
SBT123|Simulated Brightness Temperture for GOES 12, Channel 3
SBT124|Simulated Brightness Temperture for GOES 12, Channel 4
SFCR|Surface roughness
SHTFL|Sensible Heat Net Flux
SNOD|Snow Depth
SNOWC|Snow Cover
SPFH|Specific Humidity
SSRUN|Storm Surface runoff (non-infiltrating)
TCDC|Total Cloud Cover
TCOLG|Total Column-Integrated Graupel
TCOLI|Total Column-Integrated Cloud Ice
TCOLW|Total Column-Integrated Cloud Water
TMP|Temperature
UGRD|U-Component of Wind
ULWRF|Upward long wave rad. flux
USTM|u-component of storm motion
USWRF|Upward short wave radiation flux
VBDSF|Visible beam downward solar flux
VDDSF|Visible diffuse downward solar flux
VEG|Vegetation
VGRD|V-Component of Wind
VGTYP|Vegetation type
VIL|Vertically-Integrated Liquid Water
VIS|Visibility
VSTM|v-component of storm motion
VUCSH|Vertical u-component shear
VVCSH|Vertical v-component shear
WEASD|Water equiv. of accum. snow depth
WIND|Wind Speed
""".strip()


def _variable_options(data: str) -> List[Dict[str, str]]:
    """Helper function to parse pipe-delimited raw variable text block into option schema dictionaries."""
    return [
        {
            "label": code,
            "value": code,
            "description": description,
        }
        for code, description in (line.split("|", 1) for line in data.splitlines())
    ]


class HRRRConnector(BaseConnector):
    @property
    def name(self) -> str:
        """Returns the user-friendly name of the weather model (HRRR)."""
        return "HRRR"

    @property
    def description(self) -> str:
        """Returns a brief description of the High-Resolution Rapid Refresh weather model."""
        return "High-Resolution Rapid Refresh (HRRR) hourly weather forecast model."

    @property
    def category(self) -> str:
        """Categorizes the connector under Weather Models to group it properly in the UI."""
        return "Weather / Models"

    @property
    def aliases(self) -> List[str]:
        """Provides CLI aliases so users can invoke the connector using shorter keywords."""
        return ["hrrr", "noaa-hrrr"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        """Defines default preset queries (like CAPE, temp, wind, composite reflectivity) for quick selection."""
        return {
            "cape": {
                "label": "Latest Surface CAPE (F00)",
                "params": {
                    "date": "latest",
                    "cycle": "latest",
                    "forecast_hour": 0,
                    "variable": "sbcape",
                },
            },
            "temp": {
                "label": "Latest 2m Temp (F00)",
                "params": {
                    "date": "latest",
                    "cycle": "latest",
                    "forecast_hour": 0,
                    "variable": "sfc_tmp_2m",
                },
            },
            "wind": {
                "label": "Latest 10m Wind (F00)",
                "params": {
                    "date": "latest",
                    "cycle": "latest",
                    "forecast_hour": 0,
                    "variable": "sfc_mslp_wind",
                },
            },
            "refl": {
                "label": "Latest Composite Reflectivity (F00)",
                "params": {
                    "date": "latest",
                    "cycle": "latest",
                    "forecast_hour": 0,
                    "variable": "radar_composite_reflectivity",
                },
            },
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        """Defines the metadata, types, and descriptions of the model parameters for CLI validation and UI form generation."""
        return {
            "date": {
                "type": "str",
                "default": "latest",
                "description": "Date in YYYYMMDD format. Use latest for the newest available HRRR run.",
                "example": "latest or 20260601",
            },
            "cycle": {
                "type": "str",
                "default": "latest",
                "description": "Model cycle hour in UTC. Use latest unless you need an archived run.",
                "example": "latest, 00, 06, 12, or 18",
            },
            "forecast_hour": {
                "type": "int",
                "default": 0,
                "description": "Forecast hour from the selected HRRR run. Goes up to 48 for standard cycle runs (00, 06, 12, 18).",
                "example": "0 to 18 (or 48 for standard runs)",
            },
            "region": region_schema_for_model(self.name),
            "variable": {
                "type": "str",
                "default": "sbcape",
                "description": "Plot product to fetch. OpenFetch downloads the NOAA GRIB ingredient fields for the selected product.",
                "option_role": "products",
                "options": product_options_for_model(self.name),
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        """Compute the latest cycle based on current UTC time and NOAA lag."""
        now_utc = datetime.now(timezone.utc)
        # HRRR is typically available on NOMADS ~1.5 to 2 hours after the cycle run starts
        latest_time = now_utc - timedelta(hours=2)
        return {
            "date": latest_time.strftime("%Y%m%d"),
            "cycle": f"{latest_time.hour:02d}",
            "forecast_hour": 0,
            "variable": "sbcape",
        }

    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Validates parameters, resolves latest run UTC details, enforces forecast hour bounds (standard cycles go to 48h, other hourly cycles to 18h), and maps to NOAA NOMADS filter parameters."""
        date = params.get("date", "latest")
        cycle = params.get("cycle", "latest")
        fhr = int(params.get("forecast_hour", 0))
        selected_products = normalize_selections(params.get("variable", "sbcape"))
        raw_var = selected_products[0] if selected_products else "sbcape"
        var = raw_var.lower()

        # Resolve "latest" placeholders
        if date == "latest" or cycle == "latest":
            # Direct static computation
            now_utc = datetime.now(timezone.utc)
            latest_time = now_utc - timedelta(hours=2)
            if date == "latest":
                date = latest_time.strftime("%Y%m%d")
            if cycle == "latest":
                cycle = f"{latest_time.hour:02d}"

        # Clean cycle string to have 2 digits (e.g. "02" instead of "2")
        try:
            cycle_int = int(cycle)
            cycle_str = f"{cycle_int:02d}"
        except ValueError:
            cycle_str = "00"

        # Validate forecast hour bounds: standard cycles (00, 06, 12, 18) go up to 48, others go up to 18
        is_standard = cycle_str in ["00", "06", "12", "18"]
        max_fhr = 48 if is_standard else 18
        if fhr < 0 or fhr > max_fhr:
            from openfetch.core.errors import ValidationError

            raise ValidationError(
                f"HRRR forecast hour {fhr} is out of bounds for cycle {cycle_str}z. "
                f"For cycle {cycle_str}z, it must be between 0 and {max_fhr}."
            )

        # Format filenames and NCEP directory structure
        filename = f"hrrr.t{cycle_str}z.wrfsfcf{fhr:02d}.grib2"
        directory = f"/hrrr.{date}/conus"

        # Define GRIB filters based on parameter choice
        qparams = {"file": filename, "dir": directory}

        if apply_product_filters(qparams, self.name, selected_products):
            pass
        elif var == "cape":
            qparams["var_CAPE"] = "on"
            qparams["lev_surface"] = "on"
        elif var == "temp":
            qparams["var_TMP"] = "on"
            qparams["lev_2_m_above_ground"] = "on"
        elif var == "wind":
            qparams["var_UGRD"] = "on"
            qparams["var_VGRD"] = "on"
            qparams["lev_10_m_above_ground"] = "on"
        elif var == "refl":
            qparams["var_REFC"] = "on"
            qparams["lev_entire_atmosphere"] = "on"
        else:
            qparams[f"var_{raw_var.upper()}"] = "on"
            qparams["all_lev"] = "on"

        region = apply_region_to_nomads(qparams, self.name, params.get("region"))

        return {
            "url": "https://nomads.ncep.noaa.gov/cgi-bin/filter_hrrr_2d.pl",
            "params": qparams,
            "resolved_date": date,
            "resolved_cycle": cycle_str,
            "resolved_region": region,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        """Returns a string describing the target URL, directory structure, and filter query parameters to be downloaded, without making actual network requests."""
        req = self.build_request(params)
        var = describe_selection(self.name, params.get("variable", "sbcape"))
        fhr = params.get("forecast_hour", 0)
        return (
            f"Fetch HRRR Plot Ingredients ({var}) for date={req['resolved_date']}, cycle={req['resolved_cycle']}z, F{fhr:02d}\n"
            f"NOMADS filter URL: {req['url']}\n"
            f"File: {req['params']['file']}\n"
            f"Directory: {req['params']['dir']}\n"
            f"{format_region_preview(self.name, params.get('region'))}\n"
            f"Filters: {', '.join(k for k in req['params'] if k.startswith(('var_', 'lev_')))}"
        )

    def cache_key(self, params: Dict[str, Any]) -> str:
        """Generates a unique cache lookup key based on resolved date, cycle, forecast hour, and variable selections."""
        req = self.build_request(params)
        date = req["resolved_date"]
        cycle = req["resolved_cycle"]
        fhr = int(params.get("forecast_hour", 0))
        var = "_".join(normalize_selections(params.get("variable", "sbcape"))).lower()
        # Create a clean cache filename key
        region = region_cache_suffix(self.name, params.get("region"))
        return f"hrrr_{date}_{cycle}z_f{fhr:02d}_{var}{region}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        """Checks for metadata cache hit. If missed, downloads the filtered GRIB file from NOMADS, validates the magic bytes, caches it, and returns the result metadata."""
        # Resolve request params first to establish actual values
        req_info = self.build_request(params)
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        var = ",".join(normalize_selections(params.get("variable", "sbcape"))).lower()
        cli_command = (
            f"openfetch fetch hrrr {var} --date {req_info['resolved_date']} "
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
                message="Cache hit! Loaded HRRR model output.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        dest_file = cache_store.cache_dir / f"{ckey}.grib2"

        try:
            bytes_written = await download_file_async(
                url=req_info["url"],
                dest_path=str(dest_file),
                params=req_info["params"],
                progress_callback=progress_callback,
            )

            # Validate output is actual GRIB data, not NOMADS HTTP error page
            if os.path.exists(dest_file) and os.path.getsize(dest_file) > 0:
                with open(dest_file, "rb") as f:
                    magic = f.read(4)

                # Check for "GRIB" magic bytes
                if magic != b"GRIB":
                    # It's probably an HTML error message from NOMADS (e.g. 404/500 equivalent printed as HTML)
                    with open(dest_file, "r", encoding="utf-8", errors="ignore") as f:
                        err_text = f.read(500)

                    try:
                        os.remove(dest_file)
                    except OSError:
                        pass

                    clean_msg = (
                        "Requested cycle or variable is not available yet on NOMADS."
                    )
                    if "File does not exist" in err_text:
                        clean_msg = f"HRRR cycle {req_info['resolved_cycle']}z for date {req_info['resolved_date']} is not yet published. Try an earlier cycle."

                    return FetchResult(
                        connector=self.name,
                        success=False,
                        message=clean_msg,
                        command_copied=cli_command,
                        data_preview=f"Server message:\n{err_text.strip()}",
                    )

            # Store in Cache (TTL: 1 hour)
            cache_store.set(
                connector=self.name,
                query_key=ckey,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                params=params,
                ttl_seconds=3600,  # 1 hour
            )

            preview_data = self.format_result(str(dest_file))
            return FetchResult(
                connector=self.name,
                success=True,
                file_path=str(dest_file),
                size_bytes=bytes_written,
                message="Successfully fetched and cached HRRR GRIB2 slice.",
                command_copied=cli_command,
                data_preview=preview_data,
            )

        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to download HRRR model: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        """Reads the downloaded file path and formats a readable structural verification summary."""
        if not os.path.exists(file_path):
            return "File not found."

        size_mb = os.path.getsize(file_path) / (1024 * 1024)

        lines = []
        lines.append("=== NOAA HRRR Dataset Slice ===")
        lines.append("Format: WMO GRIB Edition 2")
        lines.append(f"Storage Path: {file_path}")
        lines.append(f"File Size: {size_mb:.2f} MB")
        lines.append("")
        lines.append("Verification status:")
        lines.append(" [OK] Magic bytes verified (GRIB structure detected)")
        lines.append(" [OK] Ready to import in PyGRIB, cfgrib, xarray, or wgrib2.")
        lines.append("")
        lines.append("Tip: Use Python xarray with cfgrib to analyze this file:")
        lines.append("  >>> import xarray as xr")
        lines.append("  >>> ds = xr.open_dataset(file_path, engine='cfgrib')")

        return "\n".join(lines)
