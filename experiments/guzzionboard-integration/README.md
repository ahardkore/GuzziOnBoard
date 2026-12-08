# GuzziOnBoard integration handoff

**Ready for human-reviewed integration as an offline-tested application/research
update. Not a physical ECU readiness certification.**

## Deliverable

[`guzzionboard-buell-integration.patch`](guzzionboard-buell-integration.patch)
is a self-contained **94-file** patch against:

- Repository: `ahardkore/GuzziOnBoard`
- Exact base: `250a7e7ae45c628d358191cd272e2bfa76615edc`

It includes:

- Actual application fixes for B3R3D/BUE3D map decode overflow, row-padding/cell
  ownership, explicit-vs-header import identity conflict, and provenance reporting.
- The earlier shared Honda zero-decimal fix, completed across Python **and** the
  browser parser, constants, tables, and linked-axis labels.
- Application/API/Node parity regressions; all 19 source-layout map decodes covered.
- All **38 Python modules** in the Buell research/test dependency closure, JSON
  evidence/manifests, the required **synthetic capture fixture**, and pinned
  developer requirements. No implicit dependency on the REA checkout remains.
- A tested, stdlib input restorer for **147 exact external input destinations**,
  including the installer, public repository blobs and 13 reference XDFs.
- Documentation, index links, license attribution, ignore rules and source-
  distribution packaging. Runtime fixes add no application dependencies.

Raw vendor installers, downloaded source trees and owner calibration bytes are
intentionally **not embedded**. The pinned restore recipe fetches and hash-checks
them without executing them. Owner fixtures require an explicit additional flag;
restored input files stay ignored and are not included in packages.

## Apply

Keep this directory available as `BUNDLE` and point `TARGET` at your clean
GuzziOnBoard checkout. The verifier checks the exact Git base when `TARGET` is
itself a Git root; it does not mistake a containing checkout for the target.

```sh
BUNDLE=/absolute/path/to/REA/experiments/guzzionboard-integration
TARGET=/absolute/path/to/GuzziOnBoard
python3 "$BUNDLE/verify_handoff.py" --target "$TARGET"
git -C "$TARGET" apply --check "$BUNDLE/guzzionboard-buell-integration.patch"
git -C "$TARGET" apply "$BUNDLE/guzzionboard-buell-integration.patch"
python3 "$BUNDLE/verify_handoff.py" --target "$TARGET" --after
```

Do not force-apply to a different base. Review the concrete target diff and
follow `docs/REA_BUELL_INTEGRATION.md` in the updated target for full application,
research restoration/gating, and package-build instructions. Hashes before/after
are recorded in [`manifest.json`](manifest.json); the patch hash binds the bundle.
The verifier also supports source archives, but reports that no independent Git
revision identity exists in that case.

## Executed validation

Full results, exact skip reason, code/evidence hashes and package hashes:
[`validation.json`](validation.json).

| Check | Executed result |
| --- | --- |
| Apply-check and actual apply to fresh pinned source archive | Passed |
| Every patched target file SHA256 | All 94 matched |
| Clean external-input restoration | 147 fetched, all hashes verified; no reused cache |
| Full GuzziOnBoard Python suite | **2,187 passed, 1 skipped**, zero failures/errors |
| Skip reason | Existing binary-web-asset test: no assets in `web/shots` |
| Applied-tree Buell/API/docs/Node focused suite | **135 passed**, no skips |
| Applied-tree strict Buell research gate | **182 passed**, zero failures/errors/skips |
| Full target Ruff gate | Passed |
| Wheel and sdist builds | Passed |
| Sdist archive research closure/fixture check | Passed; raw inputs absent |
| Wheel installed into separate clean venv | Passed |
| Installed-wheel self-test | **32 checks passed** |

The first transfer test caught a missing synthetic fixture; it is now included
and both a fresh restoration and the applied-tree gate pass. The first full target
run caught the incomplete Python/browser precision handoff and missing docs-index
links; both producers/index were fixed rather than tests being weakened. The
hardware extra was installed for the existing optional-dependency tests.

Playwright end-to-end browser tests and physical ECU/adapter operations were
**not executed**. Node VM parser parity, Python/API tests and installed-wheel
self-test are not substitutes for them. No new live programming provider is
introduced or enabled, and no unknown MCU interpolation/integrity/recovery
contract is promoted to proven behavior.

## Rebuilding the delivery artifact

`build_handoff.py --baseline PATH --updated PATH` regenerates the patch and
per-file manifest from the named source baseline and updated tree. Only its
explicit runtime/test/docs/package files plus the text research archive are
selected; ignored reference caches, binaries, build outputs and credentials are
not part of the artifact. Re-run all validation after changing target sources.
