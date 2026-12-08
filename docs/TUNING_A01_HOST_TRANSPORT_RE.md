# Honda A01 host byte-stream transport closure

> [Latest gate follow-up](TUNING_HONDA_OFFLINE_GATE.md) adds response-command
> correlation and a cwd-independent, no-skips validation command. All 175 tests
> pass. Counts below describe the initial host-transport experiment.

## Executed result

This follow-up to the [unified replay](TUNING_A01_UNIFIED_REPLAY.md) removes its
bypass of the tuner's raw serial `send()` method. The original pinned method now
runs offline against a fragmented in-memory byte pipe connected to the same
unified target experiment.

Two complete runs pass:

1. **Unchanged pinned source transport**: original raw `send()`, formatter,
   parser, initialization, erase, writer and post-write methods.
2. **Separate checked-boundary candidate**: the same original formatter/parser
   and higher-level methods, replacing only raw `send()` with an explicitly
   isolated, stricter byte-stream contract.

Both complete **3,098 exchanges**, produce identical target-event counts and
finish with the exact pinned A01 stock image. All **168 Honda/A01 tests pass**.

This does not execute a serial driver, libftdi or an OS USB stack, and it does not
make device-specific peripheral or physical recovery outcomes known.

## Pinned source and safe selection

Source: `roccofz1/HondaECU/HondaECU.py`, previously pinned source SHA256
`f3cc7d2d70cb7bb0d6b77f4d0ea576fd5d177f21c293f7d550cb00ca51838ddc`.

`transport_methods()` first calls the existing verified AST-selection owner,
then selects exactly the original `HondaECU.send` method into that namespace.
The original method's body is unchanged. Driver imports, constructors,
initialization/main blocks, port enumeration and USB operations are not executed.
Changing the pinned source causes rejection before selection/execution.

The original raw method:

1. Flushes the device interface.
2. Encodes the request and writes it.
3. Reads/discards as many bytes as the request length (assumed echo).
4. Reads the response type and length header.
5. Reads the number of remaining bytes declared by that header.
6. Returns them to original `send_command()` for checksum/parsing/retry behavior.

Earlier bridge experiments supplied replies directly to step 6; this experiment
now executes steps 1–5 as well, including their loops and time checks.

## Byte-pipe model

`BytePipe` exposes only the `_write`, `_read` and `flush` surface used by the
selected source. It does not implement or instantiate pylibftdi.

The full runs use read-cap pattern **`1, 0, 2, 7, 64`**, repeatedly. A zero cap
returns an empty read; positive caps can split both echo and response. Every read
returns at most the requested extent. The queued stream is request echo followed
by the target's response. The target is run synchronously by the write callback;
there is no claim that response generation and hardware reception are concurrent.

A `VirtualClock` supplies deterministic time queries and sleeps. Time advances by
`0.0001` on each query, and sleep advances virtual time without waiting. These are
loop/timeout semantics tests, not baud, USB latency or wall-clock measurements.
A blocking `_read` that never returns is outside this model.

Each full run records:

| Observation | Count |
|---|---:|
| Writes / request exchanges | 3,098 |
| Flushes | 3,098 |
| Request bytes written | 289,951 |
| Read calls | 25,734 |
| Empty reads | 5,147 |
| Echo + response bytes read | 305,448 |
| Unread bytes discarded on flush | 0 |

All requests reach the same unified target model. Application replies retain
that model's application-buffer boundary; **boot** replies come from its actual
UART-register write sequence. No claim of application transmit-ISR coverage is
added by the host pipe.

## Two reproduced weaknesses in the original source

These are executed observations from invented adversarial inputs, not actual
captured ECU behavior.

### Echo content is not checked

The original method subtracts the lengths of echo reads, ignoring their contents.
A pipe returning bitwise-inverted echo bytes followed by a valid response is
accepted. The test demonstrates acceptance through the unchanged method.

This is not proof of a practical attack or physical failure. It establishes that
matching echo **content** is not part of that source's contract.

### Invalid zero-length framing can reach the parser

With exact request echo followed by `00 00`, the original method reads those two
header bytes, computes a negative remaining length and returns immediately.
The higher-level checksum check accepts the two zero bytes. Its parsed payload
length is **-3**.

Thus the previously observed permissive parser is reachable through the actual
raw-read method, not only through a bridge that supplies arbitrary parsed replies.
No claim is made that the pinned ECU emits this malformed response.

## Checked candidate and its limits

`checked_send()` is an **offline candidate**, not a patch to the historical source
and not a new REA production/live transport. It owns validation at the byte-stream
boundary rather than repairing malformed parsed results downstream.

It:

- supports only the reviewed one-byte request classes `FE`, `7D`, `7E`;
- validates request length/checksum and complete write extent;
- compares exact echo bytes with the request;
- checks response type (`0D` for `7D`; `0E` for `FE`/`7E`);
- rejects response lengths below four, preserving the real four-byte metadata
  response instead of inventing a universal five-byte minimum;
- validates the complete response checksum;
- rejects a read provider returning a non-byte value or more than requested;
- returns explicit timeout when echo/header/body reads cannot complete.

The length maximum is the actual one-byte framing field, not an arbitrary larger
allocation. Each individual read is bounded. Missing/corrupt echo, invalid header,
short write, bad checksum and provider-extent violations have distinct failing
cases. Repeated empty reads time out under the supplied virtual clock.

The full checked-candidate run exercises the same legitimate stock-image source
sequence as the unchanged original. It is not a compatibility claim for other
ECU classes, other tuner programs or unreviewed commands.

## Regression coverage

Eight new tests cover:

- fragmented echo/header/body reads including empty reads;
- the original corrupted-echo acceptance and checked-candidate rejection;
- the original two-byte/negative-length acceptance and candidate rejection;
- absent echo, truncated header/body and absent response timeouts;
- original retry success/exhaustion and flush-per-attempt behavior;
- valid response types, the actual four-byte response, bad checksum and short write;
- bounded policies, violated read-provider extents and source-identity rejection;
- saved full-source replay evidence for **both** transport owners, including final
  image equality and matching target events.

Historical source behavior is preserved as evidence rather than silently fixed.
The candidate is a separately named executable proposal. Neither invokes a real
serial port or modifies downloaded source files.

## Artifacts and measurements

Under `experiments/tuning-installers/`:

- `a01_host_transport.py`
- `test_a01_host_transport.py`
- `a01-host-transport-evidence.json`, SHA256
  `a6f0b10336bb2c357d7470ca53faa8ddb609261d13b932b22541950a6a456df9`
- `a01-host-checked-evidence.json`, SHA256
  `fa8f7e28ef9a2429f9cd4cc84e5913bdd11a7999fdefc2c7fd8073e44fe140a5`

All **168 Honda/A01 tests across 17 modules passed**: 346.199 s wall,
345.948 s child user CPU, 0.180 s child system CPU, peak child RSS **87,636 KiB**.
The preceding 160-test run was 234.240 s / 88,844 KiB. This adds two complete
programming replays, so these are not equal-workload performance comparisons.
No speed or memory improvement is claimed. Generation of the two new evidence
files separately took 56.051 s and 55.475 s. Agent-token cost, cold build,
physical timings and OS-driver cost remain unmeasured.

The seven fast byte-boundary tests also passed independently (0.222 s). New Python
modules compile and incremental `git diff --check` passes. The earlier full
multi-family discovery failures and missing Node dependency are not resolved or
reclassified by this Honda-only test run.

From the experiments directory:

```sh
python3 a01_host_transport.py > /tmp/a01-host-transport-evidence.json
cmp a01-host-transport-evidence.json /tmp/a01-host-transport-evidence.json
python3 - <<'PY'
import json
from a01_host_transport import audit
from honda_writer_audit import inputs
print(json.dumps(audit(*inputs(), checked=True), indent=2))
PY
python3 -m unittest test_a01_host_transport -q
```

For the complete Honda suite, select every `test_a01_*.py` and `test_honda_*.py`
module as described in the unified report.

## Updated closure boundary

The host raw-read/source-transport bypass is now closed **within the offline
model**, and a stricter candidate is exercised end-to-end. The remaining external
boundaries are device-accurate MMIO/interrupt timing, complete reset/application
startup, real USB-driver behavior and physical ECU operation/recovery. Those
outcomes are not made known by success of either in-memory transport.
