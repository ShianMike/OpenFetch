from pydantic import BaseModel, Field
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone


class ConnectorInfo(BaseModel):
    """Metadata detailing a dataset connector."""

    name: str
    description: str
    category: str
    aliases: List[str] = Field(default_factory=list)
    quick_actions: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    parameters_schema: Dict[str, Any] = Field(default_factory=dict)


class FetchResult(BaseModel):
    """Represents the outcome of a fetch execution."""

    connector: str
    success: bool
    file_path: Optional[str] = None
    size_bytes: int = 0
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message: str
    command_copied: Optional[str] = None
    data_preview: Optional[str] = (
        None  # Text preview of the data (e.g. for METAR JSON/quakes GeoJSON)
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)
