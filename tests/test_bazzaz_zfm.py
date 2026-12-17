"""Synthetic tests for offline Bazzaz Z-Fi .zfm1 verification, editing, CLI, and HTTP."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from guzzionboard import bazzaz_zfm as bz
from guzzionboard import bazzaz_zfm_tune as bzt
from guzzionboard import resources
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api


def _make_zfm(
    *,
    header0: int = bz.EXPECTED_MAGIC_BYTE,
    fill: int = 0,
    overrides: dict[tuple[int, int], int] | None = None,
    sep_override: tuple[int, int] | None = None,
    flags: bytes = bz.EXPECTED_TRAILER_FLAGS,
    label: str = "Synthetic Test Map",
) -> bytes:
    buf = bytearray(bz.FILE_SIZE)
    buf[0] = header0
    for r in range(bz.N_ROWS):
        base = bz.GRID_OFFSET + r * bz.ROW_STRIDE
        row = [fill] * bz.N_COLS
        if overrides:
            for (rr, cc), val in overrides.items():
                if rr == r:
                    row[cc] = val
        struct.pack_into(f"<{bz.N_COLS}b", buf, base, *row)
        buf[base + bz.N_COLS] = 0
    if sep_override is not None:
        r, v = sep_override
        buf[bz.GRID_OFFSET + r * bz.ROW_STRIDE + bz.N_COLS] = v
    buf[bz.TRAILER_FLAGS_OFFSET : bz.TRAILER_FLAGS_OFFSET + bz.TRAILER_FLAGS_SIZE] = flags
    buf[bz.LABEL_OFFSET : bz.LABEL_OFFSET + bz.LABEL_SIZE] = label.encode("ascii").ljust(bz.LABEL_SIZE, b" ")
    return bytes(buf)


def test_verify_inspect_and_outliers():
    raw = _make_zfm(fill=2, overrides={(5, 4): 25})
    v = bz.verify_zfm(raw, outlier_threshold=10)
    assert v["ok"] and v["size_bytes"] == 516 and v["label"] == "Synthetic Test Map"
    assert v["min_trim_pct"] == 2 and v["max_trim_pct"] == 25 and v["outlier_count"] == 1
    assert v["checksum"]["present"] is False and v["hardware_tested"] is False

    ins = bz.inspect_zfm(raw, "/m.zfm1", include_grid=True)
    assert len(ins["grid"]) == 36 and len(ins["grid"][0]) == 12
    assert ins["outliers"][0]["rpm"] == 3000 and ins["outliers"][0]["tps"] == 30
    assert "Bazzaz Z-Fi .zfm1:" in bz.format_inspect_text(ins)
    assert "grid" not in bz.inspect_zfm(raw, include_grid=False)

    # Non-default header/flags & >30% trim warn (still ok)
    vw = bz.verify_zfm(_make_zfm(header0=0x55, flags=b"\x01\x02\x03\x04\x05\x06", fill=-35))
    assert vw["ok"] and len(vw["warnings"]) == 3
    assert "WARN:" in bz.format_inspect_text(bz.inspect_zfm(_make_zfm(header0=0x55)))

    # Hard errors: bad size, non-zero separator, non-ASCII label, out-of-range cell
    with pytest.raises(bz.BazzazZfmError):
        bz.verify_zfm(b"\x00" * 100)
    with pytest.raises(bz.BazzazZfmError):
        bz.verify_zfm("nope")  # type: ignore[arg-type]
    assert not bz.verify_zfm(_make_zfm(sep_override=(3, 0xFF)))["ok"]
    bad_lbl = bytearray(_make_zfm())
    bad_lbl[bz.LABEL_OFFSET] = 0x01
    assert not bz.verify_zfm(bytes(bad_lbl))["ok"]
    bad_cell = _make_zfm(overrides={(0, 0): -110})
    vb = bz.verify_zfm(bad_cell)
    assert not vb["ok"] and "ERROR:" in bz.format_inspect_text(bz.inspect_zfm(bad_cell))


def test_edits_diff_and_rejections():
    raw = _make_zfm(fill=0)
    m0, out0 = bz.apply_zfm_edits(raw, [{"rpm": 500, "tps": 0, "value": 0}])
    assert out0 == raw and m0["payload_identical_to_source"]

    edits = [
        {"rpm": 6000, "tps": 40, "value": 35},
        {"row": 0, "col": 0, "value": -5},
        {"cells": [{"rpm": 10000, "tps": 100, "value": 8}]},
        {"label": "Track 93"},
    ]
    m1, out1 = bz.apply_zfm_edits(raw, edits)
    assert len(out1) == 516
    assert out1[: bz.HEADER_SIZE] == raw[: bz.HEADER_SIZE]
    assert out1[bz.TRAILER_FLAGS_OFFSET : bz.LABEL_OFFSET] == raw[bz.TRAILER_FLAGS_OFFSET : bz.LABEL_OFFSET]
    assert m1["cell_change_count"] == 3 and m1["label_changed"] and m1["label_after"] == "Track 93"
    assert any("large trim jump" in w for w in m1["warnings"])
    assert any("exceeds +/-30%" in w for w in m1["warnings"])

    diff = bz.diff_zfm(raw, out1)
    assert diff["cell_change_count"] == 3 and diff["header_equal"] and diff["trailer_flags_equal"] and not diff["label_equal"]

    # Full grid edit
    full_grid = [[1] * bz.N_COLS for _ in range(bz.N_ROWS)]
    m2, out2 = bz.apply_zfm_edits(raw, [{"grid": full_grid}])
    assert m2["cell_change_count"] == 432 and out2[bz.LABEL_OFFSET:] == raw[bz.LABEL_OFFSET:]

    for bad_edits in (
        [{"rpm": 500, "tps": 0, "value": 101}],
        [{"rpm": 500, "tps": 0, "value": -101}],
        [{"rpm": 500, "tps": 0, "value": 1.5}],
        [{"rpm": 500, "tps": 0, "value": True}],
        [{"rpm": 555, "tps": 0, "value": 1}],
        [{"rpm": 500, "tps": 15, "value": 1}],
        [{"row": 0, "col": 0, "rpm": 500, "tps": 0, "value": 1}],
        [{"row": 99, "col": 0, "value": 1}],
        [{"row": 0, "col": 0}],
        [{"label": "x" * 28}],
        [{"label": "caf\xe9"}],
        [{"label": 123}],
        [{"label": "ok", "rpm": 500, "tps": 0, "value": 1}],
        [{"cells": []}],
        [{"cells": [{"rpm": 500, "tps": 0, "value": 1, "bad": 1}]}],
        [{"grid": [[0] * 12]}],
        [{"grid": [[0] * 3 for _ in range(36)]}],
        [{"unknown": 1}],
        ["not-a-dict"],
    ):
        with pytest.raises(bz.BazzazZfmError):
            bz.apply_zfm_edits(raw, bad_edits)  # type: ignore[arg-type]

    with pytest.raises(bz.BazzazZfmError):
        bz.apply_zfm_edits(raw, [], expected_source_sha256="0" * 64)
    with pytest.raises(bz.BazzazZfmError):
        bz.apply_zfm_edits(_make_zfm(sep_override=(0, 1)), [])


def test_cli_and_http_workflow(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "map.zfm1"
    src.write_bytes(_make_zfm())
    edits = [{"rpm": 6000, "tps": 40, "value": 4}]
    ef = tmp_path / "edits.json"
    ef.write_text(json.dumps(edits), encoding="utf-8")

    assert cli_main(["bazzaz-zfm", "verify", str(src), "--outlier-threshold", "12"]) == 0
    assert cli_main(["bazzaz-zfm", "inspect", str(src), "--no-grid", "--text"]) == 0
    assert cli_main(["bazzaz-zfm", "inspect", str(src)]) == 0
    assert cli_main(["bazzaz-zfm", "build", str(src), "--edits", str(ef)]) == 0
    out = tmp_path / "out.zfm1"
    man = tmp_path / "out.json"
    assert cli_main([
        "bazzaz-zfm", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out), "--manifest", str(man),
    ]) == 0
    assert out.is_file() and man.is_file()
    assert cli_main(["bazzaz-zfm", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    assert cli_main(["bazzaz-zfm", "build", str(src), "--edits", "{"]) == 2
    assert cli_main(["bazzaz-zfm", "diff", str(src), str(out)]) == 0

    bad = tmp_path / "bad.zfm1"
    bad.write_bytes(_make_zfm(sep_override=(0, 9)))
    assert cli_main(["bazzaz-zfm", "verify", str(bad)]) == 1

    api = Api.__new__(Api)
    assert api.post_tools_bazzaz_zfm(None)[0] == 400  # type: ignore[arg-type]
    assert api.post_tools_bazzaz_zfm({"action": "nope"})[0] == 400
    assert api.post_tools_bazzaz_zfm({"action": "verify", "path": str(src), "extra": 1})[0] == 400
    assert api.post_tools_bazzaz_zfm({"action": "inspect", "path": str(src), "include_grid": False})[0] == 200
    assert api.post_tools_bazzaz_zfm({"action": "verify", "path": str(src), "outlier_threshold": 0})[0] == 400
    assert api.post_tools_bazzaz_zfm({"action": "verify", "path": str(src)})[0] == 200
    assert api.post_tools_bazzaz_zfm({"action": "diff", "path_a": str(src), "path_b": str(out)})[0] == 200
    st, prev = api.post_tools_bazzaz_zfm({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200
    assert api.post_tools_bazzaz_zfm({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "NO",
    })[0] == 400
    assert api.post_tools_bazzaz_zfm({
        "action": "build", "path": str(src), "edits": [],
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": bzt.CONFIRM_BUILD,
    })[0] == 400
    st_ok, built = api.post_tools_bazzaz_zfm({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": bzt.CONFIRM_BUILD,
    })
    assert st_ok == 200
    exp_file = Path(built["output_path"])
    assert exp_file.is_file() and (exp_file.stat().st_mode & 0o777) == 0o600
    assert hashlib.sha256(exp_file.read_bytes()).hexdigest() == prev["output_sha256"]
