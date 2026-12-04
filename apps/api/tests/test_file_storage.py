from __future__ import annotations

import io
import uuid
from pathlib import Path

import pytest

from azra_api.files.storage import LocalFileStorage, build_key


def test_save_open_delete_round_trip(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    key = build_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    storage.save(key, io.BytesIO(b"synthetic"))
    with storage.open(key) as handle:
        assert handle.read() == b"synthetic"
    assert (tmp_path / key).stat().st_mode & 0o777 == 0o600
    storage.delete(key)
    assert not (tmp_path / key).exists()


def test_originals_are_never_overwritten(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    key = build_key(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    storage.save(key, io.BytesIO(b"first"))
    with pytest.raises(FileExistsError):
        storage.save(key, io.BytesIO(b"second"))
    with storage.open(key) as handle:
        assert handle.read() == b"first"


@pytest.mark.parametrize(
    "key", ["../etc/passwd", "a/b/c", "/abs/path", f"{uuid.uuid4()}/../../x/{uuid.uuid4()}"]
)
def test_rejects_keys_that_are_not_server_generated(tmp_path: Path, key: str) -> None:
    with pytest.raises(ValueError, match="key"):
        LocalFileStorage(tmp_path).open(key)
