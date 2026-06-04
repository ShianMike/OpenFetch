from fastapi import FastAPI, HTTPException
from typing import Dict, Any, Optional
from pydantic import BaseModel
from openfetch.core.registry import registry, initialize_registry
from openfetch.cache.store import CacheStore
from openfetch.core.models import FetchResult

app = FastAPI(
    title="OpenFetch API Server",
    description="Local HTTP API service for querying, searching, and caching public datasets.",
    version="0.1.0",
)

# Initialize registry on startup
initialize_registry()
cache_store = CacheStore()


class FetchRequest(BaseModel):
    params: Dict[str, Any] = {}


@app.get("/")
def read_root():
    return {
        "status": "online",
        "service": "OpenFetch Local API Server",
        "version": "0.1.0",
        "documentation": "/docs",
    }


@app.get("/connectors")
def list_connectors():
    """List all registered dataset connectors and their metadata."""
    conns = registry.list_connectors()
    return [
        {
            "name": conn.name,
            "description": conn.description,
            "category": conn.category,
            "aliases": conn.aliases,
            "quick_actions": conn.quick_actions,
            "parameters_schema": conn.parameters_schema,
        }
        for conn in conns
    ]


@app.get("/connectors/{name}")
def get_connector(name: str):
    """Retrieve detailed metadata for a specific connector."""
    try:
        conn = registry.get(name)
        return {
            "name": conn.name,
            "description": conn.description,
            "category": conn.category,
            "aliases": conn.aliases,
            "quick_actions": conn.quick_actions,
            "parameters_schema": conn.parameters_schema,
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/fetch/{connector_name}", response_model=FetchResult)
async def fetch_dataset(connector_name: str, request: FetchRequest):
    """Fetch and cache data from a specified dataset connector."""
    try:
        connector = registry.get(connector_name)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))

    result = await connector.fetch(request.params, cache_store)
    return result


@app.get("/cache")
def get_cache_items():
    """List cached items and total size on disk."""
    items = cache_store.list_items()
    total_size = cache_store.get_total_size()
    return {
        "total_items": len(items),
        "total_size_bytes": total_size,
        "total_size_mb": round(total_size / (1024 * 1024), 2),
        "items": items,
    }


@app.delete("/cache")
def clear_cache(connector: Optional[str] = None):
    """Clear metadata cache and remove stored files."""
    try:
        cache_store.clear(connector)
        return {
            "success": True,
            "message": f"Cache cleared successfully{' for connector ' + connector if connector else ''}.",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
