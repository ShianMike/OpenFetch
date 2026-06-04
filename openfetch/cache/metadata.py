import sqlite3
from pathlib import Path
from openfetch.core.errors import CacheError

# Default storage directories
OPENFETCH_DIR = Path.home() / ".openfetch"
DEFAULT_CACHE_DIR = OPENFETCH_DIR / "cache"
DEFAULT_DB_PATH = OPENFETCH_DIR / "openfetch.db"


def init_db(db_path: Path = DEFAULT_DB_PATH):
    """Ensure the ~/.openfetch directory exists and initialize the SQLite database schema."""
    try:
        # Create directories
        db_path.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_CACHE_DIR.mkdir(parents=True, exist_ok=True)

        # Connect to DB and run migrations
        conn = sqlite3.connect(db_path)
        try:
            cursor = conn.cursor()

            # Cache items table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS cache_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connector TEXT NOT NULL,
                    query_key TEXT UNIQUE NOT NULL,
                    file_path TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    expires_at REAL,
                    size_bytes INTEGER NOT NULL,
                    params_json TEXT
                )
            """)

            # Indexes for faster queries
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_cache_key ON cache_items (query_key)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_connector ON cache_items (connector)"
            )

            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        raise CacheError(
            f"Failed to initialize OpenFetch local cache database: {str(e)}"
        )
