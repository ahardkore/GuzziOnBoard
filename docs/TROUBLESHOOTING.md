# Troubleshooting

Symptom first, cause second, fix third. Every entry here corresponds to a
failure that has actually happened or that the code goes out of its way to
prevent; if a symptom is missing, the fix is to add it when you hit it.

## The page is blank or answers 404, but `/api/status` works

The wheel does not contain the UI. `web/` lives at the repository root (it is
also the GitHub Pages site) and is copied into the installed package at build
time by `setup.py`. If that hook did not run — an old wheel, a hand-rolled
`sdist`, an editable install of a moved checkout — the API is complete and the
page is missing.

```sh
python -c "from guzzionboard.resources import web_root; print(web_root())"
```

That path must exist and contain `index.html`. Reinstall from a current wheel
(`pip install --force-reinstall guzzionboard*.whl`); the `wheel` job in CI builds
one and runs `--selftest` against it precisely so this cannot ship.

## `403` with `code: "guard"`

The request policy refused the call. Three causes, in order of likelihood:

| Message | Cause | Fix |
| --- | --- | --- |
| `this launch's session token is missing or wrong` | You bound a non-loopback address, so the API requires the token | Open the URL the banner printed (`…?token=…`); or pass `--token` |
| `this page is on another origin` | `Origin` did not match `Host` | Use the address the server printed; do not reach it through a tunnel/proxy that rewrites `Origin` |
| `unexpected Host header` | A loopback bind was addressed by name | Use `127.0.0.1`/`localhost`, or `--host 0.0.0.0` deliberately |

A `403` is never a network problem: the guard answers before any ECU code runs.

## A session is missing from the list

Look at the API answer, not the directory:

```sh
curl -s http://127.0.0.1:8000/api/sessions | python -m json.tool | head -40
```

* A session with `partial: true` and `corrupt_lines: > 0` is listed and readable.
  Its tail was torn (power loss, killed process, full disk) and the intact part
  is served with a warning. Nothing is repaired automatically — see
  [Session files](SESSION_FILES.md) for the recovery recipe.
* An empty list on a machine that should have recordings: check `GOB_HOME` /
  `GUZZIONBOARD_HOME`. The default is `~/.guzzionboard/sessions`, and setting a
  data-root override in one shell and not another is the usual explanation.
* Recordings older than 90 days or beyond the newest 200 are pruned at session
  start by design.

## `HEAD /api/…` answers `405`

It is supposed to. `HEAD` is sent by prefetchers, monitoring probes, antivirus
link scanners and browser extensions; it must not perform a poll. Use `GET` if
you want an answer. Static files still answer `HEAD` normally.

## A reload re-downloads everything / the page is slow on first load

Check the response headers for `ETag` and `Content-Encoding: gzip`. A proxy that
strips `Accept-Encoding`, or a client that sends `If-None-Match` with a mangled
value, defeats both. `Cache-Control: no-cache` is correct for this app — the
files are expected to change between runs, and revalidating is one `304`.

## Python says `Refused to connect` / the port is in use

Another copy is running, often a desktop shell left open. `--port 0` picks a
free port and prints it; the desktop app does this automatically and records the
port in its log.

## `ModuleNotFoundError: No module named 'can'`

Physical CAN needs the optional `python-can` dependency; the protocol modules
and their tests do not. Install the extra:

```sh
pip install 'guzzionboard[can]'
```

The two virtual-bus end-to-end tests skip (not fail) without it.

## `--selftest` fails

It names the check that failed and what it expected. The checks are the things
that can be broken by packaging rather than code: the page is served, a session
can be selected and connected, identification answers, live data keeps raw
bytes, an export lands inside the export folder, and a directory name in a
filename is stripped rather than followed. A failure in the first two is almost
always the missing `web/` described above.

## The CSV looks wrong in Excel

Values are exported with units in the second row and the raw bytes beside each
value (that is the evidence). Text cells that begin with `=`, `+`, `-` or `@`
are prefixed with an apostrophe so a spreadsheet cannot execute them — if you
see a leading `'`, the cell was one of those. See
[Format tools](FORMAT_TOOLS.md).

## The page works, but nothing answers on the bike

That is the point of the app rather than a fault: simulator mode is the default
and no serial port is opened until you select an adapter and connect. The
connect refusal names the missing precondition (checklist, adapter, mode,
capability). [User workflows](USER_WORKFLOWS.md) walks the order that works.

## Related

* [HTTP API](API.md) — the error contract in full.
* [Desktop application](DESKTOP.md) — logs and the self-test.
* [Session files](SESSION_FILES.md) — the recording format and recovery.
