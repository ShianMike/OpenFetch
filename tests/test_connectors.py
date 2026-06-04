from openfetch.connectors.usgs.connector import USGSConnector
from openfetch.connectors.metar.connector import METARConnector
from openfetch.connectors.hrrr.connector import HRRRConnector
from openfetch.connectors.gfs.connector import GFSConnector
from openfetch.connectors.rap.connector import RAPConnector
from openfetch.connectors.gefs.connector import GEFSConnector
from openfetch.connectors.osm.connector import OSMConnector


def test_usgs_connector_build():
    conn = USGSConnector()
    assert conn.name == "USGS Earthquakes"
    assert "quakes" in conn.aliases

    # Test request builder
    params = {"minmagnitude": 3.0, "hours": 12}
    req = conn.build_request(params)

    assert req["url"] == "https://earthquake.usgs.gov/fdsnws/event/1/query"
    assert req["params"]["minmagnitude"] == 3.0
    assert req["params"]["format"] == "geojson"
    assert "starttime" in req["params"]
    assert "endtime" in req["params"]


def test_metar_connector_build():
    conn = METARConnector()
    assert conn.name == "METAR"

    params = {"station": "KLAX", "hours": 3}
    req = conn.build_request(params)

    assert req["url"] == "https://aviationweather.gov/api/data/metar"
    assert req["params"]["ids"] == "KLAX"
    assert req["params"]["format"] == "json"
    assert req["params"]["hours"] == 3


def test_hrrr_connector_build():
    conn = HRRRConnector()
    assert conn.name == "HRRR"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 53
    assert any(option["label"] == "500 mb Height, Wind" for option in options)
    assert not any(option["label"] == "200 mb Height, Wind" for option in options)

    # Test plot products map to the right GRIB ingredients
    params = {
        "variable": "upper_500_hgt_wind",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert req["url"] == "https://nomads.ncep.noaa.gov/cgi-bin/filter_hrrr_2d.pl"
    assert req["params"]["file"] == "hrrr.t12z.wrfsfcf03.grib2"
    assert req["params"]["dir"] == "/hrrr.20260601/conus"
    assert req["params"]["var_HGT"] == "on"
    assert req["params"]["var_UGRD"] == "on"
    assert req["params"]["var_VGRD"] == "on"
    assert req["params"]["lev_500_mb"] == "on"

    # Legacy CLI aliases still resolve to product ingredients.
    req_temp = conn.build_request(
        {"variable": "temp", "date": "20260601", "cycle": "12", "forecast_hour": 3}
    )
    assert req_temp["params"]["var_TMP"] == "on"
    assert req_temp["params"]["lev_2_m_above_ground"] == "on"

    # Test latest cycle resolution
    params_latest = {
        "variable": "cape",
        "date": "latest",
        "cycle": "latest",
        "forecast_hour": 0,
    }
    req_latest = conn.build_request(params_latest)

    assert "hrrr.t" in req_latest["params"]["file"]
    assert "/hrrr." in req_latest["params"]["dir"]
    assert req_latest["params"]["var_CAPE"] == "on"
    assert req_latest["params"]["lev_surface"] == "on"

    req_generic = conn.build_request(
        {"variable": "APCP", "date": "20260601", "cycle": "12", "forecast_hour": 0}
    )
    assert req_generic["params"]["var_APCP"] == "on"
    assert req_generic["params"]["all_lev"] == "on"

    # Test forecast hour bounds validation
    import pytest
    from openfetch.core.errors import ValidationError

    # Cycle 12 (standard): 48 is valid
    conn.build_request(
        {"variable": "cape", "date": "20260601", "cycle": "12", "forecast_hour": 48}
    )

    # Cycle 12 (standard): 49 is invalid
    with pytest.raises(ValidationError) as exc_info:
        conn.build_request(
            {"variable": "cape", "date": "20260601", "cycle": "12", "forecast_hour": 49}
        )
    assert "forecast hour 49 is out of bounds" in str(exc_info.value)

    # Cycle 03 (non-standard): 18 is valid
    conn.build_request(
        {"variable": "cape", "date": "20260601", "cycle": "03", "forecast_hour": 18}
    )

    # Cycle 03 (non-standard): 19 is invalid
    with pytest.raises(ValidationError) as exc_info:
        conn.build_request(
            {"variable": "cape", "date": "20260601", "cycle": "03", "forecast_hour": 19}
        )
    assert "forecast hour 19 is out of bounds" in str(exc_info.value)


def test_gfs_connector_build():
    conn = GFSConnector()
    assert conn.name == "GFS"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 56
    assert any(option["label"] == "200 mb Height, Wind" for option in options)
    assert any(option["label"] == "MSLP, 10 m AGL Wind" for option in options)

    params = {
        "variable": "sfc_mslp_wind",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 6,
    }
    req = conn.build_request(params)

    assert req["url"] == "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
    assert req["params"]["file"] == "gfs.t12z.pgrb2.0p25.f006"
    assert req["params"]["dir"] == "/gfs.20260601/12/atmos"
    assert req["params"]["var_PRMSL"] == "on"
    assert req["params"]["var_UGRD"] == "on"
    assert req["params"]["var_VGRD"] == "on"
    assert req["params"]["lev_mean_sea_level"] == "on"
    assert req["params"]["lev_10_m_above_ground"] == "on"

    req_generic = conn.build_request(
        {"variable": "APCP", "date": "20260601", "cycle": "12", "forecast_hour": 0}
    )
    assert req_generic["params"]["var_APCP"] == "on"
    assert req_generic["params"]["all_lev"] == "on"


def test_multi_product_request_combines_plot_ingredients():
    conn = GFSConnector()
    req = conn.build_request(
        {
            "variable": ["sfc_tmp_2m", "qpf_total"],
            "date": "20260601",
            "cycle": "12",
            "forecast_hour": 6,
        }
    )

    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"
    assert req["params"]["var_APCP"] == "on"
    assert req["params"]["lev_surface"] == "on"


def test_model_region_selection_adds_nomads_bounds_and_cache_identity():
    gfs = GFSConnector()
    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 6,
        "region": "philippines",
    }
    req = gfs.build_request(params)

    assert req["resolved_region"]["label"] == "Philippines"
    assert req["params"]["subregion"] == ""
    assert req["params"]["leftlon"] == 116
    assert req["params"]["rightlon"] == 128
    assert req["params"]["toplat"] == 22
    assert req["params"]["bottomlat"] == 4
    assert gfs.cache_key(params).endswith("_philippines")
    assert "Region: Philippines" in gfs.preview(params)

    hrrr = HRRRConnector()
    native_req = hrrr.build_request(
        {
            "variable": "sbcape",
            "date": "20260601",
            "cycle": "12",
            "forecast_hour": 0,
        }
    )
    assert "subregion" not in native_req["params"]

    northeast_req = hrrr.build_request(
        {
            "variable": "sbcape",
            "date": "20260601",
            "cycle": "12",
            "forecast_hour": 0,
            "region": "northeast",
        }
    )
    assert northeast_req["resolved_region"]["label"] == "Northeast US"
    assert northeast_req["params"]["leftlon"] == -83
    assert hrrr.cache_key({"date": "20260601", "cycle": "12", "region": "northeast"}).endswith("_northeast")


def test_rap_and_gefs_product_parameters_are_model_specific():
    rap = RAPConnector()
    gefs = GEFSConnector()

    assert len(rap.parameters_schema["variable"]["options"]) == 55
    assert len(gefs.parameters_schema["variable"]["options"]) == 26
    assert any(
        option["label"] == "200 mb Height, Wind"
        for option in rap.parameters_schema["variable"]["options"]
    )
    assert not any(
        option["label"] == "500 mb Height, Wind"
        for option in gefs.parameters_schema["variable"]["options"]
    )

    rap_req = rap.build_request(
        {
            "variable": "upper_200_hgt_wind",
            "date": "20260601",
            "cycle": "12",
            "forecast_hour": 3,
        }
    )
    assert rap_req["params"]["var_HGT"] == "on"
    assert rap_req["params"]["var_UGRD"] == "on"
    assert rap_req["params"]["var_VGRD"] == "on"
    assert rap_req["params"]["lev_200_mb"] == "on"

    gefs_req = gefs.build_request(
        {
            "variable": "qpf_total",
            "date": "20260601",
            "cycle": "12",
            "forecast_hour": 6,
            "member": "p01",
        }
    )
    assert gefs_req["params"]["file"] == "gep01.t12z.pgrb2s.0p25.f006"
    assert gefs_req["params"]["var_APCP"] == "on"
    assert gefs_req["params"]["lev_surface"] == "on"


def test_osm_connector_build():
    conn = OSMConnector()
    assert conn.name == "OpenStreetMap"

    params = {
        "amenity": "cafe",
        "latitude": 40.7128,
        "longitude": -74.0060,
        "radius_km": 2.5,
    }
    req = conn.build_request(params)

    assert req["url"] == "https://overpass-api.de/api/interpreter"
    assert "data" in req["params"]
    assert (
        'node(around:2500.0,40.7128,-74.006)["amenity"="cafe"];'
        in req["params"]["data"]
    )
    assert "out body 50;" in req["params"]["data"]


def test_nam_connector_build():
    from openfetch.connectors.nam.connector import NAMConnector

    conn = NAMConnector()
    assert conn.name == "NAM"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 48

    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert req["url"] == "https://nomads.ncep.noaa.gov/cgi-bin/filter_nam.pl"
    assert req["params"]["file"] == "nam.t12z.awphys03.tm00.grib2"
    assert req["params"]["dir"] == "/nam.20260601"
    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"


def test_nbm_connector_build():
    from openfetch.connectors.nbm.connector import NBMConnector

    conn = NBMConnector()
    assert conn.name == "NBM"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 18

    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert req["url"] == "https://nomads.ncep.noaa.gov/cgi-bin/filter_blend.pl"
    assert req["params"]["file"] == "blend.t12z.core.f003.co.grib2"
    assert req["params"]["dir"] == "/blend.20260601/12/core"
    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"


def test_gdps_connector_build():
    from openfetch.connectors.gdps.connector import GDPSConnector

    conn = GDPSConnector()
    assert conn.name == "GDPS"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 42

    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert (
        req["url"]
        == "https://dd.weather.gc.ca/today/model_gdps/15km/12/003/20260601T12Z_MSC_GDPS_AirTemp_AGL-2m_LatLon0.15_PT003H.grib2"
    )
    assert (
        req["params"]["file"]
        == "20260601T12Z_MSC_GDPS_AirTemp_AGL-2m_LatLon0.15_PT003H.grib2"
    )
    assert req["params"]["dir"] == "/today/model_gdps/15km/12/003"
    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"


def test_href_connector_build():
    from openfetch.connectors.href.connector import HREFConnector

    conn = HREFConnector()
    assert conn.name == "HREF"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 38

    params = {
        "variable": "sbcape",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert req["url"] == "https://nomads.ncep.noaa.gov/cgi-bin/filter_hrefconus.pl"
    assert req["params"]["file"] == "href.t12z.conus.mean.f03.grib2"
    assert req["params"]["dir"] == "/href.20260601/ensprod"
    assert req["params"]["var_CAPE"] == "on"
    assert req["params"]["lev_surface"] == "on"


def test_icon_connector_build():
    from openfetch.connectors.icon.connector import ICONConnector

    conn = ICONConnector()
    assert conn.name == "ICON"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 38

    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert (
        req["url"]
        == "https://opendata.dwd.de/weather/nwp/icon/grib/12/t_2m/icon_global_icosahedral_single-level_2026060112_003_T_2M.grib2.bz2"
    )
    assert (
        req["params"]["file"]
        == "icon_global_icosahedral_single-level_2026060112_003_T_2M.grib2.bz2"
    )
    assert req["params"]["dir"] == "/weather/nwp/icon/grib/12/t_2m"
    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"


def test_rrfs_connector_build():
    from openfetch.connectors.rrfs.connector import RRFSConnector

    conn = RRFSConnector()
    assert conn.name == "RRFS"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 40

    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert (
        req["url"]
        == "https://noaa-rrfs-pds.s3.amazonaws.com/rrfs_public/rrfs.20260601/12/rrfs.t12z.2dfld.3km.f003.conus.grib2"
    )
    assert req["params"]["file"] == "rrfs.t12z.2dfld.3km.f003.conus.grib2"
    assert req["params"]["dir"] == "/rrfs_public/rrfs.20260601/12"
    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"


def test_ecmwf_connector_build():
    from openfetch.connectors.ecmwf.connector import ECMWFConnector

    conn = ECMWFConnector()
    assert conn.name == "ECMWF"
    options = conn.parameters_schema["variable"]["options"]
    assert len(options) == 37

    params = {
        "variable": "sfc_tmp_2m",
        "date": "20260601",
        "cycle": "12",
        "forecast_hour": 3,
    }
    req = conn.build_request(params)

    assert (
        req["url"]
        == "https://data.ecmwf.int/forecasts/20260601/12z/ifs/0p25/oper/20260601120000-3h-oper-fc.grib2"
    )
    assert req["params"]["file"] == "20260601120000-3h-oper-fc.grib2"
    assert req["params"]["dir"] == "/20260601/12z/ifs/0p25/oper"
    assert req["params"]["var_TMP"] == "on"
    assert req["params"]["lev_2_m_above_ground"] == "on"


def test_goes_connector_build():
    from openfetch.connectors.goes.connector import GOESConnector

    conn = GOESConnector()
    assert conn.name == "GOES"
    params = {
        "satellite": "GOES-16",
        "product": "ABI-L2-MCMIPC",
        "date": "20250601",
        "cycle": "12",
    }
    req = conn.build_request(params)
    assert req["url"] == "https://noaa-goes16.s3.amazonaws.com"
    assert req["params"]["prefix"] == "ABI-L2-MCMIPC/2025/152/12/"


def test_nexrad_connector_build():
    from openfetch.connectors.nexrad.connector import NEXRADConnector

    conn = NEXRADConnector()
    assert conn.name == "NEXRAD"
    params = {
        "station": "KLTX",
        "date": "20250101",
        "cycle": "12",
    }
    req = conn.build_request(params)
    assert req["url"] == "https://unidata-nexrad-level2.s3.amazonaws.com"
    assert req["params"]["prefix"] == "2025/01/01/KLTX/"


def test_spc_connector_build():
    from openfetch.connectors.spc.connector import SPCConnector

    conn = SPCConnector()
    assert conn.name == "SPC Storm Reports"
    params = {
        "date": "20250520",
    }
    req = conn.build_request(params)
    assert req["url"] == "https://www.spc.noaa.gov/climo/reports/250520_rpts_filtered.csv"
