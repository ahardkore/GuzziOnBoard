# Session files

A session is one newline-delimited JSON file per connection, written by
`guzzionboard/sessionlog.py` and read back by the sessions, replay, compare and
export routes. This page documents the format, what the app does with a damaged
file, and how to recover one.

Records live in the session directory (`~/.guzzionboard/sessions` by default,
`GOB_HOME`/`GUZZIONBOARD_HOME` moves the whole data root). The name is
`YYYYMMDD-HHMMSS-<session id>.jsonl`, so a directory listing sorts by time.

## Format

One JSON object per line, appended and flushed as the session runs. Every
record has `t` (Unix seconds, four decimals) and `kind`:

| `kind` | Written by | Carries |
| --- | --- | --- |
| `session_start` | `SessionLog` constructor | `meta` (`ecu`, `transport`, `mode`, …) and `id` |
| `frame` | the transport wrapper | `dir` (`tx`/`rx`) and `hex` (space-separated bytes, as sent) |
| `sample` | each decoded poll | `key`, `lid` (the ECU's local identifier), `raw` (the exact bytes), `value`, `unit` |
| `action` | handlers and services | `name` and a `detail` object (identify, connect, export, …) |
| `safety` | `safety.py` | the decision record: mode, capability, confidence, verdict |
| `error` | any layer | `where` and `message` |
| `session_end` | `close()` | `counts` per kind |

Two properties matter more than the field names:

* **A value is never stored without its bytes.** `sample.value` is a decode of
  `sample.raw`; if a decoder is wrong, the recording can be replayed through a
  fixed one. That is what `/api/sessions/replay` does.
* **Nothing is rewritten.** The file is append-only for its whole life. Reading
  never edits a recording, not even to repair it.

## What happens to a damaged file

The failure that actually occurs on a real machine is a torn last line: the
laptop loses power, the process is killed, or the disk fills mid-write. The
application therefore has two readers:

* `SessionLog.read_tolerant(path) -> (events, corrupt_lines)` skips lines that
  are not a JSON object and counts them. This is what the sessions, events and
  replay routes use. A recording with a torn tail stays **listed** and stays
  **readable**; the API reports `partial: true` and the number of bad lines, and
  the UI says the file has unreadable lines rather than hiding the session.
* `SessionLog.read(path)` raises on the first bad line. It is used only where a
  partial answer would be wrong: session comparison and the confirmation path
  that turns a recording into evidence.

A blank line is not corruption. A line that parses to JSON but is not an object
(e.g. `[1,2,3]`) counts as corrupt, because every record in this format is an
object.

## Recovery

Nothing needs to be repaired to *read* a torn session: open it as usual and the
intact prefix is served with a warning.

If you want a clean file, copy it and drop the bad tail — do not edit the
original, and do not do it to a session you intend to submit as evidence:

```sh
python - <<'PY'
import json, pathlib
src = pathlib.Path("~/.guzzionboard/sessions/20260101-090000-abc.jsonl").expanduser()
dst = src.with_suffix(".clean.jsonl")
kept = dropped = 0
with src.open(encoding="utf-8", errors="replace") as fh, dst.open("w", encoding="utf-8") as out:
    for line in fh:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            dropped += 1
            continue
        if not isinstance(event, dict):
            dropped += 1
            continue
        out.write(json.dumps(event) + "\n")
        kept += 1
print(f"kept {kept} record(s), dropped {dropped}")
PY
```

## Retention

Sessions are large (raw frames per sample), so they expire: `prune()` runs at
session start and keeps the newest `MAX_SESSIONS` (200) files, deleting anything
older than `MAX_SESSION_AGE_DAYS` (90). The session currently being recorded is
never pruned, even if it is the oldest file in the directory.

## Related

* [HTTP API](API.md) — the routes that read these files.
* [Architecture](ARCHITECTURE.md) — where recording sits between transport and
  the API.
* [Physical validation](PHYSICAL_VALIDATION.md) — what a recording must contain
  before it counts as evidence.
