import os
import httpx
from typing import Any, Callable, Dict, Optional
from openfetch.core.errors import ConnectionError


async def download_file_async(
    url: str,
    dest_path: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    chunk_size: int = 8192,
) -> int:
    """Download a file asynchronously with streaming and progress updates.

    Args:
        url: Request URL.
        dest_path: Location to save file.
        params: Query parameters.
        headers: Request headers.
        progress_callback: Callback receiving (bytes_downloaded, total_bytes).
        chunk_size: Block size in bytes.

    Returns:
        The total number of bytes written.

    Raises:
        ConnectionError: If network request or writing fails.
    """
    # Ensure directory exists
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)

    # Standard User-Agent to avoid issues with NOMADS or METAR APIs
    request_headers = {
        "User-Agent": "OpenFetch/0.1.0 (Local-First Dataset Client; shian.github.io/openfetch)"
    }
    if headers:
        request_headers.update(headers)

    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            async with client.stream(
                "GET", url, params=params, headers=request_headers
            ) as response:
                if response.status_code != 200:
                    raise ConnectionError(
                        f"Server returned HTTP status code {response.status_code}",
                        details=f"URL: {url}\nResponse: {await response.aread()}",
                    )

                total_bytes = int(response.headers.get("content-length", 0))
                bytes_downloaded = 0

                # Write to temp file first to prevent half-finished downloads in cache
                temp_path = f"{dest_path}.tmp"
                with open(temp_path, "wb") as f:
                    async for chunk in response.aiter_bytes(chunk_size):
                        f.write(chunk)
                        bytes_downloaded += len(chunk)

                        if progress_callback:
                            # Invoke callback
                            progress_callback(bytes_downloaded, total_bytes)

                # Atomically rename to destination path
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                os.rename(temp_path, dest_path)
                return bytes_downloaded

    except httpx.RequestError as e:
        raise ConnectionError(
            f"HTTP connection failed: {str(e)}", details=f"URL: {url}"
        )
    except IOError as e:
        raise ConnectionError(
            f"Failed to write downloaded data to disk: {str(e)}",
            details=f"Path: {dest_path}",
        )
