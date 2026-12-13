# GuzziOnBoard patch v5 — new targets, one real algorithm

One patch on `5e21e5c` (v4 tip), from the `Targets/` set committed to `main`
on 2026-12-12 (156 MB of tuning tools).

## What was recovered

`docs/14CUX_CHECKSUM.ZIP` carries a third-party TunerPro checksum plug-in that
this repo had already assessed as **"the DLL was not run"**. It has now been read,
and it is **not** the stock calculator:

|             | stock `TPChecksumPlugin.dll`    | 14CUX 2.0                      |
| ----------- | ------------------------------- | ------------------------------ |
| sum scope   | whole range, **field included** | whole range, **field skipped** |
| fixed point | `sum + field ≡ 0`               | `sum + field ≡ 1`              |
| transform   | `twos` = `~N+1`                 | `257 - N` (identical byte)     |

Three grounds agree: the disassembly (`0x1000123d` skips `[eax+0x1c]`), the
DLL's own strings (`257 - (DATA SUM MOD 256)`), and the identity
`257-N == (1-N) & 0xFF`.

Shipped: both calculators, the 4 KiB bank copy
(`data_start` → `data_start-0x4000`), and `verify_declared_region` which routes a
declared `<XDFCHECKSUM><REGION>` by its `pluginmoduleid` — **raising on an unread
GUID** rather than defaulting to the stock scope.

## Honest scope

**This does not unblock a motorcycle family.** 14CUX is the Rover V8 Lucas ECU;
no catalogued make routes to it. `tunable_offline` stays **13**. The value is a
working provider plus a correct dispatch mechanism, and the docs say so instead
of counting it.

## The rest of the target set

| target                             | outcome                                                                                                                                                                                                                                                                                                                           |
| ---------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `TuneECU.apk`                      | right brands (`Triumph/`, `Triumph/mapRev.dat`, Guzzi, Aprilia, Ducati, KTM), real protocol layer in `com/tuneecu/m` (180 methods, `ERR_CHECKSUM`/`ERR_AUTHENTIFY`/`ERR_PSESSION`) — but R8-obfuscated, and it names `mapList.dat`/`mapRev.dat`/`Conf.dat` as **runtime downloads**. Server-side, like Rexxer. Nothing recovered. |
| `VCM Suite` / `VCM Live` / `MTune` | 7z **start header encrypted** — no file list reachable. Not pursued.                                                                                                                                                                                                                                                              |
| `MaxxECU` saves                    | real XML with 1,484 addressed tables, but for an **aftermarket standalone**; a ZX-14 on MaxxECU is not an OEM Kawasaki profile.                                                                                                                                                                                                   |
| `2003_xb9_stock.txt`               | partial Buell dump (1,138 B of an 1,206 B page) — no field to test.                                                                                                                                                                                                                                                               |

Note: the `TuneECU.apk` git blob is truncated at 12,598,198 B with no central
directory; `classes.dex` still recovers from the local headers.

## Applying

```bash
git checkout -q 5e21e5c
git am -3 0001-*.patch
python3 -m pytest tests -q     # 2584 passed, 7 skipped, ~6.5 min
```
