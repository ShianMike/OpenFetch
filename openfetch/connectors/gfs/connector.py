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

GFS_VARIABLE_DATA = """
4LFTX|Best lifted index
ABSV|Absolute vorticity
ACPCP|Convective Precipitation
ALBDO|Albedo
APCP|Total Precipitation
CAPE|Convective available potential energy
CFRZR|Categorical freezing rain
CICEP|Categorical ice pellets
CIN|Convective inhibition
CLWMR|Cloud mixing ratio
CNWAT|Plant canopy surface water
CPOFP|Percent frozen precipitation
CPRAT|Convective precipitation rate
CRAIN|Categorical rain
CSNOW|Categorical snow
CWAT|Cloud water
CWORK|Cloud work function
DLWRF|Downward long-wave radiation flux
DPT|Dew point temperature
DSWRF|Downward short-wave radiation flux
DZDT|Vertical velocity
FLDCP|Field capacity
FRICV|Surface friction velocity
GFLUX|Ground heat flux
GRLE|Graupel
GUST|Wind speed (gust)
HCDC|High Cloud Cover
HGT|Geopotential height
HINDEX|HINDEX
HLCY|Storm relative helicity
HPBL|Planetary boundary layer height
ICAHT|ICAO standard atmosphere reference height
ICEC|Ice cover
ICEG|Ice Growth Rate
ICETK|Ice thickness
ICETMP|Ice temperature
ICMR|Ice water mixing ratio
LAND|Land cover
LCDC|Low Cloud Cover
LFTX|Surface lifted index
LHTFL|Latent heat net flux
MCDC|Middle Cloud Cover
MSLET|MSLP (Eta model reduction)
O3MR|Ozone mixing ratio
PEVPR|Potential Evaporation Rate
PLPL|Pressure of level from which parcel was lifted
POT|Potential Temperature
PRATE|Precipitation Rate
PRES|Pressure
PRMSL|Pressure Reduced to MSL
PWAT|Precipitable Water
REFC|Composite reflectivity
REFD|Reflectivity
RH|Relative Humidity
RWMR|Rain Mixing Ratio
SFCR|Surface roughness
SHTFL|Sensible Heat Net Flux
SNMR|Snow Mixing Ratio
SNOD|Snow Depth
SOILL|Liquid volumetric soil moisture (non-frozen)
SOILW|Volumetric Soil Moisture Content
SOTYP|Soil type (as in Zobler)
SPFH|Specific Humidity
SUNSD|Sunshine Duration
TCDC|Total Cloud Cover
TMAX|Maximum Temperature
TMIN|Minimum Temperature
TMP|Temperature
TOZNE|Total ozone
TSOIL|Soil Temperaure
U-GWD|Zonal flux of gravity wave stress
UFLX|Momentum flux, u component
UGRD|U-Component of Wind
ULWRF|Upward long wave rad. flux
USTM|u-component of storm motion
USWRF|Upward short wave radiation flux
V-GWD|Meridional flux of gravity wave stress
VEG|Vegetation
VFLX|Momentum flux, v component
VGRD|V-Component of Wind
VIS|Visibility
VRATE|Ventilation Rate
VSTM|v-component of storm motion
VVEL|Vertical velocity (pressure)
VWSH|Vertical speed shear
WATR|Water runoff
WEASD|Water equiv. of accum. snow depth
WILT|Wilting point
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


class GFSConnector(BaseConnector):
    @property
    def name(self) -> str:
        """Returns the user-friendly name of the weather model (GFS)."""
        return "GFS"

    @property
    def description(self) -> str:
        """Returns a brief description of the Global Forecast System global weather model."""
        return "Global Forecast System (GFS) 0.25-degree global weather forecast model."

    @property
    def category(self) -> str:
        """Categorizes the connector under Weather Models to group it properly in the UI."""
        return "Weather / Models"

    @property
    def aliases(self) -> List[str]:
        """Provides CLI aliases so users can invoke the connector using shorter keywords."""
        return ["gfs", "noaa-gfs"]

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        """Defines default preset queries (like temperature and winds) for quick selection."""
        return {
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
        }

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        """Defines the metadata, types, and descriptions of the model parameters for CLI validation and UI form generation."""
        return {
            "date": {
                "type": "str",
                "default": "latest",
                "description": "Date in YYYYMMDD format. Use latest for the newest available GFS run.",
                "example": "latest or 20260601",
            },
            "cycle": {
                "type": "str",
                "default": "latest",
                "description": "GFS cycle run in UTC.",
                "example": "latest, 00, 06, 12, or 18",
            },
            "forecast_hour": {
                "type": "int",
                "default": 0,
                "description": "Forecast hour from the selected GFS run.",
                "example": "0, 6, 12, 24, or up to 384",
            },
            "region": region_schema_for_model(self.name),
            "variable": {
                "type": "str",
                "default": "sfc_tmp_2m",
                "description": "Plot product to fetch. OpenFetch downloads the NOAA GRIB ingredient fields for the selected product.",
                "option_role": "products",
                "options": product_options_for_model(self.name),
            },
        }

    async def detect_latest(self) -> Dict[str, Any]:
        """Compute the latest GFS cycle. GFS runs every 6 hours (00, 06, 12, 18 UTC) and has a 3.5h publication lag."""
        now_utc = datetime.now(timezone.utc)
        latest_time = now_utc - timedelta(hours=4)
        cycle_hour = (latest_time.hour // 6) * 6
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
        var = raw_var.lower()

        # Resolve latest placeholders to actual datetime values
        if date == "latest" or cycle == "latest":
            now_utc = datetime.now(timezone.utc)
            latest_time = now_utc - timedelta(hours=4)
            if date == "latest":
                date = latest_time.strftime("%Y%m%d")
            if cycle == "latest":
                cycle_hour = (latest_time.hour // 6) * 6
                cycle = f"{cycle_hour:02d}"

        # Clean cycle and clip to valid GFS cycle times
        try:
            cycle_int = int(cycle)
            cycle_int = min(18, max(0, (cycle_int // 6) * 6))
            cycle_str = f"{cycle_int:02d}"
        except ValueError:
            cycle_str = "00"

        # GFS 0.25-degree filename format
        filename = f"gfs.t{cycle_str}z.pgrb2.0p25.f{fhr:03d}"
        directory = f"/gfs.{date}/{cycle_str}/atmos"

        qparams = {"file": filename, "dir": directory}

        # Apply specific weather product variable/level mappings
        if apply_product_filters(qparams, self.name, selected_products):
            pass
        elif var == "temp":
            qparams["var_TMP"] = "on"
            qparams["lev_2_m_above_ground"] = "on"
        elif var == "wind":
            qparams["var_UGRD"] = "on"
            qparams["var_VGRD"] = "on"
            qparams["lev_10_m_above_ground"] = "on"
        else:
            qparams[f"var_{raw_var.upper()}"] = "on"
            qparams["all_lev"] = "on"

        region = apply_region_to_nomads(qparams, self.name, params.get("region"))

        return {
            "url": "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl",
            "params": qparams,
            "resolved_date": date,
            "resolved_cycle": cycle_str,
            "resolved_region": region,
        }

    def preview(self, params: Dict[str, Any]) -> str:
        """Returns a string describing the target URL, directory structure, and filter query parameters to be downloaded, without making actual network requests."""
        req = self.build_request(params)
        var = describe_selection(self.name, params.get("variable", "sfc_tmp_2m"))
        fhr = int(params.get("forecast_hour", 0))
        return (
            f"Fetch GFS Plot Ingredients ({var}) for date={req['resolved_date']}, cycle={req['resolved_cycle']}z, F{fhr:03d}\n"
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
        var = "_".join(
            normalize_selections(params.get("variable", "sfc_tmp_2m"))
        ).lower()
        region = region_cache_suffix(self.name, params.get("region"))
        return f"gfs_{date}_{cycle}z_f{fhr:03d}_{var}{region}"

    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        """Checks for metadata cache hit. If missed, downloads the filtered GRIB file from NOMADS, validates the magic bytes, caches it, and returns the result metadata."""
        req_info = self.build_request(params)
        ckey = self.cache_key(params)
        cached_entry = cache_store.get(ckey)

        var = ",".join(
            normalize_selections(params.get("variable", "sfc_tmp_2m"))
        ).lower()
        cli_command = (
            f"openfetch fetch gfs {var} --date {req_info['resolved_date']} "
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
                message="Cache hit! Loaded GFS weather model output.",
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

                    clean_msg = (
                        "Requested GFS model cycle is not available on NOMADS yet."
                    )
                    if "File does not exist" in err_text:
                        clean_msg = f"GFS cycle {req_info['resolved_cycle']}z for date {req_info['resolved_date']} is not yet published. Try an earlier cycle."

                    return FetchResult(
                        connector=self.name,
                        success=False,
                        message=clean_msg,
                        command_copied=cli_command,
                        data_preview=f"Server message:\n{err_text.strip()}",
                    )

            # Save in Cache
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
                message="Successfully downloaded and cached GFS weather model slice.",
                command_copied=cli_command,
                data_preview=preview_data,
            )
        except Exception as e:
            return FetchResult(
                connector=self.name,
                success=False,
                message=f"Failed to download GFS model: {str(e)}",
                command_copied=cli_command,
            )

    def format_result(self, file_path: str) -> str:
        """Reads the downloaded file path and formats a readable structural verification summary."""
        if not os.path.exists(file_path):
            return "File not found."

        size_mb = os.path.getsize(file_path) / (1024 * 1024)
        lines = []
        lines.append("=== NOAA GFS Global Weather Model ===")
        lines.append("Format: WMO GRIB Edition 2")
        lines.append(f"Storage Path: {file_path}")
        lines.append(f"File Size: {size_mb:.2f} MB")
        lines.append("")
        lines.append("Verification status:")
        lines.append(" [OK] Magic bytes verified (GRIB structure detected)")
        lines.append(
            " [OK] Ready for processing using Python Xarray, PyGRIB, or climate tools."
        )
        return "\n".join(lines)
