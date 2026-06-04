import os
import tempfile
from pathlib import Path
import pytest
from openfetch.cache.store import CacheStore


@pytest.fixture
def temp_cache():
    """Fixture that initializes a CacheStore in a temporary directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        db_file = tmp_path / "test_openfetch.db"
        cache_dir = tmp_path / "cache"
        store = CacheStore(db_path=db_file, cache_dir=cache_dir)
        yield store


def test_cache_set_and_get(temp_cache):
    store = temp_cache

    # Create a dummy cache file on disk
    dummy_file = store.cache_dir / "test_file.txt"
    dummy_file.write_text("dataset content")

    qkey = "test_connector_query"
    params = {"param1": "val1"}

    # Set Cache
    store.set(
        connector="TestConnector",
        query_key=qkey,
        file_path=str(dummy_file),
        size_bytes=len("dataset content"),
        params=params,
        ttl_seconds=60,
    )

    # Get Cache
    hit = store.get(qkey)
    assert hit is not None
    assert hit["connector"] == "TestConnector"
    assert hit["file_path"] == str(dummy_file)
    assert os.path.exists(hit["file_path"])


def test_cache_miss_expired(temp_cache):
    store = temp_cache
    dummy_file = store.cache_dir / "test_file.txt"
    dummy_file.write_text("content")

    qkey = "test_expired"

    # Set cache with negative TTL (already expired)
    store.set(
        connector="TestConnector",
        query_key=qkey,
        file_path=str(dummy_file),
        size_bytes=len("content"),
        params={},
        ttl_seconds=-10,
    )

    hit = store.get(qkey)
    assert hit is None  # Should return None because it is expired


def test_cache_miss_file_deleted(temp_cache):
    store = temp_cache
    dummy_file = store.cache_dir / "test_file.txt"
    dummy_file.write_text("content")

    qkey = "test_deleted"
    store.set(
        connector="TestConnector",
        query_key=qkey,
        file_path=str(dummy_file),
        size_bytes=len("content"),
        params={},
        ttl_seconds=60,
    )

    # Delete the actual file from disk
    os.remove(dummy_file)

    hit = store.get(qkey)
    assert hit is None  # Should miss because the file was deleted from disk


def test_cache_list_and_clear(temp_cache):
    store = temp_cache

    f1 = store.cache_dir / "f1.txt"
    f2 = store.cache_dir / "f2.txt"
    f1.write_text("f1")
    f2.write_text("f2")

    store.set("ConnA", "key1", str(f1), 2, {"a": 1})
    store.set("ConnB", "key2", str(f2), 2, {"b": 2})

    items = store.list_items()
    assert len(items) == 2

    # Clear cache
    store.clear()
    assert len(store.list_items()) == 0
    assert not os.path.exists(f1)
    assert not os.path.exists(f2)
