import asyncio
import sys
import subprocess
import typer
from typing import Optional
from rich.console import Console
from rich.table import Table
from openfetch.core.registry import registry, initialize_registry
from openfetch.cache.store import CacheStore

# Initialize the main Typer CLI app instance
app = typer.Typer(
    help="OpenFetch - Local-first NOAA weather model search, preview, and download tool.",
    add_completion=False,
)
console = Console()


def copy_to_clipboard(text: str):
    """Copies the provided command string to the system clipboard using OS-specific shell commands."""
    try:
        if sys.platform.startswith("win"):
            subprocess.run("clip", input=text, text=True, check=True, shell=True)
        elif sys.platform == "darwin":
            subprocess.run("pbcopy", input=text, text=True, check=True)
        else:
            # Linux fallback
            subprocess.run(
                ["xclip", "-selection", "clipboard"], input=text, text=True, check=True
            )
    except Exception:
        # Silently ignore clipboard errors if system utilities are unavailable
        pass


@app.callback(invoke_without_command=True)
def default_entry(ctx: typer.Context):
    """Callback function that acts as the default entry point.

    If no subcommand is passed, it mounts the registry and runs the Textual TUI interface.
    """
    if ctx.invoked_subcommand is None:
        initialize_registry()
        from openfetch.app.tui import OpenFetchTUI

        tui_app = OpenFetchTUI()
        tui_app.run()


@app.command("fetch")
def fetch_cmd(
    connector_name: str = typer.Argument(
        ..., help="Name or alias of the NOAA model (e.g. hrrr, gfs, gefs, rap)"
    ),
    action: Optional[str] = typer.Argument(
        None, help="Quick action or model variable (e.g. cape, temp, wind)"
    ),
    date: str = typer.Option("latest", help="Run date in YYYYMMDD format"),
    cycle: str = typer.Option("latest", help="Cycle hour, 00-23"),
    fhr: int = typer.Option(0, help="Forecast hour"),
    region: str = typer.Option(
        "native",
        help="Model region/domain slug, e.g. native, conus, philippines, europe.",
    ),
    satellite: str = typer.Option(
        "GOES-16", help="GOES satellite mission, e.g. GOES-16 or GOES-18"
    ),
    product: str = typer.Option(
        "ABI-L2-MCMIPC", help="GOES ABI product code, e.g. ABI-L2-MCMIPC"
    ),
    minmagnitude: float = typer.Option(2.5, help="Minimum magnitude filter (USGS)"),
    hours: Optional[int] = typer.Option(None, help="Lookup hour window (METAR, USGS)"),
    latitude: Optional[float] = typer.Option(
        None, help="Latitude for OSM or USGS radius searches"
    ),
    longitude: Optional[float] = typer.Option(
        None, help="Longitude for OSM or USGS radius searches"
    ),
    radius_km: float = typer.Option(
        5.0,
        "--radius-km",
        "--radius_km",
        help="OpenStreetMap search radius in kilometers",
    ),
    maxradiuskm: Optional[float] = typer.Option(
        None, help="USGS earthquake radius search in kilometers"
    ),
):
    """Directly fetch a dataset variable or station observation from the CLI.

    Queries the registered connector registry, builds the parameter dictionary, validates bounds,
    and runs the fetch loop asynchronously, displaying progress and status messages.
    """
    initialize_registry()

    try:
        connector = registry.get(connector_name)
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {str(e)}")
        raise typer.Exit(code=1)

    # Reconstruct parameter dict depending on connector requirements
    params = {}
    name_l = connector.name.lower()

    # First priority: check if action matches a registered quick action for this connector
    if action and action in connector.quick_actions:
        params = connector.quick_actions[action]["params"].copy()
    elif "metar" in name_l:
        # For METAR: action behaves as the station code if passed, or default KORD
        station = action if action else "KORD"
        params["station"] = station.upper()
        params["hours"] = hours if hours is not None else 2
    elif "usgs" in name_l or "quakes" in name_l:
        params["minmagnitude"] = minmagnitude
        params["hours"] = hours if hours is not None else 24
        if latitude is not None and longitude is not None and maxradiuskm is not None:
            params["latitude"] = latitude
            params["longitude"] = longitude
            params["maxradiuskm"] = maxradiuskm
    elif any(
        m in name_l
        for m in [
            "hrrr",
            "gfs",
            "gefs",
            "rap",
            "nam",
            "nbm",
            "gdps",
            "href",
            "icon",
            "rrfs",
            "ecmwf",
        ]
    ):
        # Dynamically map query parameters for weather models from their schemas
        schema = connector.parameters_schema
        default_var = schema.get("variable", {}).get("default", "temp")
        params["variable"] = action if action else default_var
        if "date" in schema:
            params["date"] = date
        if "cycle" in schema:
            params["cycle"] = cycle
        if "forecast_hour" in schema:
            params["forecast_hour"] = fhr
        if "member" in schema:
            params["member"] = "p01"
        if "region" in schema:
            params["region"] = region
    elif "goes" in name_l:
        params["satellite"] = action if action else satellite
        params["product"] = product
        params["date"] = date
        params["cycle"] = cycle
    elif "nexrad" in name_l:
        params["station"] = action if action else "KLTX"
        params["date"] = date
        params["cycle"] = cycle
    elif "spc" in name_l:
        params["date"] = action if action else date
    elif "osm" in name_l or "openstreetmap" in name_l:
        params["amenity"] = action if action else "restaurant"
        params["latitude"] = latitude if latitude is not None else 37.7749
        params["longitude"] = longitude if longitude is not None else -122.4194
        params["radius_km"] = radius_km
    else:
        # Stub fallback
        params["variable"] = action if action else "default"

    schema = connector.parameters_schema
    if "region" in schema and "region" not in params:
        params["region"] = region

    cache_store = CacheStore()

    try:
        console.print(f"[cyan]Connecting to {connector.name}...[/cyan]")
        preview_text = connector.preview(params)
        console.print(f"[dim]{preview_text}[/dim]\n")

        # Run fetch asynchronously
        result = asyncio.run(connector.fetch(params, cache_store))
    except Exception as e:
        console.print(f"[bold red]Error:[/bold red] {str(e)}")
        raise typer.Exit(code=1)

    if result.success:
        console.print(
            f"[bold green]Fetched {connector.name} successfully![/bold green]"
        )
        if result.file_path:
            console.print(
                f"Saved to: [bold underline]{result.file_path}[/bold underline]"
            )
            console.print(f"Size: {result.size_bytes / 1024:.2f} KB")
        console.print("\n[bold]Data Preview:[/bold]")
        console.print(result.data_preview)

        # Clipboard action
        if result.command_copied:
            copy_to_clipboard(result.command_copied)
            console.print(f"\n[dim]Command copied: {result.command_copied}[/dim]")
    else:
        console.print(f"[bold red]Fetch Failed:[/bold red] {result.message}")
        if result.data_preview:
            console.print(result.data_preview)
        raise typer.Exit(code=1)


# Typer sub-app for cache operations
cache_app = typer.Typer(help="Manage local metadata cache database and files.")
app.add_typer(cache_app, name="cache")


@cache_app.command("list")
def cache_list():
    """List all cached files and details.

    Queries the SQLite cache metadata database and prints a formatted Rich Table.
    """
    store = CacheStore()
    items = store.list_items()

    if not items:
        console.print("No items in cache.")
        return

    table = Table(title="OpenFetch Cached Datasets")
    table.add_column("ID", style="cyan")
    table.add_column("Connector", style="green")
    table.add_column("Cache Key", style="magenta")
    table.add_column("Size (KB)", justify="right")
    table.add_column("Expires", style="yellow")
    table.add_column("File Path", style="dim")

    for idx, item in enumerate(items, 1):
        size_kb = item["size_bytes"] / 1024
        expires = "Never"
        if item["expires_at"]:
            from datetime import datetime

            expires = datetime.fromtimestamp(item["expires_at"]).strftime(
                "%Y-%m-%d %H:%M"
            )

        table.add_row(
            str(idx),
            item["connector"],
            item["query_key"],
            f"{size_kb:.1f}",
            expires,
            item["file_path"],
        )

    console.print(table)
    console.print(f"Total Cache Size: {store.get_total_size() / (1024 * 1024):.2f} MB")


@cache_app.command("clear")
def cache_clear(
    connector: Optional[str] = typer.Option(
        None, help="Filter by connector name (e.g. metar)"
    ),
):
    """Clear all cached files and database records.

    Purges cache metadata database and deletes actual downloaded files on disk.
    """
    store = CacheStore()
    store.clear(connector)
    if connector:
        console.print(f"[green]Cache cleared for connector '{connector}'.[/green]")
    else:
        console.print("[green]Entire cache cleared successfully.[/green]")


@app.command("serve")
def serve_cmd(
    port: int = typer.Option(8000, help="Port to run local API server on"),
    host: str = typer.Option(
        "127.0.0.1", help="Host address to run local API server on"
    ),
):
    """Launch the local FastAPI server scaffold.

    Runs uvicorn daemon targeting openfetch.api.server.
    """
    import uvicorn

    console.print(f"[cyan]Starting OpenFetch API Server on {host}:{port}...[/cyan]")
    uvicorn.run("openfetch.api.server:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    app()
