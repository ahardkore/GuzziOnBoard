# 59M/5x writer security flow: original helpers, parser and retry asymmetry

[V] Eleven original-controller experiments with synthetic response bytes.
Recovered arithmetic is reused, **not rederived**. No actual seed/key pair,
accepted session, ECU operation, PE startup, serial/OS API or stock firmware
is involved. Independent confirmation remains separately deferred.

Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Archive/member/section identity: `expanded-provenance.json`. Exact additional
instruction evidence: `IAW5xWriter_V0.24-security-flow-excerpts.txt`.
This is the shared writer security helper called before its type1/type2 image
dispatch; applicability to59M retains the existing type1 mapping in `59M.md`,
not an independently confirmed ECU identity/security exchange.

## Execution boundary and explicit UI bypasses

`verify_59m_security_flow.py` begins at **40205c**, runs original seed helper
**4067f9**, original key arithmetic **404b2f**, original key-send helper
**4029fc**, and original receive parser **404c25**, reaching **4023e8 ret4**
or the explicitly bounded retry entry. Parser returns are generated from
synthetic queued wire bytes, not injected as helper results.

Two UI-only string construction/log spans are skipped at instruction boundaries:
**4020cb..402219** (seed formatting/log) and **402228..402376** (key formatting/
log), end-exclusive. Stack at each bypass is asserted at the original local
frame base; no stack words, seed/key arrays, retry locals or protocol return
values are changed by the skip. These results are **not full unmodified UI
execution** or proof of formatting/runtime behavior. The original arithmetic
call between those spans, all modeled security gates and loop decisions execute.

Remaining stubs: runtime426410, two four-DWORD scratch allocations4177d9 and
releases41792c, lower TX4054b6, serial queue/read40a92d/40a967, clock414256,
Sleep414235. Array ABI is pointer-to-pointer to four DWORD byte values; each
allocation is16 mapped sentinel bytes. Original parser byte setter executes.
Original key output must match the existing `five_x_key_from_seed` oracle;
the synthetic seed/key fixture is explicitly recorded, not a captured pair.

## Seed stage and serialization

- **40206b..4020a2** allocates both four-DWORD arrays. **4020a7** initializes
  retry local to10. **4020af..4020be** calls4067f9(handle,1,seed_array_ref).
- **406814..406846** builds `27 01`, sends via TX arguments
  `(handle,2,42d56c,2,1,0,3)`; it does not gate the parser call on TX result.
- **40684b..40686d** invokes original parser with requested27, expected target1,
  output42d6ac, timeout1000. Those target arguments differ from thef1 used by
  the later download/block/exit helpers; do not erase that distinction.
- **406876..40687d** requires copied-data count exactly5. It then copies
  bytes42d6ad..42d6b0 (response-output offsets1..4) into four DWORDs at
  **40687f..4068e4**, sets helper1 at4068e7 and returns at4068fc ret0c.
- Output offset0, conventionally the response selector, is **not checked**
  here. A checksum-valid response containingff instead of01 in that byte is
  accepted by this helper in the synthetic test; no real ECU behavior is implied.
- Only seed-helper nonzero reaches arithmetic404b2f at **402223**. Original
  seed array and resulting key DWORDs are observed and asserted in the harness.

## Key stage and acceptance predicate

- **402376..40238f** records Sleep100 then calls4029fc(handle,2,key_array_ref).
- **402a16..402a73** serializes `27 02` followed by the low byte of each key
  DWORD, in array/wire order. Every TX packet is asserted against the existing
  oracle. TX arguments are `(handle,2,42d56c,6,1,0,3)`.
- **402abf** invokes original404c25 with requested27/target1/timeout1000.
- **402ac4..402ae3** requires parser result **exactly2** and **output byte+1
  equal34 hex**. Response output byte0 is not checked; the original helper
  therefore accepts a valid two-data-byte responseff34 in the modeled test.
- Helper nonzero sets controller result1 at **402398**, skipping failure delay.
  This is a host acceptance predicate, not independently demonstrated unlock.

These are previously recovered service/key primitives composed with their
original callers and parser, not a new candidate key algorithm or flasher API.

## Retry counter is not a ten-total-attempt cap

[V/static and synthetic] Seed failure branches **4020c5 ->4023a9**, calls
Sleep1500, decrements retry local at **4023b3..4023b8**, and retries while
nonzero (**4023bc..4023c2 ->4020af**). Ten consecutive modeled seed failures
therefore complete with result0 after ten1500 delays, including the last.

**Key failure takes a different route:** **402396 ->4023a1** writes10 back
into that same local, then follows Sleep1500/decrement, leaving9 at the next
seed request. Subsequent successful-seed/failed-key passes reset it to10 again.
Thus ten-total-security-attempt language would be incorrect for this controller.

Two tests make the distinction concrete:

- **Eleven key rejections then success:** twelve seed/key exchanges complete
  through the actual controller return with result1. Counter observations at
  seed entries are10 followed by eleven9s; there are twelve100 delays and
  eleven1500 delays. This exceeds ten attempts without inventing an ECU capture.
- **Persistent key rejection, bounded:** execute twelve processed rejections,
  then deliberately stop at the thirteenth seed-helper entry. Counter is again9,
  both arrays remain allocated, no function return is claimed. Observations
  are10 followed by twelve9s. This is a bounded host-code liveness result, not
  proof of an actual wall-clock infinite loop or an observed ECU hang.

One key rejection followed by nine failed seed requests consumes the remaining9
and returns0: the reset does not prevent termination when subsequent seed
requests themselves keep failing. Two initial failed seed requests followed by
success similarly return1 with counter observations10,9,8.

## Eleven scenarios and assertions

| Case | Original modeled outcome |
|---|---|
| Normal synthetic response bytes | 1; one seed/key exchange, Sleep100 once |
| Two seed failures then success | 1; three seed requests, one key, two Sleep1500 |
| Ten zero-data positive seed replies | 0; ten seeds, no key, ten Sleep1500 |
| Ten bad-checksum seed replies | 0; same bounded seed-failure budget |
| Ten negative7f seed replies | 0; same budget; no pending success inferred |
| First key marker35, then34 | 1; two seed/key exchanges |
| Persistent key marker35 | Stop at thirteenth seed entry after twelve rejected keys |
| Eleven key marker35 replies, then34 | 1; twelve complete exchanges, beyond ten attempts |
| One key failure then nine seed failures | 0; ten seed requests, one key |
| Seed response selectorff | 1; ignored seed-output byte0 demonstrated |
| Key response selectorff with following34 | 1; ignored key-output byte0 demonstrated |

Every completed case asserts actual ret4 stack cleanup, result, both scratch
releases, exact seed/key request payloads, complete response-stream consumption,
original key-call count, counter values and100/1500 delay counts. Parser Sleep1
calls are separately recorded; the clock advances100 per call, never real time.
Bounded case explicitly asserts no frees and no returned result. The bypassed
UI spans run once each per completed seed-to-key computation and are disclosed
in saved output: `59m-security-flow-results.json`.

## Reproduction and remaining scope

```
python verify_59m_security_flow.py /path/to/GuzziOnBoard
```

Resolved for these scenarios: original local security flow, seed/key response
predicates, retry-counter asymmetry, wire-order key serialization and delays,
with original arithmetic and parser composition. Still open: actual connection/
session ordering and outer controller/cleanup, file-field provenance and
representation, lower TX framing/driver behavior, rollover/cancellation and
physical geometry. UI formatting is bypassed, not silently claimed recovered.
No production security provider, write capability or operational device interface
has been enabled; same-artifact synthetic tests do not confirm an ECU unlock.
