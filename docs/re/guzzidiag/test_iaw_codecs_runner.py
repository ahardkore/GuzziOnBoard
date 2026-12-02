"""Run the codec checks without pytest, which is not installed everywhere.

    python3 docs/re/guzzidiag/test_iaw_codecs_runner.py

Exits non-zero if any check fails, so it is usable as a gate.
"""
from __future__ import annotations

import sys
import traceback
import types
from pathlib import Path

# The checks were written for pytest; shim only the one feature they use.
_pytest = types.ModuleType("pytest")


class _Raises:
    def __init__(self, expected: type[BaseException]) -> None:
        self.expected = expected

    def __enter__(self) -> "_Raises":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            raise AssertionError(f"expected {self.expected.__name__}")
        return issubclass(exc_type, self.expected)


_pytest.raises = lambda expected: _Raises(expected)  # type: ignore[attr-defined]
sys.modules.setdefault("pytest", _pytest)

sys.path.insert(0, str(Path(__file__).parent))
import test_iaw_codecs as checks  # noqa: E402


def main() -> int:
    failures = 0
    names = sorted(n for n in dir(checks) if n.startswith("test_"))
    for name in names:
        try:
            getattr(checks, name)()
        except Exception:
            failures += 1
            print(f"FAIL {name}")
            traceback.print_exc()
        else:
            print(f"pass {name}")
    print(f"\n{len(names) - failures}/{len(names)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
