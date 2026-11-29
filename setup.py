"""Build hooks that a declarative ``pyproject.toml`` cannot express.

The workstation UI lives in ``web/`` at the repository root, because that is
also the directory GitHub Pages serves as the static demo. A wheel cannot reach
outside its own packages, so ``build_py`` copies the tree into
``guzzionboard/web/`` inside the build directory - the second location
:func:`guzzionboard.resources.web_root` already checks.

Without this hook the wheel contains the API and none of the page: ``pip
install guzzionboard`` produces an application that answers ``404`` on ``/``
while every ``/api/`` route works, which is the worst possible way to be
broken. The application's own ``--selftest`` catches it, and CI now installs
the wheel and runs that self-test (see ``.github/workflows/ci.yml``).
"""
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

ROOT = Path(__file__).parent


class build_py(_build_py):
    """Copy ``web/`` into the build tree next to the package."""

    def run(self):
        super().run()
        source = ROOT / "web"
        if not source.is_dir():
            raise SystemExit(f"the UI directory is missing: {source}")
        target = Path(self.build_lib) / "guzzionboard" / "web"
        copied = 0
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            destination = target / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            self.copy_file(str(path), str(destination), preserve_mode=False)
            copied += 1
        if not copied:
            raise SystemExit(
                "the UI directory is empty; refusing to build a wheel with no page"
            )


setup(cmdclass={"build_py": build_py})
