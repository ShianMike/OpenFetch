import pytest
from typing import Any
from openfetch.core.registry import ConnectorRegistry, initialize_registry, registry
from openfetch.core.errors import DatasetNotFoundError
from openfetch.core.connector import BaseConnector
from openfetch.core.models import FetchResult


class MockConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "Mock Weather"

    @property
    def description(self) -> str:
        return "A mock connector for testing"

    @property
    def category(self) -> str:
        return "Weather / Models"

    @property
    def aliases(self) -> list:
        return ["mock", "mweather"]

    async def detect_latest(self) -> dict:
        return {}

    def build_request(self, params: dict) -> dict:
        return {"url": "http://mock.org", "params": params}

    def preview(self, params: dict) -> str:
        return "mock"

    async def fetch(self, params: dict, cache_store: Any) -> FetchResult:
        return FetchResult(connector=self.name, success=True, message="mock")

    def cache_key(self, params: dict) -> str:
        return "mock_key"

    def format_result(self, file_path: str) -> str:
        return "mock"


def test_registry_registration_and_lookup():
    reg = ConnectorRegistry()
    conn = MockConnector()

    reg.register(conn)

    # Direct name lookup
    assert reg.get("Mock Weather") == conn

    # Case-insensitive name lookup
    assert reg.get("mock weather") == conn

    # Shorthand alias lookup
    assert reg.get("mock") == conn
    assert reg.get("mweather") == conn

    # List names
    assert "Mock Weather" in reg.list_names()

    # List categories
    categories = reg.list_categories()
    assert "Weather / Models" in categories
    assert categories["Weather / Models"][0] == conn


def test_registry_lookup_not_found():
    reg = ConnectorRegistry()
    with pytest.raises(DatasetNotFoundError) as exc_info:
        reg.get("invalid_dataset_name")

    assert "is not registered" in str(exc_info.value)


def test_default_registry_has_all_connectors():
    initialize_registry()

    assert registry.list_names() == [
        "ECMWF",
        "GDPS",
        "GEFS",
        "GFS",
        "GOES",
        "HREF",
        "HRRR",
        "ICON",
        "METAR",
        "NAM",
        "NBM",
        "NEXRAD",
        "OpenStreetMap",
        "RAP",
        "RRFS",
        "SPC Storm Reports",
        "USGS Earthquakes",
    ]

    # Assert that all aliases can be successfully retrieved without raising DatasetNotFoundError
    for alias in ["usgs", "osm", "metar", "goes", "nexrad", "spc"]:
        assert registry.get(alias) is not None
