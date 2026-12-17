"""Non-advisory mypy error ratchet for ``guzzionboard``.

Every module NOT listed in ``LEGACY_ERROR_COUNTS`` (including all newly added
modules) must pass ``mypy guzzionboard`` with zero errors. Listed legacy
modules may not exceed their pinned baseline count. Whenever a legacy module's
error count drops, lower or remove its entry in ``LEGACY_ERROR_COUNTS``.
"""
from __future__ import annotations

import subprocess
import sys
from collections import Counter
from collections.abc import Mapping

# Pinned per-file mypy error ceilings (relative POSIX paths, mypy 2.5.0). Only shrink this.
LEGACY_ERROR_COUNTS: dict[str, int] = {}


def parse_mypy_output(output: str) -> tuple[Counter[str], dict[str, list[str]]]:
    counts: Counter[str] = Counter()
    lines_by_file: dict[str, list[str]] = {}
    for line in output.splitlines():
        if ": error:" in line:
            path = line.split(":", 1)[0].replace("\\", "/")
            counts[path] += 1
            lines_by_file.setdefault(path, []).append(line)
    return counts, lines_by_file


def evaluate_counts(
    counts: Mapping[str, int],
    ceilings: Mapping[str, int] = LEGACY_ERROR_COUNTS,
) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    """Return ``(regressions, improvements)`` as ``(path, actual, limit)`` tuples."""
    regressions = [
        (path, counts[path], ceilings.get(path, 0))
        for path in sorted(counts)
        if counts[path] > ceilings.get(path, 0)
    ]
    improvements = [
        (path, counts.get(path, 0), limit)
        for path, limit in sorted(ceilings.items())
        if counts.get(path, 0) < limit
    ]
    return regressions, improvements


def main() -> int:
    proc = subprocess.run(
        [sys.executable, "-m", "mypy", "guzzionboard", "--no-error-summary", "--no-pretty"],
        text=True,
        capture_output=True,
    )
    if proc.returncode not in (0, 1):
        sys.stderr.write(proc.stderr or proc.stdout)
        return proc.returncode

    counts, lines_by_file = parse_mypy_output(proc.stdout)
    regressions, improvements = evaluate_counts(counts)

    for path, _, _ in regressions:
        for detail in lines_by_file.get(path, ()):
            print(detail)

    if improvements:
        print("mypy ratchet improvements available:")
        for path, actual, limit in improvements:
            print(f"  {path}: {actual} < pinned {limit} (please tighten)")

    if regressions:
        print("\nmypy ratchet FAILED:")
        for path, actual, limit in regressions:
            print(f"  {path}: {actual} mypy error(s) > allowed {limit}")
        return 1

    print(
        f"mypy ratchet passed: {sum(counts.values())} errors across {len(counts)} legacy file(s) "
        f"(ceiling {sum(LEGACY_ERROR_COUNTS.values())} across {len(LEGACY_ERROR_COUNTS)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
