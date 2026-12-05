# 15x Writer 0.27 initial byte handshake and timeout boundary

[V] Original-code synthetic handshake, not a device capture. Artifact
`IAW15xWriter_V0.27.exe` is SHA256-guarded in `verify_15x_handshake.py` and
`15x-handshake-results.json`. Full archive/source identity and PE section maps
are in `expanded-provenance.json`; new instruction evidence is in
`IAW15xWriter_V0.27-handshake-excerpts.txt`.

## Entry, request, accepted response

Eight cases execute the original caller from **402663**, before deadline
calculation, through the acceptance check at **402742..40274d**. They stop at
**402753** (accepted path) or **40314d** (common failure/cleanup entry), except
two explicitly bounded continuous-byte tests stopped at a queue-helper call.
They do not execute the full enclosing entrypoint or actual serial APIs.

- **402663** calls clock41220f; **40266a..402678** sets a low-DWORD deadline
  to initial time+**4e20 hex /20000 decimal**. High-DWORD arithmetic occurs
  during addition, but only low EAX is stored and later compared.
- At **40267c**, set local delay to50 decimal; **402684** writes byte80.
  **402696** sends exactly one byte through4086af. Send result is ignored.
- **40269f** calls delay4121ee with **50 milliseconds**. This helper can call
  timeBeginPeriod(1), then jumps to KERNEL32.Sleep through IAT429f70.
- **4026a8** queries queued byte count through4086e8. Nonzero reads one byte
  via408722 at **4026bf**.
- An echoed **80**, or any non-55 byte, goes back to the queue query
  (**4026cf /4026dc ->4026e0 ->4026a4**) without another send, delay or clock
  check. **55** branches to **402742**, passes the final comparison and enters
  the admitted path402753. Only one55 is needed in this slice.

## Deadline and retry policy

[V] Only when queued count is zero does **4026af ->4026e2** call the clock.
At **402731..402739**, deadline and current low DWORD are compared as signed
32-bit values. **Current > deadline** leaves the loop; **equality retries**
from **40267c**, sending80 and delaying50 again. The original deadline is not
reset by that backward edge. This is not a wrap-safe unsigned elapsed test.
No claim is made here about reachable counter-wrap behavior on real hardware.

The timeout exit checks the last byte at **402742..40274d**. In the tested
empty-queue timeouts that byte is80, so control reaches40314d, not acceptance.
The progress display branch **4026eb..40272d** uses a separate previous-display
local and updates only when current>previous+100 (signed low32 arithmetic),
showing integer (deadline-current)/1000. The tests traverse this code with UI
stubbed; it is not the termination predicate.

[V/static] Clock helper41220f has QueryPerformanceFrequency/Counter and
GetTickCount fallback paths. IAT429f74=QueryPerformanceFrequency,
429f78=QueryPerformanceCounter,429f7c=GetTickCount. Frequency is scaled by1000
(**412230..41224d**); the counter delta is divided by that scaled frequency
(**412287..4122a7**). Thus its intended time unit is milliseconds, making the
nominal deadline20 seconds. These OS functions are not executed. Frequency
rounding, zero quotient and API-error paths are not independently exercised.

## Synthetic cases

| Input queue / clock values (decimal) | Original-code outcome |
|---|---|
| 55, initial100 | Accept; one80 send and50ms delay |
| 80 then55, initial100 | Echo ignored, accept without resending |
| 12 then80 then55, initial100 | Noise/echo ignored, accept |
| 55 with send stub returning0 | Still accepts; send result ignored |
| Empty, clock100 then20101 | Timeout; one send |
| Empty, clock100 then20100 then20101 | Equality resends; timeout after second send |
| Sixteen12 bytes, initial100 only | Bounded after16 reads; one send, no subsequent clock call |
| Sixteen80 bytes, initial100 only | Same bounded behavior for continuous echo |

The two last cases intentionally stop **inside4086e8** after16 original loop
iterations, before supplying an empty-queue response. They demonstrate that
this observed byte-processing path has **no deadline check**; they do not
prove an infinite stream, a real device hang or elapsed real time. Any future
empty-queue result would re-enable the clock check.

## Reproduction and remaining scope

`python verify_15x_handshake.py /path/to/GuzziOnBoard`

Explicit stubs: clock41220f, send4086af, delay4121ee, queue4086e8,
read408722, UI4146c3. Assertions cover every sent byte, delay, consumed byte,
clock call, stack, admission/failure branch and bounded-stop location.
The saved result JSON records inputs and all key observations.

This narrows the earlier initial-handshake gap, but does not execute pre-handshake
file selection/connection, the real serial queue functions, or the downstream
admission/program/final-check slices in a single run. Earlier error/UI paths,
per-variant applicability, physical geometry and the EEPROM excluded-tail
rationale remain open. Independent ECU confirmation stays deferred by scope.
