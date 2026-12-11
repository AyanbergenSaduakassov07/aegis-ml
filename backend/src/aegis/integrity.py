"""Content digests for artifacts, datasets and manifests.

All digests are "sha256:<hex>". Manifests are hashed over canonical JSON (sorted keys,
no whitespace) so the digest is independent of key order and formatting.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

_CHUNK = 1 << 20


def _fmt(h: "hashlib._Hash") -> str:
    return f"sha256:{h.hexdigest()}"


def canonical_json(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def manifest_digest(manifest: dict[str, Any]) -> str:
    return _fmt(hashlib.sha256(canonical_json(manifest)))


def directory_digest(root: Path) -> str:
    """Digest of every regular file's relative path and bytes, in sorted path order."""
    h = hashlib.sha256()
    entries = list(root.rglob("*"))
    if any(p.is_symlink() for p in entries):
        raise ValueError(f"symlink under {root}; refusing to digest")  # fail closed
    files = sorted(p for p in entries if p.is_file())
    if not files:
        raise ValueError(f"no files under {root}")
    for path in files:
        rel = path.relative_to(root).as_posix().encode()
        h.update(len(rel).to_bytes(8, "big") + rel)
        h.update(path.stat().st_size.to_bytes(8, "big"))
        with path.open("rb") as f:
            while chunk := f.read(_CHUNK):
                h.update(chunk)
    return _fmt(h)


def arrays_digest(*arrays: np.ndarray) -> str:
    """Digest of arrays including dtype and shape, so a reshape changes the digest."""
    h = hashlib.sha256()
    for a in arrays:
        c = np.ascontiguousarray(a)
        h.update(f"{c.dtype.str}|{c.shape}|".encode())
        h.update(c.tobytes())
    return _fmt(h)
