import json
import os
import sqlite3
import time
import contextlib
from pathlib import Path
from typing import Any, Dict, List, Optional
from openfetch.cache.metadata import DEFAULT_CACHE_DIR, DEFAULT_DB_PATH, init_db
from openfetch.core.errors import CacheError


class CacheStore:
    """Manages the lifecycle of cached files and their database metadata records."""

    def __init__(
        self, db_path: Path = DEFAULT_DB_PATH, cache_dir: Path = DEFAULT_CACHE_DIR
    ):
        self.db_path = db_path
        self.cache_dir = cache_dir
        # Ensure database and cache directory are initialized
        init_db(self.db_path)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @contextlib.contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def get(self, query_key: str) -> Optional[Dict[str, Any]]:
        """Retrieve a cached entry by query key if it exists, is on disk, and has not expired.

        Returns:
            Dict containing metadata, or None if miss/expired/missing file.
        """
        try:
            with self._connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM cache_items WHERE query_key = ?", (query_key,)
                )
                row = cursor.fetchone()

                if not row:
                    return None

                # Check expiration
                expires_at = row["expires_at"]
                if expires_at and expires_at < time.time():
                    # Expired, clean up
                    self.delete_by_key(query_key)
                    return None

                # Check if file actually exists on disk
                file_path = row["file_path"]
                if not os.path.exists(file_path):
                    # Stale entry, clean up metadata
                    self.delete_by_key(query_key)
                    return None

                return dict(row)
        except Exception as e:
            raise CacheError(f"Failed to query cache database: {str(e)}")

    def set(
        self,
        connector: str,
        query_key: str,
        file_path: str,
        size_bytes: int,
        params: Dict[str, Any],
        ttl_seconds: Optional[int] = None,
    ):
        """Register or overwrite a cached file entry.

        Args:
            connector: Name of the connector.
            query_key: Unique identifier.
            file_path: Absolute path to the cached file.
            size_bytes: File size in bytes.
            params: Parameters used to generate the download.
            ttl_seconds: Optional life expectancy.
        """
        timestamp = time.time()
        expires_at = (timestamp + ttl_seconds) if ttl_seconds else None
        params_json = json.dumps(params)

        try:
            with self._connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO cache_items
                    (connector, query_key, file_path, timestamp, expires_at, size_bytes, params_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        connector,
                        query_key,
                        str(file_path),
                        timestamp,
                        expires_at,
                        size_bytes,
                        params_json,
                    ),
                )
                conn.commit()
        except Exception as e:
            raise CacheError(f"Failed to write to cache database: {str(e)}")

    def list_items(self) -> List[Dict[str, Any]]:
        """List all cached items from metadata store, verifying files exist on disk."""
        try:
            valid_items = []
            with self._connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM cache_items ORDER BY timestamp DESC")
                rows = cursor.fetchall()

                for row in rows:
                    item = dict(row)
                    # Try parsing parameters
                    try:
                        item["params"] = (
                            json.loads(item["params_json"])
                            if item["params_json"]
                            else {}
                        )
                    except Exception:
                        item["params"] = {}

                    # Verify existence
                    if os.path.exists(item["file_path"]):
                        valid_items.append(item)
                    else:
                        # Clean up invalid items on-the-fly
                        self.delete_by_key(item["query_key"])

            return valid_items
        except Exception as e:
            raise CacheError(f"Failed to list cached items: {str(e)}")

    def delete_by_key(self, query_key: str):
        """Remove metadata and the actual cache file associated with a query key."""
        try:
            with self._connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT file_path FROM cache_items WHERE query_key = ?",
                    (query_key,),
                )
                row = cursor.fetchone()

                if row:
                    file_path = row["file_path"]
                    if os.path.exists(file_path):
                        try:
                            os.remove(file_path)
                        except OSError:
                            pass

                    cursor.execute(
                        "DELETE FROM cache_items WHERE query_key = ?", (query_key,)
                    )
                    conn.commit()
        except Exception as e:
            raise CacheError(f"Failed to delete cache item '{query_key}': {str(e)}")

    def clear(self, connector: Optional[str] = None):
        """Delete files and metadata, optionally filtered by a specific connector."""
        try:
            with self._connection() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                if connector:
                    cursor.execute(
                        "SELECT query_key, file_path FROM cache_items WHERE LOWER(connector) = ?",
                        (connector.lower(),),
                    )
                else:
                    cursor.execute("SELECT query_key, file_path FROM cache_items")

                rows = cursor.fetchall()
                for row in rows:
                    file_path = row["file_path"]
                    if os.path.exists(file_path):
                        try:
                            os.remove(file_path)
                        except OSError:
                            pass

                if connector:
                    cursor.execute(
                        "DELETE FROM cache_items WHERE LOWER(connector) = ?",
                        (connector.lower(),),
                    )
                else:
                    cursor.execute("DELETE FROM cache_items")
                    # Clear out everything else in cache_dir to be safe
                    for file_name in os.listdir(self.cache_dir):
                        file_path = self.cache_dir / file_name
                        if os.path.isfile(file_path):
                            try:
                                os.remove(file_path)
                            except OSError:
                                pass
                conn.commit()
        except Exception as e:
            raise CacheError(f"Failed to clear cache: {str(e)}")

    def get_total_size(self) -> int:
        """Return the sum of size_bytes for all valid cached files."""
        items = self.list_items()
        return sum(item["size_bytes"] for item in items)
