# 15x session helpers: echo waits, return counts and response timeouts

[V] Thirty direct original-helper cases, synthetic serial boundaries only.
Artifact **IAW15xWriter_V0.27.exe**, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Source/section identity: `expanded-provenance.json`. Additional instruction
extract: `IAW15xWriter_V0.27-helper-io-excerpts.txt`.
No OS API, serial device, PE entrypoint or ECU operation executes.

## What is executed

`verify_15x_helper_io.py` calls each original helper at its entry, with a
synthetic handle and exact arguments. The helper builds its own request,
consumes synthetic echo/response bytes, invokes original parser4022d3,
classifies the result, frees scratch and reaches its actual callee-cleanup
return. Original byte/word getters/setters and checksum builders execute.
Hooks at parser entry only observe its arguments and let it run.

Stubs: runtime prologue423eb0, scratch allocator4156d8/free41582b,
send4086af, queued-count4086e8, read408722 and Sleep4121ee. Allocation uses a
mapped512-byte sentinel buffer rather than the vendor runtime. No UI or
real clock is needed by these modeled direct-helper cases. The requested
packets/checksum vocabulary reuse earlier results; no new protocol derivation.

## Six cases per helper

| Helper / entry | Echo bytes required | Original parser empty-wait budget | Normal result | Response timeout result | Send count0 result with bytes supplied |
|---|---:|---:|---:|---:|---:|
| Setup40344a | 4 | 500 | 1 | -1 | 1 |
| Range403b49(fa00,ffff) | 8 | 62 | 5678 hex | -1 | 5678 hex |
| Status4020b0 | 4 | 50 | 120 hex | -1 | 120 hex |
| Command401fde | 5 | 200 | 1 | -1 | 1 |
| Finish4042d4 | 4 | 200 | 1 | **1** | **-1** |

Each helper has normal, send_zero, read_zero, response_timeout, no_echo and
short_echo cases. Every completed case asserts actual return/stack cleanup,
one scratch release, exact requests, parser arguments and synthetic stream
consumption (except the deliberate finish send rejection, which leaves its
provided streams untouched).

### Echo wait is outside the parser timeout

[V/bounded] In no_echo and short_echo cases no response bytes are supplied.
The queue-count stub repeatedly exposes0 or request_length-1 bytes. At the
**sixteenth queue-count entry**, the harness deliberately stops execution.
Across all five helpers this reaches neither a read, parser entry, Sleep nor
scratch release; the echo byte count stays unchanged. These ten results are
explicitly **bounded stops**, not normal returns, real elapsed time, observed
ECU hangs, or proof against every possible external intervention.

Static back edges explain the bounded result:

| Helper | Original queue / threshold / back edge |
|---|---|
| Setup | 4034a7 /4034ae cmp4 /4034b3->4034a3 |
| Range | 403c41 /403c48 cmp8 /403c4d->403c3d |
| Status | 40210f /402116 cmp4 /40211b->40210b |
| Command | 40203d /402044 cmp5 /402049->402039 |
| Finish | 404336 /40433d cmp4 /404342->404332 |

No parser wait budget is consulted on these echo-loop back edges. The harness
keeps response bytes absent to isolate this boundary: it does **not** establish
what happens when real response bytes share the same queue with missing echo,
or whether an external serial runtime imposes cancellation. It also does not
prove a true wall-clock infinite loop. Code-level absence of a timeout in the
listed loop is distinct from absence of all external cancellation mechanisms.

### Send counts are not treated uniformly

[V] The send_zero case deliberately supplies the complete echo and response
while returning0 from send. This is an adversarial API-result/data combination
that isolates count checking, **not a claim the real API behaves this way**.
Setup/range/status/command proceed to their normal result. Their send calls
fall into echo polling without a result comparison (40349e,403c38,402106,
402034 respectively). Finish instead compares the send result against4 at
**40432b..404330** and skips both echo/parser on mismatch, returning its
initialized **-1**. It leaves the provided synthetic bytes unconsumed and frees
scratch. Do not generalize the finish parser-timeout mapping to send failure.
The callback's separately established ignored finish result remains a distinct
caller behavior, not an independently successful finish transaction.

### Read count0 with bytes supplied

[V] For read_zero the stub supplies every requested byte to the caller buffer
and consumes the stream, but returns0 for both echo reads and parser reads.
All five helpers still produce their normal result; the original code's
buffer use and classifications execute unchanged. This demonstrates ignored
read counts under the modeled combination, **not** valid content after a real
zero-byte read. It does not model stale/partially overwritten buffers or prove
an accepted response without bytes. Earlier parser tests independently document
writes-before-validation and malformed frames.

### Response timeout starts only after echo consumption

[V] Each response_timeout case supplies a complete echo then no response.
Original parser entry must receive exactly the listed budget. It executes that
many Sleep1 calls, returns-1, and the helper returns-1 except finish, which maps
it to1 at **404372..404377**. The range budget here is62 because
**403c65..403c73** computes `((end-begin) signed >>5)+15` for fa00..ffff;
it must not be reported as a universal fixed range timeout. No actual sleep
or clock measurement occurs. Echo wait itself never reaches this budget.

## Reproduction and remaining limits

```
python verify_15x_helper_io.py /path/to/GuzziOnBoard
```

Saved evidence: `15x-helper-io-results.json` (30 cases). These direct-helper
results complement the whole-callback synthetic-wire tests in
[15x-session-helpers.md](15x-session-helpers.md); the new I/O modes are not all
rerun through the enclosing callback. No family/firmware applicability,
physical erase geometry, transport-driver semantics, partial echo/response
interleaving or independent ECU acceptance is inferred. Actual API behavior
and authentic transaction corroboration remain outside this synthetic model.
