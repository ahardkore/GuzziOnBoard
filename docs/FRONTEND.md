# Front end

The page in `web/` is served three ways, and the differences between them are
the whole of this document:

| Loaded by | Backend | What is different |
| --- | --- | --- |
| `guzzionboard` / the desktop app | this process | `<body data-backend="live">`, demo scripts removed, API token if needed |
| GitHub Pages | `web/demo-api.js` + `web/demo-lab.js` | no Python at all; the demo answers `/api` in the tab |
| a screenshot / docs | — | nothing; the page is plain files |

## There is no build step

`web/index.html` loads classic `<script>` files in order; there is no bundler,
no transpiler, no `node_modules` in the runtime path. That is deliberate: the
application has to be auditable and runnable from a checkout, offline, on a
machine in a workshop. A file that is checked in is the file that runs.

Consequences worth knowing:

* A syntax error in one file breaks the page that loads it. `node --check` runs
  over every `web/*.js` in CI, and `tests/test_web_sources.py` fails if a script
  file is not reachable from `index.html`.
* Global names are shared (`window.GUZZI_*`, panel objects). A new global must
  not collide; the suite checks for that.
* Keep the module boundaries: `app.js` is the shell and the API client,
  `workshop.js` the workshop panels, `help-module.js` the in-app help,
  `desktop-bridge.js` the desktop token shim, `demo-api.js`/`demo-lab.js` the
  hosted-demo stand-ins. Feature modules are self-contained and registered by
  `index.html`.

## How the live page is marked

`server.py:mark_live_backend()` rewrites the body tag to
`<body data-backend="live">` and removes the two demo `<script>` tags. Both demo
files stand down when they see the marker, so removing them saves ~380 KiB per
live load without changing behaviour; the marker stays because other code reads
it and because a page that says which backend it is talking to is easier to
debug.

`mark_desktop()` then adds the desktop bridge. Nothing else about the page
changes between the console and the desktop shell.

## Security headers

Every response carries `X-Frame-Options: DENY`, a CSP with
`frame-ancestors 'none'`, `Referrer-Policy: no-referrer` and
`X-Content-Type-Options: nosniff` (see `SECURITY_HEADERS` in `server.py`).

The Origin check in `http_policy.py` stops a foreign page from *calling* the
API. It cannot stop clickjacking, because a framed page makes same-origin calls
and looks legitimate. Since this page can pulse actuators and clear faults, it
must not be embeddable anywhere — including in another page on the same
workstation.

The CSP deliberately does not restrict `script-src`: the page uses inline
handlers in a few places. Tightening it is a separate change, and it needs a
test that the whole UI still works under the stricter policy.

## Static caching

Assets are served with `Cache-Control: no-cache` plus a weak `ETag` and
`Last-Modified`, so a reload revalidates (one `304` per file) instead of
refetching ~1.5 MiB. Responses above 1 KiB are gzipped when the client offers
it, which takes `app.js` from ~390 KiB to ~100 KiB. `index.html` is never
cached: it is the file that carries the backend marker and the token bridge.

## The bench token (non-loopback binds)

A loopback bind has no token. A non-loopback bind always has one
(`--token`, `GOB_TOKEN`, or minted per launch) and every `/api/` call must carry
it as `X-GuzziOnBoard-Token` or `?token=`. The start-up banner prints
`http://<host>:<port>/?token=<value>`.

The page picks the token up from that URL with an inlined script
(`TOKEN_BRIDGE_SCRIPT` in `server.py`), which:

* stores it in `sessionStorage` for the tab,
* rewrites the address bar without it, so it does not reach history,
  a bookmark or a screenshot,
* adds the header to every `fetch('/api/…')`,
* appends it to `navigator.sendBeacon` URLs (beacons cannot carry headers).

Because it is inlined ahead of the app scripts, no request can be issued before
the patch exists. In the desktop shell the same job is done by
`web/desktop-bridge.js`, which the shell injects with its own token.

## CSV exports

`web/app.js:csvEscapeCell` mirrors `guzzionboard/csvsafe.py`: a cell that starts
with `=`, `+`, `-`, `@`, TAB or CR is prefixed with an apostrophe (a leading
sign that is part of a number is left alone), then quoted and escaped as usual.
Channel names, fault text and values can come from a third-party XDF or a
decoder table, and a spreadsheet executes a cell that looks like a formula —
including `=HYPERLINK`, `=WEBSERVICE` and DDE. The two implementations are
kept in step by `tests/test_http_hardening.py`.

## Checking a change by hand

```sh
node --check web/app.js                       # every file, in CI too
python -m guzzionboard --port 8000           # live backend, loopback
python -m http.server -d web 8001            # hosted-demo path
```

In the hosted-demo path, open `http://127.0.0.1:8001/` and the demo answers the
API from the tab. Anything it does not simulate must say so: a demo route that
silently pretends is worse than a refusal (`501 demo_local_only`).

## How the chrome stays out of the way

The shell is dense by design, but a few rules keep it readable
(`tests/browser/ux-polish.spec.mjs` pins them):

* **Disclosures fold; they never disappear.** The hosted-demo banner states
  the virtual boundary on one always-visible line; the full text sits behind
  a labelled toggle whose state is remembered in `localStorage`
  (`guzzionboard.demoBanner`). Per-view simulation notes keep their bold
  headline and fold the long tail the same way (`GUZZI_DEMO.ui.foldNote`,
  shared by `demo-api.js` and `demo-lab.js`). The full text stays in the DOM.
* **Inert views say what is missing.** Overview, Live data, Fault codes,
  Service actions and Guided tests carry a `.connect-gate` strip while no
  session is open, with one button back to the Garage. `refreshStatus()`
  hides every strip the moment a session opens.
* **Long lists cap with an explicit toggle.** The Tools quick-jump renders
  two rows of chips plus a "Show all N tools" button; short filtered lists
  render in full. There is no clipped inner scrollbar.
* **Context survives scrolling.** The `.topbar` is sticky on desktop, jump
  targets carry `scroll-margin-top`, and a back-to-top control appears only
  after real scrolling (workbench on desktop, page on narrow layouts).
* **Narrow layouts spend less chrome.** Under 960px the menubar drops the
  app name, carets, preset summary and external links; the perspective tabs
  scroll on one row; the sidebar brand hides. Navigation itself never hides.

## Related

* [HTTP API](API.md) — what the page talks to.
* [Desktop application](DESKTOP.md) — the shell, its bridge and its token.
* [Help module](HELP_MODULE.md) — the in-app help content.
