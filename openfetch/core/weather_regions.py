from typing import Any, Dict, List, Optional

from openfetch.core.errors import ValidationError


RegionOption = Dict[str, Any]


CONUS_REGIONS: List[RegionOption] = [
    {
        "value": "native",
        "label": "Native model domain",
        "description": "Fetch the full available model grid for this connector.",
    },
    {
        "value": "conus",
        "label": "CONUS",
        "description": "Contiguous United States coverage.",
        "bounds": {"leftlon": -125, "rightlon": -66, "toplat": 50, "bottomlat": 24},
    },
    {
        "value": "northeast",
        "label": "Northeast US",
        "description": "Northeast US and Mid-Atlantic subset.",
        "bounds": {"leftlon": -83, "rightlon": -66, "toplat": 48, "bottomlat": 36},
    },
    {
        "value": "southeast",
        "label": "Southeast US",
        "description": "Southeast US and Gulf Coast subset.",
        "bounds": {"leftlon": -95, "rightlon": -75, "toplat": 37, "bottomlat": 24},
    },
    {
        "value": "central",
        "label": "Central US",
        "description": "Central Plains, Midwest, and Mississippi Valley subset.",
        "bounds": {"leftlon": -105, "rightlon": -86, "toplat": 49, "bottomlat": 25},
    },
    {
        "value": "west",
        "label": "Western US",
        "description": "Rockies, Intermountain West, and West Coast subset.",
        "bounds": {"leftlon": -125, "rightlon": -103, "toplat": 49, "bottomlat": 31},
    },
    {
        "value": "california",
        "label": "California",
        "description": "California and nearby coastal waters.",
        "bounds": {"leftlon": -125, "rightlon": -113, "toplat": 43, "bottomlat": 32},
    },
]


GLOBAL_REGIONS: List[RegionOption] = [
    {
        "value": "global",
        "label": "Global",
        "description": "Fetch the full global model grid.",
    },
    {
        "value": "north_america",
        "label": "North America",
        "description": "North America and adjacent ocean basins.",
        "bounds": {"leftlon": -170, "rightlon": -50, "toplat": 75, "bottomlat": 5},
    },
    {
        "value": "conus",
        "label": "CONUS",
        "description": "Contiguous United States subset.",
        "bounds": {"leftlon": -125, "rightlon": -66, "toplat": 50, "bottomlat": 24},
    },
    {
        "value": "europe",
        "label": "Europe",
        "description": "Europe and nearby North Atlantic/Mediterranean waters.",
        "bounds": {"leftlon": -25, "rightlon": 45, "toplat": 72, "bottomlat": 30},
    },
    {
        "value": "western_pacific",
        "label": "Western Pacific",
        "description": "Western Pacific, East Asia, and Philippine Sea domain.",
        "bounds": {"leftlon": 100, "rightlon": 165, "toplat": 45, "bottomlat": -5},
    },
    {
        "value": "philippines",
        "label": "Philippines",
        "description": "Philippines and surrounding western Pacific waters.",
        "bounds": {"leftlon": 116, "rightlon": 128, "toplat": 22, "bottomlat": 4},
    },
    {
        "value": "tropics",
        "label": "Tropics",
        "description": "Tropical belt for broad cyclone and convection monitoring.",
        "bounds": {"leftlon": 0, "rightlon": 360, "toplat": 30, "bottomlat": -30},
    },
]


CONUS_MODEL_NAMES = {"HRRR", "RAP", "NAM", "NBM", "HREF", "RRFS"}
GLOBAL_MODEL_NAMES = {"GFS", "GEFS", "GDPS", "ECMWF", "ICON"}


def region_options_for_model(model_name: str) -> List[RegionOption]:
    """Return selectable geographic domains that fit the model connector."""
    model = model_name.upper()
    if model in CONUS_MODEL_NAMES:
        return [option.copy() for option in CONUS_REGIONS]
    if model in GLOBAL_MODEL_NAMES:
        return [option.copy() for option in GLOBAL_REGIONS]
    return []


def region_schema_for_model(model_name: str) -> Dict[str, Any]:
    """Build a connector schema entry for model-region/domain selection."""
    options = region_options_for_model(model_name)
    default = options[0]["value"] if options else "native"
    return {
        "type": "str",
        "default": default,
        "description": "Geographic region/domain for the model plot request.",
        "options": options,
        "option_role": "region",
    }


def resolve_region(model_name: str, selection: Optional[Any]) -> RegionOption:
    """Resolve a region slug or label to the model-specific region metadata."""
    options = region_options_for_model(model_name)
    if not options:
        return {
            "value": "native",
            "label": "Native model domain",
            "description": "Full available model grid.",
        }

    raw = str(selection or options[0]["value"]).strip().lower()
    for option in options:
        value = str(option["value"]).lower()
        label = str(option["label"]).lower()
        if raw in {value, label}:
            return option.copy()

    allowed = ", ".join(str(option["value"]) for option in options)
    raise ValidationError(
        f"Region '{selection}' is not available for {model_name}.",
        details=f"Available regions: {allowed}",
    )


def apply_region_to_nomads(
    qparams: Dict[str, Any], model_name: str, selection: Optional[Any]
) -> RegionOption:
    """Attach NOMADS subregion parameters when the selected region has bounds."""
    region = resolve_region(model_name, selection)
    bounds = region.get("bounds")
    if bounds:
        qparams.update(
            {
                "subregion": "",
                "leftlon": bounds["leftlon"],
                "rightlon": bounds["rightlon"],
                "toplat": bounds["toplat"],
                "bottomlat": bounds["bottomlat"],
            }
        )
    return region


def describe_region(model_name: str, selection: Optional[Any]) -> str:
    """Return a readable label for a model-region selection."""
    return str(resolve_region(model_name, selection)["label"])


def region_cache_suffix(model_name: str, selection: Optional[Any]) -> str:
    """Return a stable cache-key suffix for non-native region selections."""
    region = resolve_region(model_name, selection)
    value = str(region["value"]).lower()
    if value in {"native", "global"}:
        return ""
    return f"_{value}"


def format_region_cli_arg(model_name: str, selection: Optional[Any]) -> str:
    """Return the CLI flag text for a non-default region selection."""
    region = resolve_region(model_name, selection)
    value = str(region["value"]).lower()
    if value in {"native", "global"}:
        return ""
    return f" --region {value}"


def format_region_preview(model_name: str, selection: Optional[Any]) -> str:
    """Return a concise preview line for the selected region."""
    region = resolve_region(model_name, selection)
    bounds = region.get("bounds")
    if not bounds:
        return f"Region: {region['label']}"

    return (
        f"Region: {region['label']} "
        f"({bounds['bottomlat']} to {bounds['toplat']} lat, "
        f"{bounds['leftlon']} to {bounds['rightlon']} lon)"
    )
