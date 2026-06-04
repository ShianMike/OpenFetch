from typing import Dict, List
from openfetch.core.connector import BaseConnector
from openfetch.core.errors import DatasetNotFoundError


class ConnectorRegistry:
    """Registry for managing and looking up dataset connectors."""

    def __init__(self):
        self._connectors: Dict[str, BaseConnector] = {}
        self._alias_map: Dict[str, str] = {}

    def register(self, connector: BaseConnector):
        """Register a connector instance."""
        name_key = connector.name.lower()
        self._connectors[name_key] = connector
        self._alias_map[name_key] = name_key

        for alias in connector.aliases:
            self._alias_map[alias.lower()] = name_key

    def clear(self):
        """Remove all registered connectors and aliases."""
        self._connectors.clear()
        self._alias_map.clear()

    def get(self, name_or_alias: str) -> BaseConnector:
        """Look up a connector by name or alias.

        Raises:
            DatasetNotFoundError if not found.
        """
        key = name_or_alias.lower()
        target_name = self._alias_map.get(key)
        if not target_name or target_name not in self._connectors:
            raise DatasetNotFoundError(
                f"Connector '{name_or_alias}' is not registered.",
                details=f"Available options are: {', '.join(self.list_names())}",
            )
        return self._connectors[target_name]

    def list_connectors(self) -> List[BaseConnector]:
        """Return all registered connector instances."""
        return list(self._connectors.values())

    def list_names(self) -> List[str]:
        """Return sorted names of all registered connectors."""
        return sorted([c.name for c in self._connectors.values()])

    def list_categories(self) -> Dict[str, List[BaseConnector]]:
        """Return registered connectors grouped by category."""
        categories = {}
        for conn in self._connectors.values():
            cat = conn.category
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(conn)
        return categories


# Global registry instance
registry = ConnectorRegistry()


def initialize_registry():
    """Import and register the default NOAA weather model, observations, and spatial connectors."""
    # We import here to avoid circular dependencies
    from openfetch.connectors.hrrr.connector import HRRRConnector
    from openfetch.connectors.gfs.connector import GFSConnector
    from openfetch.connectors.gefs.connector import GEFSConnector
    from openfetch.connectors.rap.connector import RAPConnector
    from openfetch.connectors.nam.connector import NAMConnector
    from openfetch.connectors.nbm.connector import NBMConnector
    from openfetch.connectors.gdps.connector import GDPSConnector
    from openfetch.connectors.href.connector import HREFConnector
    from openfetch.connectors.icon.connector import ICONConnector
    from openfetch.connectors.rrfs.connector import RRFSConnector
    from openfetch.connectors.ecmwf.connector import ECMWFConnector
    from openfetch.connectors.goes.connector import GOESConnector
    from openfetch.connectors.nexrad.connector import NEXRADConnector
    from openfetch.connectors.spc.connector import SPCConnector
    from openfetch.connectors.metar.connector import METARConnector
    from openfetch.connectors.usgs.connector import USGSConnector
    from openfetch.connectors.osm.connector import OSMConnector

    registry.clear()
    registry.register(HRRRConnector())
    registry.register(GFSConnector())
    registry.register(GEFSConnector())
    registry.register(RAPConnector())
    registry.register(NAMConnector())
    registry.register(NBMConnector())
    registry.register(GDPSConnector())
    registry.register(HREFConnector())
    registry.register(ICONConnector())
    registry.register(RRFSConnector())
    registry.register(ECMWFConnector())
    registry.register(GOESConnector())
    registry.register(NEXRADConnector())
    registry.register(SPCConnector())
    registry.register(METARConnector())
    registry.register(USGSConnector())
    registry.register(OSMConnector())
