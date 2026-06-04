import abc
from typing import Any, Dict, List, Optional
from openfetch.core.models import FetchResult


class BaseConnector(abc.ABC):
    """Abstract Base Class for all OpenFetch dataset connectors."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Name of the connector (e.g. 'USGS Earthquakes')."""
        pass

    @property
    @abc.abstractmethod
    def description(self) -> str:
        """Brief description of what this dataset contains."""
        pass

    @property
    @abc.abstractmethod
    def category(self) -> str:
        """Category of the dataset (e.g. 'Weather / Models', 'Radar / Satellite', 'Observations', 'General')."""
        pass

    @property
    def aliases(self) -> List[str]:
        """List of shorthand aliases to invoke this connector via CLI (e.g. ['quakes'])."""
        return []

    @property
    def quick_actions(self) -> Dict[str, Dict[str, Any]]:
        """Dictionary of shorthand actions mapped to pre-filled query parameters."""
        return {}

    @property
    def parameters_schema(self) -> Dict[str, Dict[str, Any]]:
        """Defines the metadata of query parameters for form rendering in TUI.

        Example format:
        {
            "station": {"type": "str", "default": "KORD", "description": "ICAO Airport Code"},
            "hours": {"type": "int", "default": 2, "description": "Retrieve past N hours of data"}
        }
        """
        return {}

    @abc.abstractmethod
    async def detect_latest(self) -> Dict[str, Any]:
        """Query the remote server or perform datetime logic to detect the latest available run/data.

        Returns:
            Dict containing the parameters for the latest available run.
        """
        pass

    @abc.abstractmethod
    def build_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Build HTTP request parameters based on inputs.

        Returns:
            Dict containing HTTP parameters like 'url', 'params', 'headers', etc.
        """
        pass

    @abc.abstractmethod
    def preview(self, params: Dict[str, Any]) -> str:
        """Generate a user-friendly preview string describing what will be fetched."""
        pass

    @abc.abstractmethod
    async def fetch(
        self,
        params: Dict[str, Any],
        cache_store: Any,
        progress_callback: Optional[Any] = None,
    ) -> FetchResult:
        """Perform the fetch operation, download the data, cache it, and return metadata.

        Args:
            params: Query parameters.
            cache_store: Instance of CacheStore for checking/saving entries.
            progress_callback: Callback receiving (bytes_downloaded, total_bytes).
        """
        pass

    @abc.abstractmethod
    def cache_key(self, params: Dict[str, Any]) -> str:
        """Construct a unique cache key based on the connector name and query parameters."""
        pass

    @abc.abstractmethod
    def format_result(self, file_path: str) -> str:
        """Read the locally saved file and format it into a pretty-printed text summary."""
        pass
