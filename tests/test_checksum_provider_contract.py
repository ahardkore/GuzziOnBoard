"""What a checksum provider must do to be trusted with a calibration image.

A provider rewrites bytes inside an image that is about to be flashed, so the
contract is narrow and every clause of it is a refusal:

* it must actually implement both halves (``update`` and ``verify``);
* ``update`` must return bytes, and the same bytes twice - a provider that
  depends on wall-clock time, a random salt or a global cursor is not
  reproducible and cannot be reviewed;
* the image length must not change (these are in-place calibration fixups);
* ``verify`` must return ``True``, not a truthy value;
* an exception inside a provider is a refusal with the provider's name on it,
  never a traceback through the caller or a silent pass.

The isolated (subprocess) path is deliberately not exercised here: it needs a
frozen worker binary. Its containment is tested where the worker is built.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from guzzionboard.checksums import ChecksumProvider, ChecksumUnavailable

IMAGE = bytes(range(256))


def provider(**overrides) -> ChecksumProvider:
    def update(image: bytes, context: dict) -> bytes:
        data = bytearray(image)
        data[-1] ^= 0xFF
        return bytes(data)

    base = dict(
        provider_id="test", name="Test", version="1",
        supported_checksums=("test",),
        update_fn=update,
        verify_fn=lambda image, context: True,
    )
    base.update(overrides)
    return ChecksumProvider(**base)


def test_a_conforming_provider_returns_the_image_and_what_it_changed():
    image, report = provider().apply(IMAGE, {})
    assert len(image) == len(IMAGE) and image != IMAGE
    # The report is the review material: which bytes moved, and from what to
    # what. A provider that will not say is not reviewable.
    assert report["id"] == "test"
    assert report["status"] == "in-process-provider-verified-output-not-core-endorsed"
    assert report["changed_bytes"] == 1
    assert report["provider_verified_claim"] is False
    (change,) = report["byte_changes"]
    assert change["offset"] == "0xFF"
    assert change["length"] == 1
    assert change["before_hex"] == "ff" and change["after_hex"] == "00"


def test_a_provider_without_an_implementation_is_refused():
    with pytest.raises(ChecksumUnavailable, match="no callable update/verify"):
        provider(update_fn=None).apply(IMAGE, {})
    with pytest.raises(ChecksumUnavailable, match="no callable update/verify"):
        provider(verify_fn=None).apply(IMAGE, {})


def test_the_image_length_cannot_change():
    def growing(image: bytes, context: dict) -> bytes:
        return image + b"\x00"

    with pytest.raises(ChecksumUnavailable, match="changed the image length"):
        provider(update_fn=growing).apply(IMAGE, {})


def test_a_nondeterministic_provider_is_refused():
    calls = {"n": 0}

    def drifting(image: bytes, context: dict) -> bytes:
        calls["n"] += 1
        data = bytearray(image)
        data[0] = calls["n"]           # a counter, however plausible, is not a checksum
        return bytes(data)

    with pytest.raises(ChecksumUnavailable, match="not deterministic"):
        provider(update_fn=drifting).apply(IMAGE, {})



def test_an_update_that_does_not_return_bytes_is_refused():
    with pytest.raises(ChecksumUnavailable, match="must return bytes"):
        provider(update_fn=lambda image, context: bytearray(image)).apply(IMAGE, {})


@pytest.mark.parametrize("answer", [False, 1, "yes", None])
def test_verify_must_answer_true(answer):
    with pytest.raises(ChecksumUnavailable, match="did not verify"):
        provider(verify_fn=lambda image, context: answer).apply(IMAGE, {})


def test_a_provider_that_raises_is_named_not_swallowed():
    def exploding(image: bytes, context: dict) -> bytes:
        raise RuntimeError("checksum table missing")

    with pytest.raises(ChecksumUnavailable, match="'test' failed: checksum table missing"):
        provider(update_fn=exploding).apply(IMAGE, {})

    with pytest.raises(ChecksumUnavailable, match="verification failed"):
        provider(verify_fn=lambda image, context: 1 / 0).apply(IMAGE, {})


def test_context_is_copied_so_a_provider_cannot_mutate_the_caller():
    seen = []

    def remembering(image: bytes, context: dict) -> bytes:
        seen.append(context)
        context["mutated"] = True
        return image

    shared = {"ecu": "5am"}
    provider(update_fn=remembering).apply(IMAGE, shared)
    assert shared == {"ecu": "5am"}
    assert seen and seen[0] is not shared


def test_a_provider_declares_which_checksums_it_can_update():
    assert provider().supports(["test"]) is True
    assert provider().supports(["test", "other"]) is False
    assert provider().supports([]) is False


def test_the_descriptor_says_how_the_provider_runs():
    assert provider().as_dict()["isolation"] == "in-process-provider"
    isolated = provider(plugin_path="/tmp/x.py", plugin_sha256="0" * 64)
    described = isolated.as_dict()
    assert "fresh-python-process" in described["isolation"]
    assert described["isolation_timeout_seconds"]


def test_worker_refuses_valid_json_that_is_not_an_object(monkeypatch):
    import subprocess

    from guzzionboard.checksums import _run_worker

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        a[0], 0, stdout=b"[]", stderr=b""))
    with pytest.raises(ChecksumUnavailable, match="expected an object"):
        _run_worker(Path("plugin.py"), {}, command=["worker"])
