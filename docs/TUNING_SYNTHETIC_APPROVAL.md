# Synthetic-offline tuning approval for Buell, Honda/A01 and Marelli

**APPROVED FOR SYNTHETIC-OFFLINE USE ONLY.** Buell DDFI, Honda/A01 (Keihin
PGM-FI) and Magneti Marelli (IAW/MIU) have been treated **only** with synthetic
and pinned-offline evidence: no real ECU, bench or motorcycle was contacted, no
read was authenticated, and no write was attempted or verified. This approval
covers the software paths named below — it is not fitment, calibration integrity
or flash safety, and **ECU write authorization remains refused** for every
profile listed.

Recorded 2026-12-08 in `guzzionboard/catalog/synthetic_approvals.json`, loaded and
enforced by `guzzionboard/research_approvals.py`.

| Family | Catalog profiles | Approved offline surface | Grounds | Still not tested |
| --- | ---: | --- | --- | --- |
| Buell DDFI (EcmSpy Mono) | 0 (module family) | EEPROM/text import, definition decode, map preview, checksum-free read archive, simulator | [188/188 research gate](TUNING_BUELL_OFFLINE_GATE.md), 1 declared deferral for the absent vendor assemblies; five evidence sets reproduced | real read, complete-read authentication, physical applicability, calibration integrity, recovery, any write |
| Honda / A01 | 13 | Keihin offline checksums, XDF map editing, precision-correct rendering, image checksum preview | [175/175 Honda gate](TUNING_HONDA_OFFLINE_GATE.md); 3,098-exchange in-memory replay; [zero-precision fix](TUNING_HONDA_PRECISION_FIX.md) | live host transport, sequence-ID correlation, ECU admission, readback, recovery, any write |
| Magneti Marelli | 14 | 15x/5x/7SM/MIUG3 checksum preview, MIUG4/11MP metadata comparison, XDF map editing | [offline continuation](TUNING_MARELLI_OFFLINE_CONTINUATION.md): 43 + 9 + 15 + 4 synthetic scenarios | physical memory access, per-variant geometry, bench key unlock, complete session, recovery, any write |

## What "approved" means here, exactly

* The named modules and profiles may be used **offline**: import a file, decode a
  definition, preview a checksum, edit and save maps, publish or restore a local
  archive, run the simulators and the research gates.
* Every result keeps saying so. Archive summaries report `fresh_acquisition:
  false` and `programming_authorized: false`; the research gates report
  `hardware_access: false`.
* Nothing in this approval touches `memory.write_supported`, the programming
  service, the experimental writers or the physical-validation registry.

## What it never means

* It is **not** a claim that any of these families can be safely flashed, that a
  tune is correct, or that a version label identifies a physical ECU.
* It does not let a synthetic result stand in for a bench record. The
  physical-validation registry (`guzzionboard/physical_validation.py`) admits only
  `kind: real-ecu` or `kind: dyno` manifests with hashed captures; the approval's
  `kind` is `synthetic-offline` and the registry refuses it. A test pins that.
* The loader refuses an approvals document that claims any other kind, offers
  anything but `refused` for write authorization, drops the disclaimer, lists a
  profile the catalog does not have, or names a module the package does not ship.

## Where to read it

```sh
python -m guzzionboard.research_approvals                      # all three families
python -m guzzionboard.research_approvals --family honda-a01   # one family, or a profile id
```

The same report is available from the library (`approval_for(profile_or_family)`,
`summary()`) so a panel can show it without inventing its own wording. No web
route serves it yet: the hosted browser demo has to answer or explicitly refuse
every server route, and duplicating a legal disclaimer in the demo's JavaScript
would be a second copy to drift. When a panel is added, the route and its demo
handling should land together.

## What would upgrade this

1. A `real-ecu` physical-validation manifest per family: attributable ECU
   identity, repeated complete reads, error/cancellation behaviour, independent
   readback and recovery evidence, hashed and kept by the operator.
2. For any write path, additionally: bench-confirmed admission, the exact session
   sequence, power-loss handling and a recovery run on the same hardware.
3. Then, and only then, a deliberate change to the catalog's `write_supported`
   flags with the physical record cited beside them — a decision no synthetic
   result can make.
