from pathlib import Path

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from aegis.integrity import arrays_digest, directory_digest, manifest_digest

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=10),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(st.text(max_size=5), inner, max_size=3)
    ),
    max_leaves=10,
)


@given(st.dictionaries(st.text(max_size=8), json_values, min_size=1, max_size=6))
def test_manifest_digest_ignores_key_order(manifest: dict) -> None:
    reordered = dict(reversed(list(manifest.items())))
    assert manifest_digest(manifest) == manifest_digest(reordered)


def test_manifest_digest_changes_with_any_value() -> None:
    m = {"model": {"version": "1"}, "policy": {"version": "a"}}
    assert manifest_digest(m) != manifest_digest({**m, "policy": {"version": "b"}})


def _tree(root: Path, files: dict[str, bytes]) -> Path:
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    return root


def test_directory_digest_detects_byte_flip_and_rename(tmp_path: Path) -> None:
    base = directory_digest(
        _tree(tmp_path / "a", {"m/model.skops": b"abc", "MLmodel": b"x"})
    )
    assert base == directory_digest(
        _tree(tmp_path / "b", {"MLmodel": b"x", "m/model.skops": b"abc"})
    )
    assert base != directory_digest(
        _tree(tmp_path / "c", {"m/model.skops": b"abd", "MLmodel": b"x"})
    )
    assert base != directory_digest(
        _tree(tmp_path / "d", {"m/model2.skops": b"abc", "MLmodel": b"x"})
    )


def test_directory_digest_path_boundaries_are_unambiguous(tmp_path: Path) -> None:
    # without length-prefixing, "ab"+"c" and "a"+"bc" could collide
    one = directory_digest(_tree(tmp_path / "a", {"ab": b"c"}))
    two = directory_digest(_tree(tmp_path / "b", {"a": b"bc"}))
    assert one != two


def test_arrays_digest_includes_shape() -> None:
    a = np.arange(6, dtype=np.float64)
    assert arrays_digest(a) != arrays_digest(a.reshape(2, 3))
