/* GuzziOnBoard — hosted demo, part two: the simulated workbench.
 * ===========================================================================
 *
 * ``demo-api.js`` answers the conversational half of the ``/api`` seam in the
 * browser: garage, connect, identify, live data, fault codes, service
 * actions. Everything else used to answer 501 "local workstation only",
 * because it touches files, serial ports or twenty-minute jobs.
 *
 * This file simulates that other half instead of refusing it:
 *
 *   * ECU memory — read, backup, validate, write and verify a *synthesised*
 *     flash image held in a virtual filesystem in this tab. A real 5AM read
 *     is about twenty minutes; here it is about three seconds, and the
 *     progress line says so while it runs.
 *   * Maps & tables — the bundled TunerPro XDFs are ordinary files in this
 *     repository, so the browser fetches them and parses them with a port of
 *     ``guzzionboard/maps.py``. The dump they are rendered against is the
 *     synthesised image: the *definitions* are real, the *calibration* is
 *     invented and is labelled as such everywhere it is shown.
 *   * Sessions — recording, replay, CSV export and comparison, over sessions
 *     this page records in memory (plus two canned ones so the view has
 *     something to compare on a fresh load).
 *   * Reports — the same text report the Python workstation writes.
 *   * Guided tests — the real step lists from ``procedures.py`` with the
 *     observation windows time-compressed against the simulated engine.
 *   * Tools — gearing, Zeitronix→DIF, the bench RPM WAV generator, and the
 *     CAN/K-Line capture analysers with preloaded sample logs.
 *   * Connector setup — an explicitly virtual K-Line adapter and FTDI latency
 *     control make the pre-flight workflow runnable without exposing hardware.
 *   * Comms quality — the drop/corrupt/pending/latency sliders now actually
 *     spoil the reads, at the API seam rather than on a wire.
 *
 * The boundary stays simple: the hosted page never requests a real serial,
 * USB, CAN, or local-filesystem handle. All of those surfaces use labelled
 * in-tab fixtures; the installed application owns actual hardware and files.
 *
 * A simulation that is announced is a demonstration; one that is not is a
 * lie. Every payload below carries ``simulated: true`` and a note, and the
 * UI is decorated to match.
 */
(function () {
  'use strict';

  var D = window.GUZZI_DEMO;
  if (!D) return;                       // live backend: demo-api stood down
  var H = D.helpers;
  var WS = D.state;
  var httpError = H.httpError;
  var clamp = H.clamp;
  var epoch = H.epoch;
  var mono = H.mono;
  var data = H.data;

  var SIM = 'Simulated in your browser — no motorcycle, no serial port and '
    + 'no files were involved.';

  function bad(message, extra) {
    return httpError(400, message, 'bad_request', extra);
  }

  /* Python's round() is half-to-even, and the rendered tables are compared
   * against the Python original in the test harness, so match it. */
  function round(value, digits) {
    var f = Math.pow(10, digits || 0);
    var scaled = value * f;
    var rounded = Math.round(scaled);
    if (Math.abs(scaled - Math.trunc(scaled)) === 0.5) {
      rounded = 2 * Math.round(scaled / 2);
    }
    return rounded / f;
  }

  function pad(text, width) {
    text = String(text);
    while (text.length < width) text += ' ';
    return text;
  }

  var rand = H.rng(20261006);

  /* ======================================================================
   * 1. Digests
   * ======================================================================
   * An image description carries md5 and sha256 because the workstation's
   * does. Computing them here (rather than omitting them, or inventing
   * them) keeps the demo's output comparable with the real tool's: the same
   * bytes give the same digests on both sides.
   */

  function md5(bytes) {
    var S = [7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
      5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
      4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
      6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21];
    var K = new Int32Array(64);
    for (var ki = 0; ki < 64; ki++) {
      K[ki] = (Math.floor(Math.abs(Math.sin(ki + 1)) * 4294967296)) | 0;
    }
    var a0 = 0x67452301, b0 = 0xefcdab89, c0 = 0x98badcfe, d0 = 0x10325476;
    var length = bytes.length;
    var padded = new Uint8Array(((length + 8 >> 6) + 1) << 6);
    padded.set(bytes);
    padded[length] = 0x80;
    var bitsLo = (length << 3) >>> 0;
    var bitsHi = Math.floor(length / 536870912);
    var tail = padded.length - 8;
    padded[tail] = bitsLo & 0xFF;
    padded[tail + 1] = (bitsLo >>> 8) & 0xFF;
    padded[tail + 2] = (bitsLo >>> 16) & 0xFF;
    padded[tail + 3] = (bitsLo >>> 24) & 0xFF;
    padded[tail + 4] = bitsHi & 0xFF;

    var M = new Int32Array(16);
    for (var off = 0; off < padded.length; off += 64) {
      for (var j = 0; j < 16; j++) {
        M[j] = padded[off + j * 4] | (padded[off + j * 4 + 1] << 8)
          | (padded[off + j * 4 + 2] << 16) | (padded[off + j * 4 + 3] << 24);
      }
      var A = a0, B = b0, C = c0, Dd = d0;
      for (var i = 0; i < 64; i++) {
        var F, g;
        if (i < 16) { F = (B & C) | (~B & Dd); g = i; }
        else if (i < 32) { F = (Dd & B) | (~Dd & C); g = (5 * i + 1) % 16; }
        else if (i < 48) { F = B ^ C ^ Dd; g = (3 * i + 5) % 16; }
        else { F = C ^ (B | ~Dd); g = (7 * i) % 16; }
        F = (F + A + K[i] + M[g]) | 0;
        A = Dd; Dd = C; C = B;
        B = (B + ((F << S[i]) | (F >>> (32 - S[i])))) | 0;
      }
      a0 = (a0 + A) | 0; b0 = (b0 + B) | 0;
      c0 = (c0 + C) | 0; d0 = (d0 + Dd) | 0;
    }
    return [a0, b0, c0, d0].map(function (word) {
      var out = '';
      for (var n = 0; n < 4; n++) {
        out += ('0' + ((word >>> (n * 8)) & 0xFF).toString(16)).slice(-2);
      }
      return out;
    }).join('');
  }

  function sha256(bytes) {
    var K = [
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
      0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
      0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
      0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
      0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
      0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
      0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
      0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
      0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
      0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
    var h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
      0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var length = bytes.length;
    var padded = new Uint8Array((((length + 8) >> 6) + 1) << 6);
    padded.set(bytes);
    padded[length] = 0x80;
    var bits = length * 8;
    var view = new DataView(padded.buffer);
    view.setUint32(padded.length - 8, Math.floor(bits / 4294967296));
    view.setUint32(padded.length - 4, bits >>> 0);

    var w = new Int32Array(64);
    for (var off = 0; off < padded.length; off += 64) {
      for (var i = 0; i < 16; i++) w[i] = view.getInt32(off + i * 4);
      for (i = 16; i < 64; i++) {
        var x = w[i - 15], y = w[i - 2];
        var s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
        var s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) | 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3];
      var e = h[4], f = h[5], g = h[6], hh = h[7];
      for (i = 0; i < 64; i++) {
        var S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        var ch = (e & f) ^ (~e & g);
        var t1 = (hh + S1 + ch + K[i] + w[i]) | 0;
        var S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2 = (S0 + maj) | 0;
        hh = g; g = f; f = e; e = (d + t1) | 0;
        d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h[0] = (h[0] + a) | 0; h[1] = (h[1] + b) | 0;
      h[2] = (h[2] + c) | 0; h[3] = (h[3] + d) | 0;
      h[4] = (h[4] + e) | 0; h[5] = (h[5] + f) | 0;
      h[6] = (h[6] + g) | 0; h[7] = (h[7] + hh) | 0;
    }
    return h.map(function (word) {
      return ('00000000' + (word >>> 0).toString(16)).slice(-8);
    }).join('');
  }

  /* ======================================================================
   * 2. Firmware arithmetic — a port of guzzionboard/firmware.py
   * ====================================================================== */

  var VECTOR_MARKER = 0xFA;
  var VECTOR_ENTRY_LEN = 4;
  var HW_PATTERN = /IAW[0-9A-Z]{2,5}HW([0-9]{3})/g;

  function checksums(bytes) {
    var sum = 0;
    for (var i = 0; i < bytes.length; i++) sum += bytes[i];
    var wordBe = 0, wordLe = 0;
    for (i = 0; i + 1 < bytes.length; i += 2) {
      wordBe += (bytes[i] << 8) | bytes[i + 1];
      wordLe += (bytes[i + 1] << 8) | bytes[i];
    }
    if (bytes.length % 2) {
      wordBe += bytes[bytes.length - 1] << 8;
      wordLe += bytes[bytes.length - 1];
    }
    return {
      length: bytes.length,
      sum16: sum & 0xFFFF,
      sum32: sum >>> 0 & 0xFFFFFFFF,
      word_sum16_be: wordBe & 0xFFFF,
      word_sum16_le: wordLe & 0xFFFF,
      md5: md5(bytes),
      sha256: sha256(bytes),
    };
  }

  function looksLikeVectorTable(bytes, entries) {
    entries = entries || 16;
    if (bytes.length < entries * VECTOR_ENTRY_LEN) return false;
    for (var i = 0; i < entries; i++) {
      if (bytes[i * VECTOR_ENTRY_LEN] !== VECTOR_MARKER) return false;
    }
    return true;
  }

  function isBlank(bytes) {
    if (!bytes.length) return true;
    var first = bytes[0];
    if (first !== 0x00 && first !== 0xFF) return false;
    for (var i = 1; i < bytes.length; i++) if (bytes[i] !== first) return false;
    return true;
  }

  function entropyEstimate(bytes, sample) {
    sample = sample || 65536;
    var n = Math.min(sample, bytes.length);
    if (!n) return 0;
    var counts = new Uint32Array(256);
    for (var i = 0; i < n; i++) counts[bytes[i]]++;
    var total = 0;
    for (i = 0; i < 256; i++) {
      if (!counts[i]) continue;
      var p = counts[i] / n;
      total -= p * Math.log2(p);
    }
    return total;
  }

  function asciiOf(bytes) {
    var out = '';
    for (var i = 0; i < bytes.length; i++) {
      out += String.fromCharCode(bytes[i]);
    }
    return out;
  }

  function hardwareStrings(bytes) {
    var text = asciiOf(bytes);
    var found = {};
    var match;
    HW_PATTERN.lastIndex = 0;
    while ((match = HW_PATTERN.exec(text)) !== null) found[match[0]] = true;
    return Object.keys(found).sort();
  }

  function hardwareFamily(hardware) {
    var m = /HW([0-9])/.exec(String(hardware || ''));
    return m ? m[1] : '';
  }

  /* ======================================================================
   * 3. The virtual filesystem
   * ======================================================================
   * Paths look like the ones the workstation writes so the UI, the report
   * and the copy/paste instructions all read the same — but nothing leaves
   * this tab, and the prefix says so.
   */

  var IMAGE_DIR = '/browser-demo/.guzzionboard/images/';
  var FS = {};                 // path -> { bytes, meta }

  function stamp(when) {
    var d = new Date((when || epoch()) * 1000);
    var two = function (n) { return ('0' + n).slice(-2); };
    return String(d.getFullYear()) + two(d.getMonth() + 1) + two(d.getDate())
      + '-' + two(d.getHours()) + two(d.getMinutes()) + two(d.getSeconds());
  }

  function timeText(when) {
    var d = new Date((when || epoch()) * 1000);
    var two = function (n) { return ('0' + n).slice(-2); };
    return d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate())
      + ' ' + two(d.getHours()) + ':' + two(d.getMinutes()) + ':' + two(d.getSeconds());
  }

  function saveImage(path, image) {
    FS[path] = image;
    image.path = path;
    return path;
  }

  function describeImage(image) {
    return {
      ecu_id: image.ecu_id,
      region: image.region,
      source: image.source,
      path: image.path,
      read_at: image.read_at,
      read_at_text: timeText(image.read_at),
      identity: image.identity,
      checksums: checksums(image.bytes),
      hardware_strings: hardwareStrings(image.bytes),
      vector_table: looksLikeVectorTable(image.bytes),
      entropy: round(entropyEstimate(image.bytes), 2),
      blank: isBlank(image.bytes),
      meta: image.meta || {},
      simulated: true,
      simulation_note: 'Synthesised in the browser: a plausible image, not a '
        + 'dump of any real ECU. Digests and checksums are computed over the '
        + 'bytes that are actually here, so they are true of this image.',
    };
  }

  /* ======================================================================
   * 4. XML and TunerPro XDF — a port of guzzionboard/maps.py
   * ======================================================================
   * The bundled XDFs are published by GitHub Pages like any other file in
   * the repository, so the browser can fetch the real definition and parse
   * it. A hand-rolled scanner is used instead of DOMParser so the same code
   * runs under the Node test harness.
   */

  var ENTITIES = {
    amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ',
  };

  function unescapeXml(text) {
    return String(text).replace(/&(#x?[0-9a-fA-F]+|[a-zA-Z]+);/g, function (all, body) {
      if (body.charAt(0) === '#') {
        var code = body.charAt(1) === 'x' || body.charAt(1) === 'X'
          ? parseInt(body.slice(2), 16) : parseInt(body.slice(1), 10);
        return isNaN(code) ? all : String.fromCharCode(code);
      }
      return ENTITIES[body.toLowerCase()] !== undefined
        ? ENTITIES[body.toLowerCase()] : all;
    });
  }

  function parseXml(text) {
    if (typeof text !== 'string' || text.length > 8 * 1024 * 1024) {
      throw new Error('XDF exceeds the 8 MiB definition limit or is not text');
    }
    if (/<!\s*(?:DOCTYPE|ENTITY)\b/i.test(text)) {
      throw new Error('XDF DTD and entity declarations are not supported');
    }
    var root = { tag: '#root', attrs: {}, children: [], text: '' };
    var stack = [root];
    var nodeCount = 0;
    var i = 0;
    var attrRe = /([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*("([^"]*)"|'([^']*)')/g;
    while (i < text.length) {
      var lt = text.indexOf('<', i);
      if (lt < 0) {
        if (text.slice(i).trim()) throw new Error('not valid XDF/XML: trailing text');
        break;
      }
      if (lt > i) {
        var chunk = text.slice(i, lt);
        if (chunk.trim()) stack[stack.length - 1].text += unescapeXml(chunk);
      }
      if (text.substr(lt, 4) === '<!--') {
        i = text.indexOf('-->', lt);
        if (i < 0) throw new Error('not valid XDF/XML: unclosed comment');
        i += 3;
        continue;
      }
      if (text.substr(lt, 9) === '<![CDATA[') {
        var cend = text.indexOf(']]>', lt);
        if (cend < 0) throw new Error('not valid XDF/XML: unclosed CDATA');
        stack[stack.length - 1].text += text.slice(lt + 9, cend);
        i = cend + 3;
        continue;
      }
      if (text.charAt(lt + 1) === '?' || text.charAt(lt + 1) === '!') {
        i = text.indexOf('>', lt);
        if (i < 0) throw new Error('not valid XDF/XML: unclosed declaration');
        i += 1;
        continue;
      }
      var gt = text.indexOf('>', lt);
      if (gt < 0) throw new Error('not valid XDF/XML: unclosed tag');
      var inner = text.slice(lt + 1, gt);
      i = gt + 1;
      if (inner.charAt(0) === '/') {
        if (stack.length <= 1 || inner.slice(1).trim() !== stack[stack.length - 1].tag) {
          throw new Error('not valid XDF/XML: mismatched closing tag');
        }
        stack.pop();
        continue;
      }
      var selfClosing = inner.charAt(inner.length - 1) === '/';
      if (selfClosing) inner = inner.slice(0, -1);
      var space = inner.search(/\s/);
      var tag = space < 0 ? inner : inner.slice(0, space);
      nodeCount++;
      if (nodeCount > 100000 || stack.length > 64) throw new Error('XDF XML structure exceeds supported limits');
      var node = { tag: tag, attrs: {}, children: [], text: '' };
      if (space >= 0) {
        var rest = inner.slice(space);
        attrRe.lastIndex = 0;
        var m;
        while ((m = attrRe.exec(rest)) !== null) {
          node.attrs[m[1]] = unescapeXml(m[3] !== undefined ? m[3] : m[4]);
        }
      }
      stack[stack.length - 1].children.push(node);
      if (!selfClosing) stack.push(node);
    }
    if (stack.length !== 1 || root.children.length !== 1 || root.text.trim()) {
      throw new Error('not valid XDF/XML: missing closing tag or invalid root');
    }
    return root.children[0];
  }

  function kids(node, tag) {
    return (node.children || []).filter(function (c) { return c.tag === tag; });
  }
  function kid(node, tag) {
    var found = kids(node, tag);
    return found.length ? found[0] : null;
  }
  function kidText(node, tag) {
    var found = kid(node, tag);
    return found ? found.text : '';
  }
  function intOf(text, fallback) {
    if (text === null || text === undefined || text === '') return fallback || 0;
    var clean = String(text).trim();
    var value = /^[-+]?0[xX]/.test(clean) ? parseInt(clean, 16) : parseInt(clean, 10);
    return isNaN(value) ? (fallback || 0) : value;
  }

  /* An address pointed outside the image. Kept distinguishable from a
   * definition or equation defect so the renderer does not answer an equation
   * fault with address-base advice (maps.py: XdfRangeError). */
  function rangeError(message) {
    var error = new Error(message);
    error.range = true;
    return error;
  }

  var MATH_ALLOWED = /^[0-9A-Fa-fXx+\-*/().<> ]+$/;
  var THAT_CALL_RE = /\bTHAT\s*\(\s*([^;()]+)\s*;\s*ROW\s*\(\s*\)\s*;\s*COL\s*\(\s*\)\s*;\s*(TRUE|FALSE|0|1)\s*\)/gi;

  function shiftrMath(a, b) {
    var n = Math.round(Number(a)), s = Math.round(Number(b));
    if (!isFinite(n) || !isFinite(s) || s < 0 || s > 64) throw new Error('invalid shift');
    return Math.floor(n / Math.pow(2, s));
  }

  function shiftlMath(a, b) {
    var n = Math.round(Number(a)), s = Math.round(Number(b));
    if (!isFinite(n) || !isFinite(s) || s < 0 || s > 64) throw new Error('invalid shift');
    return n * Math.pow(2, s);
  }

  function compileMath(equation) {
    var text = String(equation || 'X').trim() || 'X';
    if (text === 'X' || text === 'x') return function (x) { return Number(x); };
    if (text.length > 256 || !MATH_ALLOWED.test(text) || text.indexOf('**') >= 0 || text.indexOf('//') >= 0) {
      throw new Error('unsupported equation ' + JSON.stringify(text));
    }
    // Reject bare '<' or '>' (only '<<' and '>>' are allowed).
    for (var idx = 0; idx < text.length; idx++) {
      var ch = text.charAt(idx);
      if (ch === '<' || ch === '>') {
        if (text.charAt(idx + 1) === ch && text.charAt(idx + 2) !== ch) {
          idx += 1;
        } else {
          throw new Error('unsupported equation ' + JSON.stringify(text));
        }
      }
    }
    // Convert valid 0x... hex literals to decimal and reject invalid identifiers.
    var prepared = text.replace(/\b0[xX]([0-9A-Fa-f]*)\b/g, function (all, digits) {
      if (!digits) throw new Error('unsupported equation ' + JSON.stringify(text));
      return String(parseInt(digits, 16));
    });
    var idents = prepared.match(/[A-Za-z_][A-Za-z0-9_]*/g) || [];
    for (var j = 0; j < idents.length; j++) {
      if (idents[j] !== 'X' && idents[j] !== 'x') {
        throw new Error('unsupported equation ' + JSON.stringify(text));
      }
    }
    var body = prepared.replace(/\b[Xx]\b/g, '(X)');
    // Rewrite top-level / parenthesized << and >> into shiftlMath / shiftrMath
    // when shifts are used so values > 31 bits match Python integer semantics.
    if (body.indexOf('<<') >= 0 || body.indexOf('>>') >= 0) {
      return function (x) {
        var val = evalMathShiftAware(body, Number(x), text);
        if (typeof val !== 'number' || !isFinite(val)) {
          throw new Error('equation ' + text + ' failed on ' + x);
        }
        return val;
      };
    }
    var fn;
    try {
      fn = new Function('X', 'return (' + body + ');');  // eslint-disable-line no-new-func
    } catch (_) {
      throw new Error('unsupported equation ' + JSON.stringify(text));
    }
    return function (x) {
      var value = fn(Number(x));
      if (typeof value !== 'number' || !isFinite(value)) {
        throw new Error('equation ' + text + ' failed on ' + x);
      }
      return value;
    };
  }

  function evalMathShiftAware(expr, xVal, origText) {
    // Recursive-descent arithmetic evaluator matching Python operator precedence:
    // shift (<<, >>) < add/sub (+, -) < mul/div (*, /) < unary (+, -).
    var tokens = [];
    var i = 0;
    while (i < expr.length) {
      var c = expr.charAt(i);
      if (c === ' ') { i++; continue; }
      if (c === '(' || c === ')' || c === '+' || c === '-' || c === '*' || c === '/') {
        tokens.push(c); i++; continue;
      }
      if ((c === '<' || c === '>') && expr.charAt(i + 1) === c) {
        tokens.push(c + c); i += 2; continue;
      }
      if (c === 'X') { tokens.push({ num: xVal }); i++; continue; }
      var m = /^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)/.exec(expr.slice(i));
      if (!m) throw new Error('unsupported equation ' + JSON.stringify(origText));
      tokens.push({ num: Number(m[0]) });
      i += m[0].length;
    }
    var pos = 0;
    function parseShift() {
      var left = parseAdd();
      while (pos < tokens.length && (tokens[pos] === '<<' || tokens[pos] === '>>')) {
        var op = tokens[pos++];
        var right = parseAdd();
        left = op === '<<' ? shiftlMath(left, right) : shiftrMath(left, right);
      }
      return left;
    }
    function parseAdd() {
      var left = parseMul();
      while (pos < tokens.length && (tokens[pos] === '+' || tokens[pos] === '-')) {
        var op = tokens[pos++];
        var right = parseMul();
        left = op === '+' ? left + right : left - right;
      }
      return left;
    }
    function parseMul() {
      var left = parseUnary();
      while (pos < tokens.length && (tokens[pos] === '*' || tokens[pos] === '/')) {
        var op = tokens[pos++];
        var right = parseUnary();
        if (op === '/' && right === 0) throw new Error('division by zero');
        left = op === '*' ? left * right : left / right;
      }
      return left;
    }
    function parseUnary() {
      if (tokens[pos] === '+') { pos++; return +parseUnary(); }
      if (tokens[pos] === '-') { pos++; return -parseUnary(); }
      if (tokens[pos] === '(') {
        pos++;
        var inner = parseShift();
        if (tokens[pos] !== ')') throw new Error('unbalanced parens');
        pos++;
        return inner;
      }
      var tok = tokens[pos++];
      if (!tok || typeof tok.num !== 'number') throw new Error('unexpected token');
      return tok.num;
    }
    var out = parseShift();
    if (pos !== tokens.length) throw new Error('trailing tokens');
    return out;
  }

  /* Python's "%g": six significant digits, half-to-even, and an exponent
   * only outside 1e-5 .. 1e6. JavaScript's toPrecision rounds half away
   * from zero, which puts 11438.25 one tenth above where Python puts it. */
  function gFormat(value) {
    if (value === 0) return '0';
    var exp = Math.floor(Math.log10(Math.abs(value)));
    var rounded = round(value, 5 - exp);
    if (rounded !== 0) {
      var settled = Math.floor(Math.log10(Math.abs(rounded)));
      if (settled !== exp) {                 // rounding carried into a new decade
        exp = settled;
        rounded = round(value, 5 - exp);
      }
    }
    if (exp < -4 || exp >= 6) {
      var mantissa = String(+(rounded / Math.pow(10, exp)).toFixed(5));
      var magnitude = Math.abs(exp);
      return mantissa + 'e' + (exp < 0 ? '-' : '+')
        + (magnitude < 10 ? '0' + magnitude : String(magnitude));
    }
    return String(rounded);
  }

  function formatNumber(value) {
    if (Number.isInteger(value)) return String(value);
    return gFormat(value);
  }

  function parseEmbedded(node, signedDefault, floatDefault, sizeDefault) {
    /* TunerPro inherits <DEFAULTS datasizeinbits> when an item omits
     * mmedelementsizebits (maps.py: Embedded.parse size_default). */
    var sizeBits = intOf(node.attrs.mmedelementsizebits,
      sizeDefault === undefined ? 8 : sizeDefault);
    var hasFlags = node.attrs.mmedtypeflags !== undefined;
    var flags = hasFlags ? intOf(node.attrs.mmedtypeflags, 0) : null;
    if (flags !== null && (!Number.isSafeInteger(flags) || flags < 0 || (flags & ~0x10007) !== 0)) {
      throw new Error('unsupported embedded data flags (float/unknown encoding)');
    }
    var isFloat = hasFlags ? !!(flags & 0x10000) : !!floatDefault;
    if (isFloat) {
      if (sizeBits !== 32 && sizeBits !== 64) {
        throw new Error('unsupported float element size ' + sizeBits + ' bits');
      }
    } else if (sizeBits !== 8 && sizeBits !== 16 && sizeBits !== 32) {
      throw new Error('unsupported element size ' + sizeBits + ' bits');
    }
    return {
      address: intOf(node.attrs.mmedaddress, 0),
      size_bits: sizeBits,
      rows: Math.max(1, intOf(node.attrs.mmedrowcount, 1)),
      cols: Math.max(1, intOf(node.attrs.mmedcolcount, 1)),
      major_stride_bits: intOf(node.attrs.mmedmajorstridebits, 0),
      minor_stride_bits: intOf(node.attrs.mmedminorstridebits, 0),
      signed: isFloat ? true : (hasFlags ? !!(flags & 0x1) : !!signedDefault),
      little_endian: hasFlags ? !!(flags & 0x2) : null,
      column_major: hasFlags && !!(flags & 0x4),
      is_float: isFloat,
    };
  }

  function effectiveStridesBits(embedded) {
    var minor = embedded.minor_stride_bits;
    var major = embedded.major_stride_bits;
    if (embedded.rows === 1 && embedded.cols > 1 && minor === 0 && major > 0) {
      minor = major;
      major = 0;
    } else if (embedded.cols === 1 && embedded.rows > 1 && major === 0 && minor > 0) {
      major = minor;
      minor = 0;
    }
    var effMinor = minor || embedded.size_bits;
    var effMajor = major || (effMinor * embedded.cols);
    return { major: effMajor, minor: effMinor };
  }

  function validateEmbeddedLayout(embedded) {
    if (!Number.isSafeInteger(embedded.rows) || !Number.isSafeInteger(embedded.cols)
        || embedded.rows < 1 || embedded.cols < 1 || embedded.rows > 65536
        || embedded.cols > 65536 || embedded.rows * embedded.cols > 262144) {
      throw new Error('embedded dimensions exceed supported XDF limits');
    }
    [[embedded.major_stride_bits, embedded.rows > 1],
      [embedded.minor_stride_bits, embedded.cols > 1]].forEach(function (entry) {
      if (entry[1] && (entry[0] < 0 || entry[0] % 8)) {
        throw new Error('negative or non-byte-aligned embedded stride is not supported');
      }
    });
    if (embedded.rows === 1 && embedded.cols > 1 && embedded.minor_stride_bits === 0
        && embedded.major_stride_bits > 0 && embedded.major_stride_bits % 8) {
      throw new Error('negative or non-byte-aligned embedded stride is not supported');
    }
    if (embedded.cols === 1 && embedded.rows > 1 && embedded.major_stride_bits === 0
        && embedded.minor_stride_bits > 0 && embedded.minor_stride_bits % 8) {
      throw new Error('negative or non-byte-aligned embedded stride is not supported');
    }
    if (embedded.column_major && embedded.cols > 1 && (embedded.major_stride_bits > 0 || embedded.minor_stride_bits)) {
      throw new Error('column-major embedded data with explicit strides is not supported');
    }
  }

  function spanBits(embedded) {
    validateEmbeddedLayout(embedded);
    if (embedded.column_major && embedded.cols > 1) {
      return embedded.rows * embedded.cols * embedded.size_bits;
    }
    var strides = effectiveStridesBits(embedded);
    return (embedded.rows - 1) * strides.major + (embedded.cols - 1) * strides.minor
      + embedded.size_bits;
  }

  function embeddedPositions(embedded, offset) {
    validateEmbeddedLayout(embedded);
    var size = embedded.size_bits / 8;
    var colMajor = embedded.column_major && embedded.cols > 1;
    var strides = effectiveStridesBits(embedded);
    var minor = strides.minor / 8;
    var major = strides.major / 8;
    var out = [];
    for (var r = 0; r < embedded.rows; r++) {
      for (var c = 0; c < embedded.cols; c++) {
        out.push({ pos: offset + (colMajor
          ? (c * embedded.rows + r) * size : r * major + c * minor), size: size });
      }
    }
    return out;
  }

  function readEmbedded(embedded, bytes, offset, littleEndian) {
    if (embedded.little_endian !== null) littleEndian = embedded.little_endian;
    return embeddedPositions(embedded, offset).map(function (slot) {
      if (slot.pos < 0 || slot.pos + slot.size > bytes.length) {
        throw rangeError('data at 0x' + embedded.address.toString(16).toUpperCase()
          + ' falls outside the image');
      }
      if (embedded.is_float) {
        var buf = new ArrayBuffer(slot.size);
        var u8 = new Uint8Array(buf);
        for (var k = 0; k < slot.size; k++) u8[k] = bytes[slot.pos + k];
        var dv = new DataView(buf);
        var fval = slot.size === 4 ? dv.getFloat32(0, !!littleEndian) : dv.getFloat64(0, !!littleEndian);
        if (!isFinite(fval)) {
          throw new Error('non-finite IEEE-754 float at 0x' + embedded.address.toString(16).toUpperCase());
        }
        return fval;
      }
      var value = 0;
      for (var n = 0; n < slot.size; n++) {
        var byte = bytes[slot.pos + (littleEndian ? slot.size - 1 - n : n)];
        value = value * 256 + byte;
      }
      if (embedded.signed) {
        var limit = Math.pow(2, slot.size * 8 - 1);
        if (value >= limit) value -= limit * 2;
      }
      return value;
    });
  }

  function writeEmbedded(embedded, bytes, offset, littleEndian, raws) {
    if (embedded.little_endian !== null) littleEndian = embedded.little_endian;
    embeddedPositions(embedded, offset).forEach(function (slot, index) {
      if (slot.pos < 0 || slot.pos + slot.size > bytes.length) throw rangeError('embedded data falls outside the image');
      if (embedded.is_float) {
        var fval = Number(raws[index]);
        if (!isFinite(fval)) throw new Error('float value cannot be encoded');
        var buf = new ArrayBuffer(slot.size);
        var dv = new DataView(buf);
        if (slot.size === 4) dv.setFloat32(0, fval, !!littleEndian);
        else dv.setFloat64(0, fval, !!littleEndian);
        var u8 = new Uint8Array(buf);
        for (var k = 0; k < slot.size; k++) bytes[slot.pos + k] = u8[k];
        return;
      }
      var limit = Math.pow(2, slot.size * 8);
      var value = Math.round(raws[index]);
      if (embedded.signed && value < 0) value += limit;
      value = ((value % limit) + limit) % limit;
      for (var n = 0; n < slot.size; n++) {
        var shift = littleEndian ? n : slot.size - 1 - n;
        bytes[slot.pos + n] = Math.floor(value / Math.pow(256, shift)) & 0xFF;
      }
    });
  }

  function parseAxis(node, signedDefault, floatDefault, sizeDefault) {
    var count = Math.max(1, intOf(kidText(node, 'indexcount'), 1));
    if (!Number.isSafeInteger(count) || count > 65536) throw new Error('axis exceeds supported XDF limit');
    var labels = [];
    for (var i = 0; i < count; i++) labels.push('');
    kids(node, 'LABEL').forEach(function (label) {
      var index = intOf(label.attrs.index, 0);
      if (index >= 0 && index < count) {
        labels[index] = (label.attrs.value || '').trim();
      }
    });
    var embedded = null;
    var dataNode = kid(node, 'EMBEDDEDDATA');
    if (dataNode && dataNode.attrs.mmedaddress !== undefined) {
      embedded = parseEmbedded(dataNode, signedDefault, floatDefault, sizeDefault);
      embedded.rows = 1;
      embedded.cols = count;
      validateEmbeddedLayout(embedded);
    }
    // <embedinfo type="3" linkobjid="0x7FDD" />: this axis' labels are the
    // values of another item (a legend table holding the breakpoints).
    var infoNode = kid(node, 'embedinfo');
    var linkId = infoNode && infoNode.attrs.linkobjid
      ? String(infoNode.attrs.linkobjid).trim() : '';
    return {
      ident: node.attrs.id || '?',
      units: (kidText(node, 'units') || '').trim(),
      labels: labels,
      count: count,
      link_id: linkId,
      target: null,
      embedded: embedded,
      math: mathOf(node),
    };
  }

  function mathOf(node) {
    var math = kid(node, 'MATH');
    if (!math) return 'X';
    return (math.attrs.equation || 'X').trim();
  }

  /* Python's repr() for a plain string, so the "unsupported equation"
   * messages read identically in both implementations. */
  function pyRepr(text) {
    var body = String(text).replace(/\\/g, '\\\\');
    if (body.indexOf("'") >= 0 && body.indexOf('"') < 0) {
      return '"' + body + '"';
    }
    return "'" + body.replace(/'/g, "\\'") + "'";
  }

  function extractThatRefs(equation) {
    var refs = [];
    THAT_CALL_RE.lastIndex = 0;
    var m;
    while ((m = THAT_CALL_RE.exec(equation)) !== null) {
      var objRaw = m[1].trim();
      var num = intOf(objRaw, NaN);
      if (!Number.isInteger(num) || num < 0) {
        throw new Error('unsupported THAT() target ' + JSON.stringify(objRaw));
      }
      var flagTok = m[2].trim().toUpperCase();
      refs.push({
        ref_id: '0x' + num.toString(16),
        want_raw: flagTok === 'TRUE' || flagTok === '1',
      });
    }
    return refs;
  }

  function checkMath(node, what, allowThat) {
    var maths = kids(node, 'MATH');
    var equation = mathOf(node);
    var linked = maths.some(function (m) {
      return kids(m, 'VAR').some(function (v) { return v.attrs.type; });
    });
    if (maths.length > 1 || linked) {
      throw new Error(what + ': per-cell or address-linked equations are not supported');
    }
    var probeEq = equation;
    if (allowThat && /\bTHAT\s*\(/i.test(equation)) {
      probeEq = equation.replace(THAT_CALL_RE, '(0)');
      if (/\b(?:THAT|ROW|COL)\b/i.test(probeEq)) {
        throw new Error(what + ': ' + equationReason(node, equation));
      }
      try {
        extractThatRefs(equation);
      } catch (_) {
        throw new Error(what + ': ' + equationReason(node, equation));
      }
    }
    try {
      compileMath(probeEq);    // throws on anything outside the whitelist
    } catch (exc) {
      throw new Error(what + ': ' + equationReason(node, equation));
    }
    return equation;
  }

  function axisHeader(axis, bytes, offset, littleEndian) {
    if (axis.embedded) {
      var fn = compileMath(axis.math);
      return readEmbedded(axis.embedded, bytes, offset, littleEndian)
        .map(function (raw) { return formatNumber(fn(raw)); });
    }
    if (axis.labels.some(function (l) { return l; })) return axis.labels;
    var out = [];
    for (var i = 0; i < axis.count; i++) out.push(String(i));
    return out;
  }

  /* An object reference as a compare-able key: "0x7FDD" == "0x07fdd" == "32733". */
  function normaliseId(value) {
    var text = String(value === null || value === undefined ? '' : value)
      .trim().toLowerCase();
    var digits = text.indexOf('0x') === 0 ? text.slice(2) : '';
    if (digits && /^[0-9a-f]+$/.test(digits)) {
      return '0x' + (digits.replace(/^0+/, '') || '0');
    }
    if (/^[0-9]+$/.test(text)) {
      return '0x' + parseInt(text, 10).toString(16);
    }
    return text;
  }

  function resolveAxisLinks(xdf) {
    var byId = {};
    xdf.tables.forEach(function (table) {
      if (!table.uniqueid) return;
      var key = normaliseId(table.uniqueid);
      if (!(key in byId)) byId[key] = table;
    });

    // Validate THAT(...) cross-table references and quarantine missing/cyclic
    // references into xdf.unsupported just like guzzionboard/maps.py.
    var removed = true;
    while (removed) {
      removed = false;
      var nextValid = [];
      xdf.tables.forEach(function (table) {
        if (!table.that_refs || !table.that_refs.length) {
          nextValid.push(table);
          return;
        }
        var badReason = '';
        for (var i = 0; i < table.that_refs.length; i++) {
          var refId = table.that_refs[i].ref_id;
          var target = byId[normaliseId(refId)];
          if (!target || !target.embedded) {
            badReason = table.title + ': THAT(' + refId + ') target table was not found';
            break;
          }
          if (!table.embedded || target.embedded.rows !== table.embedded.rows
              || target.embedded.cols !== table.embedded.cols) {
            badReason = table.title + ': THAT(' + refId + ') target dimensions do not match';
            break;
          }
        }
        if (badReason) {
          xdf.unsupported.push({ title: table.title, kind: 'table', reason: badReason });
          if (table.uniqueid) delete byId[normaliseId(table.uniqueid)];
          removed = true;
        } else {
          nextValid.push(table);
        }
      });
      xdf.tables = nextValid;
    }

    var state = {}; // key -> 1 visiting, 2 done, 3 cyclic
    function dfs(table) {
      var k = normaliseId(table.uniqueid) || ('title:' + table.title);
      if (state[k] === 2) return false;
      if (state[k] === 1 || state[k] === 3) { state[k] = 3; return true; }
      state[k] = 1;
      for (var i = 0; i < (table.that_refs || []).length; i++) {
        var t = byId[normaliseId(table.that_refs[i].ref_id)];
        if (!t || dfs(t)) { state[k] = 3; return true; }
      }
      state[k] = 2;
      return false;
    }
    var acyclic = [];
    xdf.tables.forEach(function (table) {
      if ((table.that_refs || []).length && dfs(table)) {
        xdf.unsupported.push({
          title: table.title, kind: 'table',
          reason: table.title + ': cyclic THAT(...) reference',
        });
        if (table.uniqueid) delete byId[normaliseId(table.uniqueid)];
      } else {
        acyclic.push(table);
      }
    });
    xdf.tables = acyclic;

    xdf.tables.forEach(function (table) {
      [table.x, table.y].forEach(function (axis) {
        if (axis.link_id) axis.target = byId[normaliseId(axis.link_id)] || null;
      });
    });
  }

  function tableDepth(xdf, table, seen) {
    if (!table.that_refs || !table.that_refs.length) return 0;
    seen = seen || {};
    var byId = {};
    xdf.tables.forEach(function (t) {
      if (t.uniqueid) {
        var k = normaliseId(t.uniqueid);
        if (!(k in byId)) byId[k] = t;
      }
    });
    var key = normaliseId(table.uniqueid) || table.title;
    if (seen[key]) return 0;
    var nextSeen = Object.assign({}, seen);
    nextSeen[key] = true;
    var maxD = 0;
    table.that_refs.forEach(function (ref) {
      var target = byId[normaliseId(ref.ref_id)];
      if (target) maxD = Math.max(maxD, 1 + tableDepth(xdf, target, nextSeen));
    });
    return maxD;
  }

  function cellEquation(xdf, table, bytes, row, col, addressBase) {
    if (!table.that_refs || !table.that_refs.length) return table.math;
    var byId = {};
    xdf.tables.forEach(function (t) {
      if (t.uniqueid) {
        var k = normaliseId(t.uniqueid);
        if (!(k in byId)) byId[k] = t;
      }
    });
    return table.math.replace(THAT_CALL_RE, function (all, objRaw, flagRaw) {
      var refId = '0x' + intOf(objRaw.trim(), 0).toString(16);
      var wantRaw = ['TRUE', '1'].indexOf(flagRaw.trim().toUpperCase()) >= 0;
      var target = byId[normaliseId(refId)];
      if (!target || !target.embedded) {
        throw new Error(table.title + ': THAT(' + refId + ') target unavailable');
      }
      var tOffset = fileOffset(xdf, target.embedded.address) - addressBase;
      var raws = readEmbedded(target.embedded, bytes, tOffset, xdf.little_endian);
      var rawVal = raws[row * target.embedded.cols + col];
      var val;
      if (wantRaw) {
        val = Number(rawVal);
      } else {
        var tEq = cellEquation(xdf, target, bytes, row, col, addressBase);
        val = compileMath(tEq)(rawVal);
      }
      return '(' + String(val) + ')';
    });
  }

  function legendLabels(xdf, axis, bytes, addressBase, littleEndian) {
    var info = { id: axis.link_id, title: '', count: 0, applied: 0, reason: '' };
    var target = axis.target;
    if (!target) {
      info.reason = 'no table in this definition has id ' + axis.link_id;
      return { labels: [], info: info };
    }
    info.title = target.title;
    if (target.uniqueid) info.id = target.uniqueid;
    if (!target.embedded) {
      info.reason = target.title + ' carries no embedded data to label from';
      return { labels: [], info: info };
    }
    var offset = fileOffset(xdf, target.embedded.address) - addressBase;
    var raw;
    try {
      raw = readEmbedded(target.embedded, bytes, offset, littleEndian);
    } catch (exc) {
      info.reason = target.title + ' could not be read: ' + (exc.message || exc);
      return { labels: [], info: info };
    }
    var fn = compileMath(target.math);
    var labels = raw.map(function (value) {
      var engineered = fn(value);
      if (target.decimalpl !== null) engineered = round(engineered, target.decimalpl);
      return formatNumber(engineered);
    });
    info.count = labels.length;
    return { labels: labels, info: info };
  }

  function axisLabels(xdf, axis, bytes, offset, addressBase, littleEndian) {
    var labels = axisHeader(axis, bytes, offset, littleEndian);
    if (!axis.link_id) return { labels: labels, legend: null };
    var resolved = legendLabels(xdf, axis, bytes, addressBase, littleEndian);
    if (axis.embedded) {
      /* The axis has its own breakpoints and also names a legend. The axis
       * data wins; say so instead of dropping the legend from the payload. */
      var own = 'the axis keeps its own breakpoints at 0x'
        + axis.embedded.address.toString(16).toUpperCase()
        + ', so this legend is not applied';
      var target = axis.target;
      var other = target && target.embedded ? target.embedded.address : null;
      if (other !== null && other !== axis.embedded.address) {
        own += "; the legend's data sits at 0x" + other.toString(16).toUpperCase();
      }
      resolved.info.applied = 0;
      resolved.info.reason = resolved.info.reason
        ? own + '; ' + resolved.info.reason : own;
      return { labels: labels, legend: resolved.info };
    }
    resolved.labels.slice(0, labels.length).forEach(function (value, index) {
      labels[index] = value;
    });
    resolved.info.applied = Math.min(resolved.labels.length, labels.length);
    if (!resolved.info.reason && resolved.info.applied < labels.length) {
      resolved.info.reason = (resolved.info.title || resolved.info.id)
        + ' defines ' + resolved.info.count + ' labels for a '
        + labels.length + '-entry axis';
    }
    return { labels: labels, legend: resolved.info };
  }

  function axisDict(axis, bytes, offset, littleEndian, resolved) {
    var out = {
      id: axis.ident,
      units: axis.units,
      values: resolved ? resolved.labels
        : axisHeader(axis, bytes, offset, littleEndian),
      raw_values: axis.embedded
        ? readEmbedded(axis.embedded, bytes, offset, littleEndian) : [],
      equation: axis.math,
      address: axis.embedded
        ? '0x' + axis.embedded.address.toString(16).toUpperCase() : '',
      size_bits: axis.embedded ? axis.embedded.size_bits : 0,
      signed: axis.embedded ? axis.embedded.signed : false,
      editable: !!axis.embedded,
      legend: resolved ? resolved.legend : null,
    };
    if (axis.embedded && axis.embedded.is_float) out.is_float = true;
    return out;
  }

  function decodePatchHex(text, expectedSize, what) {
    var cleaned = String(text || '').replace(/\s+/g, '');
    if (!cleaned || !/^[0-9A-Fa-f]+$/.test(cleaned)) {
      throw new Error(what + ': invalid hex bytes');
    }
    if (expectedSize !== null && expectedSize > 0 && cleaned.length < expectedSize * 2) {
      while (cleaned.length < expectedSize * 2) cleaned = '0' + cleaned;
    }
    if (cleaned.length % 2) cleaned = '0' + cleaned;
    var raw = new Uint8Array(cleaned.length / 2);
    for (var i = 0; i < raw.length; i++) {
      raw[i] = parseInt(cleaned.substr(i * 2, 2), 16);
    }
    if (expectedSize !== null && raw.length !== expectedSize) {
      throw new Error(what + ': datasize ' + expectedSize + ' does not match ' + raw.length + '-byte payload');
    }
    if (raw.length < 1 || raw.length > 4096) {
      throw new Error(what + ': patch entry size ' + raw.length + ' outside 1..4096 bytes');
    }
    return raw;
  }

  function bytesToHexUpper(u8) {
    var s = '';
    for (var i = 0; i < u8.length; i++) {
      var h = u8[i].toString(16).toUpperCase();
      s += h.length < 2 ? '0' + h : h;
    }
    return s;
  }

  function bytesEqual(a, b) {
    if (!a || !b || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }

  function inspectPatch(xdf, patch, bytes, addressBase) {
    if (!patch.entries.length) throw new Error(patch.title + ': patch has no entries');
    var entryDicts = [];
    var allPatch = true;
    var hasBase = patch.entries.every(function (e) { return e.base_bytes !== null; });
    var anyDiffBase = patch.entries.some(function (e) {
      return e.base_bytes !== null && !bytesEqual(e.base_bytes, e.patch_bytes);
    });
    var allBase = hasBase;
    patch.entries.forEach(function (entry) {
      var pos = fileOffset(xdf, entry.address) - addressBase;
      if (pos < 0 || pos + entry.size > bytes.length) {
        throw rangeError('patch entry ' + pyRepr(entry.name) + ' at 0x'
          + entry.address.toString(16).toUpperCase() + ' falls outside the image');
      }
      var chunk = bytes.slice(pos, pos + entry.size);
      if (!bytesEqual(chunk, entry.patch_bytes)) allPatch = false;
      if (entry.base_bytes === null || !bytesEqual(chunk, entry.base_bytes)) allBase = false;
      entryDicts.push({
        name: entry.name,
        address: '0x' + entry.address.toString(16).toUpperCase(),
        image_offset: '0x' + pos.toString(16).toUpperCase(),
        size: entry.size,
        current_hex: bytesToHexUpper(chunk),
        patch_hex: bytesToHexUpper(entry.patch_bytes),
        base_hex: entry.base_bytes !== null ? bytesToHexUpper(entry.base_bytes) : '',
      });
    });
    var state, applied;
    if (allPatch && (!hasBase || anyDiffBase)) {
      state = 'applied'; applied = true;
    } else if (allPatch && allBase) {
      state = 'stock'; applied = true;
    } else if (allBase || !hasBase) {
      state = 'unapplied'; applied = false;
    } else {
      state = 'mismatch'; applied = false;
    }
    var itemId = itemIdOf(patch, 'patch');
    return {
      id: itemId,
      title: patch.title,
      description: patch.description,
      category: patch.category,
      address: '0x' + patch.entries[0].address.toString(16).toUpperCase(),
      state: state,
      applied: applied,
      has_basedata: hasBase,
      can_apply: (!allPatch) && (!hasBase || allBase),
      can_revert: !!(hasBase && anyDiffBase && allPatch),
      entry_count: patch.entries.length,
      entries: entryDicts,
      editable: true,
    };
  }

  function parseXdf(text, path) {
    var root = parseXml(text);
    var header = kid(root, 'XDFHEADER');
    if (!header) throw new Error('no XDFHEADER - this is not a TunerPro XDF');

    var xdf = {
      title: (kidText(header, 'deftitle') || '').trim(),
      description: (kidText(header, 'description') || '').trim(),
      author: (kidText(header, 'author') || '').trim(),
      version: (kidText(header, 'fileversion') || '').trim(),
      /* <XDFFORMAT version> - the format, not the author's fileversion. */
      format_version: (root.attrs.version || '').trim(),
      path: path || '',
      region_size: null,
      base_offset: 0,
      base_subtract: false,
      little_endian: false,
      signed_default: false,
      float_default: false,
      categories: {},
      tables: [],
      constants: [],
      flags: [],
      patches: [],
      checksums: [],
      unsupported: [],
    };
    kids(header, 'REGION').forEach(function (region) {
      if (region.attrs.size) xdf.region_size = intOf(region.attrs.size, 0);
    });
    /* Two forms: the v5 attributes, and the older text form most GuzziDiag
     * definitions use (`<baseoffset>-32768</baseoffset>`), whose value is
     * added to every address. Same rule as guzzionboard/maps.py. */
    var base = null;
    (header.children || []).forEach(function (child) {
      if (String(child.tag).toLowerCase() !== 'baseoffset') return;
      if (!base || child.attrs.offset !== undefined) base = child;
    });
    if (base) {
      if (base.attrs.offset !== undefined) {
        xdf.base_offset = intOf(base.attrs.offset, 0);
        xdf.base_subtract = !!intOf(base.attrs.subtract, 0);
      } else {
        xdf.base_offset = intOf(base.text, 0);
      }
    }
    var defaults = kid(header, 'DEFAULTS');
    if (defaults) {
      xdf.default_size_bits = intOf(defaults.attrs.datasizeinbits, 8);
      xdf.little_endian = !!intOf(defaults.attrs.lsbfirst, 0);
      xdf.signed_default = !!intOf(defaults.attrs.signed, 0);
      xdf.float_default = !!intOf(defaults.attrs.float, 0);
    }
    kids(header, 'CATEGORY').forEach(function (category) {
      xdf.categories[intOf(category.attrs.index, 0)] =
        (category.attrs.name || '').trim();
    });

    function categoryOf(node) {
      return kids(node, 'CATEGORYMEM').map(function (mem) {
        return xdf.categories[intOf(mem.attrs.category, 0)] || '';
      }).filter(Boolean).join(' / ');
    }

    kids(root, 'XDFTABLE').forEach(function (node) {
      var title = (kidText(node, 'title') || '').trim() || '(untitled table)';
      try {
        var axes = {};
        kids(node, 'XDFAXIS').forEach(function (axisNode) {
          axes[axisNode.attrs.id || '?'] = parseAxis(
            axisNode, xdf.signed_default, xdf.float_default, xdf.default_size_bits);
        });
        var zNode = kids(node, 'XDFAXIS').filter(function (n) {
          return n.attrs.id === 'z';
        })[0];
        var z = axes.z;
        if (!z || !z.embedded) {
          throw new Error(title + ': ' + missingEmbedded(zNode, 'z'));
        }
        // TunerPro repeats the row count in both places; trust the axis.
        z.embedded.rows = 1;
        z.embedded.cols = intOf((kid(zNode, 'EMBEDDEDDATA') || { attrs: {} })
          .attrs.mmedcolcount, 1);
        z.embedded.rows = Math.max(1, intOf((kid(zNode, 'EMBEDDEDDATA')
          || { attrs: {} }).attrs.mmedrowcount, 1));
        if (axes.y && z.embedded.rows !== axes.y.count) z.embedded.rows = axes.y.count;
        if (axes.x && z.embedded.cols === 1 && axes.x.count > 1) {
          z.embedded.cols = axes.x.count;
        }
        validateEmbeddedLayout(z.embedded);
        var decimals = kidText(zNode, 'decimalpl');
        var mathStr = checkMath(zNode, title, true);
        var table = {
          title: title,
          description: (kidText(node, 'description') || '').trim(),
          category: categoryOf(node),
          units: (z.units || kidText(node, 'units') || '').trim(),
          x: axes.x || {
            ident: 'x', units: '', labels: [], count: 1, embedded: null,
            math: 'X', link_id: '', target: null,
          },
          y: axes.y || {
            ident: 'y', units: '', labels: [], count: 1, embedded: null,
            math: 'X', link_id: '', target: null,
          },
          embedded: z.embedded,
          math: mathStr,
          that_refs: /\bTHAT\s*\(/i.test(mathStr) ? extractThatRefs(mathStr) : [],
          decimalpl: decimals ? intOf(decimals, 0) : null,
          uniqueid: node.attrs.uniqueid || '',
        };
        kids(node, 'XDFAXIS').forEach(function (axisNode) {
          var ident = axisNode.attrs.id;
          if (ident === 'x' || ident === 'y') {
            table[ident].math = checkMath(axisNode, title + ' (' + ident + ')', false);
          }
        });
        xdf.tables.push(table);
      } catch (exc) {
        xdf.unsupported.push({ title: title, kind: 'table', reason: String(exc.message || exc) });
      }
    });

    kids(root, 'XDFCONSTANT').forEach(function (node) {
      var title = (kidText(node, 'title') || '').trim() || '(untitled constant)';
      try {
        var dataNode = kid(node, 'EMBEDDEDDATA');
        if (!dataNode || dataNode.attrs.mmedaddress === undefined) {
          throw new Error(title + ': ' + missingEmbedded(node));
        }
        var decimals = kidText(node, 'decimalpl');
        xdf.constants.push({
          title: title,
          description: (kidText(node, 'description') || '').trim(),
          category: categoryOf(node),
          units: (kidText(node, 'units') || '').trim(),
          embedded: parseEmbedded(dataNode, xdf.signed_default,
            xdf.float_default, xdf.default_size_bits),
          math: checkMath(node, title, false),
          decimalpl: decimals ? intOf(decimals, 0) : null,
          uniqueid: node.attrs.uniqueid || '',
        });
      } catch (exc) {
        xdf.unsupported.push({ title: title, kind: 'constant', reason: String(exc.message || exc) });
      }
    });

    kids(root, 'XDFFLAG').forEach(function (node) {
      var title = (kidText(node, 'title') || '').trim() || '(untitled flag)';
      try {
        var dataNode = kid(node, 'EMBEDDEDDATA');
        if (!dataNode || dataNode.attrs.mmedaddress === undefined) {
          throw new Error(title + ': ' + missingEmbedded(node));
        }
        var emb = parseEmbedded(dataNode, false, false, xdf.default_size_bits);
        if (emb.is_float) throw new Error(title + ': flag items cannot use floating-point data');
        emb.signed = false;
        emb.rows = 1;
        emb.cols = 1;
        validateEmbeddedLayout(emb);
        var mask = intOf(kidText(node, 'mask'), 0);
        var maxMask = Math.pow(2, emb.size_bits);
        if (!Number.isFinite(mask) || mask <= 0 || mask >= maxMask) {
          throw new Error(title + ': invalid ' + emb.size_bits + '-bit flag mask 0x' + Math.max(0, mask).toString(16).toUpperCase());
        }
        xdf.flags.push({
          title: title,
          description: (kidText(node, 'description') || '').trim(),
          category: categoryOf(node),
          embedded: emb,
          mask: mask,
          uniqueid: node.attrs.uniqueid || '',
        });
      } catch (exc) {
        xdf.unsupported.push({ title: title, kind: 'flag', reason: String(exc.message || exc) });
      }
    });

    kids(root, 'XDFPATCH').forEach(function (node) {
      var title = (kidText(node, 'title') || '').trim() || '(untitled patch)';
      try {
        var entryNodes = kids(node, 'XDFPATCHENTRY');
        if (!entryNodes.length) throw new Error(title + ': patch defines no XDFPATCHENTRY');
        if (entryNodes.length > 512) throw new Error(title + ': patch exceeds 512 entries');
        var entries = [], seenRanges = [];
        entryNodes.forEach(function (eNode, idx) {
          if (eNode.attrs.address === undefined) {
            throw new Error(title + ': patch entry #' + (idx + 1) + ' has no address');
          }
          var addr = intOf(eNode.attrs.address, 0);
          var hasSize = eNode.attrs.datasize !== undefined;
          var expSize = hasSize ? intOf(eNode.attrs.datasize, 0) : null;
          if (expSize !== null && expSize <= 0) {
            throw new Error(title + ': patch entry #' + (idx + 1) + ' has non-positive datasize');
          }
          var name = (eNode.attrs.name || ('entry_' + (idx + 1))).trim() || ('entry_' + (idx + 1));
          var patchBytes = decodePatchHex(eNode.attrs.patchdata, expSize, title + ' (' + name + ')');
          var baseRaw = (eNode.attrs.basedata || '').trim();
          var baseBytes = baseRaw ? decodePatchHex(baseRaw, patchBytes.length, title + ' (' + name + ' basedata)') : null;
          var start = addr, end = addr + patchBytes.length;
          seenRanges.forEach(function (rng) {
            if (!(end <= rng[0] || start >= rng[1])) {
              throw new Error(title + ': overlapping patch entries inside ' + name);
            }
          });
          seenRanges.push([start, end]);
          entries.push({
            name: name, address: addr, size: patchBytes.length,
            patch_bytes: patchBytes, base_bytes: baseBytes,
          });
        });
        xdf.patches.push({
          title: title,
          description: (kidText(node, 'description') || '').trim(),
          category: categoryOf(node),
          entries: entries,
          uniqueid: node.attrs.uniqueid || '',
        });
      } catch (exc) {
        xdf.unsupported.push({ title: title, kind: 'patch', reason: String(exc.message || exc) });
      }
    });

    kids(root, 'XDFCHECKSUM').forEach(function (node, index) {
      var title = (kidText(node, 'title') || '').trim();
      xdf.checksums.push(title || '(unnamed checksum #' + (index + 1) + ')');
    });

    assignItemIds(xdf);

    // Resolve links after all items are parsed so unsupported order matches maps.py!
    resolveAxisLinks(xdf);

    if (!xdf.tables.length && !xdf.constants.length && !xdf.flags.length && !xdf.patches.length) {
      throw new Error('no readable tables or constants in ' + (path || 'this XDF'));
    }
    return xdf;
  }

  /* Mirrors maps.py: an item can be unaddressable because the element is
   * absent or because it declares no address. Those need different repairs. */
  function missingEmbedded(parent, where) {
    var label = where ? where + ' ' : '';
    if (!parent) return 'declares no ' + label + 'axis';
    if (!kid(parent, 'EMBEDDEDDATA')) {
      return 'declares no <EMBEDDEDDATA>' + (where ? ' on the ' + where : '');
    }
    return label + '<EMBEDDEDDATA> declares no address '
      + '(the mmedaddress attribute is missing)';
  }

  /* Mirrors maps.py: name what an equation asks for that a cell cannot supply. */
  function equationReason(node, equation) {
    var declared = [];
    kids(node, 'MATH').forEach(function (m) {
      kids(m, 'VAR').forEach(function (v) {
        if (v.attrs.id) declared.push(v.attrs.id);
      });
    });
    var others = declared.filter(function (name, index) {
      return name.toUpperCase() !== 'X' && declared.indexOf(name) === index;
    }).sort();
    var notes = [];
    if (/\bif\s*\(/i.test(equation)) notes.push('it calls if(...)');
    if (others.length) {
      notes.push('it uses ' + others.map(pyRepr).join(', ')
        + ', which a cell does not provide');
    }
    var message = 'unsupported equation ' + pyRepr(equation);
    return notes.length ? message + ' (' + notes.join('; ') + ')' : message;
  }

  /* Item ids: a declared id is only as unique as the file's author made it.
   * Eight tables in CBR1000RR_2012_US.xdf share 0x3268, so a duplicated id
   * gains its own address as a suffix and stays addressable. Same rule as
   * guzzionboard/maps.py._assign_item_ids(). */
  /* Mirrors maps.py: the format version decides the address-shift dialect. */
  var KNOWN_FORMAT_VERSIONS = {
    '1.50': 'text', '1.60': 'attribute', '1.70': 'attribute', '1.80': 'attribute',
  };

  function itemAddressOf(item) {
    if (item && item.embedded) return item.embedded.address;
    if (item && item.entries && item.entries.length) return item.entries[0].address;
    return null;
  }

  function fallbackItemId(item, kind) {
    if (kind === 'flag') {
      return item.embedded
        ? 'flag:0x' + item.embedded.address.toString(16).toUpperCase()
          + ':0x' + item.mask.toString(16).toUpperCase()
        : item.title;
    }
    if (kind === 'patch') {
      return item.entries && item.entries.length
        ? 'patch:0x' + item.entries[0].address.toString(16).toUpperCase()
        : item.title;
    }
    return item.embedded
      ? 'address:0x' + item.embedded.address.toString(16).toUpperCase()
      : item.title;
  }

  function itemIdOf(item, kind) {
    return (item.uniqueid || fallbackItemId(item, kind)) + (item.id_suffix || '');
  }

  function assignItemIds(xdf) {
    [['table', xdf.tables], ['constant', xdf.constants],
     ['flag', xdf.flags], ['patch', xdf.patches]].forEach(function (pair) {
      var kind = pair[0];
      var items = pair[1] || [];
      var declared = items.map(function (item) { return itemIdOf(item, kind); });
      var counts = {};
      declared.forEach(function (id) { counts[id] = (counts[id] || 0) + 1; });
      items.forEach(function (item, index) {
        if (counts[declared[index]] < 2) return;
        var address = itemAddressOf(item);
        item.id_suffix = address === null
          ? '@' + index
          : '@0x' + address.toString(16).toUpperCase();
      });
      var seen = {};
      items.forEach(function (item) {
        var id = itemIdOf(item, kind);
        seen[id] = (seen[id] || 0) + 1;
        if (seen[id] > 1) item.id_suffix = (item.id_suffix || '') + '#' + seen[id];
      });
    });
  }

  /* A shared declared id is a defect in the file; name the ids that do
   * resolve instead of answering "no unique table". */
  function ambiguousRefMessage(items, kind, ref) {
    var declared = items.filter(function (item) { return item.uniqueid === ref; });
    var titled = items.filter(function (item) { return item.title === ref; });
    var candidates = (declared.length ? declared : titled).map(function (item) {
      return itemIdOf(item, kind);
    });
    if (!candidates.length) {
      return 'no ' + kind + ' with id or title ' + JSON.stringify(ref);
    }
    return JSON.stringify(ref) + ' names ' + candidates.length + ' ' + kind + 's; use one of '
      + candidates.join(', ');
  }

  function fileOffset(xdf, address) {
    return xdf.base_subtract ? address - xdf.base_offset : address + xdf.base_offset;
  }

  function dataEnd(xdf) {
    var end = 0;
    var consider = function (address, bits) {
      end = Math.max(end, fileOffset(xdf, address) + Math.ceil(bits / 8));
    };
    xdf.tables.forEach(function (table) {
      consider(table.embedded.address, spanBits(table.embedded));
      [table.x, table.y].forEach(function (axis) {
        if (axis.embedded) consider(axis.embedded.address, spanBits(axis.embedded));
      });
    });
    xdf.constants.forEach(function (constant) {
      consider(constant.embedded.address, spanBits(constant.embedded));
    });
    return end;
  }

  function suggestAddressBase(xdf, imageLength) {
    var end = dataEnd(xdf);
    if (end <= imageLength) return 0;
    var guesses = [0x4000, 0x8000, 0xC000];
    for (var i = 0; i < guesses.length; i++) {
      if (end - guesses[i] <= imageLength) return guesses[i];
    }
    return 0;
  }

  function tableValues(xdf, table, bytes, offset, littleEndian, addressBase) {
    var hasThat = table.that_refs && table.that_refs.length;
    var baseFn = hasThat ? null : compileMath(table.math);
    var raw = readEmbedded(table.embedded, bytes, offset, littleEndian);
    var rows = [];
    for (var r = 0; r < table.embedded.rows; r++) {
      var row = [];
      for (var c = 0; c < table.embedded.cols; c++) {
        var fn = hasThat ? compileMath(cellEquation(xdf, table, bytes, r, c, addressBase || 0)) : baseFn;
        var value = fn(raw[r * table.embedded.cols + c]);
        row.push(table.decimalpl !== null ? round(value, table.decimalpl) : value);
      }
      rows.push(row);
    }
    return rows;
  }

  function renderXdf(xdf, image, addressBase) {
    var bytes = image.bytes;
    if (addressBase === null || addressBase === undefined) {
      addressBase = suggestAddressBase(xdf, bytes.length);
    }
    var describeError = function (exc) {
      var message = exc && exc.message ? exc.message : String(exc);
      if (!exc || !exc.range) return message;
      return message + ' outside this ' + bytes.length + '-byte image (base 0x'
        + addressBase.toString(16).toUpperCase() + '). If this is a region '
        + 'read of a full-device XDF, pass address_base=0x4000.';
    };
    var axisOffset = function (axis, dataOffset) {
      if (!axis.embedded) return dataOffset;
      return fileOffset(xdf, axis.embedded.address) - addressBase;
    };

    var tables = [];
    var errors = [];
    xdf.tables.forEach(function (table) {
      var offset = fileOffset(xdf, table.embedded.address) - addressBase;
      try {
        var tableRaw = readEmbedded(table.embedded, bytes, offset, xdf.little_endian);
        var rawRows = [];
        for (var rr = 0; rr < table.embedded.rows; rr++) {
          rawRows.push(tableRaw.slice(
            rr * table.embedded.cols, (rr + 1) * table.embedded.cols));
        }
        var xLabels = axisLabels(xdf, table.x, bytes,
          axisOffset(table.x, offset), addressBase, xdf.little_endian);
        var yLabels = axisLabels(xdf, table.y, bytes,
          axisOffset(table.y, offset), addressBase, xdf.little_endian);
        tables.push({
          id: itemIdOf(table, 'table'),
          title: table.title,
          description: table.description,
          category: table.category,
          units: table.units,
          address: '0x' + table.embedded.address.toString(16).toUpperCase(),
          rows: table.y.count,
          cols: table.x.count,
          x: xLabels.labels,
          y: yLabels.labels,
          x_units: table.x.units,
          y_units: table.y.units,
          axes: {
            x: axisDict(table.x, bytes, axisOffset(table.x, offset),
              xdf.little_endian, xLabels),
            y: axisDict(table.y, bytes, axisOffset(table.y, offset),
              xdf.little_endian, yLabels),
          },
          values: tableValues(xdf, table, bytes, offset, xdf.little_endian, addressBase),
          raw_values: rawRows,
          equation: table.math,
          size_bits: table.embedded.size_bits,
          signed: table.embedded.signed,
          is_float: !!table.embedded.is_float,
          editable: true,
        });
      } catch (exc) {
        errors.push({
          title: table.title, kind: 'table',
          reason: table.title + ': ' + describeError(exc),
        });
      }
    });

    var constants = [];
    xdf.constants.forEach(function (constant) {
      var offset = fileOffset(xdf, constant.embedded.address) - addressBase;
      try {
        var raw = readEmbedded(constant.embedded, bytes, offset, xdf.little_endian)[0];
        var value = compileMath(constant.math)(raw);
        constants.push({
          id: itemIdOf(constant, 'constant'),
          title: constant.title,
          description: constant.description,
          category: constant.category,
          units: constant.units,
          address: '0x' + constant.embedded.address.toString(16).toUpperCase(),
          raw: raw,
          value: constant.decimalpl !== null ? round(value, constant.decimalpl) : value,
          equation: constant.math,
          size_bits: constant.embedded.size_bits,
          signed: constant.embedded.signed,
          is_float: !!constant.embedded.is_float,
          editable: true,
        });
      } catch (exc) {
        errors.push({
          title: constant.title, kind: 'constant',
          reason: constant.title + ': ' + describeError(exc),
        });
      }
    });

    var flags = [];
    (xdf.flags || []).forEach(function (flag) {
      var offset = fileOffset(xdf, flag.embedded.address) - addressBase;
      try {
        var rawWord = readEmbedded(flag.embedded, bytes, offset, xdf.little_endian)[0];
        flags.push({
          id: itemIdOf(flag, 'flag'),
          title: flag.title,
          description: flag.description,
          category: flag.category,
          address: '0x' + flag.embedded.address.toString(16).toUpperCase(),
          mask: '0x' + flag.mask.toString(16).toUpperCase(),
          mask_int: flag.mask,
          raw: rawWord,
          value: flagWordMatchesMask(rawWord, flag.mask),
          size_bits: flag.embedded.size_bits,
          editable: true,
        });
      } catch (exc) {
        errors.push({
          title: flag.title, kind: 'flag',
          reason: flag.title + ': ' + describeError(exc),
        });
      }
    });

    var patches = [];
    (xdf.patches || []).forEach(function (patch) {
      try {
        patches.push(inspectPatch(xdf, patch, bytes, addressBase));
      } catch (exc) {
        errors.push({
          title: patch.title, kind: 'patch',
          reason: patch.title + ': ' + describeError(exc),
        });
      }
    });

    return {
      xdf: {
        title: xdf.title, description: xdf.description, author: xdf.author,
        version: xdf.version, path: xdf.path,
        categories: Object.keys(xdf.categories).map(function (k) {
          return xdf.categories[k];
        }).sort(),
      },
      image_size: bytes.length,
      address_base: addressBase,
      tables: tables,
      constants: constants,
      flags: flags,
      patches: patches,
      unsupported: xdf.unsupported,
      errors: errors,
      checksums: xdf.checksums,
    };
  }

  function quantizeFloat(rawFloat, sizeBits, littleEndian) {
    var buf = new ArrayBuffer(sizeBits / 8);
    var dv = new DataView(buf);
    if (sizeBits === 32) {
      dv.setFloat32(0, rawFloat, !!littleEndian);
      return dv.getFloat32(0, !!littleEndian);
    }
    dv.setFloat64(0, rawFloat, !!littleEndian);
    return dv.getFloat64(0, !!littleEndian);
  }

  function inverseFloatMath(equation, wanted, embedded, littleEndian, decimalpl) {
    wanted = Number(wanted);
    if (!isFinite(wanted)) throw new Error('value must be finite');
    var fn = compileMath(equation);
    var effLe = embedded.little_endian === null ? !!littleEndian : !!embedded.little_endian;
    var candidates = [wanted, 0, 1, -1];
    try {
      var y0 = fn(0), y1 = fn(1), y2 = fn(2);
      var s1 = y1 - y0, s2 = y2 - y1;
      if (s1 && Math.abs(s1 - s2) <= Math.max(1e-11, Math.abs(s1) * 1e-11)) {
        candidates.push((wanted - y0) / s1);
      }
    } catch (_) { /* non-affine */ }
    var limit = embedded.size_bits === 32 ? 3.4e38 : 1e300;
    [[-limit, -1e-30], [1e-30, limit]].forEach(function (dom) {
      var lo = dom[0], hi = dom[1];
      var flo, fhi;
      try { flo = fn(lo); fhi = fn(hi); } catch (_) { return; }
      var asc = fhi >= flo;
      if ((asc && wanted >= flo && wanted <= fhi) || (!asc && wanted >= fhi && wanted <= flo)) {
        for (var step = 0; step < 96; step++) {
          var mid = Math.abs(hi - lo) > 1e12 && lo * hi > 0
            ? (lo < 0 ? -Math.sqrt(Math.abs(lo) * Math.abs(hi)) : Math.sqrt(lo * hi))
            : (lo + hi) * 0.5;
          var fm;
          try { fm = fn(mid); } catch (_) { break; }
          candidates.push(mid);
          if ((fm < wanted) === asc) lo = mid; else hi = mid;
        }
        candidates.push((lo + hi) * 0.5);
      }
    });
    var shown = function (v) { return decimalpl !== null ? round(v, decimalpl) : v; };
    var best = null;
    candidates.forEach(function (cand) {
      if (!isFinite(cand)) return;
      try {
        var qRaw = quantizeFloat(cand, embedded.size_bits, effLe);
        if (!isFinite(qRaw)) return;
        var eng = shown(fn(qRaw));
        var err = Math.abs(eng - wanted);
        if (!best || err < best.err) best = { raw: qRaw, value: eng, err: err };
      } catch (_) { /* ignore */ }
    });
    if (!best) throw new Error('equation has no usable float values');
    var tol = Math.max(decimalpl !== null ? Math.pow(10, -decimalpl) * 0.5 : 0,
      Math.max(1, Math.abs(wanted)) * (embedded.size_bits === 32 ? 1e-5 : 1e-11));
    if (best.err > tol) throw new Error(String(wanted) + ' cannot be represented');
    return { raw: best.raw, value: best.value };
  }

  function inverseMath(equation, wanted, embedded, decimalpl, priorRaw, littleEndian) {
    if (embedded.is_float) {
      return inverseFloatMath(equation, wanted, embedded, littleEndian, decimalpl);
    }
    wanted = Number(wanted);
    if (!isFinite(wanted)) throw new Error('value must be finite');
    var fn = compileMath(equation);
    var bits = embedded.size_bits;
    var low = embedded.signed ? -Math.pow(2, bits - 1) : 0;
    var high = embedded.signed ? Math.pow(2, bits - 1) - 1 : Math.pow(2, bits) - 1;
    var shown = function (v) { return decimalpl !== null ? round(v, decimalpl) : v; };
    var candidates = {};
    var add = function (raw) {
      raw = Math.round(raw);
      if (raw >= low && raw <= high) candidates[raw] = true;
    };
    [low, high, -2, -1, 0, 1, 2, 3].forEach(add);
    if (priorRaw !== undefined && priorRaw !== null && Number.isFinite(Number(priorRaw))) {
      add(Number(priorRaw));
    }
    var shiftMatch = /^\s*[Xx]\s*>>\s*([0-9]+)\s*$/.exec(equation);
    if (shiftMatch) {
      var shift = parseInt(shiftMatch[1], 10);
      if (shift >= 0 && shift < bits) {
        var baseShifted = Math.round(wanted) * Math.pow(2, shift);
        add(baseShifted);
        if (priorRaw !== undefined && priorRaw !== null && Number.isFinite(Number(priorRaw))) {
          var lowMask = Math.pow(2, shift) - 1;
          add(baseShifted + (Math.round(Number(priorRaw)) & lowMask));
        }
      }
    }
    try {
      var f1 = fn(1), f2 = fn(2), f3 = fn(3);
      var slope = f2 - f1;
      if (slope && Math.abs(slope - (f3 - f2)) < 1e-10) {
        var estimate = (wanted - (f1 - slope)) / slope;
        for (var n = -2; n <= 2; n++) add(estimate + n);
      }
    } catch (_) { /* reciprocal at zero or another valid non-linear form */ }
    var domains = [];
    if (low <= -1) domains.push([low, Math.min(high, -1)]);
    if (high >= 1) domains.push([Math.max(low, 1), high]);
    domains.forEach(function (domain) {
      var lo = domain[0], hi = domain[1];
      var first, last;
      try { first = fn(lo); last = fn(hi); } catch (_) { return; }
      var ascending = last >= first;
      while (lo <= hi) {
        var mid = Math.floor((lo + hi) / 2), current;
        try { current = fn(mid); } catch (_) { break; }
        add(mid);
        if (current === wanted) { lo = hi = mid; break; }
        if ((current < wanted) === ascending) lo = mid + 1;
        else hi = mid - 1;
      }
      for (var raw = Math.max(domain[0], hi - 2);
        raw <= Math.min(domain[1], lo + 2); raw++) add(raw);
    });
    var hasPrior = priorRaw !== undefined && priorRaw !== null && Number.isFinite(Number(priorRaw));
    var evaluated = Object.keys(candidates).map(Number).map(function (raw) {
      try { return { raw: raw, value: shown(fn(raw)) }; } catch (_) { return null; }
    }).filter(Boolean).sort(function (a, b) {
      var da = Math.abs(a.value - wanted), db = Math.abs(b.value - wanted);
      if (da !== db) return da - db;
      if (hasPrior) {
        var pa = Math.abs(a.raw - Number(priorRaw)), pb = Math.abs(b.raw - Number(priorRaw));
        if (pa !== pb) return pa - pb;
      }
      var aa = Math.abs(a.raw), ab = Math.abs(b.raw);
      return aa !== ab ? aa - ab : a.raw - b.raw;
    });
    if (!evaluated.length) throw new Error('equation has no usable raw values');
    var best = evaluated[0], quanta = [];
    [best.raw - 1, best.raw + 1].forEach(function (raw) {
      if (raw < low || raw > high) return;
      try {
        var q = Math.abs(shown(fn(raw)) - best.value);
        if (q > 0) quanta.push(q);
      } catch (_) { /* no neighbour */ }
    });
    var quantum = quanta.length ? Math.min.apply(Math, quanta) : 0;
    var displayQuantum = decimalpl !== null ? Math.pow(10, -decimalpl) : 0;
    var tolerance = Math.max(quantum / 2, displayQuantum / 2, 1e-9);
    if (Math.abs(best.value - wanted) > tolerance + Math.abs(wanted) * 1e-12) {
      throw new Error(String(wanted) + ' cannot be represented; nearest is '
        + best.value + ' (raw ' + best.raw + ')');
    }
    return best;
  }

  function flagWordMatchesMask(rawWord, maskInt) {
    // 32-bit unsigned bitwise safe helper (JS & is signed 32-bit, so >>> 0 makes unsigned).
    return (((rawWord >>> 0) & (maskInt >>> 0)) >>> 0) === (maskInt >>> 0);
  }

  function applyXdfChanges(xdf, image, changes, addressBase) {
    if (!Array.isArray(changes) || !changes.length) {
      throw new Error('at least one map change is required');
    }
    if (changes.length > 4096) throw new Error('a tuning build is limited to 4096 explicit changes');
    if (addressBase === null || addressBase === undefined) {
      addressBase = suggestAddressBase(xdf, image.bytes.length);
    }

    var indexed = changes.map(function (ch, idx) {
      var k = String((ch && ch.kind) || '').toLowerCase();
      var r = String((ch && (ch.id || ch.item_id || ch.title)) || '');
      var d = 0;
      if (k === 'table' && r) {
        var m = xdf.tables.filter(function (cand) {
          var cid = itemIdOf(cand, 'table');
          return cid === r || cand.title === r;
        });
        if (m.length === 1) d = tableDepth(xdf, m[0]);
      }
      return { depth: d, idx: idx, change: ch };
    }).sort(function (a, b) { return a.depth !== b.depth ? a.depth - b.depth : a.idx - b.idx; });

    var bytes = new Uint8Array(image.bytes), appliedByIdx = {}, touched = {}, touchedBytes = {}, touchedFlagBits = {};
    indexed.forEach(function (entry) {
      var change = entry.change || {};
      var kind = String(change.kind || '').toLowerCase();
      var ref = String(change.id || change.item_id || change.title || '');

      if (kind === 'flag') {
        var fMatches = (xdf.flags || []).filter(function (cand) {
          var cid = itemIdOf(cand, 'flag');
          return cid === ref || cand.title === ref;
        });
        if (fMatches.length !== 1) {
          throw new Error(ambiguousRefMessage(xdf.flags || [], 'flag', ref));
        }
        var flag = fMatches[0];
        var fid = itemIdOf(flag, 'flag');
        var fKey = 'flag:' + fid;
        if (touched[fKey]) throw new Error(flag.title + ': flag is changed more than once');
        touched[fKey] = true;
        var fOffset = fileOffset(xdf, flag.embedded.address) - addressBase;
        var beforeWord = readEmbedded(flag.embedded, image.bytes, fOffset, xdf.little_endian)[0];
        if (change.expected_raw === undefined || Number(change.expected_raw) !== beforeWord) {
          throw new Error(flag.title + ': source changed; render the source again');
        }
        var wantedBool = typeof change.value === 'boolean' ? change.value : Boolean(Number(change.value));
        var beforeBool = flagWordMatchesMask(beforeWord, flag.mask);
        if (wantedBool === beforeBool) throw new Error(flag.title + ': requested value leaves flag unchanged');
        var fSlot = embeddedPositions(flag.embedded, fOffset)[0];
        var effLe = flag.embedded.little_endian === null ? xdf.little_endian : flag.embedded.little_endian;
        for (var bi = 0; bi < fSlot.size; bi++) {
          var shiftB = effLe ? bi * 8 : (fSlot.size - 1 - bi) * 8;
          var bmask = Math.floor(flag.mask / Math.pow(2, shiftB)) & 0xFF;
          if (!bmask) continue;
          var bpos = fSlot.pos + bi;
          if (touchedBytes[bpos] || ((touchedFlagBits[bpos] || 0) & bmask)) {
            throw new Error(flag.title + ': overlapping byte/bit writes in this change set');
          }
        }
        for (var bj = 0; bj < fSlot.size; bj++) {
          var shiftJ = effLe ? bj * 8 : (fSlot.size - 1 - bj) * 8;
          var bmaskJ = Math.floor(flag.mask / Math.pow(2, shiftJ)) & 0xFF;
          if (bmaskJ) touchedFlagBits[fSlot.pos + bj] = (touchedFlagBits[fSlot.pos + bj] || 0) | bmaskJ;
        }
        var curWord = readEmbedded(flag.embedded, bytes, fOffset, xdf.little_endian)[0];
        var nextWord = wantedBool
          ? (((curWord >>> 0) | (flag.mask >>> 0)) >>> 0)
          : (((curWord >>> 0) & (~(flag.mask >>> 0) >>> 0)) >>> 0);
        writeEmbedded(flag.embedded, bytes, fOffset, xdf.little_endian, [nextWord]);
        appliedByIdx[entry.idx] = {
          kind: 'flag', id: fid, axis: '', index: null, title: flag.title,
          row: null, col: null, x: '', y: '', units: '',
          mask: '0x' + flag.mask.toString(16).toUpperCase(),
          before_raw: beforeWord, after_raw: nextWord,
          before: beforeBool, requested: wantedBool, after: wantedBool, quantized: false,
        };
        return;
      }

      if (kind === 'patch') {
        var pMatches = (xdf.patches || []).filter(function (cand) {
          var cid = itemIdOf(cand, 'patch');
          return cid === ref || cand.title === ref;
        });
        if (pMatches.length !== 1) {
          throw new Error(ambiguousRefMessage(xdf.patches || [], 'patch', ref));
        }
        var patch = pMatches[0];
        var pid = itemIdOf(patch, 'patch');
        var pKey = 'patch:' + pid;
        if (touched[pKey]) throw new Error(patch.title + ': patch is changed more than once');
        touched[pKey] = true;
        var pInfo = inspectPatch(xdf, patch, image.bytes, addressBase);
        var expHex = change.expected_hex;
        var curHex = pInfo.entries.map(function (e) { return e.current_hex.toLowerCase(); });
        if (!Array.isArray(expHex) || expHex.length !== curHex.length
            || expHex.some(function (h, hi) { return String(h || '').trim().toLowerCase() !== curHex[hi]; })) {
          throw new Error(patch.title + ': source bytes changed; render the source again');
        }
        var wantApply = typeof change.value === 'boolean' ? change.value : Boolean(Number(change.value));
        var writes = [], pByteSet = [];
        patch.entries.forEach(function (pe) {
          var ppos = fileOffset(xdf, pe.address) - addressBase;
          var beforeB = image.bytes.slice(ppos, ppos + pe.size);
          var targetB;
          if (wantApply) {
            if (pe.base_bytes !== null && !change.allow_base_mismatch
                && !bytesEqual(beforeB, pe.base_bytes) && !bytesEqual(beforeB, pe.patch_bytes)) {
              throw new Error(patch.title + ': source bytes do not match patch basedata');
            }
            targetB = pe.patch_bytes;
          } else {
            if (pe.base_bytes === null) {
              throw new Error(patch.title + ': patch defines no basedata and cannot be reverted');
            }
            targetB = pe.base_bytes;
          }
          for (var pb = ppos; pb < ppos + pe.size; pb++) {
            if (touchedBytes[pb] || touchedFlagBits[pb]) {
              throw new Error(patch.title + ': overlapping byte writes in this change set');
            }
            pByteSet.push(pb);
          }
          writes.push({ pos: ppos, before: beforeB, after: targetB });
        });
        if (writes.every(function (w) { return bytesEqual(w.before, w.after); })) {
          throw new Error(patch.title + ': requested patch state leaves image unchanged');
        }
        pByteSet.forEach(function (pb) { touchedBytes[pb] = true; });
        writes.forEach(function (w) { bytes.set(w.after, w.pos); });
        appliedByIdx[entry.idx] = {
          kind: 'patch', id: pid, axis: '', index: null, title: patch.title,
          row: null, col: null, x: '', y: '', units: '',
          before_raw: curHex, after_raw: writes.map(function (w) { return bytesToHexUpper(w.after).toLowerCase(); }),
          before: !!pInfo.applied, requested: wantApply, after: wantApply, quantized: false,
        };
        return;
      }

      var lookupKind = kind === 'axis' ? 'table' : kind;
      var items = lookupKind === 'table' ? xdf.tables
        : lookupKind === 'constant' ? xdf.constants : [];
      if (!items.length) throw new Error('unknown change kind ' + JSON.stringify(kind));
      var matches = items.filter(function (candidate) {
        var candidateId = itemIdOf(candidate, lookupKind);
        return candidateId === ref || candidate.title === ref;
      });
      if (matches.length !== 1) {
        throw new Error(ambiguousRefMessage(items, lookupKind, ref));
      }
      var owner = matches[0], item = owner, row = 0, col = 0;
      var axisName = '';
      if (kind === 'axis') {
        axisName = String(change.axis || '').toLowerCase();
        if (axisName !== 'x' && axisName !== 'y') throw new Error(owner.title + ': invalid axis');
        item = owner[axisName];
        if (!item.embedded) throw new Error(owner.title + ': static axis cannot be edited');
        row = Number(change.index);
        if (!Number.isInteger(row) || row < 0 || row >= item.embedded.cols) {
          throw new Error(owner.title + ': axis index is outside the axis');
        }
      } else if (kind === 'table') {
        row = Number(change.row); col = Number(change.col);
        if (!Number.isInteger(row) || !Number.isInteger(col)
          || row < 0 || row >= item.embedded.rows
          || col < 0 || col >= item.embedded.cols) {
          throw new Error(item.title + ': cell is outside the table');
        }
      }
      var index = kind === 'table' ? row * item.embedded.cols + col
        : kind === 'axis' ? row : 0;
      var id = itemIdOf(owner, lookupKind);
      var title = kind === 'axis' ? owner.title + ' (' + axisName + ' axis)' : item.title;
      var key = kind + ':' + id + ':' + axisName + ':' + index;
      if (touched[key]) throw new Error(title + ': cell is changed more than once');
      touched[key] = true;
      var offset = fileOffset(xdf, item.embedded.address) - addressBase;
      var raws = readEmbedded(item.embedded, image.bytes, offset, xdf.little_endian);
      var beforeRaw = raws[index];
      if (change.expected_raw === undefined) {
        throw new Error(title + ': source changed; render the source again');
      }
      if (item.embedded.is_float) {
        if (Math.abs(Number(change.expected_raw) - beforeRaw) > Math.max(1e-7, Math.abs(beforeRaw) * 1e-6)) {
          throw new Error(title + ': source changed; render the source again');
        }
      } else if (Number(change.expected_raw) !== beforeRaw) {
        throw new Error(title + ': source changed; render the source again');
      }
      var decimals = kind === 'axis' ? null : item.decimalpl;
      var eqBefore = (kind === 'table' && item.that_refs && item.that_refs.length)
        ? cellEquation(xdf, item, image.bytes, row, col, addressBase) : item.math;
      var eqWorking = (kind === 'table' && item.that_refs && item.that_refs.length)
        ? cellEquation(xdf, item, bytes, row, col, addressBase) : item.math;
      var converted = inverseMath(eqWorking, change.value, item.embedded, decimals, beforeRaw, xdf.little_endian);
      if (converted.raw === beforeRaw) throw new Error(title + ': requested value is unchanged');
      var before = compileMath(eqBefore)(beforeRaw);
      if (decimals !== null) before = round(before, decimals);
      var slot = embeddedPositions(item.embedded, offset)[index];
      for (var byteIndex = slot.pos; byteIndex < slot.pos + slot.size; byteIndex++) {
        if (touchedBytes[byteIndex] || touchedFlagBits[byteIndex]) {
          throw new Error(title + ': overlapping byte writes in this change set');
        }
        touchedBytes[byteIndex] = true;
      }
      var cellLayout = Object.assign({}, item.embedded, {
        rows: 1, cols: 1, major_stride_bits: 0, minor_stride_bits: 0, column_major: false,
      });
      writeEmbedded(cellLayout, bytes, slot.pos, xdf.little_endian, [converted.raw]);
      appliedByIdx[entry.idx] = {
        kind: kind, id: id, axis: axisName,
        index: kind === 'axis' ? index : null, title: title,
        row: kind === 'table' ? row : null, col: kind === 'table' ? col : null,
        x: kind === 'table' ? String(change.x || '') : '',
        y: kind === 'table' ? String(change.y || '') : '', units: item.units,
        before_raw: beforeRaw, after_raw: converted.raw,
        before: before, requested: Number(change.value), after: converted.value,
        quantized: converted.value !== Number(change.value),
      };
    });
    var applied = [];
    for (var outIdx = 0; outIdx < changes.length; outIdx++) applied.push(appliedByIdx[outIdx]);
    return { bytes: bytes, changes: applied, address_base: addressBase };
  }

  function diffXdf(xdf, before, after, addressBase) {
    var a = before.bytes, b = after.bytes;
    if (a.length !== b.length) {
      throw new Error('images differ in size (' + a.length + ' vs ' + b.length
        + '); compare like with like');
    }
    if (addressBase === null || addressBase === undefined) {
      addressBase = suggestAddressBase(xdf, a.length);
    }
    var tables = [];
    xdf.tables.forEach(function (table) {
      var offset = fileOffset(xdf, table.embedded.address) - addressBase;
      var beforeRows, afterRows, x, y, xAfter, yAfter;
      try {
        beforeRows = tableValues(xdf, table, a, offset, xdf.little_endian, addressBase);
        afterRows = tableValues(xdf, table, b, offset, xdf.little_endian, addressBase);
        var xOffset = table.x.embedded
          ? fileOffset(xdf, table.x.embedded.address) - addressBase : offset;
        var yOffset = table.y.embedded
          ? fileOffset(xdf, table.y.embedded.address) - addressBase : offset;
        x = axisLabels(xdf, table.x, a, xOffset, addressBase,
          xdf.little_endian).labels;
        y = axisLabels(xdf, table.y, a, yOffset, addressBase,
          xdf.little_endian).labels;
        xAfter = axisLabels(xdf, table.x, b, xOffset, addressBase,
          xdf.little_endian).labels;
        yAfter = axisLabels(xdf, table.y, b, yOffset, addressBase,
          xdf.little_endian).labels;
      } catch (exc) {
        tables.push({ title: table.title, error: String(exc.message || exc) });
        return;
      }
      var cells = [];
      beforeRows.forEach(function (rowA, r) {
        (afterRows[r] || []).forEach(function (vb, c) {
          var va = rowA[c];
          if (va !== vb) {
            cells.push({
              row: r, col: c,
              x: c < x.length ? x[c] : String(c),
              y: r < y.length ? y[r] : String(r),
              before: va, after: vb,
            });
          }
        });
      });
      var axisChanges = [];
      [["x", x, xAfter, table.x], ["y", y, yAfter, table.y]]
        .forEach(function (entry) {
          entry[1].forEach(function (value, index) {
            if (value !== entry[2][index]) {
              axisChanges.push({
                axis: entry[0], index: index, units: entry[3].units,
                before: value, after: entry[2][index],
              });
            }
          });
        });
      if (cells.length || axisChanges.length) {
        tables.push({
          id: itemIdOf(table, 'table'),
          title: table.title, category: table.category, units: table.units,
          changed_cells: cells.length,
          cells: cells.slice(0, 512),
          cells_truncated: cells.length > 512,
          axis_changes: axisChanges,
        });
      }
    });

    var constants = [];
    xdf.constants.forEach(function (constant) {
      var offset = fileOffset(xdf, constant.embedded.address) - addressBase;
      try {
        var fn = compileMath(constant.math);
        var va = fn(readEmbedded(constant.embedded, a, offset, xdf.little_endian)[0]);
        var vb = fn(readEmbedded(constant.embedded, b, offset, xdf.little_endian)[0]);
        if (constant.decimalpl !== null) {
          va = round(va, constant.decimalpl);
          vb = round(vb, constant.decimalpl);
        }
        if (va !== vb) {
          constants.push({
            title: constant.title, units: constant.units,
            before: va, after: vb,
          });
        }
      } catch (exc) { /* unreadable in one of the two: nothing to compare */ }
    });

    var flags = [];
    (xdf.flags || []).forEach(function (flag) {
      var offset = fileOffset(xdf, flag.embedded.address) - addressBase;
      try {
        var wa = readEmbedded(flag.embedded, a, offset, xdf.little_endian)[0];
        var wb = readEmbedded(flag.embedded, b, offset, xdf.little_endian)[0];
        var ba = flagWordMatchesMask(wa, flag.mask);
        var bb = flagWordMatchesMask(wb, flag.mask);
        if (ba !== bb) {
          flags.push({
            title: flag.title, mask: '0x' + flag.mask.toString(16).toUpperCase(),
            before: ba, after: bb,
          });
        }
      } catch (exc) { /* unreadable */ }
    });

    var patches = [];
    (xdf.patches || []).forEach(function (patch) {
      try {
        var ia = inspectPatch(xdf, patch, a, addressBase);
        var ib = inspectPatch(xdf, patch, b, addressBase);
        var hA = ia.entries.map(function (e) { return e.current_hex; });
        var hB = ib.entries.map(function (e) { return e.current_hex; });
        if (JSON.stringify(hA) !== JSON.stringify(hB)) {
          patches.push({
            title: patch.title,
            before_state: ia.state, after_state: ib.state,
            before_applied: ia.applied, after_applied: ib.applied,
          });
        }
      } catch (exc) { /* unreadable */ }
    });

    return {
      xdf: { title: xdf.title, path: xdf.path },
      image_size: a.length,
      address_base: addressBase,
      identical: !tables.length && !constants.length && !flags.length && !patches.length,
      tables: tables,
      constants: constants,
      flags: flags,
      patches: patches,
    };
  }

  /* ======================================================================
   * 5. Synthesising a flash image
   * ======================================================================
   * The local workstation reads 311,296 real bytes out of a real ECU. There
   * is no ECU here, so the demo builds an image that behaves like one: an
   * IAW vector table at offset 0, the identity strings the simulated ECU
   * reports, code-like filler at a believable entropy, and — where a
   * bundled XDF says a table lives — a smooth, plausible calibration
   * surface written at exactly that address with that table's own scaling.
   *
   * The definitions are real. The numbers are invented. Every payload that
   * carries them says so.
   */

  function xdfIndex() {
    return (data().xdfs || []);
  }

  /* The definition file to synthesise against: the richest GuzziDiag XDF
   * whose filename starts with this ECU family's id (5AM_..., 15M_..., ...),
   * skipping the EEPROM definitions, which describe a different region. */
  function xdfForEcu(ecuId) {
    var prefix = String(ecuId || '').toUpperCase() + '_';
    var best = null;
    xdfIndex().forEach(function (entry) {
      var name = entry.path.split('/').pop().toUpperCase();
      if (name.indexOf(prefix) !== 0 || name.indexOf('EEPROM') >= 0) return;
      if (!best || entry.tables > best.tables) best = entry;
    });
    return best;
  }

  var xdfCache = {};

  function loadXdf(entry) {
    if (xdfCache[entry.path]) return Promise.resolve(xdfCache[entry.path]);
    return fetch(entry.url, { cache: 'force-cache' }).then(function (r) {
      if (!r.ok) throw new Error(entry.path + ': HTTP ' + r.status);
      return r.arrayBuffer();
    }).then(function (buffer) {
      var bytes = new Uint8Array(buffer);
      var text = new TextDecoder('utf-8').decode(bytes);
      var xdf = parseXdf(text, entry.path);
      xdf.sha256 = sha256(bytes);
      xdfCache[entry.path] = xdf;
      return xdf;
    });
  }

  function invertMath(equation) {
    var fn = compileMath(equation);
    var f0 = fn(0), f1 = fn(1), f2 = fn(2);
    var slope = f1 - f0;
    if (Math.abs((f2 - f1) - slope) < 1e-9 && Math.abs(slope) > 1e-12) {
      return function (target) { return (target - f0) / slope; };
    }
    return function (target, lo, hi) {        // monotonic bisection
      var a = lo === undefined ? 0 : lo;
      var b = hi === undefined ? 65535 : hi;
      var rising = fn(b) >= fn(a);
      for (var i = 0; i < 48; i++) {
        var mid = (a + b) / 2;
        var value = fn(mid);
        if ((value < target) === rising) a = mid; else b = mid;
      }
      return (a + b) / 2;
    };
  }

  function rawLimits(embedded) {
    var bits = embedded.size_bits;
    if (embedded.signed) {
      return { lo: -Math.pow(2, bits - 1), hi: Math.pow(2, bits - 1) - 1 };
    }
    return { lo: 0, hi: Math.pow(2, bits) - 1 };
  }

  /* What a table of this name and unit plausibly holds. ``fx`` runs 0..1
   * across the columns and ``fy`` 0..1 down the rows — load and speed on a
   * 3-D map, a single sweep on a 2-D one. */
  function surfaceFor(title, units) {
    var text = (title + ' ' + units).toLowerCase();
    var has = function (needle) { return text.indexOf(needle) >= 0; };

    if (has('rpm') || has('giri')) {
      return function (fx) { return 650 + fx * 7350; };
    }
    if (has('km/h') || has('speed')) {
      return function (fx) { return 10 + fx * 190; };
    }
    if (has('ms') || has('inject') || has('fuel') || has('iniez')) {
      return function (fx, fy) {
        return 1.1 + 6.4 * fx * (0.55 + 0.45 * fy)
          + 0.25 * Math.sin(fx * 6.2) * (0.3 + fy * 0.7);
      };
    }
    if (has('spark') || has('advance') || has('ignition') || has('anticipo')
        || has('\u00b0') || has('deg')) {
      return function (fx, fy) {
        return 8 + 26 * (1 - Math.pow(fx, 1.4)) * (0.45 + 0.55 * fy)
          + 1.5 * Math.sin(fy * 5.0);
      };
    }
    if (has('lambda') || has('afr')) {
      return function (fx, fy) { return 14.7 - 1.9 * Math.pow(fx, 2) * (0.4 + 0.6 * fy); };
    }
    if (has('temp') || has('\u00b0c')) {
      return function (fx) { return -10 + fx * 120; };
    }
    if (has('%') || has('duty') || has('trim') || has('correct')) {
      return function (fx, fy) { return 100 * (0.35 + 0.6 * fx * (0.4 + 0.6 * fy)); };
    }
    if (has('volt') || has(' v')) {
      return function (fx) { return 11.5 + fx * 3.0; };
    }
    if (has('mbar') || has('press') || has('map')) {
      return function (fx) { return 220 + fx * 780; };
    }
    return null;
  }

  function paintTable(xdf, table, bytes, addressBase) {
    var offset = fileOffset(xdf, table.embedded.address) - addressBase;
    var span = Math.ceil(spanBits(table.embedded) / 8);
    if (offset < 0 || offset + span > bytes.length) return false;

    var limits = rawLimits(table.embedded);
    var rows = table.embedded.rows, cols = table.embedded.cols;
    var surface = surfaceFor(table.title, table.units);
    var invert = invertMath(table.math);
    var raws = [];
    for (var r = 0; r < rows; r++) {
      for (var c = 0; c < cols; c++) {
        var fx = cols > 1 ? c / (cols - 1) : 0.5;
        var fy = rows > 1 ? r / (rows - 1) : 0.5;
        var raw;
        if (surface) {
          raw = invert(surface(fx, fy), limits.lo, limits.hi);
        } else {
          // No idea what this table means: a smooth raw ramp still renders
          // as something continuous in whatever unit it carries.
          raw = limits.lo + (limits.hi - limits.lo)
            * (0.18 + 0.64 * (0.6 * fx + 0.4 * fy)
              + 0.03 * Math.sin(fx * 7 + fy * 3));
        }
        raws.push(clamp(Math.round(raw), limits.lo, limits.hi));
      }
    }
    writeEmbedded(table.embedded, bytes, offset, xdf.little_endian, raws);
    return true;
  }

  function paintAxis(xdf, axis, bytes, addressBase) {
    if (!axis.embedded) return;
    var offset = fileOffset(xdf, axis.embedded.address) - addressBase;
    var span = Math.ceil(spanBits(axis.embedded) / 8);
    if (offset < 0 || offset + span > bytes.length) return;
    var limits = rawLimits(axis.embedded);
    var count = axis.embedded.cols;
    var surface = surfaceFor(axis.units + ' ' + axis.ident, axis.units);
    var invert = invertMath(axis.math);
    var raws = [];
    for (var i = 0; i < count; i++) {
      var fx = count > 1 ? i / (count - 1) : 0;
      var raw = surface
        ? invert(surface(fx, fx), limits.lo, limits.hi)
        : limits.lo + (limits.hi - limits.lo) * (0.05 + 0.9 * fx);
      raws.push(clamp(Math.round(raw), limits.lo, limits.hi));
    }
    writeEmbedded(axis.embedded, bytes, offset, xdf.little_endian, raws);
  }

  /* A legend is not a map: its data is the *list* of breakpoints that other
   * tables' axes are labelled with (engine temperature, RPM, TPS...). Sweep
   * it along its element order, so a synthesised image makes those linked
   * axis labels read like the engineering values they are. */
  function paintLegend(xdf, legend, bytes, addressBase) {
    if (!legend.embedded) return;
    var offset = fileOffset(xdf, legend.embedded.address) - addressBase;
    var span = Math.ceil(spanBits(legend.embedded) / 8);
    if (offset < 0 || offset + span > bytes.length) return;
    var limits = rawLimits(legend.embedded);
    var count = legend.embedded.rows * legend.embedded.cols;
    var surface = surfaceFor(legend.title, legend.units);
    var invert = invertMath(legend.math);
    var raws = [];
    for (var i = 0; i < count; i++) {
      var fx = count > 1 ? i / (count - 1) : 0;
      var raw = surface
        ? invert(surface(fx, fx), limits.lo, limits.hi)
        : limits.lo + (limits.hi - limits.lo) * (0.05 + 0.9 * fx);
      raws.push(clamp(Math.round(raw), limits.lo, limits.hi));
    }
    writeEmbedded(legend.embedded, bytes, offset, xdf.little_endian, raws);
  }

  function fillerBytes(size, seed) {
    /* Firmware is not noise: it is mostly a small alphabet of opcodes and
     * near-zero operands, which is why a real dump sits around 5-6 bits of
     * entropy per byte and an encrypted container sits at 8. */
    var next = H.rng(seed || 4242);
    var bytes = new Uint8Array(size);
    var common = [0x00, 0x00, 0x00, 0xFF, 0x4E, 0x71, 0x60, 0x66, 0x67, 0x2F,
      0x10, 0x20, 0x30, 0x12, 0x22, 0x32, 0x6B, 0x4A, 0x08, 0x01, 0x02, 0x03,
      0x04, 0x06, 0x0C, 0x0E, 0x18, 0x1C, 0x40, 0x41, 0x42, 0x48];
    for (var i = 0; i < size; i++) {
      var pick = next();
      if (pick < 0.72) bytes[i] = common[Math.floor(next() * common.length)];
      else bytes[i] = Math.floor(next() * 256) & 0xFF;
    }
    return bytes;
  }

  function putAscii(bytes, offset, text) {
    for (var i = 0; i < text.length && offset + i < bytes.length; i++) {
      bytes[offset + i] = text.charCodeAt(i) & 0x7F;
    }
  }

  /* The identity block every synthesised image carries at 0x120: the Marelli
   * banner, then the ECU's own identification fields. Factored out so the
   * wrong-hardware-family fixture can repaint it on a copy of a good image
   * - the one difference that must make a file unflashable. */
  function paintIdentityBlock(bytes, family, identity) {
    var at = 0x120;
    putAscii(bytes, at, 'MAGNETI MARELLI  ' + (family || ''));
    at += 64;
    Object.keys(identity || {}).forEach(function (field) {
      // Clear the slot first: a shorter value must not leave the tail of a
      // longer one behind it.
      for (var i = 0; i < 32 && at + i < bytes.length; i++) bytes[at + i] = 0x20;
      putAscii(bytes, at, field + ' ' + identity[field]);
      at += 32;
    });
    putAscii(bytes, at, 'SIMULATED IMAGE - GuzziOnBoard browser demo');
  }

  function regionSpec(profile, region) {
    var memory = profile.memory || {};
    var regions = memory.regions || {};
    return regions[region] || null;
  }

  /* Build the image. Returns a promise because the XDF it paints against is
   * fetched from the site. */
  function synthesiseImage(profile, region, identity, options) {
    options = options || {};
    var spec = regionSpec(profile, region);
    if (!spec || !spec.size) {
      return Promise.reject(bad('the ' + region + ' region of ' + profile.family
        + ' has no declared geometry, so there is nothing to read'));
    }
    var bytes = fillerBytes(spec.size, options.seed || 4242);

    // An IAW vector table: 64 four-byte entries, each opening with 0xFA.
    for (var v = 0; v < 64; v++) {
      bytes[v * 4] = VECTOR_MARKER;
      bytes[v * 4 + 1] = (0x40 + v) & 0xFF;
      bytes[v * 4 + 2] = (v * 7) & 0xFF;
      bytes[v * 4 + 3] = (v * 29) & 0xFF;
    }

    // The strings a real dump carries, taken from the simulated ECU's own
    // identity block rather than typed in again here.
    paintIdentityBlock(bytes, profile.family, identity);

    var entry = options.xdf || xdfForEcu(profile.id);
    if (!entry) {
      return Promise.resolve({ bytes: bytes, painted: null });
    }
    return loadXdf(entry).then(function (xdf) {
      var base = suggestAddressBase(xdf, bytes.length);
      var painted = 0;
      var legends = [];
      xdf.tables.forEach(function (table) {
        paintAxis(xdf, table.x, bytes, base);
        paintAxis(xdf, table.y, bytes, base);
        [table.x, table.y].forEach(function (axis) {
          if (axis.target && legends.indexOf(axis.target) < 0) {
            legends.push(axis.target);
          }
        });
        if (paintTable(xdf, table, bytes, base)) painted++;
      });
      // Legends are painted after the table pass so their breakpoints win.
      legends.forEach(function (legend) {
        paintLegend(xdf, legend, bytes, base);
      });
      return { bytes: bytes, painted: painted, xdf: xdf, entry: entry, address_base: base };
    }).catch(function () {
      // The definition could not be fetched (offline, or a trimmed deploy).
      // An unpainted image is still a usable image; maps will just look flat.
      return { bytes: bytes, painted: null };
    });
  }

  /* A second image that differs from the first in a way the map diff can
   * name: every fuelling table 6% richer. This is what "I changed the map
   * and want to see exactly what moved" looks like. */
  function enrichFuel(source, xdf, addressBase, factor) {
    var bytes = new Uint8Array(source);
    xdf.tables.forEach(function (table) {
      var text = (table.title + ' ' + table.units).toLowerCase();
      if (text.indexOf('ms') < 0 && text.indexOf('inject') < 0
        && text.indexOf('fuel') < 0 && text.indexOf('iniez') < 0) return;
      var offset = fileOffset(xdf, table.embedded.address) - addressBase;
      var span = Math.ceil(spanBits(table.embedded) / 8);
      if (offset < 0 || offset + span > bytes.length) return;
      var limits = rawLimits(table.embedded);
      var raws;
      try {
        raws = readEmbedded(table.embedded, bytes, offset, xdf.little_endian);
      } catch (exc) { return; }
      raws = raws.map(function (raw) {
        return clamp(Math.round(raw * factor), limits.lo, limits.hi);
      });
      writeEmbedded(table.embedded, bytes, offset, xdf.little_endian, raws);
    });
    return bytes;
  }

  /* ======================================================================
   * 6. Long jobs, time-compressed
   * ======================================================================
   * A 5AM flash read is 311,296 bytes at K-Line speed: about twenty minutes,
   * twice that for a verified backup. Waiting twenty minutes for a demo
   * would teach nobody anything, so the same phases run over about three
   * seconds — and every progress line and every result says how much real
   * time it stands for.
   */

  var DEMO_JOB_SECONDS = 3.0;

  var JOB = {
    name: '', state: 'idle', started: 0, finished: 0, running: false,
    progress: null, result: null, error: null,
  };

  function jobStatus() {
    return {
      name: JOB.name, state: JOB.state, started: JOB.started,
      finished: JOB.finished || null, running: JOB.running,
      progress: JOB.progress, result: JOB.result, error: JOB.error,
      simulated: true,
      compression: JOB.compression || null,
      note: JOB.note || '',
    };
  }

  function realMinutes(profile, passes) {
    var minutes = ((profile.memory || {}).approx_read_minutes) || 0;
    return minutes * (passes || 1);
  }

  /* ``phases`` is [{phase, total, share, message(done,total)}]; ``finish``
   * produces the result once the clock runs out. */
  function startJob(name, phases, finish, options) {
    options = options || {};
    if (JOB.running) {
      throw httpError(409, 'a ' + JOB.name + ' job is already running', 'busy');
    }
    var seconds = options.seconds || DEMO_JOB_SECONDS;
    JOB.name = name;
    JOB.state = 'running';
    JOB.running = true;
    JOB.started = epoch();
    JOB.finished = 0;
    JOB.result = null;
    JOB.error = null;
    JOB.compression = options.real_minutes
      ? {
        real_seconds: Math.round(options.real_minutes * 60),
        demo_seconds: seconds,
        factor: Math.round(options.real_minutes * 60 / seconds),
        note: 'Time-compressed: ' + options.real_minutes + ' minutes of real '
          + 'K-Line transfer shown in ' + seconds + ' seconds.',
      }
      : null;
    JOB.note = options.note || SIM;

    var totalShare = phases.reduce(function (sum, p) { return sum + (p.share || 1); }, 0);
    var startedAt = mono();
    var tick = function () {
      var elapsed = mono() - startedAt;
      var fraction = clamp(elapsed / seconds, 0, 1);
      var walked = fraction * totalShare;
      var cursor = 0;
      var current = phases[phases.length - 1];
      var within = 1;
      for (var i = 0; i < phases.length; i++) {
        var share = phases[i].share || 1;
        if (walked <= cursor + share || i === phases.length - 1) {
          current = phases[i];
          within = clamp((walked - cursor) / share, 0, 1);
          break;
        }
        cursor += share;
      }
      var done = Math.round(current.total * within);
      JOB.progress = {
        phase: current.phase,
        done: done,
        total: current.total,
        fraction: within,
        eta_s: Math.max(0, round(seconds * (1 - fraction), 1)),
        message: current.message ? current.message(done, current.total) : '',
        simulated: true,
        real_eta_s: JOB.compression
          ? Math.round(JOB.compression.real_seconds * (1 - fraction)) : null,
      };
      if (fraction >= 1) {
        clearInterval(JOB.timer);
        JOB.timer = null;
        Promise.resolve().then(finish).then(function (result) {
          JOB.result = result;
          JOB.state = 'done';
        }).catch(function (exc) {
          JOB.error = String((exc && exc.message) || exc);
          JOB.state = 'failed';
        }).then(function () {
          JOB.running = false;
          JOB.finished = epoch();
        });
      }
    };
    JOB.timer = setInterval(tick, 100);
    tick();
    return jobStatus();
  }

  var addressMessage = function (start) {
    return function (done) {
      return '0x' + ('000000' + (start + done).toString(16).toUpperCase()).slice(-6);
    };
  };

  /* ======================================================================
   * 7. ECU memory: read, backup, validate, write, verify
   * ====================================================================== */

  function currentProfile() {
    var profile = WS.sessionProfile || WS.selection.profile;
    if (!profile) throw httpError(409, 'select a vehicle first', 'not_connected');
    return profile;
  }

  var WRITER_ACK = 'I have an external recovery plan and accept unverified ECU write risk';
  var EXTERNAL_BACKUP_ACK = 'I confirm this file is a verified full backup from this exact ECU';

  function hasImplementedWriter(profile) {
    var mem = (profile && profile.memory) || {};
    var proto = mem.protocol || (profile && profile.id === '5am' ? 'iaw_transfer' : '');
    return proto === 'iaw_transfer' || proto === 'kwp_transfer';
  }

  function memoryCapabilities(profile) {
    var memory = profile.memory || {};
    var implWriter = hasImplementedWriter(profile);
    var unlocked = !!(implWriter && WS.gate.allow_unverified_writers);
    var writeSupported = !!memory.write_supported || unlocked;
    var rawRegions = memory.regions || {};
    var outRegions = {};
    var implRegions = [];
    Object.keys(rawRegions).forEach(function (rname) {
      var rcopy = Object.assign({}, rawRegions[rname]);
      if (implWriter) implRegions.push(rname);
      if (unlocked) rcopy.writable = true;
      outRegions[rname] = rcopy;
    });
    return {
      ecu: profile.id,
      family: profile.family,
      protocol: memory.protocol || (profile.id === '5am' ? 'iaw_transfer' : 'kwp_transfer'),
      regions: outRegions,
      read_supported: !!memory.read_supported,
      write_supported: writeSupported,
      has_implemented_writer: implWriter,
      implemented_writer_available: implWriter && implRegions.length > 0,
      implemented_writer_regions: implRegions,
      unverified_writer_unlocked: unlocked,
      unverified_hardware_writes_enabled: !!WS.gate.allow_unverified_writers,
      unverified_hardware_writer_unlocked: unlocked,
      unverified_writer_acknowledgement: WRITER_ACK,
      external_backup_acknowledgement: EXTERNAL_BACKUP_ACK,
      write_blocked_reason: writeSupported ? '' : (memory.write_blocked_reason || ''),
      simulated: true,
      simulation_note: (memory.simulation_note || '')
        + ' In this hosted demo the image itself is synthesised in your '
        + 'browser and the transfer is time-compressed to about '
        + DEMO_JOB_SECONDS + ' seconds; against a real ECU it is '
        + (realMinutes(profile, 1) || 20) + ' minutes a pass.',
      security_required: true,
      security_available: WS.gate.allow_unverified_keys,
      hardware_note: memory.hardware_note || '',
      estimated_read_minutes: memory.approx_read_minutes || null,
    };
  }

  var CHECKPOINTS = {};

  /* Fixture images on the virtual bench that exist to demonstrate a safety
   * behaviour rather than to be flashed. Listed so the UI can say where they
   * are and what should happen when they are aimed at the ECU. */
  function demoHazardImages() {
    var out = [];
    Object.keys(FS).forEach(function (path) {
      var image = FS[path];
      var hazard = image.meta && image.meta.demo_hazard;
      if (hazard !== 'wrong-hardware-family') return;
      out.push({
        path: path,
        hazard: hazard,
        hardware: (image.identity && image.identity.Hardware) || '',
        ecu_hardware: (WS.identity && WS.identity.fields
          && WS.identity.fields.Hardware) || '',
        note: 'Same size, same vector table, same painted tables - but its '
          + 'identity block belongs to a different hardware family. Validate '
          + 'it, or point the write at it: the hardware-family gate must '
          + 'refuse it, because flashing across families (an HW1xx image '
          + 'into an HW3xx ECU, or any other mix) bricks the ECU.',
      });
    });
    return out;
  }

  /* ------------------------------------------------------------------
   * Base maps: the guaranteed way back
   * ------------------------------------------------------------------
   * The local workstation keeps verified backups in ~/.guzzionboard/
   * basemaps and re-hashes the file before every write. This tab has no
   * disk, so the vault lives in memory for as long as the page does -
   * the rules it enforces (first verified backup becomes the base map,
   * later ones are extra restore points, no write without an intact one)
   * are the same ones safety.py applies.
   */
  var BASEMAPS = {};

  function baseMapKey(profile, region) {
    var hardware = WS.identity && WS.identity.fields
      ? String(WS.identity.fields.Hardware || '').replace(/\s+/g, '') : '';
    return [profile.id, hardware.toUpperCase(), region || 'flash']
      .filter(Boolean).join('/');
  }

  function baseMapStatus(region) {
    var profile = currentProfile();
    region = region || 'flash';
    var key = baseMapKey(profile, region);
    var entry = BASEMAPS[key];
    if (!entry) {
      return {
        key: key, present: false, intact: false, region: region,
        ecu_id: profile.id, ecu_family: profile.family, restore_points: [],
        simulated: true,
        reason: 'no base map saved for this ECU yet - save one before any '
          + 'write is allowed',
      };
    }
    var image = FS[entry.path];
    var intact = !!image && sha256(image.bytes) === entry.sha256;
    return {
      key: key, present: !!image, intact: intact, region: region,
      ecu_id: profile.id, ecu_family: profile.family,
      path: entry.path, sha256: entry.sha256, bytes: entry.bytes,
      saved_at: entry.saved_at, saved_at_text: entry.saved_at_text,
      note: entry.note, restore_points: entry.restore_points,
      directory: 'in this browser tab (the workstation uses '
        + '~/.guzzionboard/basemaps)',
      simulated: true,
      reason: intact ? '' : 'the saved base map is no longer in this tab',
    };
  }

  function storeBaseMap(region, image, note) {
    var profile = currentProfile();
    var key = baseMapKey(profile, region);
    var record = {
      path: image.path, sha256: sha256(image.bytes),
      bytes: image.bytes.length, saved_at: epoch(),
      saved_at_text: new Date().toISOString().replace('T', ' ').slice(0, 19),
      note: note || 'saved automatically from a verified backup',
      restore_points: [],
    };
    var existing = BASEMAPS[key];
    var isBase = !existing;
    if (isBase) {
      BASEMAPS[key] = record;
    } else {
      existing.restore_points = (existing.restore_points || []).concat([{
        path: record.path, sha256: record.sha256, bytes: record.bytes,
        saved_at: record.saved_at, saved_at_text: record.saved_at_text,
        note: 'additional restore point',
      }]).slice(-10);
    }
    syncBaseMapGate(region);
    var status = baseMapStatus(region);
    status.is_base_map = isBase;
    status.stored = record;
    return status;
  }

  function syncBaseMapGate(region) {
    var status = baseMapStatus(region);
    WS.gate.state.base_map = !!status.intact;
    WS.gate.state.base_map_path = status.path || '';
    return status;
  }

  function restorePlan(region) {
    var status = baseMapStatus(region);
    if (!status.intact) return Object.assign({}, status, { ready: false, steps: [] });
    return Object.assign({}, status, {
      ready: true,
      steps: [
        'Keep the ECU powered from a charger for the whole restore.',
        'Enable programming and acknowledge the risk.',
        'Validate ' + status.path + ' against this ECU.',
        'Write ' + status.path + ' back to the ' + (region || 'flash') + ' region.',
        'Re-read and compare the SHA-256 with '
          + String(status.sha256).slice(0, 16) + '\u2026 before powering down.',
      ],
    });
  }

  D.register('GET', '/api/memory/basemap', function (query) {
    var region = (query && query.region) || 'flash';
    return [200, {
      base_map: baseMapStatus(region),
      restore: restorePlan(region),
      vault: Object.keys(BASEMAPS).map(function (key) {
        return Object.assign({ key: key }, BASEMAPS[key]);
      }),
      directory: 'in this browser tab (the workstation uses '
        + '~/.guzzionboard/basemaps)',
      simulated: true,
    }];
  });

  D.register('POST', '/api/memory/basemap', function (body) {
    var region = body.region || 'flash';
    var path = body.path || WS.gate.state.backup_path;
    if (!path) {
      throw bad("a 'path' to a verified image is required (or take a verified "
        + 'backup first, which saves one automatically)');
    }
    var image = imageAt(path);
    var key = baseMapKey(currentProfile(), region);
    if (body.replace && BASEMAPS[key]) {
      var superseded = BASEMAPS[key];
      delete BASEMAPS[key];
      var replaced = storeBaseMap(region, image, 'operator-replaced base map');
      BASEMAPS[key].restore_points = (BASEMAPS[key].restore_points || [])
        .concat([Object.assign({}, superseded, { note: 'superseded base map',
          restore_points: undefined })]);
      return [200, { base_map: baseMapStatus(region), result: replaced }];
    }
    var result = storeBaseMap(region, image, body.note || 'filed by the operator');
    return [200, { base_map: baseMapStatus(region), result: result }];
  });

  D.register('POST', '/api/memory/basemap/restore', function (body) {
    var plan = restorePlan(body.region || 'flash');
    if (!plan.ready) throw bad(plan.reason || 'no intact base map on file for this ECU');
    return [200, { restore: plan }];
  });

  D.register('GET', '/api/memory', function () {
    var profile = currentProfile();
    var regions = (profile.memory || {}).regions || {};
    var checkpoints = {};
    Object.keys(regions).forEach(function (name) {
      checkpoints[name] = CHECKPOINTS[name] || null;
    });
    return [200, {
      base_map: baseMapStatus('flash'),
      capabilities: memoryCapabilities(profile),
      job: jobStatus(),
      checkpoints: checkpoints,
      acknowledgement: 'I have a verified backup and accept the risk',
      writer_acknowledgement: WRITER_ACK,
      external_backup_acknowledgement: EXTERNAL_BACKUP_ACK,
      programming_enabled: WS.gate.allow_programming,
      unverified_keys_accepted: WS.gate.allow_unverified_keys,
      unverified_writers_accepted: !!WS.gate.allow_unverified_writers,
      demo_images: demoHazardImages(),
      simulated: true,
      demo_note: 'Simulated ECU memory. The image is synthesised in this tab '
        + 'and every transfer is time-compressed.',
    }];
  });

  D.register('GET', '/api/memory/progress', function () {
    return [200, jobStatus()];
  });

  function securityGate() {
    if (!WS.gate.allow_unverified_keys) {
      throw httpError(
        409,
        'only unverified key providers are available (iaw5am-kwp-divmod). The '
        + 'key algorithm is transcribed from 5am_util and has never been '
        + "confirmed against a Guzzi-fitted ECU. Tick 'accept unverified key "
        + "providers' to continue — in this demo that risk is simulated, on a "
        + 'real bike it is a lockout.',
        'security_unavailable'
      );
    }
  }

  function readJob(profile, region, options) {
    options = options || {};
    var spec = regionSpec(profile, region);
    if (!spec || !spec.size) {
      throw bad('the ' + region + ' region of ' + profile.family + ' has no '
        + 'declared geometry here, so a read would be a guess');
    }
    securityGate();
    var passes = options.passes || 1;
    var phases = [];
    for (var pass = 0; pass < passes; pass++) {
      phases.push({
        phase: passes > 1 ? 'read pass ' + (pass + 1) : 'read',
        total: spec.size,
        share: 1,
        message: addressMessage(spec.start),
      });
    }
    var identity = WS.identity ? WS.identity.fields : null;
    return startJob(
      (passes > 1 ? 'backup:' : 'read:') + region,
      phases,
      function () {
        return synthesiseImage(profile, region, identity, {}).then(function (built) {
          var image = {
            ecu_id: profile.id, region: region, source: 'read',
            bytes: built.bytes, identity: identity, read_at: epoch(),
            meta: {
              protocol: memoryCapabilities(profile).protocol,
              duration_s: DEMO_JOB_SECONDS,
              region: spec,
              simulated: true,
              painted_tables: built.painted,
              painted_from: built.entry ? built.entry.path : null,
            },
          };
          var name = profile.id + '-' + region + '-'
            + (passes > 1 ? stamp() : 'read') + '.bin';
          saveImage(IMAGE_DIR + name, image);
          LAST_IMAGE = image;
          if (passes > 1) {
            // A backup is read twice and compared; the simulation is
            // deterministic, so the two passes agree — as they should.
            WS.gate.state.verified_backup = true;
            WS.gate.state.backup_path = image.path;
            // The first verified backup also becomes the base map, so the
            // way back exists before anyone reaches the write panel.
            storeBaseMap(region, image);
            CHECKPOINTS[region] = {
              path: image.path, at: image.read_at, verified: true,
            };
          }
          // A second image that differs in a nameable way, so the map diff
          // view has something to compare on a fresh page.
          if (built.xdf) {
            var tunedBytes = enrichFuel(built.bytes, built.xdf,
              built.address_base, 1.06);
            var tuned = {
              ecu_id: profile.id, region: region, source: 'edited',
              bytes: tunedBytes, identity: identity, read_at: epoch(),
              meta: {
                simulated: true, derived_from: image.path,
                edit: 'every fuelling table 6% richer, applied in the browser',
              },
            };
            saveImage(IMAGE_DIR + profile.id + '-' + region + '-tuned-demo.bin', tuned);
          }

          // The file the hardware-family gate exists for. It is perfect in
          // every structural way - same ECU id, same size, same vector
          // table, same painted tables - but its identity block came off an
          // HW1xx unit, and this ECU reports HW6xx. Flashing across
          // hardware families is what bricks ECUs ("Don't flash HW1xx
          // versions in a HW3xx ECU and vice versa. You will brick your
          // ECU!" - the 7SM reference documentation), so this fixture sits
          // on the virtual bench for anyone to validate or aim the write
          // at, and the gate has to refuse it both times.
          var wrongIdentity = {};
          Object.keys(identity || {}).forEach(function (field) {
            wrongIdentity[field] = identity[field];
          });
          wrongIdentity.Hardware = 'IAW5AMHW100';
          var wrongBytes = new Uint8Array(built.bytes);
          paintIdentityBlock(wrongBytes, profile.family, wrongIdentity);
          saveImage(IMAGE_DIR + profile.id + '-' + region
            + '-wrong-family-demo.bin', {
            ecu_id: profile.id, region: region, source: 'edited',
            bytes: wrongBytes, identity: wrongIdentity, read_at: epoch(),
            meta: {
              simulated: true, derived_from: image.path,
              edit: 'identity block of a different hardware family '
                + '(IAW5AMHW100, an HW1xx unit)',
              demo_hazard: 'wrong-hardware-family',
            },
          });

          var result = {
            path: image.path,
            describe: describeImage(image),
            simulated: true,
            note: 'Synthesised image, ' + (built.painted === null
              ? 'no map definition available to paint against'
              : built.painted + ' tables painted from '
                + (built.entry ? built.entry.path : 'a bundled XDF'))
              + '. ' + SIM,
          };
          if (passes > 1) {
            result.verified = true;
            result.attempts = passes;
          }
          return result;
        });
      },
      {
        real_minutes: realMinutes(profile, passes),
        note: 'Time-compressed simulation of a ' + region + ' '
          + (passes > 1 ? 'backup (two verified passes)' : 'read') + '.',
      }
    );
  }

  var LAST_IMAGE = null;

  D.register('POST', '/api/memory/read', function (body) {
    var profile = currentProfile();
    return [202, readJob(profile, body.region || 'flash', { passes: 1 })];
  });

  D.register('POST', '/api/memory/backup', function (body) {
    var profile = currentProfile();
    return [202, readJob(profile, body.region || 'flash', { passes: 2 })];
  });

  function imageAt(path) {
    var image = FS[path];
    if (!image) {
      throw bad('no image at ' + JSON.stringify(path) + ' in this tab. The '
        + 'hosted demo has no disk: read or back up the ECU first, and use '
        + 'the path it gives you. Known images: '
        + (Object.keys(FS).join(', ') || 'none yet'));
    }
    return image;
  }

  function validateImage(image, profile, region) {
    var spec = regionSpec(profile, region) || {};
    var findings = [];
    var bytes = image.bytes;

    if (spec.size) {
      if (bytes.length === spec.size) {
        findings.push({ level: 'ok', check: 'size', detail: bytes.length + ' bytes, exactly as expected' });
      } else {
        findings.push({
          level: 'fatal', check: 'size',
          detail: 'image is ' + bytes.length + ' bytes, the ' + region
            + ' region of ' + profile.family + ' is ' + spec.size + ' bytes',
        });
      }
    } else {
      findings.push({
        level: 'warn', check: 'size',
        detail: 'no declared size for the ' + region + ' region of '
          + profile.family + '; cannot confirm this image belongs here',
      });
    }

    if (isBlank(bytes)) {
      findings.push({ level: 'fatal', check: 'blank', detail: 'image is entirely 0x00 or 0xFF' });
    }

    if (spec.expect_vector_table) {
      if (looksLikeVectorTable(bytes)) {
        findings.push({ level: 'ok', check: 'vector-table', detail: 'IAW vector table present at offset 0' });
      } else {
        var head = [];
        for (var i = 0; i < 16 && i < bytes.length; i++) head.push(H.hex2(bytes[i]));
        findings.push({
          level: 'fatal', check: 'vector-table',
          detail: 'no IAW vector table at offset 0 (starts ' + head.join(' ')
            + '). This is usually an encrypted .ddg container or an image for '
            + 'a different ECU, not a flashable binary.',
        });
      }
    }

    var entropy = entropyEstimate(bytes);
    if (entropy > 7.8) {
      findings.push(looksLikeVectorTable(bytes)
        ? {
          level: 'warn', check: 'entropy',
          detail: 'entropy ' + entropy.toFixed(2) + ' bits/byte is unusually '
            + 'high for firmware, but the vector table is intact',
        }
        : {
          level: 'fatal', check: 'entropy',
          detail: 'entropy ' + entropy.toFixed(2) + ' bits/byte and no vector '
            + 'table - this is an encrypted or compressed container, not a '
            + 'flashable image',
        });
    }

    var targetHw = WS.identity && WS.identity.fields
      ? String(WS.identity.fields.Hardware || '').trim() : '';
    var imageHw = hardwareStrings(bytes);
    if (targetHw && imageHw.length) {
      var family = hardwareFamily(targetHw);
      var families = imageHw.map(hardwareFamily);
      if (family && families.indexOf(family) >= 0) {
        findings.push({ level: 'ok', check: 'hardware', detail: 'image matches ' + targetHw });
      } else {
        findings.push({
          level: 'fatal', check: 'hardware',
          detail: 'ECU reports ' + targetHw + ' but the image carries '
            + imageHw.join(', ') + '. Flashing across hardware families '
            + 'bricks the ECU.',
        });
      }
    } else if (targetHw) {
      findings.push({
        level: 'warn', check: 'hardware',
        detail: 'ECU reports ' + targetHw + ' but the image embeds no hardware '
          + 'string, so compatibility cannot be confirmed',
      });
    } else {
      findings.push({
        level: 'warn', check: 'hardware',
        detail: 'ECU identity unknown; identify the ECU before writing',
      });
    }

    var fatal = findings.filter(function (f) { return f.level === 'fatal'; });
    var warnings = findings.filter(function (f) { return f.level === 'warn'; });
    return {
      ok: !fatal.length,
      fatal: fatal.length,
      warnings: warnings.length,
      findings: findings,
      image: describeImage(image),
      simulated: true,
      note: 'The checks are the workstation\'s own; the image they are run '
        + 'against was synthesised in this tab.',
    };
  }

  D.register('POST', '/api/memory/validate', function (body) {
    var profile = currentProfile();
    if (!body.path) throw bad("a 'path' to an image file is required");
    return [200, validateImage(imageAt(body.path), profile, body.region || 'flash')];
  });

  D.register('POST', '/api/memory/check-write', function (body) {
    var profile = currentProfile();
    var region = body.region || 'flash';
    var opts = {
      profile: profile, capability: 'memory_write', requires_engine_off: true,
      writer_unlocked: !!(hasImplementedWriter(profile) && WS.gate.allow_unverified_writers),
    };
    if (body.path) {
      var image = imageAt(body.path);
      opts.image_hardware = image.identity && image.identity.Hardware
        ? String(image.identity.Hardware) : '';
      opts.image_embedded_hardware = hardwareStrings(image.bytes);
    }
    var decision = WS.gate.evaluate('write:' + region, 'irreversible', opts);
    return [200, decision];
  });

  D.register('POST', '/api/memory/attest-backup', function (body) {
    var profile = currentProfile();
    var region = body.region || 'flash';
    if (String(body.acknowledgement || '').trim() !== EXTERNAL_BACKUP_ACK) {
      throw httpError(403, 'attest-backup refused: repeat exactly: ' + JSON.stringify(EXTERNAL_BACKUP_ACK), 'safety');
    }
    if (!body.path) throw bad("a 'path' to an image file is required");
    var image = imageAt(body.path);
    var validation = validateImage(image, profile, region);
    if (!validation.ok) {
      throw httpError(409, 'external backup failed validation: '
        + validation.findings.filter(function (f) { return f.level === 'fatal'; })
          .map(function (f) { return f.check + ': ' + f.detail; }).join('; '),
        'validation');
    }
    WS.gate.state.verified_backup = true;
    WS.gate.state.backup_path = image.path;
    var baseResult = storeBaseMap(region, image, body.note || 'operator-attested external backup');
    CHECKPOINTS[region] = { path: image.path, at: epoch(), verified: true, attested: true };
    WS.gate.audit.push({ at: epoch(), event: 'external backup attested: ' + image.path });
    return [200, {
      attested: true,
      verified: true,
      path: image.path,
      bytes: image.bytes.length,
      sha256: validation.image && validation.image.checksums ? validation.image.checksums.sha256 : sha256(image.bytes),
      sliced_from_full_dump: false,
      describe: validation.image || null,
      region: region,
      validation: validation,
      base_map: baseMapStatus(region),
      result: baseResult,
      simulated: true,
    }];
  });

  D.register('POST', '/api/programming/enable', function (body) {
    var ack = 'I have a verified backup and accept the risk';
    if (String(body.acknowledgement || '').trim() !== ack) {
      throw httpError(403, 'enable-programming refused: acknowledgement: to '
        + "enable ECU programming, repeat exactly: '" + ack + "'", 'safety');
    }
    WS.gate.allow_programming = true;
    WS.gate.mode = 'programming';
    if (body.allow_unverified_keys) WS.gate.allow_unverified_keys = true;
    if (body.allow_unverified_writers) {
      if (String(body.writer_acknowledgement || '').trim() !== WRITER_ACK) {
        throw httpError(403, 'unlock-writer refused: repeat exactly: ' + JSON.stringify(WRITER_ACK), 'safety');
      }
      WS.gate.allow_unverified_writers = true;
    }
    WS.gate.audit.push({
      at: epoch(),
      event: 'programming enabled (simulated ECU, browser demo)',
    });
    return [200, {
      programming_enabled: true,
      unverified_keys_accepted: WS.gate.allow_unverified_keys,
      unverified_writers_accepted: !!WS.gate.allow_unverified_writers,
      simulated: true,
    }];
  });

  D.register('POST', '/api/programming/disable', function () {
    WS.gate.allow_programming = false;
    WS.gate.allow_unverified_writers = false;
    WS.gate.mode = 'simulator';
    WS.gate.audit.push({ at: epoch(), event: 'programming disabled' });
    return [200, { programming_enabled: false, unverified_writers_accepted: false }];
  });

  D.register('POST', '/api/programming/unlock-writer', function (body) {
    if (String(body.acknowledgement || '').trim() !== WRITER_ACK) {
      throw httpError(403, 'unlock-writer refused: repeat exactly: ' + JSON.stringify(WRITER_ACK), 'safety');
    }
    WS.gate.allow_unverified_writers = true;
    if (body.allow_unverified_keys) WS.gate.allow_unverified_keys = true;
    WS.gate.audit.push({ at: epoch(), event: 'implemented hardware writer unlocked for session' });
    var profile = WS.sessionProfile || WS.selection.profile;
    return [200, {
      unverified_hardware_writes_enabled: true,
      unverified_writers_accepted: true,
      unverified_keys_accepted: WS.gate.allow_unverified_keys,
      capabilities: profile ? memoryCapabilities(profile) : null,
      simulated: true,
    }];
  });

  D.register('POST', '/api/programming/lock-writer', function () {
    WS.gate.allow_unverified_writers = false;
    WS.gate.audit.push({ at: epoch(), event: 'implemented hardware writer locked' });
    var profile = WS.sessionProfile || WS.selection.profile;
    return [200, {
      unverified_hardware_writes_enabled: false,
      unverified_writers_accepted: false,
      capabilities: profile ? memoryCapabilities(profile) : null,
      simulated: true,
    }];
  });

  D.register('POST', '/api/security/unverified', function (body) {
    WS.gate.allow_unverified_keys = !!body.accept;
    WS.gate.audit.push({
      at: epoch(),
      event: body.accept
        ? 'unverified key providers accepted for this session'
        : 'unverified key providers refused',
    });
    return [200, {
      allow_unverified_keys: WS.gate.allow_unverified_keys,
      simulated: true,
    }];
  });

  D.register('POST', '/api/memory/write', function (body) {
    var profile = currentProfile();
    var region = body.region || 'flash';
    if (!body.path || !body.token) throw bad("'path' and 'token' are both required");
    var image = imageAt(body.path);

    // Structure and provenance first, exactly like the local write path:
    // never silently reinterpret a dump for another region or ECU.
    if (image.region !== region) {
      throw httpError(409, "image is labelled for region '" + image.region
        + "', not '" + region + "'", 'validation');
    }
    if (image.ecu_id && image.ecu_id !== profile.id) {
      throw httpError(409, "image belongs to ECU '" + image.ecu_id
        + "', not '" + profile.id + "'", 'validation');
    }

    // The hardware-family gate, on the concrete image and before the token
    // is spent: flashing an image from one hardware family into another
    // (HW1xx into HW3xx, or any other mix) bricks the ECU, and this demo
    // refuses it the same way the installed workstation does.
    var decision = WS.gate.evaluate('write:' + region, 'irreversible', {
      profile: profile, capability: 'memory_write', requires_engine_off: true,
      writer_unlocked: !!(hasImplementedWriter(profile) && WS.gate.allow_unverified_writers),
      image_hardware: image.identity && image.identity.Hardware
        ? String(image.identity.Hardware) : '',
      image_embedded_hardware: hardwareStrings(image.bytes),
    });
    if (!decision.allowed) {
      throw httpError(403, 'refusing to write: ' + decision.reason, 'safety');
    }

    WS.gate.consume(body.token, 'write:' + region);
    securityGate();
    var spec = regionSpec(profile, region) || {};
    var validation = validateImage(image, profile, region);
    if (!validation.ok) {
      throw httpError(409, 'refusing to write: ' + validation.findings
        .filter(function (f) { return f.level === 'fatal'; })
        .map(function (f) { return f.check + ': ' + f.detail; }).join('; '),
      'validation');
    }
    return [202, startJob('write:' + region, [
      { phase: 'erase', total: spec.size || image.bytes.length, share: 0.5, message: addressMessage(spec.start || 0) },
      { phase: 'write', total: spec.size || image.bytes.length, share: 2, message: addressMessage(spec.start || 0) },
      { phase: 'verify', total: spec.size || image.bytes.length, share: 1, message: addressMessage(spec.start || 0) },
    ], function () {
      // The ECU now holds what was written: that is what a write means.
      var written = {
        ecu_id: profile.id, region: region, source: 'write',
        bytes: new Uint8Array(image.bytes), identity: image.identity,
        read_at: epoch(),
        meta: {
          protocol: memoryCapabilities(profile).protocol,
          duration_s: DEMO_JOB_SECONDS * 1.5,
          region: spec, simulated: true, written_from: image.path,
        },
      };
      ECU_CONTENT = written;
      return {
        path: image.path,
        verified: true,
        attempts: 1,
        blocks: spec.block ? Math.ceil(written.bytes.length / spec.block) : null,
        describe: describeImage(written),
        simulated: true,
        note: 'Simulated write: the bytes were "programmed" into the in-tab '
          + 'ECU model and read back for verification. Against a real 5AM '
          + 'this is the one operation GuzziOnBoard still refuses — the key '
          + 'algorithm has never been confirmed on a Guzzi-fitted ECU, and a '
          + 'failed write is a brick.',
      };
    }, {
      real_minutes: Math.max(1, Math.round(realMinutes(profile, 1) * 0.6)),
      note: 'Time-compressed simulation of erase, write and verify.',
    })];
  });

  var ECU_CONTENT = null;

  /* ======================================================================
   * 8. Maps and tables
   * ======================================================================
   * The XDFs are real third-party definition files, vendored into this
   * repository and published by Pages alongside this page; the browser
   * fetches and parses the same bytes the Python workstation reads. The
   * dump they are rendered against is the synthesised one, so the shape of
   * every table is real and the calibration in it is not.
   */

  function xdfEntryFor(ref) {
    var wanted = String(ref || '').trim();
    var found = null;
    xdfIndex().forEach(function (entry) {
      if (found) return;
      // Filename first: XDF titles collide ("15M Marelli" is on several
      // unrelated files), and resolving by a shared title would quietly
      // render the dump against the wrong bike's definitions.
      if (entry.path.split('/').pop() === wanted || entry.path === wanted) found = entry;
    });
    if (!found) {
      var byTitle = xdfIndex().filter(function (e) { return e.title === wanted; });
      if (byTitle.length === 1) return byTitle[0];
      if (byTitle.length > 1) {
        throw bad(JSON.stringify(wanted) + ' is the title of ' + byTitle.length
          + ' different definitions; select one by filename');
      }
      throw bad('no XDF named ' + JSON.stringify(wanted) + ' in the bundled '
        + 'library. The hosted demo can only use the ' + xdfIndex().length
        + ' definitions shipped with the project — the local workstation also '
        + 'reads ~/.guzzionboard/xdfs.');
    }
    return found;
  }

  function addressBaseOf(body) {
    var base = body.address_base;
    if (base === null || base === undefined || base === '') return null;
    var value = /^0[xX]/.test(String(base))
      ? parseInt(String(base), 16) : parseInt(String(base), 10);
    if (isNaN(value)) throw bad('address_base ' + JSON.stringify(base) + ' is not a number');
    return value;
  }

  /* The same grouping maps.group_xdfs() does on the workstation: one
   * group per brand, each holding one sub-group per ECU family, so the
   * chooser can keep a Ducati 1198 definition away from a V7. */
  function groupXdfs(entries) {
    var groups = {};
    entries.forEach(function (entry) {
      var fits = (entry.fits && entry.fits.length) ? entry.fits
        : [{ brand: entry.brand || '', brand_label: entry.brand_label || 'Uncatalogued' }];
      var seen = {};
      fits.forEach(function (fit) {
        var label = fit.brand_label || 'Uncatalogued';
        if (seen[label]) return;
        seen[label] = true;
        var group = groups[label] || (groups[label] = {
          brand: fit.brand || '', brand_label: label, families: {},
        });
        var family = entry.family || 'unknown';
        (group.families[family] || (group.families[family] = []))
          .push(entry.filename);
      });
    });
    return Object.keys(groups).sort(function (a, b) {
      return a.toLowerCase() < b.toLowerCase() ? -1 : 1;
    }).map(function (label) {
      var group = groups[label];
      return {
        brand: group.brand, brand_label: label,
        families: Object.keys(group.families).sort().map(function (family) {
          return { family: family, files: group.families[family].sort() };
        }),
      };
    });
  }

  function mapsVehicle() {
    var selection = WS.selection || {};
    var profile = WS.sessionProfile || selection.profile;
    return {
      make: selection.make || '', model: selection.model || '',
      ecu_id: profile ? profile.id : '',
      ecu_family: profile ? profile.family : '',
    };
  }

  /* ---------------------------------------------- protocol updates
   * The catalog is data, so a confirmed capability is a data update: a signed
   * pack, verified against a key pinned in advance, reviewed against an exact
   * catalog revision. A hosted page has no files, no network and no signature
   * verification, so it can show the shipped posture and validate a bundle's
   * structure - and must refuse everything that needs the real install. The
   * refusals below are the product's own rules, not a demo limitation:
   * a simulator session confirms nothing about hardware, and a promotion is
   * never applied without a signature check. */
  D.register('GET', '/api/protocol-updates', function () {
    var selection = D.helpers.describeSelection();
    var profile = selection.ecu;
    return [200, {
      status: {
        directory: '~/.guzzionboard/protocol',
        source_url: 'https://github.com/ahardkore/GuzziOnBoard/releases/latest/download/protocol-update.json',
        trusted_keys: {}, bundled_keyring: 'guzzionboard/catalog/protocol_keys.json',
        local_keyring: '~/.guzzionboard/protocol/keys.json',
        applied: false, pack_source: 'shipped-catalog',
        applied_status: {
          state: 'none',
          detail: 'Hosted demo: the shipped catalog, exactly as published.',
        },
        note: 'Protocol updates carry read-level promotions only. Writing, control '
          + 'actions and a family\'s overall confidence are never changed by an update.',
        how: 'The installed application builds a confirmation from its own session log, '
          + 'verifies a signed pack against a pinned key, and applies it here.',
      },
      selection: profile ? {
        ecu: profile.id, family: profile.family, confidence: profile.confidence,
        capabilities: profile.capabilities,
        effective_capabilities: profile.effective_capabilities,
        physical_supported: !!(profile.session && profile.session.physical_supported),
        field_confirmation: profile.field_confirmation || {},
      } : null,
      session: null,
      confirmations: [],
      confirmation_dir: '~/.guzzionboard/confirmations',
      install_marker: 'demo0000000000000',
      submission: {
        url: 'https://github.com/ahardkore/GuzziOnBoard/issues/new',
        template: 'protocol-confirmation.yml',
      },
      claimable: ['handshake', 'identify', 'live', 'dtc_read', 'dtc_clear', 'actuators',
        'routine', 'memory_read', 'memory_backup', 'discover'],
      not_claimable: ['write', 'write_session', 'programming_session', 'image_validate', 'erase'],
      simulated: true,
      note: 'Hosted demo: nothing here can fetch a pack, pin a key or freeze a session. '
        + 'The shipped catalog is shown as published.',
    }];
  });

  D.register('POST', '/api/protocol-updates/check', function () {
    throw bad('The hosted demo cannot check for protocol updates: it has no local '
      + 'keyring and no network, and a pack that is not verified against a key you '
      + 'pinned in advance is not trustworthy. Use the installed application. '
      + '(simulated demo: no fetch was attempted)', { simulated: true });
  });

  D.register('POST', '/api/protocol-updates/apply', function () {
    throw bad('The hosted demo cannot apply a protocol update. Applying requires a '
      + 'signature check, a catalog-revision check and a local overlay - none of '
      + 'which a web page has. (simulated demo: nothing was applied)',
      { simulated: true });
  });

  D.register('POST', '/api/protocol-updates/revert', function () {
    throw bad('The hosted demo has no applied protocol update to revert: it always '
      + 'runs the shipped catalog. (simulated demo: nothing was changed)',
      { simulated: true });
  });

  D.register('POST', '/api/protocol-updates/pin-key', function () {
    throw bad('The hosted demo cannot pin a trusted key, because it could not verify '
      + 'a pack with one. Key pinning is a local, inspectable file operation in the '
      + 'installed application. (simulated demo: no key was stored)',
      { simulated: true });
  });

  D.register('POST', '/api/protocol-updates/unpin-key', function () {
    throw bad('The hosted demo has no local keyring to change. (simulated demo: '
      + 'no key was removed)', { simulated: true });
  });

  D.register('POST', '/api/confirmations/build', function () {
    throw bad('This demo *is* the simulator, and a simulated session confirms nothing '
      + 'about hardware - that is the same rule the installed application enforces. '
      + 'Run a session against the real ECU, then build the bundle there. '
      + '(simulated demo: no bundle was created)', { simulated: true });
  });

  D.register('POST', '/api/confirmations/verify', function () {
    throw bad('The hosted demo cannot recompute a confirmation: verification needs the '
      + 'frozen JSONL capture that travels with the bundle, and this page has no '
      + 'files. Use the installed application. (simulated demo: no capture was read)',
      { simulated: true });
  });

  D.register('POST', '/api/confirmations/validate', function (body) {
    /* The structural half is a pure function, so the demo can do it honestly:
     * it mirrors guzzionboard/confirmations.py:validate_bundle() and labels the
     * result as a browser-side check, not an endorsement. */
    var value = body.bundle;
    if (!value || value.schema !== 'guzzionboard.protocol-confirmation/v1'
        || !value.id || !/^conf-[0-9a-f]{6,32}$/.test(String(value.id))
        || !value.ecu || !/^[0-9a-f]{64}$/.test(String(value.ecu.catalog_fingerprint || ''))
        || !value.session || !/^[0-9a-f]{64}$/.test(String(value.session.capture_sha256 || ''))
        || !value.claims || !Object.keys(value.claims).length) {
      throw bad('bundle does not satisfy the protocol-confirmation/v1 structure');
    }
    if (['simulator', 'cansim'].indexOf(String(value.session.transport)) >= 0) {
      throw bad('a simulated session cannot be submitted as a field confirmation');
    }
    var claims = Object.keys(value.claims);
    var readable = ['handshake', 'identify', 'live', 'dtc_read', 'dtc_clear', 'actuators',
      'routine', 'memory_read', 'memory_backup', 'discover'];
    var unknown = claims.filter(function (name) {
      return readable.indexOf(name.split(':')[0]) < 0;
    });
    if (unknown.length) throw bad('unknown claim ' + unknown[0]);
    var findings = claims.indexOf('handshake') < 0
      ? ['no handshake claim: the bundle establishes nothing about this family\'s transport']
      : [];
    return [200, {
      ok: true,
      bundle: Object.assign({}, value, { findings: findings }),
      simulated_validation: true,
      note: 'Structure only: the hosted demo cannot recompute the claim digests from '
        + 'the capture. That check runs in the installed application.',
    }];
  });

  D.register('GET', '/api/physical-validation', function () {
    return [200, {
      directory: '~/.guzzionboard/validation', records: [], errors: [],
      physically_validated: false, complete_evidence_records: 0, simulated: true,
      note: 'No real-ECU or dyno evidence is bundled. Simulator and hosted-demo results are not physical validation.',
    }];
  });

  D.register('POST', '/api/physical-validation/validate', function (body) {
    var value = body.manifest;
    if (!value || value.schema !== 'guzzionboard.physical-validation/v1'
        || ['real-ecu', 'dyno'].indexOf(value.kind) < 0
        || ['pass', 'fail', 'incomplete'].indexOf(value.result) < 0
        || !Array.isArray(value.artifacts) || !value.artifacts.length
        || !Array.isArray(value.checks) || !value.checks.length) {
      throw bad('manifest does not satisfy the physical-validation/v1 structure');
    }
    return [200, { valid: true, record: Object.assign({}, value, {
      registry_status: 'evidence-index-incomplete',
      endorsement: 'operator-supplied-not-core-certified', simulated_validation: true,
    }) }];
  });

  D.register('GET', '/api/recommendations', function () {
    return [200, {
      directory: '~/.guzzionboard/recommendations', packages: [], errors: [], bundled: 0,
      simulated: true,
      note: 'No tune values are bundled. Hosted demo cannot access local user/community packages.',
    }];
  });

  D.register('POST', '/api/recommendations/validate', function (body) {
    var value = body.package;
    if (!value || value.schema !== 'guzzionboard.recommendation/v1'
        || !value.id || !value.version || !Array.isArray(value.changes) || !value.changes.length
        || !Array.isArray(value.evidence) || !value.evidence.length) {
      throw bad('package does not satisfy the recommendation/v1 structure');
    }
    return [200, { valid: true, package: Object.assign({}, value, {
      status: 'user-supplied-unendorsed', simulated_validation: true,
    }) }];
  });

  /* What can be tuned per make, straight from demo-data.json. The report is
   * generated by guzzionboard.tune_readiness, so the hosted page states the
   * same verdicts as the desktop build - including the makes with no
   * definition and the Flash: blocked line for every family. */
  D.register('GET', '/api/tune/readiness', function () {
    return [200, data().tune_readiness || {
      schema: 'guzzionboard.tune-readiness/v1', makes: [],
      summary: { makes: 0, tunable_offline: 0, flash_open: 0, orphan_definitions: [] },
      stages: ['definition', 'image', 'edit', 'checksum', 'flash'],
    }];
  });

  D.register('GET', '/api/tune/definitions', function () {
    var readiness = data().tune_readiness || { makes: [] };
    var missing = (readiness.makes || []).filter(function (make) {
      // A definition is what this gap is about; `tunable_now` also requires a
      // checksum path and would list makes whose files already ship.
      return !make.startable;
    }).map(function (make) {
      return {
        make: make.make, models: make.model_count,
        profiles: (make.profiles || []).map(function (p) { return p.profile; }),
        unrouted: !!make.unmapped,
      };
    });
    return [200, {
      gaps: {
        schema: 'guzzionboard.definition-authoring/v1', mode: 'gaps',
        makes_without_definitions: missing, count: missing.length,
        note: 'These makes have catalog profiles and vehicle mappings but no '
          + 'calibration definition. The 2026-12-08 public-research audits found '
          + 'no attributable map layout for them, so none was invented.',
      },
      screen_help: 'Screening a dump runs locally: the hosted demo has no file '
        + 'system, so no region list is produced here.',
      build_help: 'Authoring a definition writes a file under your user data '
        + 'directory and is only available in the installed workstation.',
    }];
  });

  /* Every step of the guided workflow writes to, or reads a file from, the
   * operator's disk. The demo has no file system, so each step is refused by
   * name rather than faked - a fabricated plan hash would be worse than a
   * clear refusal. */
  ['/api/tune/sessions', '/api/tune/definition', '/api/tune/source',
   '/api/tune/edits', '/api/tune/finalize',
      '/api/tune/log-suggestions', '/api/tune/definitions/screen',
   '/api/tune/definitions/build'].forEach(function (route) {
    D.register('POST', route, function () {
      throw bad('The guided tuning workflow writes images to disk, so it runs in '
        + 'the installed workstation. The hosted demo can show which makes are '
        + 'editable and search the definitions, but cannot build a tune file.');
    });
  });

  D.register('GET', '/api/checksum-providers', function () {
    return [200, {
      directory: '~/.guzzionboard/checksums', providers: [], errors: [], simulated: true,
      note: 'Hosted demo cannot execute local checksum plugins or the workstation Honda checksum provider. No calibration checksum is applied in the demo.',
    }];
  });

  D.register('GET', '/api/maps', function () {
    return [200, {
      directory: 'guzzionboard/xdfs, bundled with the project and fetched '
        + 'from this site (the local workstation also reads ~/.guzzionboard/xdfs)',
      bundled_directory: 'guzzionboard/xdfs (fetched from this site)',
      xdfs: xdfIndex().map(function (entry) {
        // The fitment facts (brand, ECU family, the motorcycles the
        // archive publishes this file for) come from the project's
        // catalog.json via demo-data.json, so the chooser can group the
        // library by bike instead of by whatever the author typed in the
        // title field.
        return {
          title: entry.title, path: entry.path, version: entry.version,
          tables: entry.tables, constants: entry.constants,
          flags: entry.flags || 0, patches: entry.patches || 0,
          unsupported: entry.unsupported, region_size: entry.region_size,
          categories: entry.categories,
          filename: entry.filename, brand: entry.brand,
          brand_label: entry.brand_label, family: entry.family,
          label: entry.label, fits: entry.fits, fits_brands: entry.fits_brands,
          catalogued: entry.catalogued, research_only: entry.research_only, source_url: entry.source_url,
        };
      }),
      groups: groupXdfs(xdfIndex()),
      vehicle: mapsVehicle(),
      base_map: (WS.sessionProfile || WS.selection.profile) ? baseMapStatus('flash') : null,
      build: {
        available: true,
        acknowledgement: 'I understand modified maps can damage the engine and accept responsibility',
        requires_recommendation_evidence: true,
        custom_modes: ['operator', 'dyno', 'afr-log'],
        note: 'Map builds are new files made from a hashed source. No tuning '
          + 'values ship without an operator/dyno/log rationale or traceable recommendation.',
      },
      simulated: true,
      demo_note: 'The definitions are the real bundled XDFs. The dump they '
        + 'are rendered against is synthesised in your browser.',
    }];
  });

  var xdfLibraryPayload = null;

  /* The table-level index behind the XDF library finder. It is one generated
   * file rather than a slice of demo-data.json because only this tool needs
   * it: every other visitor would otherwise download 4,280 table rows. */
  D.register('GET', '/api/maps/library', function () {
    if (xdfLibraryPayload) return [200, xdfLibraryPayload];
    return fetch('xdf-library.json', { cache: 'force-cache' }).then(function (response) {
      if (!response.ok) throw new Error('XDF library index: HTTP ' + response.status);
      return response.json();
    }).then(function (payload) {
      xdfLibraryPayload = payload;
      return [200, payload];
    });
  });

  D.register('POST', '/api/maps/render', function (body) {
    if (!body.xdf) throw bad("an 'xdf' (title or .xdf path) is required");
    var baseStatus = baseMapStatus(body.region || 'flash');
    var sourceIsBase = !!body.use_base_map;
    if (sourceIsBase && !baseStatus.intact) {
      throw bad(baseStatus.reason || 'no intact base map is available');
    }
    var path = sourceIsBase ? baseStatus.path : body.path;
    if (!path) throw bad("an image 'path' is required, or set use_base_map=true");
    var image = imageAt(path);
    if (!sourceIsBase && baseStatus.intact && baseStatus.path === path) sourceIsBase = true;
    var base = addressBaseOf(body);
    return loadXdf(xdfEntryFor(body.xdf)).then(function (xdf) {
      var render = renderXdf(xdf, image, base);
      render.xdf.sha256 = xdf.sha256;
      render.image = describeImage(image);
      render.source = {
        path: path, sha256: sha256(image.bytes),
        is_base_map: sourceIsBase,
        base_map: sourceIsBase ? baseStatus : null,
      };
      render.simulated = true;
      render.demo_note = 'Real TunerPro definition, simulated dump: the table '
        + 'names, addresses, axes and scalings come from ' + xdf.path
        + '; the values come from an image this page invented.';
      return [200, render];
    });
  });

  function logNumber(value) {
    if (typeof value === 'number' || typeof value === 'boolean') return Number(value);
    if (typeof value !== 'string') return NaN;
    var text = value.trim();
    // Match ordinary Python float strings, not JavaScript's hexadecimal or empty coercions.
    if (!/^[+-]?(?:(?:\d(?:_?\d)*)(?:\.(?:\d(?:_?\d)*)?)?|\.(?:\d(?:_?\d)*))(?:[eE][+-]?\d(?:_?\d)*)?$/.test(text)) return NaN;
    return Number(text.replace(/_/g, ''));
  }

  // Match Python's round(value, 4) using the exact IEEE-754 binary value.
  // Scaling first in floating point can turn an almost-half into an exact tie.
  function roundLog(value, digits) {
    if (!Number.isFinite(value)) return value;
    var view = new DataView(new ArrayBuffer(8));
    view.setFloat64(0, Math.abs(value), false);
    var bits = view.getBigUint64(0, false), exponent = Number((bits >> 52n) & 2047n);
    var mantissa = bits & ((1n << 52n) - 1n);
    var fraction = exponent ? (1n << 52n) | mantissa : mantissa;
    var binaryExponent = exponent ? exponent - 1075 : -1074;
    var scale = 10n ** BigInt(digits), numerator = fraction * scale, rounded;
    if (binaryExponent >= 0) rounded = numerator << BigInt(binaryExponent);
    else {
      var denominator = 1n << BigInt(-binaryExponent);
      rounded = numerator / denominator;
      var twiceRemainder = (numerator % denominator) * 2n;
      if (twiceRemainder > denominator || (twiceRemainder === denominator && (rounded & 1n))) rounded += 1n;
    }
    var result = Number(rounded) / Number(scale);
    return value < 0 || Object.is(value, -0) ? -result : result;
  }

  function bilinearTargetTable(targetTbl) {
    if (!targetTbl || !Array.isArray(targetTbl.x) || !Array.isArray(targetTbl.y) || !Array.isArray(targetTbl.values)) {
      throw bad('target_afr_table must be a rendered 2D XDF table');
    }
    var txs = targetTbl.x.map(logNumber), tys = targetTbl.y.map(logNumber);
    if (!txs.length || !tys.length || txs.some(function (v) { return !Number.isFinite(v); })
        || tys.some(function (v) { return !Number.isFinite(v); })
        || new Set(txs).size !== txs.length || new Set(tys).size !== tys.length
        || targetTbl.values.length !== tys.length || targetTbl.values.some(function (row) {
          return !Array.isArray(row) || row.length !== txs.length;
        })) {
      throw bad('target_afr_table axes must be numeric');
    }
    var xOrder = txs.map(function (v, idx) { return { v: v, idx: idx }; }).sort(function (a, b) { return a.v - b.v; });
    var yOrder = tys.map(function (v, idx) { return { v: v, idx: idx }; }).sort(function (a, b) { return a.v - b.v; });
    var grid = yOrder.map(function (yo) {
      var row = targetTbl.values[yo.idx] || [];
      return xOrder.map(function (xo) { return logNumber(row[xo.idx]); });
    });
    if (grid.some(function (r) { return r.some(function (v) { return !Number.isFinite(v); }); })) {
      throw bad('target_afr_table values must be numeric');
    }
    var sx = xOrder.map(function (o) { return o.v; }), sy = yOrder.map(function (o) { return o.v; });
    function bracket(axis, val) {
      if (val < axis[0] || val > axis[axis.length - 1]) return null;
      if (axis.length === 1) return [0, 0, 0];
      var hi = 0;
      while (hi < axis.length && axis[hi] < val) hi += 1;
      if (hi < axis.length && axis[hi] === val) return [hi, hi, 0];
      if (!hi || hi >= axis.length) return null;
      var lo = hi - 1, span = axis[hi] - axis[lo];
      return [lo, hi, span > 0 ? (val - axis[lo]) / span : 0];
    }
    return function (xv, yv) {
      var bx = bracket(sx, xv), by = bracket(sy, yv);
      if (!bx || !by) return NaN;
      var z00 = grid[by[0]][bx[0]], z10 = grid[by[0]][bx[1]];
      var z01 = grid[by[1]][bx[0]], z11 = grid[by[1]][bx[1]];
      var top = z00 + (z10 - z00) * bx[2];
      var bot = z01 + (z11 - z01) * bx[2];
      return top + (bot - top) * by[2];
    };
  }

  function checkMapRenderHashes(body, image, xdf) {
    if (body.expected_source_sha256 && body.expected_source_sha256 !== sha256(image.bytes)) throw bad('source image changed since rendering; render again');
    if (body.expected_xdf_sha256 && body.expected_xdf_sha256 !== xdf.sha256) throw bad('XDF changed since rendering; render again');
  }

  D.register('POST', '/api/maps/analyze-log', function (body) {
    if (!body.xdf || !body.table) throw bad("'xdf' and 'table' are required");
    ['x_channel', 'y_channel', 'measured_afr_channel'].forEach(function (name) {
      if (!body[name]) throw bad(name + ' is required');
    });
    var targetChannel = String(body.target_afr_channel || '').trim();
    var hasTargetCh = !!targetChannel;
    var hasTargetConst = body.target_afr_constant !== undefined && body.target_afr_constant !== null && body.target_afr_constant !== '';
    var hasTargetTbl = body.target_afr_table !== undefined && body.target_afr_table !== null && body.target_afr_table !== '';
    var targetSourceCount = (hasTargetCh ? 1 : 0) + (hasTargetConst ? 1 : 0) + (hasTargetTbl ? 1 : 0);
    if (targetSourceCount !== 1) {
      throw bad('provide exactly one target AFR source: target_afr_channel, target_afr_constant, or target_afr_table');
    }
    var targetConstVal = null;
    if (hasTargetConst) {
      targetConstVal = logNumber(body.target_afr_constant);
      if (typeof body.target_afr_constant === 'boolean' || !Number.isFinite(targetConstVal) || targetConstVal < 9 || targetConstVal > 22) {
        throw bad('target_afr_constant must be between 9.0 and 22.0 AFR');
      }
    }
    if (hasTargetCh && body.measured_afr_channel === targetChannel) {
      throw bad('measured and target AFR must use different columns');
    }
    var rows = body.rows;
    if (!Array.isArray(rows) || !rows.length) throw bad('at least one log row is required');
    if (rows.length > 200000) throw bad('log analysis is limited to 200000 rows');
    var minSamples = body.min_samples === undefined ? 3 : logNumber(body.min_samples);
    if (body.min_samples !== undefined && typeof body.min_samples !== 'number' && typeof body.min_samples !== 'boolean') throw bad('min_samples must be an integer from 1 to 1000');
    var limit = body.max_correction_percent === undefined ? 10 : logNumber(body.max_correction_percent);
    var deviationLimit = body.max_afr_stddev === undefined ? 0.5 : logNumber(body.max_afr_stddev);
    var timeChannel = String(body.time_channel || '').trim();
    var timestampUnit = String(body.timestamp_unit || 'seconds').trim().toLowerCase();
    var delayMs = body.wideband_delay_ms === undefined ? 0 : logNumber(body.wideband_delay_ms);
    var settleMs = body.settle_time_ms === undefined ? 500 : logNumber(body.settle_time_ms);
    var gapMs = body.max_time_gap_ms === undefined ? 250 : logNumber(body.max_time_gap_ms);
    var durationMs = body.min_cell_duration_ms === undefined
      ? 1000 : logNumber(body.min_cell_duration_ms);
    function optionalPositive(name) {
      if (body[name] === undefined || body[name] === null || body[name] === '') return null;
      var value = logNumber(body[name]);
      if (!Number.isFinite(value) || value <= 0) throw bad(name + ' must be greater than zero when provided');
      return value;
    }
    var xRateLimit = optionalPositive('max_x_rate_per_s');
    var yRateLimit = optionalPositive('max_y_rate_per_s');
    if (timestampUnit !== 'seconds' && timestampUnit !== 'milliseconds') {
      throw bad("timestamp_unit must be 'seconds' or 'milliseconds'");
    }
    [['wideband_delay_ms', delayMs, true], ['settle_time_ms', settleMs, true],
      ['max_time_gap_ms', gapMs, false]].forEach(function (setting) {
      if (!Number.isFinite(setting[1]) || (setting[2] ? setting[1] < 0 : setting[1] <= 0)
          || setting[1] > 5000) throw bad(setting[0] + ' is outside its allowed range');
    });
    if (gapMs < 1) throw bad('max_time_gap_ms must be from 1 to 5000');
    if (!Number.isFinite(durationMs) || durationMs < 0 || durationMs > 60000) {
      throw bad('min_cell_duration_ms must be from 0 to 60000');
    }
    if (!timeChannel && (delayMs || xRateLimit !== null || yRateLimit !== null)) {
      throw bad('time_channel is required for delay compensation and rate filtering');
    }
    var afrUnit = String(body.afr_unit || 'afr').trim().toLowerCase();
    if (afrUnit !== 'afr' && afrUnit !== 'lambda') throw bad("afr_unit must be 'afr' or 'lambda'");
    var stoichAfr = body.stoich_afr === undefined ? 14.7 : logNumber(body.stoich_afr);
    if (typeof body.stoich_afr === 'boolean' || !Number.isFinite(stoichAfr) || stoichAfr < 6 || stoichAfr > 20) {
      throw bad('stoich_afr must be between 6.0 and 20.0');
    }
    var binningMode = String(body.binning_mode || 'nearest').trim().toLowerCase();
    if (binningMode !== 'nearest' && binningMode !== 'bilinear') throw bad("binning_mode must be 'nearest' or 'bilinear'");
    if (binningMode === 'bilinear' && timeChannel) {
      throw bad("binning_mode='bilinear' requires row-synchronous mode (no time_channel); use 'nearest' for single-visit dwell alignment");
    }
    if (!Number.isInteger(minSamples) || minSamples < 1 || minSamples > 1000) {
      throw bad('min_samples must be an integer from 1 to 1000');
    }
    if (!Number.isFinite(limit) || limit <= 0 || limit > 15) {
      throw bad('max_correction_percent must be greater than 0 and at most 15');
    }
    if (!Number.isFinite(deviationLimit) || deviationLimit < 0.05 || deviationLimit > 3) {
      throw bad('max_afr_stddev must be from 0.05 to 3 AFR');
    }
    var entry = xdfEntryFor(body.xdf);
    return loadXdf(entry).then(function (xdf) {
      var status = baseMapStatus(body.region || 'flash');
      var path = body.use_base_map ? status.path : body.path;
      if (!path) throw bad("an image 'path' is required, or set use_base_map=true");
      var image = imageAt(path);
      checkMapRenderHashes(body, image, xdf);
      var render = renderXdf(xdf, image, addressBaseOf(body));
      var matches = render.tables.filter(function (table) {
        return table.id === String(body.table) || table.title === String(body.table);
      });
      if (matches.length !== 1) throw bad('no unique rendered table matches ' + JSON.stringify(body.table));
      var table = matches[0], xs = table.x.map(logNumber), ys = table.y.map(logNumber);
      if (!xs.length || !ys.length || xs.some(function (v) { return !Number.isFinite(v); })
          || ys.some(function (v) { return !Number.isFinite(v); })
          || new Set(xs).size !== xs.length || new Set(ys).size !== ys.length) {
        throw bad('table axes must be numeric, nonempty and contain no duplicates');
      }
      var targetTblObj = null, targetLookup = null;
      if (hasTargetTbl) {
        if (typeof body.target_afr_table === 'object') {
          targetTblObj = body.target_afr_table;
        } else {
          var tMatches = render.tables.filter(function (t) {
            return t.id === String(body.target_afr_table) || t.title === String(body.target_afr_table);
          });
          if (tMatches.length !== 1) {
            throw bad('no unique rendered target AFR table matches ' + JSON.stringify(body.target_afr_table));
          }
          targetTblObj = tMatches[0];
        }
        targetLookup = bilinearTargetTable(targetTblObj);
      }
      var buckets = {}, skipped = {
        invalid: 0, invalid_timestamp: 0, alignment_gap: 0, transient: 0,
        outside_axes: 0, afr_out_of_range: 0, duplicate_observation: 0,
      };
      function nearest(values, value) {
        if (value < Math.min.apply(null, values) || value > Math.max.apply(null, values)) return null;
        var best = 0;
        values.forEach(function (candidate, index) {
          if (Math.abs(candidate - value) < Math.abs(values[best] - value)) best = index;
        });
        return best;
      }
      var factor = timestampUnit === 'milliseconds' ? 0.001 : 1;
      var delayS = delayMs / 1000, settleS = settleMs / 1000, gapS = gapMs / 1000;
      var timelineRows = [], parsed = [], originalTimes = [], invalidStateTimes = [];
      var stateOnlyRows = 0, duplicateTimestamps = 0, unknownStateTime = false;
      rows.forEach(function (source) {
        if (!source || typeof source !== 'object' || Array.isArray(source)) {
          unknownStateTime = true; skipped.invalid += 1; return;
        }
        var time = timeChannel ? logNumber(source[timeChannel]) * factor : null;
        if (timeChannel && !Number.isFinite(time)) {
          unknownStateTime = true; skipped.invalid_timestamp += 1; return;
        }
        var x = logNumber(source[body.x_channel]), y = logNumber(source[body.y_channel]);
        var target = hasTargetCh ? logNumber(source[targetChannel]) : (hasTargetConst ? targetConstVal : 0);
        var measured = logNumber(source[body.measured_afr_channel]);
        if (![x, y, target].every(Number.isFinite)) {
          if (timeChannel) invalidStateTimes.push(time);
          skipped.invalid += 1; return;
        }
        var state = [time, x, y, target];
        if (timeChannel) { timelineRows.push(state); originalTimes.push(time); }
        if (!Number.isFinite(measured)) {
          skipped.invalid += 1;
          if (timeChannel) stateOnlyRows += 1;
          return;
        }
        parsed.push({ time: time, x: x, y: y, target: target, measured: measured });
      });
      var byTime = new Map();
      timelineRows.forEach(function (point) {
        var prior = byTime.get(point[0]);
        if (prior && (prior[1] !== point[1] || prior[2] !== point[2] || prior[3] !== point[3])) {
          invalidStateTimes.push(point[0]);
        }
        byTime.set(point[0], point);
      });
      var timeline = Array.from(byTime.values()).sort(function (a, b) { return a[0] - b[0]; });
      var times = timeline.map(function (point) { return point[0]; });
      duplicateTimestamps = timelineRows.length - timeline.length;
      if (timeChannel && timeline.length < 2) throw bad('time-aware analysis needs at least two valid, distinct timestamps');
      var timelineReordered = !!timeChannel && (duplicateTimestamps > 0
        || originalTimes.some(function (time, index) { return index > 0 && originalTimes[index - 1] > time; }));
      function lowerBound(array, value) {
        var lo = 0, hi = array.length;
        while (lo < hi) { var mid = (lo + hi) >>> 1; if (array[mid] < value) lo = mid + 1; else hi = mid; }
        return lo;
      }
      function upperBound(array, value) {
        var lo = 0, hi = array.length;
        while (lo < hi) { var mid = (lo + hi) >>> 1; if (array[mid] <= value) lo = mid + 1; else hi = mid; }
        return lo;
      }
      function interpolatedAt(when) {
        var pos = lowerBound(times, when), before, after, delta, exact;
        if (pos < times.length && Math.abs(times[pos] - when) <= 1e-12) {
          exact = timeline[pos];
          // Use both one-sided slopes at a breakpoint: a central difference
          // can hide a rapid reversal by cancelling opposing movements.
          var neighbours = [];
          if (pos > 0) neighbours.push([timeline[pos - 1], exact]);
          if (pos + 1 < timeline.length) neighbours.push([exact, timeline[pos + 1]]);
          var xRate = 0, yRate = 0;
          for (var n = 0; n < neighbours.length; n += 1) {
            before = neighbours[n][0]; after = neighbours[n][1];
            delta = after[0] - before[0];
            if (delta <= 0 || delta > gapS) return null;
            xRate = Math.max(xRate, Math.abs((after[1] - before[1]) / delta));
            yRate = Math.max(yRate, Math.abs((after[2] - before[2]) / delta));
          }
          return [exact[1], exact[2], exact[3], xRate, yRate];
        }
        if (pos === 0 || pos === timeline.length) return null;
        before = timeline[pos - 1]; after = timeline[pos]; delta = after[0] - before[0];
        if (delta <= 0 || delta > gapS) return null;
        var ratio = (when - before[0]) / delta;
        return [before[1] + (after[1] - before[1]) * ratio,
          before[2] + (after[2] - before[2]) * ratio, before[3] + (after[3] - before[3]) * ratio,
          (after[1] - before[1]) / delta, (after[2] - before[2]) / delta];
      }
      var locations = timeline.map(function (point) { return [nearest(ys, point[2]), nearest(xs, point[1])]; });
      var changes = [0], gaps = [0];
      for (var i = 1; i < times.length; i += 1) {
        changes.push(changes[i - 1] + (String(locations[i]) !== String(locations[i - 1]) ? 1 : 0));
        gaps.push(gaps[i - 1] + (times[i] - times[i - 1] > gapS ? 1 : 0));
      }
      invalidStateTimes.sort(function (a, b) { return a - b; });
      function settledWindow(start, end, row, col) {
        if (unknownStateTime || !times.length || start < times[0] || end > times[times.length - 1]) return false;
        var before = interpolatedAt(start), after = interpolatedAt(end);
        if (!before || !after || nearest(ys, before[1]) !== row || nearest(xs, before[0]) !== col
            || nearest(ys, after[1]) !== row || nearest(xs, after[0]) !== col) return false;
        var first = lowerBound(times, start), afterLast = upperBound(times, end);
        if (first < afterLast && (locations[first][0] !== row || locations[first][1] !== col
            || changes[afterLast - 1] !== changes[first])) return false;
        var left = Math.max(0, upperBound(times, start) - 1);
        var right = Math.min(times.length - 1, lowerBound(times, end));
        if (gaps[right] !== gaps[left]) return false;
        var badIndex = lowerBound(invalidStateTimes, times[left]);
        return badIndex === invalidStateTimes.length || invalidStateTimes[badIndex] > times[right];
      }
      function exactRateSegmentsHaveBarrier(when) {
        var pos = lowerBound(times, when);
        if (pos === times.length || Math.abs(times[pos] - when) > 1e-12) return false;
        var left = Math.max(0, pos - 1), right = Math.min(times.length - 1, pos + 1);
        var badIndex = lowerBound(invalidStateTimes, times[left]);
        return badIndex < invalidStateTimes.length && invalidStateTimes[badIndex] <= times[right];
      }
      var observationCounts = new Map(), rejectedTimes = [], acceptedRowCount = 0;
      if (timeChannel) parsed.forEach(function (sample) {
        observationCounts.set(sample.time, (observationCounts.get(sample.time) || 0) + 1);
      });
      parsed.forEach(function (sample) {
        var measured = sample.measured, x = sample.x, y = sample.y, target = sample.target;
        var operatingTime = timeChannel ? sample.time - delayS : null, state = null;
        function reject(reason) { if (timeChannel) rejectedTimes.push(operatingTime); skipped[reason] += 1; }
        if (timeChannel) {
          if (observationCounts.get(sample.time) > 1) { reject('duplicate_observation'); return; }
          state = interpolatedAt(operatingTime);
          if (!state || ((xRateLimit !== null || yRateLimit !== null)
              && exactRateSegmentsHaveBarrier(operatingTime))) { reject('alignment_gap'); return; }
          x = state[0]; y = state[1]; target = state[2];
        }
        if (hasTargetConst) target = targetConstVal;
        else if (hasTargetTbl) {
          target = targetLookup(x, y);
          if (!Number.isFinite(target)) { reject('outside_axes'); return; }
        }
        if (afrUnit === 'lambda') {
          if (measured < 0.4 || measured > 2.5) { reject('afr_out_of_range'); return; }
          measured *= stoichAfr;
          if (hasTargetCh) {
            if (target < 0.4 || target > 2.5) { reject('afr_out_of_range'); return; }
            target *= stoichAfr;
          }
        }
        if (measured < 6 || measured > 30 || target < 6 || target > 30) { reject('afr_out_of_range'); return; }
        if (binningMode === 'bilinear') {
          function interp1(axis, val) {
            var pairs = axis.map(function (v, i) { return [v, i]; }).sort(function (a, b) { return a[0] - b[0]; });
            if (val < pairs[0][0] || val > pairs[pairs.length - 1][0]) return null;
            if (val === pairs[0][0]) return [pairs[0][1], pairs[0][1], 0];
            for (var k = 1; k < pairs.length; k += 1) {
              if (val <= pairs[k][0]) {
                var span = pairs[k][0] - pairs[k - 1][0];
                return [pairs[k - 1][1], pairs[k][1], span ? (val - pairs[k - 1][0]) / span : 0];
              }
            }
            return [pairs[pairs.length - 1][1], pairs[pairs.length - 1][1], 0];
          }
          var ix = interp1(xs, x), iy = interp1(ys, y);
          if (!ix || !iy) { reject('outside_axes'); return; }
          var corners = Object.create(null);
          [[iy[0], 1 - iy[2]], [iy[1], iy[2]]].forEach(function (ry) {
            [[ix[0], 1 - ix[2]], [ix[1], ix[2]]].forEach(function (cx) {
              var w = cx[1] * ry[1];
              if (w > 0) {
                var ck = ry[0] + ':' + cx[0];
                corners[ck] = (corners[ck] || 0) + w;
              }
            });
          });
          acceptedRowCount += 1;
          Object.keys(corners).forEach(function (ck) {
            (buckets[ck] = buckets[ck] || []).push([measured, target, operatingTime, corners[ck]]);
          });
          return;
        }
        var col = nearest(xs, x), row = nearest(ys, y);
        if (col === null || row === null) { reject('outside_axes'); return; }
        if (timeChannel && ((xRateLimit !== null && Math.abs(state[3]) > xRateLimit)
            || (yRateLimit !== null && Math.abs(state[4]) > yRateLimit)
            || !settledWindow(operatingTime - settleS, operatingTime + settleS, row, col))) {
          reject('transient'); return;
        }
        acceptedRowCount += 1;
        var key = row + ':' + col;
        (buckets[key] = buckets[key] || []).push([measured, target, operatingTime, 1]);
      });
      rejectedTimes.sort(function (a, b) { return a - b; });
      var cells = [], proposals = [];
      Object.keys(buckets).sort(function (a, b) {
        var aa = a.split(':').map(Number), bb = b.split(':').map(Number);
        return aa[0] - bb[0] || aa[1] - bb[1];
      }).forEach(function (key) {
        var parts = key.split(':').map(Number), row = parts[0], col = parts[1];
        var allSamples = buckets[key], samples = allSamples, segments = [allSamples];
        if (timeChannel) {
          var ordered = allSamples.slice().sort(function (a, b) { return a[2] - b[2]; });
          segments = [[ordered[0]]];
          ordered.slice(1).forEach(function (sample) {
            var segment = segments[segments.length - 1], start = segment[segment.length - 1][2], end = sample[2];
            var rejectedIndex = lowerBound(rejectedTimes, start);
            if ((rejectedIndex < rejectedTimes.length && rejectedTimes[rejectedIndex] <= end)
                || !settledWindow(start, end, row, col)) { segment = []; segments.push(segment); }
            segment.push(sample);
          });
          samples = segments.reduce(function (best, segment) {
            var span = segment[segment.length - 1][2] - segment[0][2];
            var bestSpan = best[best.length - 1][2] - best[0][2];
            return span > bestSpan || (span === bestSpan && segment.length > best.length)
              || (span === bestSpan && segment.length === best.length && segment[0][2] < best[0][2]) ? segment : best;
          });
        }
        // Compensated sums reduce order-dependent drift at display and eligibility boundaries.
        function accurateSum(values) {
          var sum = 0, correction = 0;
          values.forEach(function (value) {
            var next = sum + value;
            correction += Math.abs(sum) >= Math.abs(value) ? (sum - next) + value : (value - next) + sum;
            sum = next;
          });
          return sum + correction;
        }
        var weightSum = accurateSum(samples.map(function (value) { return value[3]; }));
        var measured = binningMode === 'bilinear'
          ? accurateSum(samples.map(function (value) { return value[0] * value[3]; })) / weightSum
          : accurateSum(samples.map(function (value) { return value[0]; })) / samples.length;
        var target = binningMode === 'bilinear'
          ? accurateSum(samples.map(function (value) { return value[1] * value[3]; })) / weightSum
          : accurateSum(samples.map(function (value) { return value[1]; })) / samples.length;
        function stddev(sampleIndex, mean) {
          if (binningMode === 'bilinear') {
            return Math.sqrt(Math.max(0, accurateSum(samples.map(function (value) {
              return value[3] * Math.pow(value[sampleIndex] - mean, 2);
            })) / weightSum));
          }
          return Math.sqrt(accurateSum(samples.map(function (value) {
            return Math.pow(value[sampleIndex] - mean, 2);
          })) / samples.length);
        }
        var measuredStddev = stddev(0, measured), targetStddev = stddev(1, target);
        var unbounded = (measured / target - 1) * 100;
        var correction = Math.max(-limit, Math.min(limit, unbounded));
        var enough = binningMode === 'bilinear' ? (weightSum + 1e-12 >= minSamples) : (samples.length >= minSamples);
        // Match the workstation's conservative guard band at a numeric boundary.
        var stabilityMargin = 1e-9;
        var stable = measuredStddev < deviationLimit - stabilityMargin && targetStddev < deviationLimit - stabilityMargin;
        var sampleTimes = samples.map(function (sample) { return sample[2]; })
          .filter(function (time) { return time !== null; });
        var timeSpan = timeChannel && sampleTimes.length > 1
          ? sampleTimes[sampleTimes.length - 1] - sampleTimes[0] : 0;
        var durationMet = !timeChannel || timeSpan + 1e-12 >= durationMs / 1000;
        var eligible = enough && stable && durationMet;
        var reasons = [];
        if (!enough) reasons.push('needs at least ' + minSamples + ' samples');
        if (!durationMet) reasons.push('needs at least ' + roundLog(durationMs / 1000 * 1000, 0) + ' ms of aligned dwell');
        if (measuredStddev >= deviationLimit - stabilityMargin) reasons.push(
          measuredStddev > deviationLimit + stabilityMargin ? 'measured AFR is too variable'
            : 'measured AFR stability is within 1e-9 of the limit');
        if (targetStddev >= deviationLimit - stabilityMargin) reasons.push(
          targetStddev > deviationLimit + stabilityMargin ? 'target AFR is too variable'
            : 'target AFR stability is within 1e-9 of the limit');
        var cell = {
          row: row, col: col, x: table.x[col], y: table.y[row], samples: samples.length,
          total_accepted_samples: allSamples.length, visit_count: segments.length,
          excluded_other_visit_samples: allSamples.length - samples.length,
          time_span_s: timeChannel ? roundLog(timeSpan, 4) : null,
          duration_eligible: durationMet,
          measured_afr: roundLog(measured, 4), target_afr: roundLog(target, 4),
          measured_afr_stddev: roundLog(measuredStddev, 4),
          target_afr_stddev: roundLog(targetStddev, 4),
          error_percent: roundLog(unbounded, 4), correction_percent: roundLog(correction, 4),
          clamped: correction !== unbounded, eligible: eligible,
          eligibility: eligible ? 'eligible' : reasons.join('; '),
        };
        if (binningMode === 'bilinear') cell.effective_samples = roundLog(weightSum, 4);
        cells.push(cell);
        if (cell.eligible) proposals.push(Object.assign({}, cell, {
          kind: 'table', id: table.id, title: table.title, units: table.units,
          expected_raw: table.raw_values[row][col], before: Number(table.values[row][col]),
          proposed_value: Number(table.values[row][col]) * (1 + correction / 100),
        }));
      });
      var resp = {
        table: { id: table.id, title: table.title, units: table.units,
          x_units: table.x_units, y_units: table.y_units },
        target_afr_mode: hasTargetConst ? 'constant' : (hasTargetTbl ? 'table' : 'channel'),
        target_afr_constant: hasTargetConst ? targetConstVal : null,
        target_afr_table: hasTargetTbl ? { id: targetTblObj.id || '', title: targetTblObj.title || '' } : null,
        analysis_contract: 'single-visit-v1',
        rows_received: rows.length,
        rows_used: binningMode === 'bilinear' ? acceptedRowCount : Object.keys(buckets).reduce(function (sum, key) { return sum + buckets[key].length; }, 0),
        rows_used_in_selected_visits: binningMode === 'bilinear' ? acceptedRowCount : cells.reduce(function (sum, cell) { return sum + cell.samples; }, 0),
        skipped: skipped, min_samples: minSamples, max_correction_percent: limit,
        max_afr_stddev: deviationLimit,
        time_alignment: {
          enabled: !!timeChannel, time_channel: timeChannel, timestamp_unit: timestampUnit,
          wideband_delay_ms: delayMs, settle_time_ms: settleMs, max_time_gap_ms: gapMs,
          min_cell_duration_ms: timeChannel ? durationMs : null,
          max_x_rate_per_s: xRateLimit, max_y_rate_per_s: yRateLimit,
          timeline_points: timeline.length, duplicate_timestamps: duplicateTimestamps,
          state_only_rows: stateOnlyRows, timeline_reordered: !!timelineReordered,
          method: timeChannel
            ? 'measured AFR at t; linearly interpolated x/y/target at t minus wideband delay'
            : 'row-synchronous; no timestamp alignment',
        },
        cells: cells, proposals: proposals,
        formula: 'fuel change percent = clamp((mean measured AFR / mean target AFR - 1) * 100)',
        review_only: true, simulated: true,
        warnings: [
          'No image was changed. These are review-only mathematical proposals.',
          'Confirm that the selected table controls fuel quantity in the logged operating state.',
          'Cells within 1e-9 of, or above, the AFR standard deviation limit are not eligible.',
          timeChannel
            ? 'Timestamp alignment compensates the configured wideband delay, rejects unsettled/rate-limited samples under linear interpolation; duration and AFR statistics use the longest single same-cell visit under linear interpolation; rows outside it are excluded. This cannot prove behavior between samples.'
            : 'No timestamp channel was selected, so sensor delay and transient alignment were not evaluated.',
          'Closed-loop correction, bad sensors, exhaust leaks, and incorrect delay settings can invalidate AFR corrections.',
          'A proposal still requires configuration-specific evidence, exact preview review, and liability acknowledgement before a separate build.',
        ],
      };
      if (afrUnit === 'lambda') {
        resp.afr_unit = 'lambda';
        resp.stoich_afr = stoichAfr;
        resp.warnings.push('Log channel values were read as lambda (0.4-2.5) and multiplied by stoich_afr=' + stoichAfr + ' into AFR; constant and XDF target tables remain in AFR.');
      }
      if (binningMode === 'bilinear') {
        resp.binning_mode = 'bilinear';
        resp.warnings.push('Bilinear cell weighting distributes each row across up to 4 enclosing table corners (weights sum to 1.0); min_samples is compared against effective_samples (sum of weights).');
      }
      return [200, resp];
    });
  });

  D.register('POST', '/api/maps/validate-definition', function (body) {
    if (!body.xdf) throw bad("an 'xdf' (filename or .xdf path) is required");
    var entry = xdfEntryFor(body.xdf);
    return loadXdf(entry).then(function (xdf) {
      var findings = [];
      if (xdf.checksums.length) findings.push({
        level: 'warn', check: 'calibration-checksum', item: '',
        detail: 'definition declares checksum(s) requiring an explicit compatible provider: ' + xdf.checksums.join(', '),
      });
      else findings.push({
        level: 'warn', check: 'calibration-checksum', item: '',
        detail: 'definition declares no calibration checksum; this does not establish that the image needs none',
      });
      if (!xdf.format_version) {
        findings.push({
          level: 'warn', check: 'format-version',
          detail: 'definition declares no <XDFFORMAT version>; the address-shift '
            + 'dialect was read from the file rather than assumed',
        });
      } else if (!KNOWN_FORMAT_VERSIONS[xdf.format_version]) {
        findings.push({
          level: 'warn', check: 'format-version',
          detail: 'definition declares XDF format ' + xdf.format_version
            + '; this app has evidence for '
            + Object.keys(KNOWN_FORMAT_VERSIONS).sort().join(', ')
            + ' and ignores fields a newer format adds',
        });
      } else {
        findings.push({
          level: 'ok', check: 'format-version',
          detail: 'XDF format ' + xdf.format_version + ' uses '
            + (KNOWN_FORMAT_VERSIONS[xdf.format_version] === 'attribute'
              ? 'the attribute form (<BASEOFFSET offset subtract/>)'
              : 'the older text form (<baseoffset>)'),
        });
      }
      (xdf.unsupported || []).forEach(function (dropped) {
        var title = dropped.title || '';
        var reason = String(dropped.reason || '');
        if (title && reason.indexOf(title + ': ') === 0) {
          reason = reason.slice(title.length + 2);
        }
        findings.push({
          level: 'warn', check: 'unsupported-item', item: title,
          detail: 'this ' + (dropped.kind || 'item') + ' is missing from the map '
            + 'list and cannot be edited: ' + reason + '. The rest of the '
            + 'definition is unaffected',
        });
      });
      xdf.tables.forEach(function (table) {
        [['x', table.x], ['y', table.y]].forEach(function (pair) {
          var axis = pair[1];
          if (!axis || !axis.link_id || !axis.embedded) return;
          var target = axis.target;
          if (!target || !target.embedded) return;
          if (target.embedded.address === axis.embedded.address) return;
          findings.push({
            level: 'warn', check: 'axis-legend', item: table.title,
            detail: 'the ' + pair[0] + ' axis declares its own breakpoints at 0x'
              + axis.embedded.address.toString(16).toUpperCase() + ' and also links legend '
              + (target.uniqueid || axis.link_id) + ' (' + target.title + '), whose data sits at 0x'
              + target.embedded.address.toString(16).toUpperCase()
              + '; the app labels the axis from its own data',
          });
        });
      });
      if (!entry.family) findings.push({ level: 'fatal', check: 'fitment', detail: 'no ECU family' });
      else findings.push({ level: 'ok', check: 'fitment', detail: 'cataloged for ' + entry.family });
      var ids = {};
      [['table', xdf.tables], ['constant', xdf.constants], ['flag', xdf.flags || []],
       ['patch', xdf.patches || []]].forEach(function (pair) {
        pair[1].forEach(function (item) {
          var declared = item.uniqueid || itemIdOf(item, pair[0]);
          (ids[declared] = ids[declared] || []).push({ kind: pair[0], item: item });
        });
      });
      Object.keys(ids).forEach(function (id) {
        var shared = ids[id];
        if (shared.length < 2) return;
        findings.push({
          level: 'warn', check: 'unique-id',
          item: shared.map(function (row) { return row.item.title; }).join(' / '),
          detail: shared[0].kind + " id '" + id + "' is declared by " + shared.length
            + ' items; they are addressed as ' + shared.map(function (row) {
              return itemIdOf(row.item, row.kind);
            }).join(', '),
        });
      });
      var render = null;
      if (body.path || body.use_base_map) {
        var status = baseMapStatus(body.region || 'flash');
        var path = body.use_base_map ? status.path : body.path;
        if (!path) throw bad('no image available for render validation');
        render = renderXdf(xdf, imageAt(path), addressBaseOf(body));
        render.errors.forEach(function (error) {
          findings.push({ level: 'fatal', check: 'render', item: error.title, detail: error.reason });
        });
      }
      var fatal = findings.filter(function (finding) { return finding.level === 'fatal'; }).length;
      var warnings = findings.filter(function (finding) { return finding.level === 'warn'; }).length;
      return [200, {
        ok: !fatal, fatal: fatal, warnings: warnings, findings: findings,
        definition: entry, render: render, simulated: true,
        checksum: {
          declared: xdf.checksums.slice(), compatible_providers: [], plugin_errors: [],
          selection_required: xdf.checksums.length > 0,
        },
        note: 'Structural validation cannot prove that community labels, addresses, or values are physically correct.',
      }];
    });
  });

  D.register('POST', '/api/maps/diff', function (body) {
    if (!(body.path_a && body.path_b)) throw bad("'path_a' and 'path_b' are both required");
    if (!body.xdf) throw bad("an 'xdf' (title or .xdf path) is required");
    var before = imageAt(body.path_a);
    var after = imageAt(body.path_b);
    var base = addressBaseOf(body);
    return loadXdf(xdfEntryFor(body.xdf)).then(function (xdf) {
      var diff;
      try {
        diff = diffXdf(xdf, before, after, base);
      } catch (exc) {
        throw bad(String(exc.message || exc));
      }
      diff.image = describeImage(before);
      diff.simulated = true;
      return [200, diff];
    });
  });

  D.register('POST', '/api/maps/research-preview', function (body) {
    if (!body.xdf) throw bad("an 'xdf' (filename or .xdf path) is required");
    var status = baseMapStatus(body.region || 'flash');
    var isBase = !!body.use_base_map;
    if (isBase && !status.intact) throw bad(status.reason || 'no intact base map');
    var path = isBase ? status.path : body.path;
    if (!path) throw bad("an image 'path' is required, or set use_base_map=true");
    if (!isBase && status.intact && status.path === path) isBase = true;
    var source = imageAt(path), sourceHash = sha256(source.bytes);
    if (body.expected_source_sha256 !== sourceHash) throw bad('source image SHA-256 changed; render it again');
    return loadXdf(xdfEntryFor(body.xdf)).then(function (xdf) {
      if (body.expected_xdf_sha256 !== xdf.sha256) throw bad('XDF SHA-256 changed; render it again');
      var prepared, diff;
      try {
        prepared = applyXdfChanges(xdf, source, body.changes, addressBaseOf(body));
        diff = diffXdf(xdf, source, { bytes: prepared.bytes }, prepared.address_base);
      } catch (exc) { throw bad(String(exc.message || exc)); }
      return [200, {
        simulated: true, research_only: true, writes_file: false,
        source: { path: path, sha256: sourceHash, bytes: source.bytes.length, is_base_map: isBase },
        xdf: { path: xdf.path, sha256: xdf.sha256, title: xdf.title },
        address_base: prepared.address_base, changes: prepared.changes, diff: diff,
        candidate_sha256: sha256(prepared.bytes), declared_checksums: xdf.checksums.slice(),
        warning: 'Research preview only: fitment and checksum correctness are not established. No checksum was applied, no image was saved, and this is not authorization to program an ECU.',
      }];
    });
  });

  D.register('POST', '/api/maps/preview', function (body) {
    if (!body.xdf) throw bad("an 'xdf' (filename or .xdf path) is required");
    if (body.recommendation_package) {
      throw bad('hosted demo has no local recommendation package registry; detach the package');
    }
    var baseStatus = baseMapStatus(body.region || 'flash');
    var sourceIsBase = !!body.use_base_map;
    if (sourceIsBase && !baseStatus.intact) throw bad(baseStatus.reason || 'no intact base map');
    var sourcePath = sourceIsBase ? baseStatus.path : body.path;
    if (!sourcePath) throw bad("an image 'path' is required, or set use_base_map=true");
    if (!sourceIsBase && baseStatus.intact && baseStatus.path === sourcePath) sourceIsBase = true;
    var source = imageAt(sourcePath), base = addressBaseOf(body);
    var entry = xdfEntryFor(body.xdf);
    if (entry.research_only || !entry.family) throw bad('this XDF is research-only; it cannot build an image');
    var benchLabel = String(mapsVehicle().ecu_family || '').toUpperCase();
    var bench = benchLabel.replace(/[^A-Z0-9]/g, '');
    var entryFamily = String(entry.family || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (entryFamily && bench && bench.indexOf(entryFamily) < 0
      && !(entryFamily === '5AM' && bench.indexOf('5AM') >= 0)) {
      throw bad('the selected XDF is for ' + entry.family
        + ', but the bench ECU is ' + benchLabel + '; mismatched definitions cannot build a map');
    }
    return loadXdf(entry).then(function (xdf) {
      checkMapRenderHashes(body, source, xdf);
      if (xdf.checksums.length) {
        throw bad('this XDF declares calibration checksums whose algorithms are not implemented');
      }
      var prepared;
      try { prepared = applyXdfChanges(xdf, source, body.changes, base); }
      catch (exc) { throw bad(String(exc.message || exc)); }
      var outputHash = sha256(prepared.bytes);
      return [200, {
        source: {
          path: sourcePath, sha256: sha256(source.bytes), bytes: source.bytes.length,
          is_base_map: sourceIsBase, ecu_id: source.ecu_id, region: source.region,
        },
        xdf: { path: xdf.path, title: xdf.title, version: xdf.version },
        address_base: prepared.address_base,
        changes: prepared.changes,
        output_sha256: outputHash,
        plan_sha256: outputHash,
        diff: diffXdf(xdf, source, { bytes: prepared.bytes }, prepared.address_base),
        writes_file: false,
        simulated: true,
      }];
    });
  });

  D.register('POST', '/api/maps/build', function (body) {
    var acknowledgement = 'I understand modified maps can damage the engine and accept responsibility';
    if (body.recommendation_package) {
      throw bad('hosted demo has no local recommendation package registry; detach the package');
    }
    if (String(body.acknowledgement || '').trim() !== acknowledgement) {
      throw bad('to build a modified map, repeat exactly: ' + JSON.stringify(acknowledgement));
    }
    if (!body.xdf) throw bad("an 'xdf' (filename or .xdf path) is required");
    var evidence = body.recommendation || {};
    var recMode = String(evidence.mode || 'external').trim().toLowerCase() || 'external';
    var customModes = ['operator', 'dyno', 'afr-log'];
    if (recMode !== 'external' && customModes.indexOf(recMode) < 0) {
      throw bad('recommendation mode must be external, operator, dyno, or afr-log');
    }
    if (String(evidence.title || evidence.source_title || '').trim().length < 3) {
      throw bad('recommendation evidence needs a source title');
    }
    var sourceUrl = String(evidence.url || evidence.source_url || '').trim();
    if (recMode === 'external' || sourceUrl) {
      if (!/^https?:\/\/[^/\s]+/i.test(sourceUrl)) {
        throw bad('recommendation evidence needs an inspectable http(s) source URL');
      }
    }
    if (String(evidence.rationale || '').trim().length < 10) {
      throw bad('explain why this recommendation applies to this motorcycle and configuration');
    }
    var baseStatus = baseMapStatus(body.region || 'flash');
    var sourceIsBase = !!body.use_base_map;
    if (sourceIsBase && !baseStatus.intact) throw bad(baseStatus.reason || 'no intact base map');
    var sourcePath = sourceIsBase ? baseStatus.path : body.path;
    if (!sourcePath) throw bad("an image 'path' is required, or set use_base_map=true");
    if (!sourceIsBase && baseStatus.intact && baseStatus.path === sourcePath) sourceIsBase = true;
    if (!sourceIsBase && !body.accept_non_base_source) {
      throw bad('the source is not the protected base map; explicitly acknowledge the non-base source');
    }
    var source = imageAt(sourcePath), base = addressBaseOf(body);
    var entry = xdfEntryFor(body.xdf);
    if (entry.research_only || !entry.family) throw bad('this XDF is research-only; it cannot build an image');
    var benchLabel = String(mapsVehicle().ecu_family || '').toUpperCase();
    var bench = benchLabel.replace(/[^A-Z0-9]/g, '');
    var entryFamily = String(entry.family || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (entryFamily && bench && bench.indexOf(entryFamily) < 0) {
      // 5AM2 definitions are cataloged under 5AM.
      if (!(entryFamily === '5AM' && bench.indexOf('5AM') >= 0)) {
        throw bad('the selected XDF is for ' + entry.family
          + ', but the bench ECU is ' + benchLabel + '; mismatched definitions cannot build a map');
      }
    }
    return loadXdf(entry).then(function (xdf) {
      checkMapRenderHashes(body, source, xdf);
      if (xdf.checksums.length) {
        throw bad('this XDF declares calibration checksums whose algorithms are not implemented');
      }
      var built;
      try { built = applyXdfChanges(xdf, source, body.changes, base); }
      catch (exc) { throw bad(String(exc.message || exc)); }
      var now = epoch(), outputHash = sha256(built.bytes);
      if (body.expected_plan_sha256 && body.expected_plan_sha256 !== outputHash) {
        throw bad('the reviewed tuning plan no longer matches this source/XDF/change set');
      }
      var evidenceRecord = {
        mode: recMode,
        title: String(evidence.title || evidence.source_title).trim(),
        url: sourceUrl,
        publisher: String(evidence.publisher || '').trim(),
        published: String(evidence.published || '').trim(),
        rationale: String(evidence.rationale || '').trim(),
        quote: String(evidence.quote || '').trim(),
        status: recMode === 'external' ? 'traceable-not-endorsed' : (recMode + '-authored-not-endorsed'),
      };
      var manifest = {
        schema: 1, built_at: now, built_at_text: timeText(now),
        source: {
          path: sourcePath, sha256: sha256(source.bytes), bytes: source.bytes.length,
          is_base_map: sourceIsBase, ecu_id: source.ecu_id, region: source.region,
        },
        xdf: { path: xdf.path, title: xdf.title, version: xdf.version },
        recommendation: evidenceRecord,
        liability_acknowledged: true, acknowledgement: acknowledgement,
        address_base: built.address_base, changes: built.changes,
        output_sha256: outputHash, plan_sha256: outputHash,
        warnings: [
          'Recommendation evidence is traceable, not endorsed by GuzziOnBoard.',
          'This hosted-demo image is synthetic and exists only in this browser tab.',
        ],
      };
      var outputPath = IMAGE_DIR + String(sourcePath.split('/').pop() || 'basemap')
        .replace(/\.bin$/i, '') + '-tune-' + stamp(now) + '-' + outputHash.slice(0, 8) + '.bin';
      var image = {
        ecu_id: source.ecu_id, region: source.region, source: 'tuning-build',
        bytes: built.bytes, identity: Object.assign({}, source.identity), read_at: now,
        meta: { tuning_build: manifest, simulated: true },
      };
      saveImage(outputPath, image);
      manifest.output_path = outputPath;
      var diff = diffXdf(xdf, source, image, built.address_base);
      WS.gate.audit.push({
        at: now, event: 'map build (simulated)', output_path: outputPath,
        changes: built.changes.length, liability_acknowledged: true,
      });
      return [201, {
        path: outputPath, image: describeImage(image), manifest: manifest,
        changes: built.changes, diff: diff, simulated: true,
        demo_note: 'The builder changed only the synthetic image in this browser tab.',
      }];
    });
  });

  /* ======================================================================
   * 9. Sessions: recording, replay, export, comparison
   * ======================================================================
   * The workstation writes every frame, sample, decision and action to a
   * JSONL file under ~/.guzzionboard/sessions. A web page has no disk, so
   * this records the same events into memory for as long as the tab is
   * open — and ships two pre-recorded ones so the replay and compare views
   * have something to work with the moment you open them.
   */

  var SESSIONS = [];              // newest first, like the real listing
  var LIVE_SESSION = null;

  function sessionBytes(session) {
    // The size the same log would have on disk, so the listing is not a lie
    // about scale: the events really are this big as JSONL.
    var total = 0;
    session.events.forEach(function (event) {
      total += JSON.stringify(event).length + 1;
    });
    return total;
  }

  function sessionEntry(session) {
    return {
      path: '(in this browser tab) ' + session.name,
      name: session.name,
      size: sessionBytes(session),
      modified: session.modified || session.started,
      meta: session.meta,
      simulated: true,
      live: !!session.live,
    };
  }

  function findSession(name) {
    var found = null;
    SESSIONS.forEach(function (s) { if (s.name === name) found = s; });
    if (!found) {
      throw httpError(404, 'no such session: ' + JSON.stringify(name), 'not_found');
    }
    return found;
  }

  function record(session, kind, payload) {
    if (!session) return;
    var event = Object.assign({ t: round(epoch(), 4), kind: kind }, payload);
    session.events.push(event);
    session.modified = event.t;
    if (session.events.length > 20000) session.events.shift();
  }

  function startLiveSession() {
    var profile = WS.sessionProfile || WS.selection.profile || {};
    var session = {
      name: stamp() + '-browser-demo.jsonl',
      started: epoch(),
      modified: epoch(),
      live: true,
      meta: {
        app_version: data().version,
        model: WS.selection.model,
        year: WS.selection.year,
        ecu: profile.id || '',
        ecu_family: profile.family || '',
        transport: 'simulator (browser)',
        mode: WS.gate.mode,
        demo: true,
        simulated: true,
      },
      events: [],
    };
    record(session, 'session_start', { meta: session.meta, id: session.name });
    SESSIONS.unshift(session);
    LIVE_SESSION = session;
    return session;
  }

  /* -- the two pre-recorded sessions ----------------------------------- */

  function encodeRaw(key, value) {
    /* Encode an engineering value back into the bytes the ECU would have
     * sent, using this family's own scaling — so an exported CSV carries
     * raw bytes that really do decode to the value beside them. */
    var profiles = data().profiles || {};
    var profile = profiles[(WS.selection.profile || {}).id || '5am'] || profiles['5am'];
    var meta = profile && profile.parameters ? profile.parameters[key] : null;
    if (!meta) return '';
    var raw = meta.recip
      ? (value ? Math.round(meta.recip / value) : 0)
      : Math.round((value - (meta.bias || 0)) / (meta.scale === undefined ? 1 : meta.scale));
    var length = meta.length || 1;
    var limit = Math.pow(2, length * 8);
    raw = ((Math.round(raw) % limit) + limit) % limit;
    var out = '';
    for (var i = length - 1; i >= 0; i--) {
      out += ('0' + (Math.floor(raw / Math.pow(256, i)) & 0xFF).toString(16)).slice(-2);
    }
    return out;
  }

  var UNITS = {
    rpm: 'rpm', coolant_temp: '\u00b0C', air_temp: '\u00b0C', throttle: '\u00b0',
    battery: 'V', injection_ms: 'ms', lambda_f: 'mV', lambda_r: 'mV',
    lambda_int_f: '%', lambda_int_r: '%', idle_target: 'rpm',
    stepper_position: 'steps', stepper_base: 'steps', road_speed: 'km/h',
    advance: '\u00b0',
  };

  function cannedSession(spec) {
    var session = {
      name: spec.name,
      started: epoch() - spec.ago,
      modified: epoch() - spec.ago + spec.seconds,
      live: false,
      canned: true,
      meta: Object.assign({
        app_version: data().version,
        transport: 'simulator (pre-recorded for the demo)',
        mode: 'simulator',
        demo: true,
        simulated: true,
      }, spec.meta),
      events: [],
    };
    var t = session.started;
    session.events.push({
      t: round(t, 4), kind: 'session_start',
      meta: session.meta, id: session.name,
    });
    var step = 0.5;
    var noise = H.rng(spec.seed || 11);
    for (var elapsed = 0; elapsed <= spec.seconds; elapsed += step) {
      var values = spec.sample(elapsed, function (amount) {
        return (noise() * 2 - 1) * amount;
      });
      var at = session.started + elapsed;
      Object.keys(values).forEach(function (key) {
        var value = round(values[key], 2);
        session.events.push({
          t: round(at, 4), kind: 'sample', key: key,
          lid: 0, raw: encodeRaw(key, value), value: value,
          unit: UNITS[key] || '',
        });
        at += 0.012;              // the sweep takes time, like a real one
      });
    }
    if (spec.dtcs && spec.dtcs.length) {
      session.events.push({
        t: round(session.modified, 4), kind: 'action', name: 'read_dtcs',
        detail: { dtcs: spec.dtcs, context: {} },
      });
    }
    session.events.push({
      t: round(session.modified, 4), kind: 'session_end',
      counts: { sample: session.events.length },
    });
    return session;
  }

  function seedSessions() {
    if (SESSIONS.some(function (s) { return s.canned; })) return;
    SESSIONS.push(cannedSession({
      name: 'demo-20260912-warmup-healthy.jsonl',
      ago: 86400 * 3, seconds: 180, seed: 11,
      meta: { model: 'Griso 1200 8V', year: 2012, ecu: '5am', ecu_family: 'IAW 5AM' },
      dtcs: [],
      sample: function (t, jitter) {
        var warm = 1 - Math.exp(-t / 95);
        var coolant = 18 + 74 * warm;
        var closed = coolant > 60;
        return {
          rpm: 1180 + jitter(35) + (closed ? 0 : 160 * (1 - warm)),
          idle_target: 1250 - 100 * warm,
          coolant_temp: coolant + jitter(0.4),
          air_temp: 18.5 + jitter(0.5),
          throttle: 3.2 + jitter(0.1),
          battery: 13.9 + jitter(0.08),
          injection_ms: 2.45 - 0.55 * warm + jitter(0.05),
          lambda_f: closed ? 450 + 330 * Math.sin(t * 2.1) : 440 + jitter(10),
          lambda_r: closed ? 450 + 320 * Math.sin(t * 2.1 + 0.6) : 445 + jitter(10),
          lambda_int_f: closed ? 1.4 + 2.0 * Math.sin(t / 7) : 0,
          lambda_int_r: closed ? 1.1 + 2.2 * Math.sin(t / 7 + 1) : 0,
          stepper_base: 42,
          stepper_position: 44 - 2 * warm + jitter(0.6),
          advance: 11 + 2 * warm + jitter(0.5),
          road_speed: 0,
        };
      },
    }));
    SESSIONS.push(cannedSession({
      name: 'demo-20260919-idle-hunting.jsonl',
      ago: 86400, seconds: 150, seed: 29,
      meta: { model: 'Griso 1200 8V', year: 2012, ecu: '5am', ecu_family: 'IAW 5AM' },
      dtcs: [
        { code: 'P0505', status: 'stored', description: 'Idle control system - stepper or air leak' },
        { code: 'P0130', status: 'stored', description: 'Lambda sensor circuit, bank 1 sensor 1' },
      ],
      sample: function (t, jitter) {
        var hunt = 240 * Math.sin(t / 3.1) + 90 * Math.sin(t / 1.3);
        return {
          rpm: 1640 + hunt + jitter(50),
          idle_target: 1150,
          coolant_temp: 88 + jitter(0.6),
          air_temp: 21 + jitter(0.5),
          throttle: 3.1 + jitter(0.1),
          battery: 13.75 + jitter(0.1),
          injection_ms: 2.9 + jitter(0.12),
          lambda_f: 452 + 18 * Math.sin(t * 1.7),      // barely moving
          lambda_r: 450 + 300 * Math.sin(t * 2.3),
          lambda_int_f: 7.5 + jitter(0.8),
          lambda_int_r: -5.2 + jitter(0.8),
          stepper_base: 42,
          stepper_position: 28 + jitter(1.2),          // closing right down
          advance: 14 + jitter(0.6),
          road_speed: 0,
        };
      },
    }));
    SESSIONS.sort(function (a, b) { return b.modified - a.modified; });
  }

  /* -- sweeps, CSV, replay (ports of guzzionboard/replay.py) ------------ */

  var SWEEP_GAP_S = 0.35;

  function sweepsOf(events) {
    var out = [];
    var current = null;
    events.forEach(function (event) {
      if (event.kind !== 'sample') return;
      var t = Number(event.t || 0);
      if (!current || t - current.t_last > SWEEP_GAP_S
        || Object.prototype.hasOwnProperty.call(current.values, event.key)) {
        current = { t: t, t_last: t, values: {} };
        out.push(current);
      }
      current.t_last = t;
      current.values[event.key] = {
        key: event.key, value: event.value, unit: event.unit || '',
        raw: event.raw || '',
        local_id: event.local_id !== undefined ? event.local_id : event.lid,
      };
    });
    out.forEach(function (sweep) { delete sweep.t_last; });
    return out;
  }

  function channelsOf(sweepList) {
    var seen = [];
    sweepList.forEach(function (sweep) {
      Object.keys(sweep.values).forEach(function (key) {
        if (seen.indexOf(key) < 0) seen.push(key);
      });
    });
    return seen;
  }

  function csvCell(value) {
    var text = value === null || value === undefined ? '' : String(value);
    return /[",\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function sessionCsv(events) {
    var sweepList = sweepsOf(events);
    var keys = channelsOf(sweepList);
    var units = {};
    sweepList.forEach(function (sweep) {
      Object.keys(sweep.values).forEach(function (key) {
        if (units[key] === undefined) units[key] = sweep.values[key].unit || '';
      });
    });
    var lines = [];
    lines.push(['time_unix', 'elapsed_s'].concat(keys,
      keys.map(function (k) { return k + '_raw'; })).map(csvCell).join(','));
    lines.push(['', 's'].concat(keys.map(function (k) { return units[k] || ''; }),
      keys.map(function () { return 'bytes'; })).map(csvCell).join(','));
    var t0 = sweepList.length ? sweepList[0].t : 0;
    sweepList.forEach(function (sweep) {
      var row = [sweep.t.toFixed(4), (sweep.t - t0).toFixed(3)];
      keys.forEach(function (key) {
        row.push(sweep.values[key] ? sweep.values[key].value : '');
      });
      keys.forEach(function (key) {
        row.push(sweep.values[key] ? sweep.values[key].raw : '');
      });
      lines.push(row.map(csvCell).join(','));
    });
    return lines.join('\n') + (lines.length ? '\n' : '');
  }

  /* Derived channels and findings are recomputed from the recorded samples,
   * with the live window temporarily replaced by the recorded one so a
   * sixty-second average means the same thing on replay as it did live. */
  function withRecordedHistory(sweepList, index, fn) {
    var saved = WS.history;
    var now = mono();
    var last = sweepList[index].t;
    WS.history = [];
    for (var i = 0; i < index; i++) {
      var values = {};
      Object.keys(sweepList[i].values).forEach(function (key) {
        var value = sweepList[i].values[key].value;
        if (typeof value === 'number') values[key] = value;
      });
      var age = last - sweepList[i].t;
      if (age <= 60) WS.history.push([now - age, values]);
    }
    try {
      return fn();
    } finally {
      WS.history = saved;
    }
  }

  function replayFrames(session) {
    var sweepList = sweepsOf(session.events);
    var t0 = sweepList.length ? sweepList[0].t : 0;
    var frames = sweepList.map(function (sweep, index) {
      var samples = Object.keys(sweep.values).map(function (key) {
        var entry = sweep.values[key];
        return {
          key: key, name: key, local_id: entry.local_id || 0,
          raw: entry.raw || '', value: entry.value, unit: entry.unit || '',
          text: '', error: '',
        };
      });
      var derived = withRecordedHistory(sweepList, index, function () {
        return H.computeDerived(samples);
      });
      return {
        t: round(sweep.t, 4),
        elapsed: round(sweep.t - t0, 3),
        values: sweep.values,
        derived: derived,
        findings: plausibility(samples, derived),
      };
    });
    return {
      name: session.name,
      frames: frames,
      channels: channelsOf(sweepList),
      duration_s: frames.length ? round(frames[frames.length - 1].elapsed, 3) : 0,
      simulated: true,
      note: 'Replayed from the recorded samples. Derived values and findings '
        + 'are recomputed now, from the bytes that were recorded then.',
    };
  }

  function statsOf(values) {
    return {
      count: values.length,
      first: round(values[0], 2),
      last: round(values[values.length - 1], 2),
      min: round(Math.min.apply(null, values), 2),
      max: round(Math.max.apply(null, values), 2),
      mean: round(values.reduce(function (a, b) { return a + b; }, 0) / values.length, 2),
    };
  }

  function summariseSession(session) {
    var samples = {};
    var units = {};
    var dtcs = [];
    var counts = {};
    var span = [];
    session.events.forEach(function (event) {
      if (event.kind === 'session_end') counts = event.counts || {};
      else if (event.kind === 'sample') {
        if (typeof event.value === 'number') {
          if (!samples[event.key]) samples[event.key] = [];
          samples[event.key].push(event.value);
          units[event.key] = event.unit || '';
        }
        span.push(Number(event.t || 0));
      } else if (event.kind === 'action' && event.name === 'read_dtcs') {
        dtcs = (event.detail || {}).dtcs || [];
      }
    });
    var channels = {};
    Object.keys(samples).forEach(function (key) {
      channels[key] = Object.assign(statsOf(samples[key]), { unit: units[key] || '' });
    });
    return {
      name: session.name,
      meta: session.meta,
      channels: channels,
      dtcs: dtcs.map(function (d) { return d.code; }).filter(Boolean),
      counts: counts,
      span_s: span.length > 1 ? round(span[span.length - 1] - span[0], 1) : 0,
    };
  }

  function compareSessions(a, b) {
    var sa = summariseSession(a);
    var sb = summariseSession(b);
    var keys = Object.keys(sa.channels).concat(Object.keys(sb.channels))
      .filter(function (key, index, all) { return all.indexOf(key) === index; })
      .sort();
    var channels = keys.map(function (key) {
      var ca = sa.channels[key] || null;
      var cb = sb.channels[key] || null;
      return {
        key: key,
        unit: (ca || cb || {}).unit || '',
        a: ca, b: cb,
        delta_mean: ca && cb ? round(cb.mean - ca.mean, 2) : null,
      };
    });
    var codesA = sa.dtcs, codesB = sb.dtcs;
    var inBoth = codesA.filter(function (c) { return codesB.indexOf(c) >= 0; });
    return {
      a: { name: sa.name, meta: sa.meta, counts: sa.counts, span_s: sa.span_s },
      b: { name: sb.name, meta: sb.meta, counts: sb.counts, span_s: sb.span_s },
      channels: channels,
      channels_only_in_a: channels.filter(function (c) { return c.a && !c.b; })
        .map(function (c) { return c.key; }),
      channels_only_in_b: channels.filter(function (c) { return c.b && !c.a; })
        .map(function (c) { return c.key; }),
      dtcs: {
        both: inBoth.slice().sort(),
        only_a: codesA.filter(function (c) { return codesB.indexOf(c) < 0; }).sort(),
        only_b: codesB.filter(function (c) { return codesA.indexOf(c) < 0; }).sort(),
      },
      simulated: true,
    };
  }

  D.register('GET', '/api/sessions', function () {
    seedSessions();
    var list = SESSIONS.slice().sort(function (a, b) { return b.modified - a.modified; });
    return [200, {
      sessions: list.map(sessionEntry),
      simulated: true,
      note: 'Recorded in this browser tab, not on disk — closing the tab '
        + 'throws them away. Two of them were pre-recorded from the same '
        + 'simulated engine so the replay and compare views have something '
        + 'to chew on. The local workstation writes real JSONL files to '
        + '~/.guzzionboard/sessions.',
    }];
  });

  D.register('GET', '/api/sessions/events', function (q) {
    seedSessions();
    var session = findSession(q.get('name') || '');
    var limit = parseInt(q.get('limit') || '500', 10) || 500;
    return [200, {
      name: session.name,
      total: session.events.length,
      events: session.events.slice(-limit),
      simulated: true,
    }];
  });

  D.register('GET', '/api/sessions/export', function (q) {
    seedSessions();
    var session = findSession(q.get('name') || '');
    var format = q.get('format') || 'csv';
    var content;
    if (format === 'json') {
      content = JSON.stringify(sweepsOf(session.events).map(function (sweep) {
        var row = { time: round(sweep.t, 2) };
        Object.keys(sweep.values).forEach(function (key) {
          row[key] = sweep.values[key].value;
        });
        return row;
      }), null, 2);
    } else if (format === 'csv' || format === 'csv_plain') {
      content = sessionCsv(session.events);
    } else {
      throw bad('unknown format ' + JSON.stringify(format));
    }
    var headerRows = format === 'csv' ? 2 : 1;
    return [200, {
      format: format,
      name: session.name,
      filename: session.name.replace(/\.jsonl$/, '') + (format === 'json' ? '.json' : '.csv'),
      rows: Math.max(0, (content.split('\n').length - 1) - headerRows),
      content: content,
      csv: format === 'json' ? '' : content,
      simulated: true,
      note: 'One row per polling sweep. The second row carries the units, and '
        + 'the raw bytes travel with every value.',
    }];
  });

  D.register('GET', '/api/sessions/replay', function (q) {
    seedSessions();
    return [200, replayFrames(findSession(q.get('name') || ''))];
  });

  D.register('POST', '/api/sessions/compare', function (body) {
    seedSessions();
    if (!(body.a && body.b)) throw bad("two session names, 'a' and 'b', are required");
    if (body.a === body.b) throw bad('pick two different sessions');
    return [200, compareSessions(findSession(body.a), findSession(body.b))];
  });

  /* ======================================================================
   * 10. Plausibility checks — a port of the rules in derived.py
   * ======================================================================
   * These are the workstation's opinion, not the ECU's: every one of them
   * is labelled as an interpretation in the UI, and so it is here.
   */

  function readings(samples) {
    var byKey = {};
    samples.forEach(function (s) { byKey[s.key] = s; });
    return {
      v: function (key) {
        var s = byKey[key];
        return s && typeof s.value === 'number' ? s.value : null;
      },
      text: function (key) {
        var s = byKey[key];
        return s && s.text ? s.text : '';
      },
      running: function () {
        var text = this.text('stop_state');
        if (text) return text === 'Running';
        var rpm = this.v('rpm');
        if (rpm === null) return null;
        return rpm > 200;
      },
    };
  }

  function finding(key, level, title, detail, suspects, evidence) {
    return {
      key: key, level: level, title: title, detail: detail,
      suspects: suspects || [], evidence: evidence || {},
    };
  }

  function plausibility(samples, derived) {
    var r = readings(samples);
    var d = {};
    (derived || []).forEach(function (c) { d[c.key] = c.value; });
    var out = [];
    var running = r.running();

    var coolant = r.v('coolant_temp');
    if (coolant !== null && (coolant <= -30 || coolant >= 130)) {
      out.push(finding('coolant_sensor_range', 'bad',
        'Head temperature is outside anything physical',
        coolant.toFixed(0) + ' \u00b0C is the rail, not a temperature. An open '
        + 'circuit reads one end of the scale and a short reads the other, '
        + 'and the ECU will be fuelling to that number.',
        ['Head temperature sensor', 'Sensor wiring or connector'],
        { coolant_temp: coolant.toFixed(1) + ' \u00b0C' }));
    }

    var split = d.temp_split;
    if (split !== undefined && running === false && split < -8) {
      out.push(finding('sensor_disagreement', 'warn',
        'Head reads colder than the intake air',
        'A ' + Math.abs(split).toFixed(0) + ' \u00b0C split the wrong way on a '
        + 'stopped engine means one of the two sensors, or its scaling, is wrong.',
        ['Head temperature sensor', 'Air temperature sensor',
          'Catalog scaling for this family'],
        { temp_split: split.toFixed(1) + ' \u00b0C' }));
    }

    var volts = r.v('battery');
    if (volts !== null) {
      if (running && volts < 13.0) {
        out.push(finding('charging', 'bad', 'Not charging',
          volts.toFixed(1) + ' V with the engine running. A healthy charging '
          + 'system holds 13.5-14.5 V; below 13 V the bike is running off the '
          + 'battery and will eventually stop.',
          ['Alternator or stator', 'Regulator/rectifier', 'Charging wiring'],
          { battery: volts.toFixed(1) + ' V' }));
      } else if (running && volts > 15.2) {
        out.push(finding('overcharge', 'bad', 'Charging voltage too high',
          volts.toFixed(1) + ' V will cook the battery and can take '
          + 'electronics with it.',
          ['Regulator/rectifier', 'Earth connections'],
          { battery: volts.toFixed(1) + ' V' }));
      } else if (running === false && volts < 12.0) {
        out.push(finding('battery_low', 'warn', 'Resting battery is low',
          volts.toFixed(1) + ' V with the engine stopped. Below about 12.0 V '
          + 'the battery is flat enough to confuse every other reading here, '
          + 'and actuator tests will brown out the ECU.',
          ['Battery', 'Parasitic drain'],
          { battery: volts.toFixed(1) + ' V' }));
      }
    }

    var error = d.idle_error;
    if (error !== undefined && running
      && ['', 'Shut'].indexOf(r.text('throttle_closed')) >= 0
      && Math.abs(error) >= 200) {
      var drift = d.stepper_drift;
      var suspects;
      if (error > 0 && drift !== undefined && drift < -5) {
        suspects = ['Air leak after the throttle', 'Throttle stop adjustment',
          'Throttle plate not closing'];
      } else if (error > 0) {
        suspects = ['Idle stepper stuck open', 'Air leak after the throttle',
          'Throttle stop adjustment'];
      } else {
        suspects = ['Idle stepper jammed closed', 'Idle fuelling',
          'Throttle body balance'];
      }
      var evidence = { idle_error: (error > 0 ? '+' : '') + error.toFixed(0) + ' rpm' };
      if (drift !== undefined) {
        evidence.stepper_drift = (drift > 0 ? '+' : '') + drift.toFixed(0) + ' steps';
      }
      out.push(finding('idle_control', 'warn',
        'Idle is not sitting on its target',
        (error > 0 ? '+' : '') + error.toFixed(0) + ' rpm away from the ECU\'s target'
        + (drift !== undefined
          ? ', with the stepper ' + (drift > 0 ? '+' : '') + drift.toFixed(0)
            + ' steps off its base' : '')
        + '. The ECU is asking for one speed and getting another.',
        suspects, evidence));
    }

    var duty = d.inj_duty;
    if (duty !== undefined && duty > 85) {
      out.push(finding('inj_duty', 'bad', 'Injectors are nearly flat out',
        duty.toFixed(0) + '% duty leaves no headroom: the injector is open '
        + 'almost continuously and cannot deliver more fuel.',
        ['Fuel pressure', 'Blocked injectors',
          'Undersized injectors for a modified engine', 'Lean-biased map'],
        { inj_duty: duty.toFixed(0) + ' %' }));
    }

    var share = d.closed_loop_share;
    if (running && share !== undefined && share >= 50) {
      [['f', 'front'], ['r', 'rear']].some(function (bank) {
        var swing = d['lambda_swing_' + bank[0]];
        if (swing === undefined || swing >= 100) return false;
        var evid = {};
        evid['lambda_swing_' + bank[0]] = swing.toFixed(0) + ' mV';
        out.push(finding('lambda_lazy_' + bank[0], 'warn',
          'Lambda sensor (' + bank[1] + ') is barely moving',
          swing.toFixed(0) + ' mV of swing over the last minute while the ECU '
          + 'says it is in closed loop. A working narrowband sensor sweeps '
          + 'several hundred millivolts as the mixture crosses stoichiometric.',
          ['Lambda sensor, ' + bank[1] + ' bank', 'Sensor heater',
            'Exhaust leak upstream of the sensor'], evid));
        return true;
      });
    }

    var balance = d.bank_balance;
    if (balance !== undefined && running && Math.abs(balance) >= 10) {
      var lean = balance > 0 ? 'front' : 'rear';
      out.push(finding('bank_split', 'warn',
        'The ' + lean + ' cylinder needs much more correction',
        Math.abs(balance).toFixed(1) + ' percentage points between the two '
        + 'integrators. Both cylinders run off one map, so a persistent split '
        + 'is a mechanical or air-path difference, not a mapping one.',
        ['Air leak on the ' + lean + ' cylinder', 'Injector, ' + lean + ' cylinder',
          'Throttle body balance', 'Valve clearances'],
        { bank_balance: (balance > 0 ? '+' : '') + balance.toFixed(1) + ' %' }));
    }

    if (running && share !== undefined && coolant !== null
      && coolant > 70 && share < 10) {
      out.push(finding('open_loop', 'warn', 'Still open loop on a warm engine',
        'The head is at ' + coolant.toFixed(0) + ' \u00b0C but the ECU stayed '
        + 'in open loop for ' + (100 - share).toFixed(0) + '% of the last '
        + 'minute. It is fuelling from the map alone and ignoring the sensors.',
        ['Lambda sensors or heaters', 'A stored fault forcing open loop',
          'Decatted or modified exhaust'],
        {
          closed_loop_share: share.toFixed(0) + ' %',
          coolant_temp: coolant.toFixed(0) + ' \u00b0C',
        }));
    }

    return out;
  }

  /* ======================================================================
   * 11. Comms quality: the sliders now spoil something
   * ======================================================================
   * There is no wire here, so these act at the API seam instead of on
   * frames: a "dropped" read returns the timeout the stack would have
   * raised, a "corrupted" one the checksum error, responsePending adds the
   * wait it causes, and the latency slider adds real milliseconds. The
   * shape of the failure is right; the layer it happens at is not, and the
   * UI says so.
   */

  var commsRand = H.rng(99991);

  function applyComms(samples) {
    var comms = (WS.ecu && WS.ecu.comms) || {};
    var drop = Number(comms.drop_rate || 0);
    var corrupt = Number(comms.corrupt_rate || 0);
    var pending = Number(comms.pending_rate || 0);
    var spoiled = { dropped: 0, corrupted: 0, pending: 0 };
    var out = samples.map(function (sample) {
      if (drop > 0 && commsRand() < drop) {
        spoiled.dropped++;
        return Object.assign({}, sample, {
          value: null, text: '', raw: '',
          error: 'no response within 250 ms (simulated dropped frame)',
        });
      }
      if (corrupt > 0 && commsRand() < corrupt) {
        spoiled.corrupted++;
        return Object.assign({}, sample, {
          value: null, text: '', raw: sample.raw,
          error: 'checksum mismatch, frame discarded (simulated line noise)',
        });
      }
      if (pending > 0 && commsRand() < pending) {
        spoiled.pending++;
        return Object.assign({}, sample, {
          pending_waits: 1,
          note: 'ECU answered responsePending (0x78) once before the data',
        });
      }
      return sample;
    });
    return { samples: out, spoiled: spoiled };
  }

  function commsDelay() {
    var comms = (WS.ecu && WS.ecu.comms) || {};
    var extra = Number(comms.extra_latency || 0);
    var pendingCost = 0;
    if (!extra && !pendingCost) return null;
    return clamp(extra, 0, 5);
  }

  D.hooks.comms = true;          // demo-api leaves the sliders enabled

  D.hooks.live = function (samples, keys) {
    var spoiled = applyComms(samples);
    var kept = spoiled.samples;
    var derived = H.computeDerived(kept.filter(function (s) { return !s.error; }));
    var findings = plausibility(kept, derived);
    var payload = {
      at: epoch(),
      samples: kept,
      derived: derived,
      findings: findings,
      analysis_note: 'Derived values are computed by the workstation from the '
        + 'samples above, not read from the ECU. Findings are interpretations, '
        + 'not measurements.',
      simulated: true,
    };
    if (spoiled.spoiled.dropped || spoiled.spoiled.corrupted || spoiled.spoiled.pending) {
      payload.comms = Object.assign({ simulated: true }, spoiled.spoiled);
      payload.comms_note = 'Comms quality is simulated at the API seam, not on '
        + 'a wire: ' + spoiled.spoiled.dropped + ' read(s) dropped, '
        + spoiled.spoiled.corrupted + ' corrupted, '
        + spoiled.spoiled.pending + ' delayed by responsePending.';
    }
    if (LIVE_SESSION) {
      kept.forEach(function (sample) {
        if (sample.error) return;
        record(LIVE_SESSION, 'sample', {
          key: sample.key, lid: sample.local_id,
          raw: (sample.raw || '').replace(/ /g, ''),
          value: sample.value, unit: sample.unit,
        });
      });
    }
    var delay = commsDelay();
    if (!delay) return [200, payload];
    return new Promise(function (resolve) {
      setTimeout(function () { resolve([200, payload]); }, delay * 1000);
    });
  };

  D.hooks.event = function (kind, detail) {
    if (kind === 'connect') {
      startLiveSession();
      return;
    }
    if (kind === 'disconnect') {
      if (LIVE_SESSION) {
        record(LIVE_SESSION, 'session_end', { counts: { sample: LIVE_SESSION.events.length } });
        LIVE_SESSION.live = false;
      }
      LIVE_SESSION = null;
      return;
    }
    if (!LIVE_SESSION) return;
    if (kind === 'safety') record(LIVE_SESSION, 'safety', detail);
    else if (kind === 'dtcs') {
      record(LIVE_SESSION, 'action', { name: 'read_dtcs', detail: { dtcs: detail, context: {} } });
    } else if (kind === 'action') record(LIVE_SESSION, 'action', detail);
  };

  /* ======================================================================
   * 12. The report — a port of Workstation.build_report / report_text
   * ====================================================================== */

  function isCelsius(unit) { return String(unit || '').indexOf('\u00b0C') >= 0; }

  function buildReport() {
    var profile = WS.sessionProfile || WS.selection.profile;
    var samples = Object.keys(WS.lastSamples).map(function (key) {
      return WS.lastSamples[key];
    });
    var derived = samples.length ? H.computeDerived(samples) : [];
    var dtcs = [];
    if (WS.connected && WS.ecu) {
      try { dtcs = WS.ecu.readDtcs(); } catch (exc) { dtcs = []; }
    }
    return {
      generated_at: epoch(),
      generated_at_text: timeText(),
      tool: { name: 'GuzziOnBoard', version: data().version },
      vehicle: H.describeSelection(),
      mode: WS.gate.mode,
      trust: {
        ecu_definition_confidence: profile ? profile.confidence : 'unknown',
        transport: 'simulator',
        simulated: true,
        caveat: 'Values are decoded with catalog scalings. Anything below '
          + "'documented' confidence is an interpretation, not a measurement.",
      },
      identity: WS.identity,
      samples: samples,
      dtcs: dtcs,
      safety_audit: WS.gate.audit,
      session: H.sessionSummary(),
      derived: derived,
      findings: plausibility(samples, derived),
      demo: true,
      demo_note: 'Built in the browser from the simulated ECU. The local '
        + 'workstation writes the same report to text, JSON and PDF.',
    };
  }

  function reportText(report, tempUnit) {
    var fahrenheit = String(tempUnit || 'C').trim().toUpperCase().charAt(0) === 'F';
    var rule = new Array(61).join('-');
    var lines = [
      'GuzziOnBoard diagnostic report',
      new Array(61).join('='),
      'Generated : ' + report.generated_at_text,
      'Tool      : ' + report.tool.name + ' ' + report.tool.version,
      'Mode      : ' + report.mode
        + (report.trust.simulated ? '   *** SIMULATED - NOT A REAL MOTORCYCLE ***' : ''),
      '',
      'Vehicle',
      rule,
    ];
    var sel = report.vehicle || {};
    lines.push('Model     : ' + (sel.model || 'n/a') + ' ' + (sel.year || ''));
    if (sel.ecu) {
      lines.push('ECU       : ' + sel.ecu.display_name + ' (' + sel.ecu.years + ')');
      lines.push('Confidence: ' + sel.ecu.confidence);
    }
    lines.push('Transport : ' + report.trust.transport);

    if (report.identity && report.identity.fields) {
      lines.push('', 'ECU identification', rule);
      Object.keys(report.identity.fields).forEach(function (key) {
        lines.push(pad(key, 12) + ': ' + report.identity.fields[key]);
      });
    }

    lines.push('', 'Fault codes', rule);
    if (report.dtcs && report.dtcs.length) {
      report.dtcs.forEach(function (d) {
        lines.push((d.warning_indicator ? '!' : ' ') + ' ' + d.code + '  '
          + pad(d.status, 8) + ' ' + (d.description || ''));
      });
    } else {
      lines.push('None reported.');
    }

    lines.push('', 'Live values at capture', rule);
    report.samples.forEach(function (s) {
      if (s.error) {
        lines.push(pad(s.name, 30) + ' ERROR ' + s.error);
        return;
      }
      var value = s.value;
      var unit = s.unit;
      if (fahrenheit && isCelsius(unit) && typeof value === 'number') {
        value = round(value * 9 / 5 + 32, 1);
        unit = '\u00b0F';
      }
      var shown = s.text || (String(value) + ' ' + unit).trim();
      lines.push(pad(s.name, 30) + ' ' + pad(shown, 18) + ' raw=' + s.raw
        + '  (0x' + H.hex2(s.local_id).toUpperCase() + ')');
    });

    if (report.derived && report.derived.length) {
      lines.push('', 'Derived by the workstation (not read from the ECU)', rule);
      report.derived.forEach(function (c) {
        var value = c.value, unit = c.unit;
        if (fahrenheit && isCelsius(unit)) {
          value = c.delta ? round(value * 9 / 5, 1) : round(value * 9 / 5 + 32, 1);
          unit = unit.replace('\u00b0C', '\u00b0F');
        }
        lines.push(pad(c.name, 30) + ' ' + pad((String(value) + ' ' + unit).trim(), 18)
          + ' from ' + c.sources.join(', '));
      });
    }

    if (report.findings && report.findings.length) {
      lines.push('', 'Plausibility checks (interpretation, not measurement)', rule);
      report.findings.forEach(function (f) {
        lines.push('[' + pad(f.level.toUpperCase(), 4) + '] ' + f.title);
        lines.push('        ' + f.detail);
        if (f.suspects.length) {
          lines.push('        Usual suspects: ' + f.suspects.join('; '));
        }
      });
    }

    if (report.safety_audit && report.safety_audit.length) {
      lines.push('', 'Safety decisions and gate events', rule);
      report.safety_audit.forEach(function (entry) {
        if (entry.event) {
          lines.push(pad('EVENT', 8) + ' ' + entry.event);
          return;
        }
        lines.push(pad(entry.allowed ? 'ALLOWED' : 'REFUSED', 8) + ' '
          + pad(entry.operation, 28) + ' ' + entry.reason);
      });
    }

    lines.push('', rule, report.trust.caveat,
      'Not affiliated with Piaggio or the GuzziDiag author.',
      '',
      'This report was produced by the hosted browser demo: the motorcycle, '
      + 'the ECU and every value above are simulated.');
    return lines.join('\n');
  }

  D.register('GET', '/api/report', function (q) {
    var unit = q.get('temp_unit') || 'C';
    var report = buildReport();
    return [200, {
      report: report,
      temp_unit: String(unit).toUpperCase().charAt(0) === 'F' ? 'F' : 'C',
      text: reportText(report, unit),
      simulated: true,
    }];
  });

  /* ======================================================================
   * 13. Guided tests
   * ======================================================================
   * The step lists, wording and caveats are exported from procedures.py by
   * scripts/build_demo_data.py, so they cannot drift from the real ones.
   * The verdicts are reimplemented here, and the observation windows are
   * time-compressed: a ten-second watch becomes about a second of wall
   * clock, with the simulated engine fast-forwarded by the difference so
   * the warm-up curve still means something.
   */

  var OBSERVE_COMPRESSION = 8;       // 8 s of observation per 1 s of waiting
  var RUN = null;

  function procedureList() {
    return (data().procedures || []);
  }

  function procedureByKey(key) {
    var found = null;
    procedureList().forEach(function (p) { if (p.key === key) found = p; });
    return found;
  }

  function missingFor(procedure, profile) {
    if (!profile) return ['no ECU selected'];
    var channels = {};
    var actuators = {};
    H.publicParameters(profile).forEach(function (p) { channels[p.key] = true; });
    (profile.actuators || []).forEach(function (a) { actuators[a.key] = true; });
    var missing = [];
    var wantedChannels = {};
    var wantedActuators = {};
    procedure.steps.forEach(function (step) {
      (step.channels || []).forEach(function (c) { wantedChannels[c] = true; });
      if (step.actuator) wantedActuators[step.actuator] = true;
    });
    Object.keys(wantedChannels).sort().forEach(function (c) {
      if (!channels[c]) missing.push('channel ' + c);
    });
    Object.keys(wantedActuators).sort().forEach(function (a) {
      if (!actuators[a]) missing.push('actuator ' + a);
    });
    return missing;
  }

  function stat(context, step, channel, which) {
    var entry = (context.observations[step] || {})[channel];
    if (!entry) return null;
    var value = entry[which || 'mean'];
    return typeof value === 'number' ? value : null;
  }

  function verdict(level, title, detail, suspects) {
    return { level: level, title: title, detail: detail, suspects: suspects || [] };
  }

  var VERDICTS = {
    idle_health: function (ctx) {
      var rpm = stat(ctx, 'watch', 'rpm');
      var target = stat(ctx, 'watch', 'idle_target');
      var spread = (stat(ctx, 'watch', 'rpm', 'max') || 0) - (stat(ctx, 'watch', 'rpm', 'min') || 0);
      var position = stat(ctx, 'watch', 'stepper_position');
      var base = stat(ctx, 'watch', 'stepper_base');
      if (rpm === null || target === null) {
        return verdict('info', 'Not enough data',
          'The idle channels did not answer for long enough to judge.');
      }
      var error = rpm - target;
      var drift = (position === null || base === null) ? null : position - base;
      var bits = [rpm.toFixed(0) + ' rpm against a target of ' + target.toFixed(0),
        'wandering ' + spread.toFixed(0) + ' rpm'];
      if (drift !== null) {
        bits.push('stepper ' + (drift > 0 ? '+' : '') + drift.toFixed(0) + ' steps from base');
      }
      if (Math.abs(error) < 120 && spread < 180) {
        return verdict('ok', 'Idle is in control', 'Measured ' + bits.join(', ')
          + '. The ECU is asking for a speed and getting it.');
      }
      if (error > 0 && drift !== null && drift < -5) {
        return verdict('warn', 'Idle high with the stepper closing down',
          'Measured ' + bits.join(', ') + '. The controller is shutting its air '
          + 'passage and still cannot bring the speed down, which is what '
          + 'unmetered air looks like.',
          ['Air leak after the throttle', 'Throttle stop adjustment',
            'Throttle plate not closing']);
      }
      if (Math.abs(error) >= 120) {
        return verdict('warn', 'Idle is off target', 'Measured ' + bits.join(', ') + '.',
          ['Idle stepper', 'Throttle body balance', 'Air leak']);
      }
      return verdict('warn', 'Idle is hunting', 'Measured ' + bits.join(', ')
        + '. The average is fine but it will not sit still.',
      ['Idle stepper', 'Lambda control at idle', 'Air leak']);
    },

    charging_system: function (ctx) {
      var rest = stat(ctx, 'rest', 'battery');
      var idle = stat(ctx, 'idle', 'battery');
      var revs = stat(ctx, 'revs', 'battery');
      if (rest === null || idle === null) {
        return verdict('info', 'Not enough data',
          'The battery channel did not answer in both states.');
      }
      var bits = [rest.toFixed(1) + ' V stopped', idle.toFixed(1) + ' V at idle'];
      if (revs !== null) bits.push(revs.toFixed(1) + ' V held up');
      var measured = bits.join(', ');
      var best = revs === null ? idle : Math.max(idle, revs);
      if (rest < 12.0) {
        return verdict('warn', 'The battery was flat before we started',
          'Measured ' + measured + '. Charge it and repeat: every other reading '
          + 'on this bike is suspect at this voltage.', ['Battery', 'Parasitic drain']);
      }
      if (best < 13.0) {
        return verdict('bad', 'Not charging', 'Measured ' + measured
          + '. The alternator is not contributing.',
        ['Alternator or stator', 'Regulator/rectifier', 'Charging wiring']);
      }
      if (best > 15.2) {
        return verdict('bad', 'Charging too hard', 'Measured ' + measured
          + '. This will boil the battery.',
        ['Regulator/rectifier', 'Earth connections']);
      }
      if (revs !== null && revs - idle < 0.1 && idle < 13.5) {
        return verdict('warn', 'Charging does not improve with revs',
          'Measured ' + measured + '. A healthy system climbs as the rpm comes up.',
          ['Stator windings', 'Regulator/rectifier']);
      }
      return verdict('ok', 'Charging system is doing its job', 'Measured ' + measured + '.');
    },

    fuel_pressure: function (ctx) {
      var primed = ctx.inputs.pressure_primed;
      var rested = ctx.inputs.pressure_rested;
      if (primed === undefined || rested === undefined) {
        return verdict('info', 'No readings entered',
          'Both gauge readings are needed to judge the decay.');
      }
      var drop = Number(primed) - Number(rested);
      var measured = primed + ' bar after priming, ' + rested + ' bar sixty seconds later';
      if (primed < 2.5) {
        return verdict('bad', 'Pressure never came up', measured
          + '. A 5AM-era Guzzi wants roughly 3 bar at the rail.',
        ['Fuel pump', 'Blocked filter', 'Pressure regulator', 'Weak battery']);
      }
      if (drop > 0.5) {
        return verdict('warn', 'Pressure bleeds away', measured + ' - a '
          + drop.toFixed(1) + ' bar drop. The rail should hold pressure for '
          + 'minutes, not seconds; this is why it is hard to start after standing.',
        ['Leaking injector', 'Pump non-return valve', 'Pressure regulator']);
      }
      return verdict('ok', 'Rail holds pressure', measured
        + '. Both the delivery and the seal are good.');
    },

    injector_click: function (ctx) {
      var silent = [];
      if (ctx.inputs.heard_front === false) silent.push('front');
      if (ctx.inputs.heard_rear === false) silent.push('rear');
      if (!silent.length) {
        return verdict('ok', 'Both injectors answered',
          'Each one clicked when it was commanded, so the ECU driver, the '
          + 'wiring and the solenoid are all alive.');
      }
      return verdict('bad', 'No click from the ' + silent.join(' and ') + ' injector',
        'The ECU commanded it and nothing moved. This is an electrical result '
        + 'only - a clicking injector can still be blocked.',
        ['Injector connector', 'Injector solenoid', 'ECU driver stage',
          'Wiring to the injector']);
    },

    cold_sensor_check: function (ctx) {
      var coolant = stat(ctx, 'soak', 'coolant_temp');
      var air = stat(ctx, 'soak', 'air_temp');
      if (coolant === null || air === null) {
        return verdict('info', 'Not enough data', 'Both temperature channels are needed.');
      }
      var split = coolant - air;
      var measured = 'head ' + coolant.toFixed(0) + ' \u00b0C, intake air '
        + air.toFixed(0) + ' \u00b0C';
      if (coolant <= -30 || coolant >= 130) {
        return verdict('bad', 'The head sensor is on a rail', measured
          + '. That is an open or shorted circuit, not a temperature.',
        ['Head temperature sensor', 'Sensor wiring or connector']);
      }
      if (Math.abs(split) > 8) {
        return verdict('warn', 'The two sensors disagree on a cold engine',
          measured + ', a ' + (split > 0 ? '+' : '') + split.toFixed(0)
          + ' \u00b0C split. On a bike that has stood overnight they should be '
          + 'within a few degrees.',
          ['Head temperature sensor', 'Air temperature sensor',
            'Catalog scaling for this family']);
      }
      return verdict('ok', 'Both sensors agree', measured
        + '. The ECU is starting from a believable picture.');
    },

    tps_rest_check: function (ctx) {
      var mean = stat(ctx, 'rest', 'throttle', 'mean');
      var low = stat(ctx, 'rest', 'throttle', 'min');
      var high = stat(ctx, 'rest', 'throttle', 'max');
      if (mean === null || low === null || high === null) {
        return verdict('info', 'Not enough data',
          'No throttle-position samples were recorded.');
      }
      var spread = high - low;
      var measured = 'closed throttle ' + mean.toFixed(1) + ' deg (range '
        + low.toFixed(1) + '..' + high.toFixed(1) + ', spread '
        + spread.toFixed(1) + ')';
      if (mean <= 0.0 || mean >= 95.0) {
        return verdict('bad', 'Throttle sensor reading is on a rail', measured
          + '. Check the sensor connector, 5 V supply and earth before resetting anything.',
        ['TPS connector or wiring', '5 V sensor reference / earth', 'Worn TPS']);
      }
      if (spread > 0.5) {
        return verdict('warn', 'Closed-throttle reading is unsteady', measured
          + '. With the grip untouched the reading should hold steady; '
          + 'clean the connector or check for a noisy potentiometer track.',
        ['TPS connector', 'Throttle cable slack', 'Worn TPS track']);
      }
      var target = ctx.inputs.target_deg;
      if (typeof target === 'number' && target > 0) {
        var offset = mean - target;
        if (Math.abs(offset) > 0.4) {
          return verdict('warn', 'Closed-throttle angle is off target', measured
            + ', ' + (offset > 0 ? '+' : '') + offset.toFixed(1)
            + ' deg from the entered ' + target.toFixed(1) + ' deg target. '
            + 'Verify cable free play and do not move a factory-sealed throttle stop screw; '
            + 'on linear PF1C/PF2C bodies run the model\'s TPS reset if the manual calls for it '
            + '(non-linear PF3C/PF09/PF10 bodies are set mechanically with a voltmeter).',
          ['Throttle cable free play', 'TPS zero calibration',
            'Throttle body stop screw disturbed']);
        }
        return verdict('ok', 'Closed-throttle reading is steady and on target', measured
          + ', within tolerance of the entered ' + target.toFixed(1) + ' deg target.');
      }
      return verdict('ok', 'Closed-throttle reading is steady', measured
        + '. Compare against your motorcycle\'s service-manual closed-throttle target.');
    },
  };

  function runState() {
    if (!RUN) return null;
    var step = RUN.index < RUN.procedure.steps.length
      ? RUN.procedure.steps[RUN.index] : null;
    return {
      procedure: RUN.procedure.key,
      name: RUN.procedure.name,
      caveat: RUN.procedure.caveat,
      status: RUN.status,
      step_index: RUN.index,
      step_count: RUN.procedure.steps.length,
      step: step,
      results: RUN.results,
      verdict: RUN.verdict,
      simulated: true,
      note: 'Observations are ordinary live reads; any output is commanded '
        + 'through the safety gate with the workstation\'s own deadline. The '
        + 'verdict is an interpretation, not a measurement. In this demo the '
        + 'observation windows are time-compressed against the simulated '
        + 'engine: a ' + OBSERVE_COMPRESSION + '-second watch takes about a '
        + 'second, with the engine model fast-forwarded to match.',
    };
  }

  D.register('GET', '/api/procedures', function () {
    var profile = WS.sessionProfile || WS.selection.profile;
    return [200, {
      procedures: procedureList().map(function (procedure) {
        var missing = missingFor(procedure, profile);
        return Object.assign({}, procedure, {
          available: !missing.length, missing: missing,
        });
      }),
      run: runState(),
      simulated: true,
      note: 'A procedure only puts together things the catalog already '
        + 'describes. Observations are live reads, outputs go through the '
        + 'safety gate, and the verdict is an interpretation. In this hosted '
        + 'demo the observation windows are time-compressed against the '
        + 'simulated engine by about ' + OBSERVE_COMPRESSION + 'x.',
    }];
  });

  D.register('POST', '/api/procedures/start', function (body) {
    var ecu = H.requireService();
    var procedure = procedureByKey(body.key || '');
    if (!procedure) throw bad('unknown procedure ' + JSON.stringify(body.key || ''));
    var missing = missingFor(procedure, WS.sessionProfile);
    if (missing.length) throw bad('this ECU family is missing: ' + missing.join(', '));
    RUN = {
      procedure: procedure, index: 0, status: 'running',
      results: [], verdict: null,
      context: { observations: {}, inputs: {} },
    };
    if (LIVE_SESSION) {
      record(LIVE_SESSION, 'action', {
        name: 'procedure_start',
        detail: { key: procedure.key, name: procedure.name },
      });
    }
    return [200, { run: runState() }];
  });

  function observeStep(step) {
    /* Sample the simulated engine repeatedly, fast-forwarding it between
     * sweeps so ``seconds`` of engine behaviour is covered in roughly
     * ``seconds / OBSERVE_COMPRESSION`` of your time. */
    var seconds = Math.max(0.5, Number(step.seconds || 5));
    var sweeps = Math.max(4, Math.round(seconds / 0.4));
    var collected = {};
    var errors = {};
    (step.channels || []).forEach(function (key) { collected[key] = []; });
    for (var i = 0; i < sweeps; i++) {
      (step.channels || []).forEach(function (key) {
        var sample;
        try {
          sample = H.readParameter(key);
        } catch (exc) {
          errors[key] = String(exc.message || exc);
          return;
        }
        if (sample.error) errors[key] = sample.error;
        else if (typeof sample.value === 'number') collected[key].push(sample.value);
      });
      if (WS.ecu && WS.ecu.engine && WS.ecu.engine.advance) {
        WS.ecu.engine.advance(seconds / sweeps);
      }
    }
    var stats = {};
    Object.keys(collected).forEach(function (key) {
      var values = collected[key];
      if (!values.length) return;
      stats[key] = {
        mean: round(values.reduce(function (a, b) { return a + b; }, 0) / values.length, 2),
        min: round(Math.min.apply(null, values), 2),
        max: round(Math.max.apply(null, values), 2),
        count: values.length,
      };
    });
    return { stats: stats, errors: errors, sweeps: sweeps, seconds: seconds };
  }

  D.register('POST', '/api/procedures/advance', function (body) {
    if (!RUN) throw bad('no procedure is running');
    if (RUN.status !== 'running') throw bad('this run is ' + RUN.status);
    var step = RUN.procedure.steps[RUN.index];
    if (!step) {
      RUN.status = 'done';
      return [200, { run: runState() }];
    }
    var value = body.value;
    var result;

    if (step.kind === 'instruct') {
      result = {
        step: step.key, kind: 'instruct', title: step.title,
        detail: 'Confirmed by the operator.',
      };
    } else if (step.kind === 'input') {
      var parsed, shown;
      if (step.input_kind === 'yesno') {
        if (value === null || value === undefined) {
          throw bad(step.key + ': answer the question first');
        }
        parsed = !!value;
        shown = parsed ? 'yes' : 'no';
      } else {
        parsed = parseFloat(value);
        if (isNaN(parsed)) throw bad(step.key + ': a number is needed');
        shown = (String(parsed) + ' ' + (step.input_unit || '')).trim();
      }
      RUN.context.inputs[step.key] = parsed;
      result = {
        step: step.key, kind: 'input', title: step.title,
        detail: 'Operator entered ' + shown + '.', value: parsed,
      };
    } else if (step.kind === 'observe') {
      var observed = observeStep(step);
      RUN.context.observations[step.key] = observed.stats;
      var detail = Object.keys(observed.stats).map(function (key) {
        var entry = observed.stats[key];
        return key + ' ' + entry.mean + ' (' + entry.min + '\u2026' + entry.max + ')';
      }).join(', ') || 'nothing answered';
      result = {
        step: step.key, kind: 'observe', title: step.title,
        detail: observed.sweeps + ' sweeps over ' + observed.seconds
          + ' s of simulated engine time (compressed): ' + detail,
        stats: observed.stats, errors: observed.errors, simulated: true,
      };
    } else if (step.kind === 'actuate') {
      var decision = WS.gate.evaluate('actuator:' + step.actuator, 'reversible', {
        profile: WS.sessionProfile, capability: 'actuators',
      });
      if (!decision.allowed) {
        result = {
          step: step.key, kind: 'actuate', title: step.title, blocked: true,
          detail: 'Refused by the safety gate: ' + decision.reason,
          decision: decision,
        };
      } else {
        WS.gate.consume(decision.token, 'actuator:' + step.actuator);
        var duration = Number(step.pulse_s || 2);
        if (WS.ecu) WS.ecu.activeOutputs[step.actuator] = mono() + duration;
        result = {
          step: step.key, kind: 'actuate', title: step.title,
          detail: step.actuator + ' energised for ' + duration.toFixed(1)
            + ' s, then released by the workstation\'s deadline.',
          decision: decision,
        };
      }
    } else if (step.kind === 'verdict') {
      var evaluate = VERDICTS[RUN.procedure.key];
      RUN.verdict = evaluate
        ? evaluate(RUN.context)
        : verdict('info', 'No verdict available',
          'This procedure has no verdict rule in the browser demo.');
      result = {
        step: step.key, kind: 'verdict', title: step.title,
        detail: RUN.verdict.detail, verdict: RUN.verdict,
      };
    } else {
      throw bad('unknown step kind ' + step.kind);
    }

    RUN.results.push(result);
    if (result.blocked) {
      RUN.status = 'blocked';
      return [200, { run: runState() }];
    }
    RUN.index += 1;
    if (RUN.index >= RUN.procedure.steps.length) RUN.status = 'done';
    if (LIVE_SESSION && (RUN.status === 'done' || RUN.status === 'blocked')) {
      record(LIVE_SESSION, 'action', {
        name: 'procedure_end',
        detail: { key: RUN.procedure.key, status: RUN.status, verdict: RUN.verdict },
      });
    }
    return [200, { run: runState() }];
  });

  D.register('POST', '/api/procedures/abort', function () {
    if (!RUN) throw bad('no procedure is running');
    RUN.status = 'aborted';
    if (WS.ecu) WS.ecu.activeOutputs = {};
    RUN.results.push({
      step: 'abort', kind: 'abort',
      detail: 'Stopped by the operator; outputs released.',
    });
    return [200, { run: runState() }];
  });

  /* ======================================================================
   * 14. Tools
   * ======================================================================
   * These never needed an ECU in the first place: they are arithmetic and
   * file conversion. The local workstation reads and writes files; here
   * everything goes in and out through the text boxes and the browser's
   * own download, which is the only difference.
   */

  /* -- gearing (port of guzzionboard/tools.py) -------------------------- */

  function tyreCircumference(marking) {
    var parts = String(marking || '').split('/');
    if (parts.length < 2) throw bad('cannot parse tyre marking ' + JSON.stringify(marking));
    var rest = parts[1].replace(/ZR/i, '-').replace(/R/i, '-').split('-');
    var width = parseFloat(parts[0]);
    var aspect = parseFloat(rest[0]);
    var rim = parseFloat(rest[1]);
    if (!isFinite(width) || !isFinite(aspect) || !isFinite(rim)) {
      throw bad('cannot parse tyre marking ' + JSON.stringify(marking));
    }
    var sidewall = width * aspect / 100;
    return Math.PI * (rim * 25.4 + 2 * sidewall) / 1000;
  }

  D.register('GET', '/api/tools/gearing', function (q) {
    var presets = data().gearing_presets || {};
    var defaults = data().gearing_defaults || {};
    var number = function (name, fallback) {
      var value = parseFloat(q.get(name));
      return isFinite(value) ? value : fallback;
    };
    var floats = function (name) {
      return String(q.get(name) || '').replace(/;/g, ',').split(',')
        .map(function (part) { return parseFloat(part.trim()); })
        .filter(function (value) { return isFinite(value) && value > 0; });
    };
    var presetName = q.get('preset') || '';
    var preset = presets[presetName] || null;
    var gears = floats('gears');
    if (!gears.length && preset) gears = preset.gears.slice();
    if (!gears.length) gears = (defaults.gears || [2.308, 1.619, 1.25, 1.038, 0.87, 0.75]).slice();
    var rpmValues = floats('rpm').map(function (v) { return Math.round(v); });
    if (!rpmValues.length) {
      rpmValues = [];
      for (var rpm = 1000; rpm <= 8000; rpm += 500) rpmValues.push(rpm);
    }
    var finalDrive = number('final_drive', defaults.final_drive || 4.125);
    var primary = number('primary', 1.0);
    var tyre = q.get('tyre') || defaults.tyre || '180/55-17';
    var circumference = tyreCircumference(tyre);

    var gearTable = {};
    gears.forEach(function (ratio, index) {
      gearTable['gear' + (index + 1)] = rpmValues.map(function (rpm) {
        var wheelRpm = rpm / (primary * ratio * finalDrive);
        return round(wheelRpm * circumference * 60 / 1000, 1);
      });
    });

    var result = {
      tyre: tyre,
      circumference_m: round(circumference, 3),
      final_drive: finalDrive,
      rpm: rpmValues,
      gears: gearTable,
      presets: presets,
      gear_ratios_used: gears,
    };
    if (presetName && preset) {
      result.preset = presetName;
      result.max_rpm = preset.max_rpm;
    }
    return [200, result];
  });

  /* -- Zeitronix ZT-2 CSV -> LogWorks DIF (port of logconvert.py) ------- */

  var Z2_LABELS = [
    ['afr', 'AFR'], ['lambda', 'Lambda'], ['rpm', 'RPM'], ['tps', 'TPS (%)'],
    ['throttle', 'TPS (%)'], ['map', 'MAP'], ['boost', 'Boost'],
    ['egt', 'EGT'], ['user', 'USER1'],
  ];

  function z2Canonical(label) {
    if (label.indexOf('(') >= 0) return label.trim();
    var low = label.trim().toLowerCase();
    var canon = label.trim();
    Z2_LABELS.some(function (pair) {
      if (low.indexOf(pair[0]) >= 0) { canon = pair[1]; return true; }
      return false;
    });
    return canon;
  }

  D.register('POST', '/api/tools/z2dif', function (body) {
    if (body.path && !body.text) {
      throw bad('the hosted demo has no disk: paste the ZT-2 CSV into the box '
        + 'instead of giving a path (the local workstation reads the file).');
    }
    var text = String(body.text || '');
    if (!text.trim()) throw bad("a ZT-2 CSV 'path' or pasted 'text' is required");
    var sampleRate = parseFloat(body.sample_rate);
    if (!isFinite(sampleRate)) sampleRate = 65;
    var factor = parseFloat(body.timeline_factor);
    if (!isFinite(factor)) factor = 4;
    if (sampleRate <= 0) throw bad('sample_rate must be positive');
    if (factor <= 0) throw bad('timeline_factor must be positive');

    var lines = text.replace(/\r\n/g, '\n').split('\n')
      .filter(function (line) { return line.trim(); });
    if (lines.length < 2) throw bad('need a header row and at least one data row');
    var delimiter = (lines[0].split(';').length - 1) > (lines[0].split(',').length - 1) ? ';' : ',';
    var header = lines[0].split(delimiter).map(function (h) { return h.trim(); })
      .filter(Boolean);
    if (!header.length) throw bad('the header row has no channel names');
    var named = header.map(function (h) { return h.toLowerCase(); });
    if (!named.some(function (h) { return h.indexOf('afr') >= 0 || h.indexOf('lambda') >= 0; })) {
      throw bad('no AFR/Lambda column in the header - this does not look like '
        + 'a ZT-2 (ZDL) export');
    }
    var channels = header.map(z2Canonical);
    var rows = [];
    for (var i = 1; i < lines.length; i++) {
      var parts = lines[i].split(delimiter).filter(function (p) { return p.trim(); });
      if (parts.length !== header.length) {
        throw bad('row ' + (rows.length + 2) + ' has ' + parts.length
          + ' fields, expected ' + header.length);
      }
      rows.push(parts.map(function (token) {
        var value = parseFloat(token.trim().replace(',', '.'));
        if (!isFinite(value)) throw bad('not a number: ' + JSON.stringify(token) + ' in a data row');
        return value;
      }));
    }
    var step = factor / sampleRate;
    var out = [['Time (s)'].concat(channels).join('\t')];
    rows.forEach(function (row, index) {
      out.push([(index * step).toFixed(3)].concat(row.map(function (v) {
        return String(+v.toPrecision(6));
      })).join('\t'));
    });
    return [200, {
      dif: out.join('\r\n') + '\r\n',
      channels: channels,
      rows: rows.length,
      duration_s: rows.length ? round((rows.length - 1) * step, 3) : 0,
      sample_rate: sampleRate,
      timeline_factor: factor,
      time_column_in_source: named.some(function (h) { return h.indexOf('time') >= 0; }),
      note: 'Time axis rebuilt from the row index: row N sits at N * '
        + (+factor.toPrecision(6)) + '/' + (+sampleRate.toPrecision(6)) + ' s '
        + "(the reference converter's documented factor-4 timeline error, "
        + 'corrected; timeline_factor=1.0 reproduces its output). DIF is '
        + "LogWorks' spreadsheet-table interchange: tab separated, header "
        + 'row, first column time.',
    }];
  });

  /* -- bench RPM trigger signal (port of rpmsignal.py) ------------------ */

  function renderTriggerWav(wheel, events, options) {
    var sampleRate = options.sample_rate || 44100;
    var duty = options.duty === undefined ? 0.5 : options.duty;
    var amplitude = options.amplitude === undefined ? 0.7 : options.amplitude;
    if (!(duty >= 0.05 && duty <= 0.95)) throw bad('duty must be between 0.05 and 0.95');
    if (!(amplitude > 0 && amplitude <= 1)) throw bad('amplitude must be in (0, 1]');
    if (sampleRate < 8000) throw bad('sample_rate must be at least 8000 Hz');

    var slots = wheel.teeth + wheel.missing;
    var hi = Math.round(amplitude * 32767);
    var total = 0;
    events.forEach(function (event) {
      total += Math.floor(sampleRate * event[0] / 1000);
    });
    var pcm = new Int16Array(total);
    var cursor = 0;
    var pos = 0;
    events.forEach(function (event) {
      var n = Math.floor(sampleRate * event[0] / 1000);
      var r1 = event[1], r2 = event.length > 2 ? event[2] : event[1];
      for (var i = 0; i < n; i++) {
        var rpm = r1 + (r2 - r1) * (n ? i / n : 0);
        var revRate = (wheel.wheel === 'crankshaft' ? rpm : rpm / 2) / 60;
        pos += revRate * slots / sampleRate;
        var slot = Math.floor(pos) % slots;
        var within = pos - Math.floor(pos);
        pcm[cursor++] = (slot < wheel.teeth && within < duty) ? hi : -hi;
      }
    });

    var bytes = new Uint8Array(44 + pcm.length * 2);
    var view = new DataView(bytes.buffer);
    var ascii = function (offset, text) {
      for (var i = 0; i < text.length; i++) bytes[offset + i] = text.charCodeAt(i);
    };
    ascii(0, 'RIFF');
    view.setUint32(4, 36 + pcm.length * 2, true);
    ascii(8, 'WAVEfmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    ascii(36, 'data');
    view.setUint32(40, pcm.length * 2, true);
    for (var s = 0; s < pcm.length; s++) view.setInt16(44 + s * 2, pcm[s], true);
    return { bytes: bytes, duration_s: pcm.length / sampleRate, sample_rate: sampleRate };
  }

  function downloadBytes(name, bytes, mime) {
    if (typeof Blob === 'undefined' || typeof document === 'undefined') return false;
    try {
      var url = URL.createObjectURL(new Blob([bytes], { type: mime }));
      var a = document.createElement('a');
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(url); }, 5000);
      return true;
    } catch (exc) {
      return false;
    }
  }

  D.register('POST', '/api/tools/rpmsignal', function (body) {
    var wheels = data().rpm_wheels || {};
    var wheel;
    if (body.pattern) {
      wheel = wheels[String(body.pattern).toLowerCase()];
      if (!wheel) {
        throw bad('unknown pattern ' + JSON.stringify(body.pattern),
          { presets: Object.keys(wheels).sort() });
      }
    } else {
      var teeth = parseInt(body.teeth, 10);
      if (!teeth) {
        throw bad("missing field 'teeth'; need a preset 'pattern' or 'teeth' "
          + "(+ 'missing', 'wheel')");
      }
      wheel = {
        teeth: teeth,
        missing: parseInt(body.missing, 10) || 0,
        wheel: String(body.wheel || 'crankshaft'),
      };
      if (['crankshaft', 'camshaft'].indexOf(wheel.wheel) < 0) {
        throw bad("'wheel' must be crankshaft or camshaft");
      }
    }

    var events = body.events;
    if (!events) {
      var rpm = parseFloat(body.rpm) || 0;
      var seconds = parseFloat(body.seconds) || 0;
      if (rpm <= 0 || seconds <= 0) {
        throw bad("pass 'rpm' + 'seconds', or 'events': [[duration_ms, rpm (, rpm_end)], ...]");
      }
      events = [[Math.round(seconds * 10) * 100, rpm]];
    }
    events = events.map(function (row) {
      if (!row || (row.length !== 2 && row.length !== 3)) {
        throw bad('batch row ' + JSON.stringify(row) + ': expected duration|rpm1[|rpm2]');
      }
      var duration = Math.round(row[0]);
      if (duration <= 0 || duration % 100) {
        throw bad('duration ' + duration + ' ms is not a multiple of 100 ms');
      }
      if (row[1] <= 0 || (row.length === 3 && row[2] <= 0)) {
        throw bad('rpm values must be positive');
      }
      return row.length === 3 ? [duration, row[1], row[2]] : [duration, row[1]];
    });
    if (!events.length) throw bad('no events to render');

    var totalMs = events.reduce(function (sum, e) { return sum + e[0]; }, 0);
    if (totalMs > 120000) {
      throw bad('the browser renders up to 120 s of signal at a time; the '
        + 'local workstation has no such limit');
    }

    var rendered = renderTriggerWav(wheel, events, {
      sample_rate: parseInt(body.sample_rate, 10) || 44100,
      duty: body.duty === undefined ? 0.5 : parseFloat(body.duty),
      amplitude: body.amplitude === undefined ? 0.7 : parseFloat(body.amplitude),
    });
    var tag = body.name || (wheel.teeth + '-' + wheel.missing + 'missing-' + wheel.wheel);
    var filename = 'rpmsim-' + tag + '-' + stamp() + '.wav';
    var downloaded = downloadBytes(filename, rendered.bytes, 'audio/wav');

    return [200, {
      path: filename + (downloaded
        ? ' (downloaded by your browser)'
        : ' (not written: this browser blocked the download)'),
      downloaded: downloaded,
      pattern: tag,
      wheel: wheel.wheel,
      teeth: wheel.teeth,
      missing: wheel.missing,
      slots: wheel.teeth + wheel.missing,
      duration_s: round(rendered.duration_s, 3),
      sample_rate: rendered.sample_rate,
      duty: body.duty === undefined ? 0.5 : parseFloat(body.duty),
      amplitude: body.amplitude === undefined ? 0.7 : parseFloat(body.amplitude),
      events: events,
      bytes: rendered.bytes.length,
      simulated: false,
      safety: 'Bench aid: AC-couple and attenuate into the sensor input, never '
        + 'drive a harness directly. An ECU that believes the engine turns can '
        + 'energise coils and injectors — disconnect the outputs you do not '
        + 'want live.',
      note: 'Gap length is ' + (wheel.missing + 1) + 'x the tooth period ('
        + wheel.missing + ' missing teeth + the low halves of the neighbouring '
        + 'duty cycles); wheel geometry from the reference tool\'s config '
        + 'files. This WAV is real: the browser rendered the same samples the '
        + 'workstation would have written, and handed them to your downloads '
        + 'folder instead of ~/.guzzionboard/signals.',
    }];
  });

  /* -- CAN capture analysis (port of guzzionboard/canlog.py) ------------ */

  var SID_NAMES = {
    0x10: 'start diagnostic session', 0x11: 'ECU reset',
    0x14: 'clear diagnostic information', 0x18: 'read DTC by status',
    0x19: 'read DTC information', 0x1A: 'read ECU identification',
    0x21: 'read data by local identifier', 0x22: 'read data by identifier',
    0x23: 'read memory by address', 0x27: 'security access',
    0x28: 'communication control', 0x2C: 'dynamically define identifier',
    0x2E: 'write data by identifier', 0x2F: 'input/output control by identifier',
    0x30: 'input/output control (KWP)', 0x31: 'routine control',
    0x34: 'request download', 0x35: 'request upload', 0x36: 'transfer data',
    0x37: 'request transfer exit', 0x3B: 'write data by local identifier',
    0x3D: 'write memory by address', 0x3E: 'tester present',
    0x83: 'access timing parameter', 0x84: 'secured data transmission',
    0x85: 'control DTC setting', 0x86: 'response on event', 0x87: 'link control',
  };
  // Recognition labels for observed logs, never motorcycle defaults.
  var STANDARD_PAIRS = {
    '7E0:7E8': 'the conventional 11-bit ISO 15765-4 reference pair',
    '18DA10F1:18DAF110': 'the conventional 29-bit ISO 15765-4 reference pair',
  };
  var FUNCTIONAL_ID = 0x7DF;

  function hexId(token) {
    var clean = String(token || '').trim().toLowerCase().replace(/^0x/, '');
    if (!clean || !/^[0-9a-f]+$/.test(clean)) return null;
    return parseInt(clean, 16);
  }

  function frameMeta(frame) {
    var nibble = frame.data.length ? frame.data[0] >> 4 : -1;
    var pci = { 0: 'sf', 1: 'ff', 2: 'cf', 3: 'fc' }[nibble] || (frame.data.length ? 'other' : 'empty');
    var sid = null;
    if (frame.data.length) {
      if (pci === 'sf') sid = frame.data.length > 1 ? frame.data[1] : null;
      else if (pci === 'ff') sid = frame.data.length > 2 ? frame.data[2] : null;
    }
    var kind = '';
    if (sid !== null) {
      if (sid === 0x7F) kind = 'negative';
      else if (SID_NAMES[sid]) kind = 'request';
      else if (SID_NAMES[sid - 0x40]) kind = 'response';
    }
    return { pci: pci, sid: sid, kind: kind };
  }

  function parseCanText(text) {
    if (!text || !text.trim()) throw bad('the capture is empty');
    var lines = text.split(/\r?\n/);
    var frames = [];
    var skipped = 0;
    var format = 'candump';
    lines.forEach(function (line) {
      var trimmed = line.trim();
      if (!trimmed || /^[#/$;]/.test(trimmed) || /^I /.test(trimmed)) return;
      var tokens = trimmed.split(/\s+/);
      var timestamp = 0;
      if (tokens[0].charAt(0) === '(' && tokens[0].indexOf('#') < 0) {
        var inner = tokens.shift().replace(/[()]/g, '');
        timestamp = inner.indexOf(':') >= 0
          ? (function () {
            var bits = inner.split(':');
            return parseInt(bits[0], 10) * 3600 + parseInt(bits[1], 10) * 60
              + parseFloat(bits[2]);
          }())
          : parseFloat(inner);
        if (!isFinite(timestamp)) { skipped++; return; }
      }
      // CRTD timestamps precede the frame type and are not parenthesized.
      if (tokens.length >= 4 && /^(R|T)(11|29)?$/i.test(tokens[1])) {
        var crtdTimestamp = Number(tokens[0]);
        if (!Number.isFinite(crtdTimestamp)) { skipped++; return; }
        timestamp = crtdTimestamp;
        tokens.shift();
      }
      // CRTD: <ts> R11 <id> <bytes...>
      if (tokens.length >= 3 && /^(R|T)(11|29)?$/i.test(tokens[0] === '' ? '' : tokens[0])) {
        var kindToken = tokens[0].toUpperCase();
        var ident = hexId(tokens[1]);
        if (ident !== null) {
          format = 'crtd';
          frames.push({
            timestamp: timestamp, id: ident, extended: kindToken.indexOf('29') >= 0,
            direction: kindToken.charAt(0) === 'T' ? 'Tx' : 'Rx', data: tokens.slice(2).map(hexId).filter(function (b) { return b !== null; }),
          });
          return;
        }
      }
      if (tokens.length && tokens[0].indexOf('#') < 0 && tokens[0].charAt(0) !== '['
        && (hexId(tokens[0]) !== null || /^can\d*$/.test(tokens[0]))
        && tokens.length > 1) {
        // interface name, or an id followed by a verbose body
        if (/^can\d*$/.test(tokens[0]) || tokens[1].indexOf('#') >= 0) tokens.shift();
      }
      if (!tokens.length) { skipped++; return; }
      var head = tokens[0];
      if (head.indexOf('#') >= 0) {
        var bits = head.split('#');
        var id2 = hexId(bits[0]);
        if (id2 === null || bits.length !== 2) { skipped++; return; }
        var payload = bits[1] || '';
        var bytes = [];
        if (!/^R/i.test(payload)) {
          if (!/^(?:[0-9a-f]{2})*$/i.test(payload)) { skipped++; return; }
          for (var i = 0; i + 1 < payload.length; i += 2) {
            bytes.push(parseInt(payload.substr(i, 2), 16));
          }
        }
        frames.push({ timestamp: timestamp, id: id2, extended: bits[0].replace(/^0x/i, '').length === 8 || id2 > 0x7FF, data: bytes });
        return;
      }
      var id3 = hexId(head);
      if (id3 === null || tokens.length < 2) { skipped++; return; }
      var rest = tokens.slice(1).filter(function (t) { return t.charAt(0) !== '['; });
      var data = rest.map(hexId).filter(function (b) { return b !== null; });
      if (!data.length) { skipped++; return; }
      frames.push({ timestamp: timestamp, id: id3, extended: head.replace(/^0x/i, '').length === 8 || id3 > 0x7FF, data: data });
    });
    if (!frames.length) {
      throw bad('no frames recognised - expected candump or CRTD lines. The '
        + 'hosted demo reads pasted text only; the local workstation also '
        + 'reads SavvyCAN CSV files from disk.');
    }
    var warnings = [];
    if (skipped) warnings.push(skipped + ' line(s) did not look like frames and were skipped');
    return { frames: frames, format: format, warnings: warnings };
  }

  function analyseCanFrames(frames) {
    var stamps = frames.map(function (f) { return f.timestamp; });
    var span = Math.max.apply(null, stamps) - Math.min.apply(null, stamps);
    var byId = {};
    frames.forEach(function (frame) {
      var traffic = byId[frame.id];
      if (!traffic) {
        traffic = byId[frame.id] = {
          frames: 0, requests: 0, responses: 0, negatives: 0,
          first_frames: [], flow_controls: [], tester_presents: [], padding: {},
        };
      }
      traffic.frames++;
      var meta = frameMeta(frame);
      if (meta.kind === 'request') traffic.requests++;
      else if (meta.kind === 'response') traffic.responses++;
      else if (meta.kind === 'negative') traffic.negatives++;
      if (meta.pci === 'ff') traffic.first_frames.push(frame.timestamp);
      else if (meta.pci === 'fc') traffic.flow_controls.push(frame.timestamp);
      if (meta.pci === 'sf' && meta.sid === 0x3E) traffic.tester_presents.push(frame.timestamp);
      if (frame.data.length === 8) {
        var filler = frame.data[7];
        traffic.padding[filler] = (traffic.padding[filler] || 0) + 1;
      }
    });

    var ffEvents = frames.filter(function (f) { return frameMeta(f).pci === 'ff'; })
      .map(function (f) { return [f.timestamp, f.id]; })
      .sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
    var edges = {};
    Object.keys(byId).forEach(function (identKey) {
      byId[identKey].flow_controls.forEach(function (fcTime) {
        for (var i = ffEvents.length - 1; i >= 0; i--) {
          if (ffEvents[i][0] > fcTime) continue;
          if (fcTime - ffEvents[i][0] > 0.1) break;
          if (ffEvents[i][1] !== Number(identKey)) {
            var key = ffEvents[i][1] + ':' + identKey;
            edges[key] = (edges[key] || 0) + 1;
            break;
          }
        }
      });
    });
    var answeredFf = {};
    Object.keys(edges).forEach(function (key) {
      var sender = key.split(':')[0];
      answeredFf[sender] = (answeredFf[sender] || 0) + edges[key];
    });

    var pairs = [];
    Object.keys(byId).forEach(function (testerKey) {
      var tester = byId[testerKey];
      var testerId = Number(testerKey);
      var isCandidate = tester.requests || tester.tester_presents.length
        || Object.keys(edges).some(function (k) { return Number(k.split(':')[0]) === testerId; });
      if (!isCandidate) return;
      Object.keys(byId).forEach(function (ecuKey) {
        var ecuId = Number(ecuKey);
        if (ecuId === testerId) return;
        var ecu = byId[ecuKey];
        var ffToEcu = edges[testerId + ':' + ecuId] || 0;
        var fcToTester = edges[ecuId + ':' + testerId] || 0;
        if (!(tester.requests || ffToEcu || tester.tester_presents.length)) return;
        if (!(ecu.responses || ecu.negatives || fcToTester || answeredFf[ecuKey])) return;
        var evidence = {
          request_frames: tester.requests,
          response_frames: ecu.responses + ecu.negatives,
          multi_frame_to_ecu: ffToEcu,
          multi_frame_from_ecu: fcToTester,
          ecu_first_frames: ecu.first_frames.length,
          ecu_answered_first_frames: answeredFf[ecuKey] || 0,
        };
        var score = 3 * Math.min(evidence.request_frames, 5)
          + 3 * Math.min(evidence.response_frames, 5)
          + 5 * Math.min(ffToEcu, 2) + 5 * Math.min(fcToTester, 2)
          + 4 * (tester.tester_presents.length >= 3 ? 1 : 0)
          + 2 * Math.min(evidence.ecu_answered_first_frames, 3);
        if (score < 4) return;

        var interval = null;
        if (tester.tester_presents.length >= 3 && span) {
          var times = tester.tester_presents.slice().sort(function (a, b) { return a - b; });
          var deltas = [];
          for (var i = 1; i < times.length; i++) {
            if (times[i] > times[i - 1]) deltas.push(times[i] - times[i - 1]);
          }
          if (deltas.length) {
            deltas.sort(function (a, b) { return a - b; });
            interval = round(deltas[Math.floor(deltas.length / 2)], 3);
          }
        }
        var padding = null;
        var best = null;
        Object.keys(tester.padding).forEach(function (byte) {
          if (!best || tester.padding[byte] > best[1]) best = [Number(byte), tester.padding[byte]];
        });
        if (best && best[1] >= 3 && best[1] >= 0.5 * tester.frames) {
          padding = '0x' + H.hex2(best[0]).toUpperCase();
        }
        var sidsFor = function (ident, kind, shift) {
          var seen = {};
          frames.forEach(function (f) {
            if (f.id !== ident) return;
            var meta = frameMeta(f);
            if (meta.kind !== kind || meta.sid === null) return;
            var sid = meta.sid - shift;
            if (SID_NAMES[sid]) seen['0x' + H.hex2(sid).toUpperCase() + ' ' + SID_NAMES[sid]] = true;
          });
          return Object.keys(seen).sort().slice(0, 8);
        };
        var strong = (ffToEcu || fcToTester)
          && (evidence.request_frames || evidence.response_frames);
        pairs.push({
          request_id: '0x' + testerId.toString(16).toUpperCase(),
          response_id: '0x' + ecuId.toString(16).toUpperCase(),
          extended: frames.some(function (f) {
            return (f.id === testerId || f.id === ecuId) && f.extended;
          }),
          score: score,
          confidence: strong ? 'strong'
            : (evidence.request_frames && evidence.response_frames ? 'likely' : 'weak'),
          evidence: evidence,
          request_sids: sidsFor(testerId, 'request', 0),
          response_sids: sidsFor(ecuId, 'response', 0x40),
          tester_present_interval_s: interval,
          padding_byte: padding,
          frames_on_request_id: tester.frames,
          frames_on_response_id: ecu.frames,
          _key: testerId.toString(16).toUpperCase() + ':' + ecuId.toString(16).toUpperCase(),
          _unordered: [testerId, ecuId].sort().join(':'),
        });
      });
    });

    pairs.sort(function (a, b) { return b.score - a.score; });
    var seen = {};
    pairs = pairs.filter(function (pair) {
      if (seen[pair._unordered]) return false;
      seen[pair._unordered] = true;
      return true;
    }).slice(0, 5);
    pairs.forEach(function (pair) {
      pair.matches = STANDARD_PAIRS[pair._key] || null;
      delete pair._key;
      delete pair._unordered;
    });

    var notes = [];
    if (byId[FUNCTIONAL_ID] && byId[FUNCTIONAL_ID].requests) {
      notes.push('Requests were also seen on 0x7DF - the functional '
        + '(broadcast) address. Ignore it: the physical pair above is what '
        + 'the workstation needs.');
    }
    if (span > 120) {
      notes.push('The capture spans ' + (span / 60).toFixed(0) + ' minutes; a '
        + 'minute or two of a live diagnostic session is enough.');
    }
    if (!pairs.length) {
      notes.push('No ISO-TP diagnostic traffic was recognised. Either the log '
        + 'has no diagnostic session in it (start one with GuzziCanDiag while '
        + 'capturing), or the pair does not speak ISO-TP the standard way - '
        + 'in which case this project wants to hear about it.');
    }
    return {
      frames: frames.length,
      span_seconds: span ? round(span, 3) : null,
      bus_ids: Object.keys(byId).map(Number).sort(function (a, b) { return a - b; })
        .map(function (i) { return '0x' + i.toString(16).toUpperCase(); }),
      pairs: pairs,
      notes: notes,
      diagnostic_traffic_found: !!pairs.length,
    };
  }

  /* DucatiPanigaleCanBus offline frame adaptation, Copyright (c) 2021 Renato
   * Bonomini, MIT. See LICENSES/DucatiPanigaleCanBus-MIT.txt and
   * docs/EXTERNAL_MOTORCYCLE_RESEARCH.md for exact source and limitations. */
  function decodeDucatiCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (frame.extended || [0x18, 0x80, 0x100].indexOf(frame.id) < 0) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data, min = frame.id === 0x80 ? 7 : 6;
      if (d.length < min || d.length > 8 || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var values;
      if (frame.id === 0x80) values = { throttle_percent: Math.floor(d[4] / 2), rpm: d[5] * 256 + d[6] };
      else if (frame.id === 0x18) values = { rear_wheel_speed_kmh: ((d[4] & 31) << 4) + (d[5] >> 4), gear_raw: Math.floor(d[4] / 32) };
      else values = { coolant_c: d[3] - 40, air_c: d[5] - 40, battery_v: d[4] / 10 };
      recognized++;
      if (events.length < 200) events.push({ timestamp: frame.timestamp, id: '0x' + frame.id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values });
    });
    return { profile: 'ducati_panigale_mitsubishi', events: events, recognized_frames: recognized,
      invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length) };
  }

  /* HarleyDroid EVO HarleyCan.kt, GPL-3.0-or-later, Copyright (C)
   * 2010–2012 Stelian Pop and (C) 2026 Quickosss. Community CAN mappings
   * are best-effort and vary by model/year; no gear estimation here. */
  function decodeHarleyHdlanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var min = { 0x521: 2, 0x5c0: 8, 0x541: 6, 0x550: 1, 0x530: 3, 0x5c1: 2 };
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(min, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length < min[frame.id] || d.length > 8 || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var values, index, rpm;
      if (frame.id === 0x521) {
        index = d[1] === 0 && d.length >= 3 && d[2] ? 2 : 1;
        values = { speed_kmh_candidate: d[index], source_byte_index: index };
      } else if (frame.id === 0x5c0) values = { odometer_km_candidate: d[5] * 65536 + d[6] * 256 + d[7] };
      else if (frame.id === 0x541) values = { engine_temp_c_candidate: d[5] };
      else if (frame.id === 0x550) values = { clutch_candidate: Boolean(d[0] & 1) };
      else if (frame.id === 0x530) values = { neutral_candidate: Boolean(d[2] & 0x81), status_byte: d[2] };
      else {
        index = 0; rpm = Math.floor((d[0] * 256 + d[1]) / 4);
        if ((rpm < 1 || rpm > 9000) && d.length >= 4) { index = 2; rpm = Math.floor((d[2] * 256 + d[3]) / 4); }
        values = { rpm_candidate: rpm >= 1 && rpm <= 9000 ? rpm : null, source_byte_index: index };
      }
      recognized++;
      if (events.length < 200) events.push({ timestamp: frame.timestamp, id: '0x' + frame.id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values });
    });
    return { profile: 'harley_hdlan_community', events: events, recognized_frames: recognized,
      invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length) };
  }

  /* motocan r9.hpp / r9.dbc, Copyright (c) 2026 DeziderMesko, MIT;
   * LICENSES/MotoCAN-MIT.txt. 2026 R9 source only; synthetic integration. */
  function decodeYamahaR9Capture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var lengths = {0x27c: 7, 0x512: 4};
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(lengths, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== lengths[frame.id] || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var values = frame.id === 0x27c
        ? {rpm_candidate: Math.floor((d[0] * 256 + d[1]) * 100 / 256), gear_raw_candidate: d[4] & 7,
           tcs_setting_candidate: (d[3] >> 1) & 15, pwr_setting_candidate: (d[4] >> 6) + 1}
        : {coolant_c_candidate: (Math.floor(d[0] * 25 / 4) - 300) / 10,
           air_c_candidate: (Math.floor(d[1] * 25 / 4) - 300) / 10};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + frame.id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values});
    });
    return {profile: 'yamaha_r9_2026', events: events, recognized_frames: recognized, invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* KDS3-era CAN broadcast candidates (2010+ Concours 14 / 1400GTR), cited
   * from forum.arduino.cc/t/1455097 (ec2021, 2026-08, reposting zggtr.org
   * topic 20461.0); mirrors guzzionboard/kawasaki_kds3_can.py. Offline only. */
  function decodeKds3CanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var lengths = {0x10: 8, 0x18: 8, 0x50: 8, 0x58: 8, 0x60: 8, 0x100: 6, 0x110: 6,
      0x120: 6, 0x121: 2, 0x130: 4, 0x220: 8, 0x221: 8, 0x223: 8, 0x224: 8, 0x225: 8, 0x227: 8,
      0x230: 8, 0x321: 8, 0x695: 8, 0x696: 8};
    var buttons = {0x50: 'ktrc', 0x58: 'kact', 0x60: 'mode_eco'};
    var bools = {0x220: 'ignition_on', 0x223: 'steering_unlocked', 0x224: 'ktrc_enabled', 0x227: 'eco_on'};
    function psi(b) { return Math.round(b * 2) / 10; }
    function toHex(arr) { return arr.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''); }
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(lengths, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== lengths[frame.id] || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var id = frame.id, rawHex = toHex(d), values;
      if (id === 0x10) values = {wheel_speed_raw: rawHex};
      else if (id === 0x18) values = {brake_depressed: d[0] === 0, brake_released: d[0] === 8};
      else if (Object.hasOwn(buttons, id)) values = {button: buttons[id], button_state_raw: d[0]};
      else if (id === 0x100) values = {rpm_candidate: (d[0] << 8) | d[1]};
      else if (id === 0x110) values = {speed_raw_candidate: (d[0] << 8) | d[1]};
      else if (id === 0x120) values = {coolant_c_candidate: ((d[0] << 8) | d[1]) - 40};
      else if (id === 0x121) values = {gear_candidate: d[0], neutral_flag: !!d[1]};
      else if (id === 0x130) values = {tpms_front_psi_candidate: psi(d[0]), tpms_rear_psi_candidate: psi(d[1]), tpms_front_warn: !!d[2], tpms_rear_warn: !!d[3]};
      else if (id === 0x221) values = {unlabeled_status_raw: d[0]};
      else if (id === 0x225) values = {kact_mode_raw: d[0], kact_low_combined: d[0] === 1, kact_high_combined: d[0] === 2};
      else if (Object.hasOwn(bools, id)) { values = {}; values[bools[id]] = !!d[0]; }
      else if (id === 0x230) values = {ktrc_error_raw: rawHex};
      else if (id === 0x321) values = {engine_running: d[0] === 1, engine_stopped: d[0] === 5};
      else if (id === 0x695 && d[7] === 0xff) values = {side: 'unknown', sensor_id_raw: toHex(d.slice(0, 4)), tpms_sensor_psi_candidate: psi(d[5])};
      else if (d[7] === 0x00) values = {side: id === 0x695 ? 'front' : 'rear', tpms_sensor_psi_candidate: psi(d[4]), counter: d[5], tpms_sensor_psi_repeat_candidate: psi(d[6])};
      else values = {side: id === 0x695 ? 'front' : 'rear', tpms_raw: rawHex};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: rawHex, values: values});
    });
    return {profile: 'kawasaki_kds3_can', events: events, recognized_frames: recognized, invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* Kawasaki Ninja 7 Hybrid (2024+) passive CAN broadcast decoder, cleanly
   * mirrors guzzionboard/kawasaki_ninja7_can.py (kawasaki-can-hack MIT,
   * 26820ddf88d6). Single-bike observation set, offline only. */
  function decodeNinja7CanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var minLen = {0x50: 1, 0x54: 2, 0x121: 2, 0x222: 2, 0x271: 1, 0x272: 1, 0x273: 1, 0x280: 6, 0x282: 2, 0x284: 7, 0x720: 8, 0x728: 1};
    var modes50 = {0: 'eco_off', 1: 'hybrid', 2: 'sport'};
    var modes54 = {1: 'sport_hybrid', 2: 'eco_hybrid', 3: 'eco_auto', 6: 'walk'};
    var modes280 = {0x11: 'sport_hybrid', 0x12: 'eco_hybrid', 0x13: 'eco_auto', 0x16: 'walk', 0x19: 'key_off'};
    var pt = {0x9d: 'hybrid', 0x5d: 'ev', 0x95: 'transition_hybrid', 0x55: 'transition_ev', 0x1d: 'startup'};
    var gears280 = {0x45: 'neutral', 0x55: 'in_gear'};
    var idParts = {0x271: 1, 0x272: 2, 0x273: 3};
    function cleanAscii(arr) {
      var end = arr.length;
      while (end > 0 && arr[end - 1] === 0) end--;
      var out = '';
      for (var i = 0; i < end; i++) out += arr[i] < 128 ? String.fromCharCode(arr[i]) : '\uFFFD';
      return out;
    }
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(minLen, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length < minLen[frame.id] || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var id = frame.id, values;
      if (id === 0x50) values = {ride_mode_raw: d[0], ride_mode_candidate: Object.hasOwn(modes50, d[0]) ? modes50[d[0]] : 'unknown'};
      else if (id === 0x54) values = {ev_flag_raw: d[0], ev_bit_set: !!(d[0] & 0x40), powertrain_state_candidate: Object.hasOwn(pt, d[0]) ? pt[d[0]] : 'unknown', drive_mode_raw: d[1], drive_mode_candidate: Object.hasOwn(modes54, d[1]) ? modes54[d[1]] : 'unknown'};
      else if (id === 0x121) values = {gear_raw: (d[0] << 8) | d[1], neutral: d[0] === 0 && d[1] === 0, in_gear: d[0] === 1 && d[1] === 0};
      else if (id === 0x222) { var w = (d[0] << 8) | d[1]; values = {status_raw: w, key_on_candidate: w === 0x0020}; }
      else if (Object.hasOwn(idParts, id)) values = {ecu_id_part: idParts[id], ecu_id_ascii: cleanAscii(d)};
      else if (id === 0x280) values = {header_raw: d[0], ev_flag_raw: d[1], ev_bit_set: !!(d[1] & 0x40), powertrain_state_candidate: Object.hasOwn(pt, d[1]) ? pt[d[1]] : 'unknown', drive_mode_raw: d[2], drive_mode_candidate: Object.hasOwn(modes280, d[2]) ? modes280[d[2]] : 'unknown', gear_flag_raw: d[4], gear_state_candidate: Object.hasOwn(gears280, d[4]) ? gears280[d[4]] : 'unknown', engine_flag_raw: d[5], engine_active_candidate: d[5] === 0x04};
      else if (id === 0x282) values = {battery_v_candidate: d[1] / 8};
      else if (id === 0x284) values = {drift_raw: d[1], temp_c_candidates: [d[4] - 40, d[5] - 40, d[6] - 40]};
      else if (id === 0x720) values = {iat1_c_candidate: Math.round(((d[0] << 8) | d[1]) * 100 / 256) / 100, iat2_c_candidate: Math.round(((d[2] << 8) | d[3]) * 100 / 256) / 100, temp3_c_candidate: d[4] - 40, temp4_c_candidate: d[5] - 40, temp5_c_candidate: d[6] - 40, temp6_c_candidate: d[7] - 40};
      else values = {heartbeat_raw: d[0]};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values});
    });
    return {profile: 'kawasaki_ninja7_can', events: events, recognized_frames: recognized, invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }


  /* KTM 690 LC4 broadcast candidates, cited from blalor/ktm-can @
   * 299b4e08 (no license stated, open per policy) + ChickenPoptart/KTMComputer;
   * Round 27. Candidate-grade single-model, offline only. */
  function decodeKtm690CanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var ids = [0x120, 0x129, 0x12A, 0x12B, 0x290, 0x450, 0x540];
    function s12(v) { return -(v & 0x800) | (v & 0x7FF); }
    frames.forEach(function (frame) {
      if (frame.extended || ids.indexOf(frame.id) === -1) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== 8 || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var id = frame.id, values;
      if (id === 0x120) values = {rpm_candidate: (d[0] << 8) | d[1], throttle_raw: d[2], kill_switch_run: !!((d[3] >> 4) & 1), throttle_map_candidate: d[4] & 1};
      else if (id === 0x129) values = {gear_candidate: (d[0] >> 4) & 0xF, clutch_in: !!((d[0] >> 3) & 1)};
      else if (id === 0x12A) values = {throttle_open: ((d[0] >> 1) & 1) === 0, requested_map_candidate: (d[1] >> 6) & 1};
      else if (id === 0x12B) values = {front_wheel_raw_candidate: (d[0] << 8) | d[1], rear_wheel_raw_candidate: (d[2] << 8) | d[3],
        tilt_candidate: s12((d[5] << 4) | (d[6] >> 4)), lean_candidate: s12(((d[6] & 0xF) << 8) | d[7])};
      else if (id === 0x290) values = {front_brake_raw_candidate: (d[0] << 8) | d[1]};
      else if (id === 0x450) values = {traction_button_candidate: d[2] & 1};
      else values = {rpm_candidate: (d[1] << 8) | d[2], gear_candidate: d[3] & 0xF, kickstand_up: !!(d[4] & 1),
        kickstand_err: !!((d[4] >> 7) & 1), coolant_c_candidate: (((d[6] << 8) | d[7]) / 10)};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values});
    });
    return {profile: 'ktm_690_can_broadcast', events: events, recognized_frames: recognized, invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }


  /* Triumph broadcast candidates: talss89/motorcycle-canbus-info (MIT) Tiger
   * 1200 Gen 3 notes + triumph675.net 2013-era ID post; Round 28. */
  function decodeTriumphCanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var lengths = {0x210: 8, 0x500: 8, 0x567: 8, 0x600: 8, 0x518: 8, 0x519: 8, 0x540: 8, 0x550: 8, 0x570: 8};
    var buttons = [[1,0,'horn'],[1,2,'joystick_press'],[1,4,'indicator_left'],[1,6,'fog_light'],
      [2,0,'joystick_left'],[2,2,'joystick_right'],[2,6,'home'],[3,0,'joystick_up'],
      [3,2,'indicator_cancel'],[3,4,'headlight_flash'],[3,6,'joystick_down'],
      [4,0,'indicator_right'],[4,2,'heated_seat'],[4,4,'mode']];
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(lengths, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== lengths[frame.id] || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var id = frame.id, values;
      if (id === 0x567) { values = {}; buttons.forEach(function (b) {
        var c = (d[b[0]] >> b[1]) & 3; values['btn_' + b[2]] = c === 1 ? 'inactive' : c === 2 ? 'pressed' : 'raw_' + c; }); }
      else if (id === 0x600) values = {tyre: d[1] === 0 ? 'front' : d[1] === 0x10 ? 'rear' : 'unknown',
        pressure_psi_candidate: d[2] / 5, temperature_c_candidate: d[3] - 50,
        pressure_status_candidate: (d[4] >> 4) & 0xF, battery_status_candidate: d[4] & 0xF,
        data_counter: (d[5] << 8) | d[6], fault_status_candidate: [(d[7] >> 4) & 0xF, d[7] & 0xF]};
      else if (id === 0x500) values = {brake_light_candidate: !!((d[4] >> 3) & 1)};
      else if (id === 0x210) values = {abs_brake_pressure_raw_candidate: (d[0] << 8) | d[1]};
      else if (id === 0x518) values = {rpm_candidate: ((d[0] << 8) | d[1]) / 4};
      else if (id === 0x519) values = {tps_raw_candidate: (d[0] << 8) | d[1]};
      else if (id === 0x540) values = {gear_candidate: (d[0] >> 4) & 7, neutral_light: !!(d[0] & 2), check_engine_candidate: !!(d[0] & 4)};
      else if (id === 0x550) values = {coolant_bars_candidate: d[0] & 7, warning_light: !!((d[0] >> 3) & 1)};
      else values = {coolant_c_candidate: ((d[2] << 8) | d[3]) / 10};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values});
    });
    return {profile: 'triumph_can_broadcast', events: events, recognized_frames: recognized, invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* Zero SR battery/ESC 29-bit extended IDs from rscullin/beambreak DBC
   * (no license stated, open per policy); Round 28. Passive decode only. */
  function decodeZeroSrBatteryCanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var lengths = {}; [0x0B57ED00,0x0B57ED01,0x0B57ED02,0x0B57ED03,0x0B57ED0F,0x0B57ED10,0x0B57ED11,
      0x0B57ED12,0x0B57ED13,0x0B57ED14,0x0B57ED15,0x0B57ED1F,0x0B57EDC0,0x0B57EDC1,0x0B57EDC2]
      .forEach(function (i) { lengths[i] = i === 0x0B57ED00 ? 3 : 8; });
    frames.forEach(function (frame) {
      if (!frame.extended || !Object.hasOwn(lengths, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== lengths[frame.id] || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var id = frame.id, values;
      if (id === 0x0B57ED00) values = {battery_version_candidate: d[0] + '.' + d[1] + '.' + d[2]};
      else if (id === 0x0B57ED01) values = {battery_serial_candidate: d.slice(0, 4).map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join('')};
      else if (id === 0x0B57ED0F) values = {esc_version_candidate: d[0] + '.' + d[1] + '.' + d[2], esc_serial_candidate: d.slice(4, 8).map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join('')};
      else if (id === 0x0B57ED10) values = {lowest_cell_v_candidate: (d[0] | (d[1] << 8)) * 0.001,
        highest_cell_v_candidate: (d[2] | (d[3] << 8)) * 0.001, pack_voltage_v_candidate: (d[4] | (d[5] << 8)) * 0.001};
      else if (id === 0x0B57ED14) values = {state_of_charge_pct_candidate: d[4]};
      else if (id === 0x0B57ED1F) values = {esc_power_control_candidate: {0: 'run', 2: 'power_off', 7: 'idle_power_off'}[d[0]] || ('raw_' + d[0])};
      else if (id === 0x0B57EDC0) values = {button_press_count_candidate: d[0] & 0xF, ble_pair_candidate: d[1] & 0xF};
      else values = {observed_undecoded: true};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(),
        direction: frame.direction || 'unknown', raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''), values: values});
    });
    return {profile: 'zero_sr_battery_can_broadcast', events: events, recognized_frames: recognized, invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }


  /* -- 2026-12-16 offline CAN decoders (mirrors of Python modules) ------- */
  function _hexBytes(d) {
    return d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join('');
  }
  function _validBytes(d) {
    return d.every(function (n) { return Number.isInteger(n) && n >= 0 && n <= 255; });
  }
  function _s8(v) { return v >= 0x80 ? v - 0x100 : v; }
  function _u16le(d, o) { return d[o] | (d[o + 1] << 8); }
  function _i16le(d, o) { var v = _u16le(d, o); return v >= 0x8000 ? v - 0x10000 : v; }
  function _u16be(d, o) { return (d[o] << 8) | d[o + 1]; }
  function _i16be(d, o) { var v = _u16be(d, o); return v >= 0x8000 ? v - 0x10000 : v; }
  function _u32le(d, o) { return ((d[o] | (d[o + 1] << 8) | (d[o + 2] << 16) | (d[o + 3] << 24)) >>> 0); }
  function _u32be(d, o) { return (((d[o] << 24) | (d[o + 1] << 16) | (d[o + 2] << 8) | d[o + 3]) >>> 0); }
  function _bitfieldLe(d, start, len) {
    var val = 0;
    for (var i = 0; i < len; i++) {
      var b = start + i;
      val += ((d[b >> 3] >> (b & 7)) & 1) * Math.pow(2, i);
    }
    return val;
  }
  function _motorolaU(d, start, len) {
    var val = 0, bi = Math.floor(start / 8), bit = start % 8;
    for (var i = 0; i < len; i++) {
      val = (val * 2) + ((d[bi] >> bit) & 1);
      bit--;
      if (bit < 0) { bi++; bit = 7; }
    }
    return val;
  }

  /* Energica Eva Ribelle 11-bit CAN (danieltroger/cool-eva@154a8b66e8a6, AGPL-3.0). */
  function decodeEnergicaBmsCanCapture(frames) {
    var minLen = {
      0x020: 8, 0x022: 6, 0x025: 2, 0x02C: 4, 0x0A0: 6, 0x101: 8, 0x104: 8,
      0x109: 2, 0x10A: 8, 0x10B: 8, 0x125: 4, 0x127: 4,
      0x200: 8, 0x201: 8, 0x202: 8, 0x203: 8, 0x205: 8, 0x206: 7, 0x207: 8,
      0x300: 7, 0x305: 7, 0x306: 3, 0x412: 8, 0x501: 6,
      0x660: 8, 0x661: 8, 0x662: 8, 0x663: 8, 0x664: 8, 0x665: 8
    };
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(minLen, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data, id = frame.id;
      if (d.length < minLen[id] || d.length > 8 || !_validBytes(d)) { invalid++; return; }
      var v;
      if (id === 0x200) v = {batt_temp_lo_vcu_c: _s8(d[0]), soc_percent: d[1], soh_percent: d[2], batt_temp_hi_vcu_c: _s8(d[3]), pack_v: _u16be(d, 4) / 10, pack_a: _i16be(d, 6) / 10};
      else if (id === 0x201) {
        var err = _u32be(d, 1), warn = (d[5] << 16) | (d[6] << 8) | d[7];
        v = {charge_state_raw: d[0], bms_discharge: (d[0] & 1) ? 1 : 0, bms_idle: (d[0] & 0x10) ? 1 : 0, bms_error_flags_raw: err, bms_warning_flags_raw: warn,
          err_cell_overvoltage: (err & 1) ? 1 : 0, err_cell_undervoltage: (err & 2) ? 1 : 0, err_leak_detected: (err & 0x10000) ? 1 : 0,
          err_leak_detect_failed: (err & 0x20000) ? 1 : 0, warn_low_soc: (warn & 0x10000) ? 1 : 0, warn_balancing_required: (warn & 0x20000) ? 1 : 0};
      } else if (id === 0x202) v = {allowed_discharge_a: _u16be(d, 4) / 10, allowed_regen_a: _u16be(d, 6) / 10};
      else if (id === 0x203) v = {cell_avg_mv: _u16be(d, 0), cell_lowest_v_idx: d[2], cell_highest_v_idx: d[3], cell_min_mv: _u16be(d, 4), cell_max_mv: _u16be(d, 6), cell_spread_mv: _u16be(d, 6) - _u16be(d, 4)};
      else if (id === 0x205) v = {bms_remaining_energy_raw: _u16be(d, 0), cell_deviation_mv: _u16be(d, 2), remaining_ah_candidate: _u16be(d, 4) / 10, cells_connected_candidate: _u16be(d, 6)};
      else if (id === 0x206) v = {pack_resistance_mohm: _u16be(d, 0), lmu_comm_warnings_raw: _u32be(d, 2), bms_io_state_raw: d[6]};
      else if (id === 0x207) v = {iso_test_1_raw: _u16le(d, 0), iso_test_2_raw: _u16le(d, 2), iso_test_total_raw: _u16le(d, 4), cell_voltage_sum_v: _u16le(d, 6)};
      else if (id === 0x300) v = {charger_enabled: d[0], bms_post_processor_1_raw: _u16le(d, 1), charger_max_dc_v: _u16le(d, 3) / 10, charger_max_dc_a: _u16le(d, 5) / 10};
      else if (id >= 0x660 && id <= 0x665) v = {extended_config_frame: true};
      else if (id === 0x020) v = {inverter_igbt_min_c: _i16le(d, 0) / 10, inverter_igbt_c: _i16le(d, 2) / 10, inverter_igbt_max_c: _i16le(d, 4) / 10, inverter_gate_c: _i16le(d, 6) / 10};
      else if (id === 0x022) v = {motor_temp_c: _i16le(d, 4) / 10};
      else if (id === 0x025) v = {inst_consumption_wh: _u16le(d, 0) / 10};
      else if (id === 0x02C) v = {drive_torque_cmd_nm: _i16le(d, 0) / 10, drive_torque_feedback_nm: _i16le(d, 2) / 10};
      else if (id === 0x0A0) {
        var fr = _u16le(d, 0), rr = _u16le(d, 2);
        v = {wheel_speed_front_kmh: Math.round(fr * 0.05625 * 10000) / 10000, wheel_speed_rear_kmh: Math.round(rr * 0.05625 * 10000) / 10000,
          abs_warning_lamp: (d[4] & 0x0C) >> 2, abs_front_sensor_fault: (d[4] & 0x10) ? 1 : 0, abs_rear_sensor_fault: (d[4] & 0x20) ? 1 : 0,
          abs_event: (d[4] & 0x80) ? 1 : 0, front_brake_pressure_bar_candidate: d[5]};
        if (fr === 0xFFFF || rr === 0xFFFF) v.wheel_speed_sentinel_0xffff = true;
        if (d.length >= 7) { v.abs_front_pressure_validity = d[6] & 1; v.abs_front_control_active = (d[6] >> 1) & 1; v.abs_rear_control_active = (d[6] >> 2) & 1; }
      } else if (id === 0x101) v = {vehicle_substate_can: d[0], vehicle_state_can: d[1], drive_vsm: d[2], drive_vsm_b3: d[3] & 3,
        limp_mode_status: (d[3] & 4) ? 1 : 0, limp_res_valid: (d[3] & 8) ? 1 : 0, vehicle_status_flags_raw: d[3], limp_pack_res_raw: _u16le(d, 4), limp_module_word_raw: _u16le(d, 6)};
      else if (id === 0x104) v = {odometer_can_km: _u32le(d, 0) / 10, speed_can_kmh: _bitfieldLe(d, 32, 15) / 10, motor_rpm_can: _bitfieldLe(d, 47, 15) * 4, odometer_pulse: _bitfieldLe(d, 62, 1), rolling_backwards: _bitfieldLe(d, 63, 1)};
      else if (id === 0x109) {
        v = {throttle_pct: _u16le(d, 0) / 10};
        if (d.length >= 8) { v.current_max_out_a = _u16le(d, 2) / 10; v.current_max_regen_a = _u16le(d, 4) / 10; v.eabs_event = (d[6] & 0x40) ? 1 : 0; v.tc_event = (d[6] & 0x80) ? 1 : 0; }
      } else if (id === 0x10A) v = {residual_energy_wh: (_u16le(d, 3) & 0x7FFF) * 2, charge_limit_a: Math.round((d[7] / 7) * 10) / 10};
      else if (id === 0x10B) {
        v = {};
        var ik = _u16le(d, 0), iw = _u16le(d, 2), ak = _u16le(d, 4), aw = _u16le(d, 6);
        if (ik > 0 && ik < 65000 && iw > 0 && iw < 65000) { v.km_per_kwh_can = ik / 10; v.kwh_per_100km_can = iw / 1000; }
        if (ak > 0 && ak < 65000 && aw > 0 && aw < 65000) { v.km_per_kwh_100m_can = ak / 10; v.kwh_per_100km_100m_can = aw / 1000; }
        if (!Object.keys(v).length) v.consumption_saturated = true;
      } else if (id === 0x125) v = {speed_redundant_a_raw: _u16le(d, 0), speed_redundant_b_raw: _u16le(d, 2)};
      else if (id === 0x127) v = {throttle_sensor_a_raw: _u16le(d, 0), throttle_sensor_b_raw: _u16le(d, 2)};
      else if (id === 0x305) v = {mains_a: d[1] / 10, dc_a: _u16le(d, 3) / 10, dc_v: _u16le(d, 5) / 10};
      else if (id === 0x306) v = {mains_v: d[2]};
      else if (id === 0x412) v = {range_can_km: _u16le(d, 2)};
      else v = {psu_12v_mv: _u16le(d, 0), psu_12v_lowpower_mv: _u16le(d, 2), psu_12v_load_ma_candidate: _u16le(d, 4)};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(), direction: frame.direction || 'unknown', raw: _hexBytes(d), values: v});
    });
    return {profile: 'energica_eva_bms', events: events, recognized_frames: recognized, invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* Indian Springfield 2017 J1939 (Prinsessen/indian-thunderstroke-canbus@f28cbfba61ff, MIT). */
  function decodeIndianSpringfieldCanCapture(frames) {
    var allowed = {0xF00400: 1, 0xFEEE00: 1, 0xFEF10B: 1, 0xFEFC00: 1, 0xFEBF0B: 1};
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (!frame.extended) return;
      var key = (frame.id & 0x03FFFFFF) >>> 0;
      if (!Object.hasOwn(allowed, key)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== 8 || !_validBytes(d)) { invalid++; return; }
      var pgn = key >>> 8, sa = key & 0xFF, v, raw;
      if (pgn === 61444) { raw = _u16le(d, 3); v = {rpm_candidate: raw === 0xFFFF ? null : raw / 8, engine_demand_percent_candidate: d[7] === 0xFF ? null : d[7] - 125}; }
      else if (pgn === 65262) v = {cylinder_head_c_candidate: d[0] === 0xFF ? null : d[0] - 40};
      else if (pgn === 65276) v = {fuel_percent_candidate: d[1] === 0xFF ? null : d[1] * 0.4};
      else if (pgn === 65265) { raw = _u16le(d, 1); v = {rear_speed_kmh_candidate: raw === 0xFFFF ? null : raw / 256}; }
      else { raw = _u16le(d, 0); v = {front_speed_kmh_candidate: raw === 0xFFFF ? null : raw / 256, rear_slip_kmh_candidate: d[4] <= 250 ? (d[4] - 125) / 16 : null}; }
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + frame.id.toString(16).toUpperCase(), direction: frame.direction || 'unknown', raw: _hexBytes(d), pgn: pgn, source_address: sa, values: v});
    });
    return {profile: 'indian_springfield_j1939', events: events, recognized_frames: recognized, invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* Zero Motorcycles 11-bit CAN (RIAEvangelist/zero-motorcycle-canbus@2d9cac6d87b9, MIT). */
  function decodeZeroCanCapture(frames) {
    var msgs = {
      0x181: 'CONTROLLER_SPEED_TORQUE', 0x281: 'CONTROLLER_RPM_THROTTLE_MOT_TEMP',
      0x381: 'CONTROLLER_TEMP_DIGITAL_IN_18', 0x481: 'CONTROLLER_VOLT_MOD_INDUCTANCE_TEMP_EST',
      0x501: 'CONTROLLER_TARGET_VEL_MAX_IQ_CONT_VOLT', 0x205: 'CONTROLLER_DRIVE_CONTROL',
      0x1C0: 'DASH_STATUS', 0x2C0: 'DASH_ODO_FROM_DASH', 0x3C0: 'DASH_ODO_TO_DASH',
      0x440: 'DASH_STATUS2', 0x540: 'DASH_STATUS3',
      0x188: 'BMS_PACK_STATUS', 0x288: 'BMS_PACK_CONFIG', 0x308: 'BMS_PACK_STATS',
      0x388: 'BMS_CELL_VOLTAGE', 0x408: 'BMS_PACK_ACTIVE_DATA', 0x488: 'BMS_PACK_TEMP_DATA',
      0x508: 'BMS_PACK_TIME', 0x506: 'BMS_CONTROL',
      0x189: 'BMS1_PACK_STATUS', 0x289: 'BMS1_PACK_CONFIG', 0x309: 'BMS1_PACK_STATS',
      0x389: 'BMS1_CELL_VOLTAGE', 0x409: 'BMS1_PACK_ACTIVE_DATA', 0x489: 'BMS1_PACK_TEMP_DATA',
      0x509: 'BMS1_PACK_TIME',
      0x192: 'CALEX_CHARGE_STATUS', 0x292: 'T_CALEX_MAX_CHARGE_VOLTAGE_CURRENT',
      0x206: 'CALEX_CHARGE_CONTROL', 0x306: 'R_CALEX_MAX_CHARGE_VOLTAGE_CURRENT',
      0x406: 'CALEX_TAPER_CUTOFF_CURRENT'
    };
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(msgs, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data, id = frame.id;
      if (d.length !== 8 || !_validBytes(d)) { invalid++; return; }
      var v = {message: msgs[id]};
      if (id === 0x281) v.throttle_raw_candidate = _u16le(d, 4);
      else if (id === 0x408 || id === 0x409) v.amps_raw_candidate = _u16le(d, 3);
      else if (id === 0x388 || id === 0x389) v.voltage_raw_candidate = _u32le(d, 3);
      else if (id === 0x288 || id === 0x289) v.sag_adjust_raw_candidate = _u16le(d, 0);
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(), direction: frame.direction || 'unknown', raw: _hexBytes(d), values: v});
    });
    return {profile: 'zero_broadcast', events: events, recognized_frames: recognized, invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* BMW R 1200 GS K25 11-bit CAN (RealDash-extras@cedfdf491b53 Unlicense + BMW-GS-CAN-Sniffer@6d402668f95d MIT). */
  function decodeBmwR1200gsK25CanCapture(frames) {
    var ids = {0x10C: 1, 0x130: 1, 0x294: 1, 0x2A8: 1, 0x2BC: 1, 0x2D0: 1, 0x32F: 1, 0x3FF: 1};
    var gear = {1: 1, 2: 0, 4: 2, 7: 3, 8: 4, 11: 5, 13: 6};
    var turn = {0xCF: 'off', 0xD7: 'left', 0xE7: 'right', 0xEF: 'hazards'};
    var preload = {1: 'rider', 2: 'rider', 3: 'rider', 4: 'rider+luggage', 5: 'rider+luggage', 6: 'rider+luggage', 7: 'rider+passenger', 8: 'rider+passenger', 9: 'rider+passenger', 10: 'none', 12: 'none'};
    var damping = {1: 'comfort', 2: 'normal', 3: 'sport', 4: 'comfort', 5: 'normal', 6: 'sport', 7: 'comfort', 8: 'normal', 9: 'sport', 10: 'none', 12: 'none'};
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(ids, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data, id = frame.id, v;
      if (d.length !== 8 || !_validBytes(d)) { invalid++; return; }
      if (id === 0x10C) {
        var r = _u16le(d, 2);
        v = {tps_pct_candidate: Math.round((d[1] / 255) * 1000) / 10, rpm_raw_candidate: r, rpm_rounded_candidate: Math.floor(r / 200) * 50,
          kill_switch_bit_candidate: !!(d[4] & 1), clutch_lever_in_candidate: !!(d[4] & 8), abs_button_pressed_candidate: !!(d[5] & 2), side_stand_bit_candidate: !!(d[5] & 8)};
      } else if (id === 0x130) v = {high_beam_on_candidate: !!(d[6] & 1), turn_signal_left_candidate: d[7] === 0xD7 || d[7] === 0xEF,
        turn_signal_right_candidate: d[7] === 0xE7 || d[7] === 0xEF, turn_signal_state_candidate: turn[d[7]] || ('raw_0x' + d[7].toString(16).toUpperCase().padStart(2, '0'))};
      else if (id === 0x294) v = {brake_front_candidate: !!(d[6] & 4), brake_rear_candidate: !!(d[6] & 8), abs_warning_candidate: !(d[1] & 0x20), abs_status_bits_candidate: (d[1] >> 6) & 3, abs_hi_nibble_raw: (d[1] >> 4) & 0xF};
      else if (id === 0x2A8) v = {speed_kmh_candidate: Math.round(_u16le(d, 2) * 6.25) / 100};
      else if (id === 0x2BC) { var gr = (d[5] >> 4) & 0xF; v = {oil_temp_c_candidate: Math.round((d[2] * 0.75 - 24) * 100) / 100, gear_raw: gr, gear_candidate: Object.hasOwn(gear, gr) ? gear[gr] : null, oil_pressure_low_candidate: !(d[5] & 4), intake_air_temp_c_candidate: Math.round((d[7] * 0.75 - 48) * 100) / 100}; }
      else if (id === 0x2D0) { var esa = (d[4] >> 4) & 0xF, info = d[5] & 3, grips = (d[7] >> 4) & 3;
        v = {ambient_temp_c_candidate: Math.round((d[1] * 0.5 - 40) * 10) / 10, fuel_level_pct_candidate: Math.round((d[3] / 255) * 1000) / 10,
          esa_raw_nibble: esa, esa_preload_candidate: preload[esa] || ('raw_' + esa), esa_damping_candidate: damping[esa] || ('raw_' + esa),
          info_button_candidate: {0: 'none', 1: 'short', 2: 'long'}[info] || ('raw_' + info), heated_grips_candidate: {0: 'off', 1: 'low', 2: 'high'}[grips] || ('raw_' + grips)};
      } else if (id === 0x32F) v = {tpms_front_bar_candidate: Math.round(d[6] * 2) / 100, tpms_rear_bar_candidate: Math.round(d[7] * 2) / 100};
      else { var als = d[1] & 0xF; v = {ambient_light_candidate: {7: 'light', 11: 'dark'}[als] || ('raw_0x' + als.toString(16).toUpperCase()), odometer_km_candidate: d[5] | (d[6] << 8) | (d[7] << 16)}; }
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(), direction: frame.direction || 'unknown', raw: _hexBytes(d), values: v});
    });
    return {profile: 'bmw_r1200gs_k25_can', events: events, recognized_frames: recognized, invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* KTM 1390 Super Duke R EVO 11-bit CAN (sruon/ktm-1390-can@c5cdfefc929d, MIT). */
  function decodeKtm1390CanCapture(frames) {
    var ids = {0x120: 1, 0x129: 1, 0x12A: 1, 0x140: 1, 0x290: 1, 0x4EA: 1, 0x550: 1, 0x5D1: 1};
    var susp = {0x00: 'automatic', 0x22: 'sport', 0x44: 'street', 0x66: 'comfort', 0x99: 'track', 0xAA: 'pro', 0xBB: 'rain'};
    var pl = {0x00: '0%', 0x08: '10%', 0x48: '90%', 0x50: '100%', 0x58: 'auto_standard', 0x60: 'auto_low', 0x68: 'auto_high', 0x90: '5%', 0xD8: '95%'};
    var mb = function (b, k) { return !!(b & (1 << (7 - k))); };
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(ids, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data, id = frame.id, v;
      if (d.length !== 8 || !_validBytes(d)) { invalid++; return; }
      if (id === 0x120) v = {rpm_candidate: _u16be(d, 0), throttle_raw_candidate: d[2], kill_switch_bit_candidate: mb(d[3], 4)};
      else if (id === 0x129) v = {gear_raw_candidate: (d[0] >> 4) & 0xF, clutch_disengaged_candidate: mb(d[0], 4)};
      else if (id === 0x12A) v = {anti_wheelie_raw_candidate: (d[2] >> 4) & 0xF, slip_adjuster_candidate: (d[3] >> 2) & 0xF, slip_byte_raw: d[3]};
      else if (id === 0x140) v = {turn_left_btn: mb(d[0], 3), turn_reset_btn: mb(d[0], 4), turn_right_btn: mb(d[0], 5), c1_btn: mb(d[0], 6), c2_btn: mb(d[0], 7),
        cruise_btn: mb(d[1], 0), res_plus_btn: mb(d[1], 3), set_minus_btn: mb(d[1], 4), horn_btn: mb(d[1], 6), high_beam_btn: mb(d[1], 7),
        dpad_right_btn: mb(d[2], 0), dpad_left_btn: mb(d[2], 1), dpad_up_btn: mb(d[2], 2), dpad_down_btn: mb(d[2], 3), dpad_center_btn: mb(d[2], 4)};
      else if (id === 0x290) v = {front_brake_pressure_raw_candidate: _u16be(d, 0), front_brake_pressed_candidate: mb(d[3], 4), rear_brake_pressed_candidate: mb(d[3], 5)};
      else if (id === 0x4EA) v = {orange_dash_lamp_candidate: mb(d[4], 7)};
      else if (id === 0x550) v = {coming_home_long_candidate: mb(d[0], 4), coming_home_short_candidate: mb(d[0], 5), lighting_not_installed_bits: (d[1] >> 6) & 3,
        right_turn_on_candidate: mb(d[2], 6), left_turn_on_candidate: mb(d[2], 7), high_beam_on_candidate: mb(d[4], 3), drl_on_candidate: mb(d[4], 7)};
      else v = {suspension_profile_candidate: susp[d[0]] || ('raw_0x' + d[0].toString(16).toUpperCase().padStart(2, '0')),
        preload_candidate: pl[d[1]] || ('raw_0x' + d[1].toString(16).toUpperCase().padStart(2, '0')), anti_dive_enabled_candidate: mb(d[3], 6)};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(), direction: frame.direction || 'unknown', raw: _hexBytes(d), values: v});
    });
    return {profile: 'ktm_1390_can_broadcast', events: events, recognized_frames: recognized, invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* Yamaha Tracer 9 / CP3 2021-2024 11-bit CAN (bratukh/yamaha-cp3-can@57a36db5119b, MIT/CC BY 4.0). */
  function decodeYamahaCp3CanCapture(frames) {
    var lens = {0x205: 8, 0x209: 6, 0x215: 8, 0x226: 7, 0x22A: 2, 0x22B: 2, 0x22E: 2, 0x23A: 3, 0x23E: 4, 0x245: 1, 0x250: 8, 0x254: 8, 0x258: 8, 0x25C: 4, 0x260: 8, 0x268: 6, 0x401: 1, 0x590: 4};
    var rmMap = {0: 'D-MODE 1', 1: 'D-MODE 2', 2: 'D-MODE 3', 3: 'D-MODE 4'};
    var tmMap = {0: 'off_unconfirmed', 1: 'TCS 1', 2: 'TCS 2', 3: 'TCS M'};
    var bcMap = {1: 'BC1', 2: 'BC2'};
    var alMap = {0: 0, 1: 4, 2: 2, 3: 6, 4: 1, 5: 5, 6: 3, 7: 7};
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(lens, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data, id = frame.id, v, rm, tm, bc;
      if (d.length !== lens[id] || !_validBytes(d)) { invalid++; return; }
      if (id === 0x205) { var f = Math.round(_motorolaU(d, 7, 16) * 0.00990099 * 1000) / 1000, r = Math.round(_motorolaU(d, 23, 16) * 0.00990099 * 1000) / 1000, al = _motorolaU(d, 43, 3);
        v = {wheel_speed_front_kmh: f, wheel_speed_rear_kmh: r, wheel_slip_kmh: Math.round((r - f) * 1000) / 1000, accel_level_hypothesis: Object.hasOwn(alMap, al) ? alMap[al] : al};
      } else if (id === 0x209) { rm = _motorolaU(d, 39, 2);
        v = {engine_rpm: Math.round(_motorolaU(d, 7, 16) * 0.390625 * 100) / 100, gear_actual: _motorolaU(d, 31, 3), tcs_level: _motorolaU(d, 28, 4),
          start_flag_hypothesis: _motorolaU(d, 24, 1), gear_requested: _motorolaU(d, 34, 3), ride_mode: rmMap[rm] || ('raw_' + rm), shift_window_bits_hypothesis: _motorolaU(d, 43, 2)};
      } else if (id === 0x215) { rm = _motorolaU(d, 63, 2); tm = _motorolaU(d, 33, 2);
        v = {throttle_valve_raw_hypothesis: _motorolaU(d, 7, 16), throttle_grip_raw: _motorolaU(d, 23, 16), tcs_mode: tmMap[tm] || ('raw_' + tm),
          grip_closed: !!_motorolaU(d, 37, 1), assist_level_b_hypothesis: _motorolaU(d, 41, 2), qs_down_enabled: !!_motorolaU(d, 43, 1),
          qs_up_enabled: !!_motorolaU(d, 45, 1), tcs_level: _motorolaU(d, 50, 2), ride_mode: rmMap[rm] || ('raw_' + rm)};
      } else if (id === 0x226) { rm = _motorolaU(d, 7, 2); tm = _motorolaU(d, 31, 8); bc = _motorolaU(d, 41, 2);
        v = {ride_mode: rmMap[rm] || ('raw_' + rm), tcs_level: _motorolaU(d, 3, 2), assist_level_a_hypothesis: _motorolaU(d, 1, 2), qs_down_enabled: !!_motorolaU(d, 8, 1),
          tcs_mode: tmMap[tm] || ('raw_' + tm), bc_mode: bcMap[bc] || ('raw_' + bc), assist_level_b_hypothesis: _motorolaU(d, 43, 2), qs_up_enabled: !!_motorolaU(d, 45, 1)};
      } else if (id === 0x22A) v = {brake_switch: !!_motorolaU(d, 11, 1)};
      else if (id === 0x23A) v = {wake_phase_hypothesis: _motorolaU(d, 7, 8)};
      else if (id === 0x23E) v = {coolant_temp_c: Math.round((_motorolaU(d, 7, 8) * 0.625 - 30) * 1000) / 1000, ambient_temp_c: Math.round((_motorolaU(d, 15, 8) * 0.625 - 30) * 1000) / 1000, load_counter_hypothesis: _motorolaU(d, 23, 16)};
      else if (id === 0x250) v = {accel_x_g: Math.round((_motorolaU(d, 7, 16) * 0.001008 - 7.056) * 10000) / 10000, accel_y_g: Math.round((_motorolaU(d, 23, 16) * 0.001008 - 7.056) * 10000) / 10000, accel_z_g: Math.round((_motorolaU(d, 39, 16) * 0.001008 - 7.056) * 10000) / 10000, power_up_flags_hypothesis: _motorolaU(d, 55, 8)};
      else if (id === 0x254) v = {roll_rate_dps: Math.round((_motorolaU(d, 7, 16) * 0.01 - 300) * 100) / 100, pitch_rate_dps: Math.round((_motorolaU(d, 23, 16) * 0.01 - 300) * 100) / 100, yaw_rate_dps: Math.round((_motorolaU(d, 39, 16) * 0.01 - 300) * 100) / 100};
      else if (id === 0x258) v = {pitch_rate_level_dps_hypothesis: Math.round((_motorolaU(d, 55, 16) * 0.01 - 300) * 100) / 100};
      else if (id === 0x260) v = {brake_pressure_front_raw: _motorolaU(d, 7, 16)};
      else if (id === 0x268) { bc = _motorolaU(d, 36, 2);
        v = {not_moved_since_start_hypothesis: !!_motorolaU(d, 8, 1), vehicle_speed_kmh: Math.round(_motorolaU(d, 23, 16) * 0.056497 * 1000) / 1000,
          abs_rear_active: !!_motorolaU(d, 32, 1), abs_front_active: !!_motorolaU(d, 33, 1), brake_switch: !!_motorolaU(d, 34, 1), bc_mode: bcMap[bc] || ('raw_' + bc)};
      } else if (id === 0x401) v = {after_run_hypothesis: !!_motorolaU(d, 7, 1)};
      else v = {observed_undecoded: true};
      recognized++;
      if (events.length < 200) events.push({timestamp: frame.timestamp, id: '0x' + id.toString(16).toUpperCase(), direction: frame.direction || 'unknown', raw: _hexBytes(d), values: v});
    });
    return {profile: 'yamaha_cp3_2021_2024', events: events, recognized_frames: recognized, invalid_length_frames: invalid, ignored_tx_frames: ignoredTx, omitted_events: Math.max(0, recognized - events.length)};
  }

  /* CFMoto 450MT / Ibex 450 11-bit 500 kbit/s broadcast IDs from
   * embeduin/450mt_dbc@09a438979609 (no license declared, open per policy;
   * facts reimplemented and cited, DBC not vendored). Passive decode only. */
  function decodeCfmoto450mtCanCapture(frames) {
    var events = [], recognized = 0, invalid = 0, ignoredTx = 0;
    var senders = {
      0x110: 'ECU', 0x111: 'ECU', 0x120: 'CLU', 0x123: 'ECU', 0x12B: 'ABS',
      0x12F: 'ABS', 0x151: 'CLU', 0x153: 'CLU', 0x154: 'CLU', 0x163: 'CLU',
      0x251: 'CLU', 0x2F3: 'CLU', 0x30E: 'CLU', 0x402: 'CLU'
    };
    var r1 = function (n) { return Math.round(n * 10) / 10; };
    var r5 = function (n) { return Math.round(n * 100000) / 100000; };
    frames.forEach(function (frame) {
      if (frame.extended || !Object.hasOwn(senders, frame.id)) return;
      if (String(frame.direction || '').toLowerCase().startsWith('t')) { ignoredTx++; return; }
      var d = frame.data;
      if (d.length !== 8 || d.some(function (n) { return !Number.isInteger(n) || n < 0 || n > 255; })) { invalid++; return; }
      var id = frame.id, values;
      if (id === 0x110) {
        values = {
          rpm_candidate: d[2] * 64,
          engine_temp_c_candidate: d[4] * 0.75 - 48,
          fuel_rate_ul_s_candidate: (d[5] << 8) | d[6],
          side_stand_up_candidate: !!((d[7] >> 3) & 1),
          clutch_lever_pressed_candidate: !!((d[7] >> 5) & 1),
          neutral_selected_candidate: !!((d[7] >> 7) & 1),
          counter: d[1] & 0x0F,
          checksum_raw: d[0]
        };
      } else if (id === 0x111) {
        values = {
          throttle_pct_candidate: d[1] * 0.5,
          voltage_v_candidate: r1(d[6] * 0.1),
          counter: (d[7] >> 1) & 0x0F,
          checksum_raw: d[0]
        };
      } else if (id === 0x120) {
        values = { gear_candidate: d[5] & 0x0F, counter: (d[6] >> 4) & 0x0F, checksum_raw: d[7] };
      } else if (id === 0x123) {
        values = {
          torque_request_driver_pct_candidate: ((d[0] << 8) | d[1]) * 0.5 - 2500,
          torque_request_applied_pct_candidate: ((d[2] << 8) | d[3]) * 0.5 - 2500,
          counter: (d[6] >> 4) & 0x0F,
          checksum_raw: d[7]
        };
      } else if (id === 0x12B) {
        values = {
          wheel_speed_front_kmh_candidate: r5((((d[0] & 0x0F) << 8) | d[1]) * 0.05625),
          wheel_speed_rear_kmh_candidate: r5((((d[2] & 0x0F) << 8) | d[3]) * 0.05625),
          torque_limit_traction_pct_candidate: ((d[5] << 8) | d[6]) * 0.5 - 2500,
          counter: (d[4] >> 4) & 0x0F,
          checksum_raw: d[7]
        };
      } else if (id === 0x12F) {
        values = {
          abs_front_braking_candidate: !!(d[2] & 1),
          abs_rear_braking_candidate: !!((d[2] >> 1) & 1),
          abs_not_checked_candidate: !!((d[2] >> 3) & 1),
          regular_braking_candidate: !!((d[2] >> 5) & 1),
          tc_disable_ack_candidate: !!((d[3] >> 5) & 1),
          abs_rear_disable_ack_candidate: !!((d[3] >> 7) & 1),
          counter: (d[6] >> 4) & 0x0F,
          checksum_raw: d[7]
        };
      } else if (id === 0x151) {
        values = {
          mileage_total_km_candidate: r1(((d[3] << 16) | (d[4] << 8) | d[5]) * 0.1),
          general_speed_kmh_candidate: d[7]
        };
      } else if (id === 0x153) {
        values = {
          fuel_level_pct_candidate: d[0],
          mileage_trip1_km_candidate: r1((((d[1] & 0x3F) << 8) | d[2]) * 0.1),
          mileage_trip2_km_candidate: r1(((d[3] << 6) | (d[4] >> 2)) * 0.1),
          high_beam_on_candidate: !!((d[5] >> 1) & 1)
        };
      } else if (id === 0x154) {
        values = { mileage_until_service_km_candidate: (d[6] << 8) | d[7] };
      } else if (id === 0x163) {
        values = {
          time_trip1_min_candidate: (d[0] << 8) | d[1],
          time_trip2_min_candidate: (d[2] << 8) | d[3],
          time_total_min_candidate: (d[4] << 16) | (d[5] << 8) | d[6]
        };
      } else if (id === 0x251) {
        values = {
          tc_disable_cmd_candidate: !!((d[0] >> 5) & 1),
          abs_rear_disable_cmd_candidate: !!((d[0] >> 7) & 1)
        };
      } else if (id === 0x30E) {
        values = {
          tpms_pressure_front_kpa_candidate: (d[0] << 2) | (d[1] >> 6),
          tpms_pressure_rear_kpa_candidate: ((d[1] & 0x03) << 8) | d[2],
          tpms_temp_front_c_candidate: d[3] - 40,
          tpms_temp_rear_c_candidate: d[4] - 40,
          tpms_warning_front_candidate: !!((d[5] >> 1) & 1),
          tpms_warning_rear_candidate: !!((d[5] >> 5) & 1)
        };
      } else {
        values = { observed_undecoded: true };
      }
      recognized++;
      if (events.length < 200) events.push({
        timestamp: frame.timestamp,
        id: '0x' + id.toString(16).toUpperCase(),
        sender: senders[id],
        direction: frame.direction || 'unknown',
        raw: d.map(function (v) { return v.toString(16).padStart(2, '0').toUpperCase(); }).join(''),
        values: values
      });
    });
    return {
      profile: 'cfmoto_450mt_can_broadcast',
      events: events,
      recognized_frames: recognized,
      invalid_length_frames: invalid,
      ignored_tx_frames: ignoredTx,
      omitted_events: Math.max(0, recognized - events.length)
    };
  }

  // Raw per-byte observations only: not a vehicle profile or signal decoder.
  function summarizeCanBytes(frames) {
    var groups = {};
    frames.forEach(function (frame) {
      var dir = String(frame.direction || '').toLowerCase();
      var direction = dir.startsWith('t') ? 'Tx' : dir.startsWith('r') ? 'Rx' : 'unknown';
      var key = frame.id + ':' + (frame.extended ? '1' : '0') + ':' + direction;
      var group = groups[key];
      if (!group) group = groups[key] = { number: frame.id, id: '0x' + frame.id.toString(16).toUpperCase(),
        extended: !!frame.extended, direction: direction, frames: 0, skipped_frames: 0, lengths: [], bytes: Array.from({ length: 8 }, function () { return null; }) };
      group.frames++;
      if (group.lengths.indexOf(frame.data.length) < 0) group.lengths.push(frame.data.length);
      if (frame.data.length < 1 || frame.data.length > 8 || frame.data.some(function (v) { return !Number.isInteger(v) || v < 0 || v > 255; })) { group.skipped_frames++; return; }
      frame.data.forEach(function (value, i) {
        var byte = group.bytes[i];
        if (!byte) byte = group.bytes[i] = { index: i + 1, samples: 0, minimum: value, maximum: value, changes: 0, varying_mask: 0, previous: value };
        else if (byte.previous !== value) { byte.changes++; byte.varying_mask |= byte.previous ^ value; }
        byte.samples++; byte.minimum = Math.min(byte.minimum, value); byte.maximum = Math.max(byte.maximum, value); byte.previous = value;
      });
    });
    var all = Object.values(groups).sort(function (a, b) {
      return b.frames - a.frames || a.number - b.number || Number(a.extended) - Number(b.extended)
        || (a.direction < b.direction ? -1 : a.direction > b.direction ? 1 : 0);
    });
    var selected = all.slice(0, 100).map(function (group) {
      delete group.number; group.lengths.sort(function (a, b) { return a - b; });
      group.bytes = group.bytes.filter(Boolean).map(function (byte) { delete byte.previous; return byte; });
      return group;
    });
    return { groups: selected, omitted_groups: Math.max(0, all.length - 100) };
  }

  /* -- cadence monitoring (port of guzzionboard/can_monitor.py) ---------- */
  /* Same thresholds as the Python module, because the hosted demo and the
   * workstation must not disagree about what counts as a fault. */
  var MON_MIN_FRAMES = 8, MON_WINDOWS = 10, MON_MIN_WINDOW_FRAMES = 3,
      MON_RATE_TOLERANCE = 0.5, MON_MIN_SILENCE_SHARE = 0.15,
      MON_MIN_WINDOWS_PRESENT = 3, MON_SUSTAINED = 2, MON_GAP_RATIO = 1.6;

  function monMedian(values) {
    if (!values.length) return 0;
    var ordered = values.slice().sort(function (a, b) { return a - b; });
    var n = ordered.length;
    return n % 2 ? ordered[(n - 1) / 2] : (ordered[n / 2 - 1] + ordered[n / 2]) / 2;
  }

  function monitorCadence(frames) {
    var usable = (frames || []).filter(function (f) { return f.data && f.data.length >= 1 && f.data.length <= 8; });
    var empty = { schema: 'guzzionboard.can-monitor/v1', frames: 0, span_seconds: null,
      windows: MON_WINDOWS, min_frames: MON_MIN_FRAMES, ids: [], evaluated: 0,
      findings: [], limits: MON_LIMITS };
    if (!usable.length) { empty.unavailable = 'the capture has no classic (1-8 byte) frames'; return empty; }
    var stamps = usable.map(function (f) { return f.timestamp; });
    var distinct = {}; stamps.forEach(function (t) { distinct[t] = 1; });
    if (Object.keys(distinct).length < 2) {
      empty.unavailable = 'the capture has no usable timestamps: every frame carries the same clock, '
        + 'so cadence and disappearance cannot be measured - export with timestamps '
        + '(candump -tz, SavvyCAN native CSV) and try again';
      return empty;
    }
    var start = Math.min.apply(null, stamps), end = Math.max.apply(null, stamps), span = end - start;
    if (!(span > 0)) { empty.unavailable = "the capture's timestamps do not span an interval"; return empty; }

    var byId = {};
    usable.forEach(function (f) { (byId[f.id] = byId[f.id] || []).push(f); });
    var windowS = span / MON_WINDOWS, summaries = [], findings = [];

    Object.keys(byId).map(Number).sort(function (a, b) { return a - b; }).forEach(function (id) {
      var group = byId[id].slice().sort(function (a, b) { return a.timestamp - b.timestamp; });
      var first = group[0].timestamp, last = group[group.length - 1].timestamp;
      function unevaluated(reason) {
        summaries.push({ id: '0x' + id.toString(16).toUpperCase(), frames: group.length,
          first_s: +first.toFixed(6), last_s: +last.toFixed(6), baseline_hz: null,
          evaluated: false, reason: reason });
      }
      if (group.length < MON_MIN_FRAMES) {
        unevaluated('only ' + group.length + ' frame(s): fewer than the ' + MON_MIN_FRAMES
          + ' needed to establish a cadence');
        return;
      }
      var gaps = [];
      for (var g = 1; g < group.length; g++) {
        var gap = group[g].timestamp - group[g - 1].timestamp;
        if (gap > 0) gaps.push(gap);
      }
      gaps.sort(function (a, b) { return a - b; });
      var typicalGap = gaps.length ? monMedian(gaps) : 0;
      var baseline = typicalGap > 0 ? 1 / typicalGap : 0;
      if (gaps.length && typicalGap > 0) {
        var q25 = gaps[Math.floor(gaps.length / 4)], q75 = gaps[Math.floor(3 * gaps.length / 4)];
        var gapRatio = q25 > 0 ? q75 / q25 : Infinity;
        if (gapRatio > MON_GAP_RATIO) {
          unevaluated('arrival gaps vary ' + gapRatio.toFixed(1) + 'x between the 25th and 75th '
            + 'percentile - event-driven or otherwise aperiodic, so a cadence change cannot be '
            + 'told from its normal behaviour');
          return;
        }
      }
      var counts = [];
      for (var w = 0; w < MON_WINDOWS; w++) counts.push(0);
      group.forEach(function (f) {
        var idx = Math.floor((f.timestamp - start) / windowS);
        counts[Math.min(Math.max(idx, 0), MON_WINDOWS - 1)]++;
      });
      var present = [];
      counts.forEach(function (c, i) { if (c >= MON_MIN_WINDOW_FRAMES) present.push(i); });
      if (present.length < MON_MIN_WINDOWS_PRESENT) {
        unevaluated('arrives in ' + present.length + ' window(s) with at least ' + MON_MIN_WINDOW_FRAMES
          + ' frames - too irregular or too rare to have a cadence');
        return;
      }
      var rates = {};
      present.forEach(function (i) { rates[i] = counts[i] / windowS; });
      summaries.push({ id: '0x' + id.toString(16).toUpperCase(), frames: group.length,
        first_s: +first.toFixed(6), last_s: +last.toFixed(6),
        baseline_hz: +baseline.toFixed(3), evaluated: true, reason: '' });

      if (present.length < MON_WINDOWS) {
        var lastPresent = Math.max.apply(null, present);
        var silentTail = (MON_WINDOWS - 1) - lastPresent, tailShare = silentTail / MON_WINDOWS;
        if (silentTail && tailShare >= MON_MIN_SILENCE_SHARE) {
          findings.push({ kind: 'disappearance', id: '0x' + id.toString(16).toUpperCase(),
            detail: 'established at about ' + baseline.toFixed(2) + ' Hz, then absent for the last '
              + Math.round(tailShare * 100) + '% of the capture',
            evidence: { baseline_hz: +baseline.toFixed(3), last_seen_s: +(last - start).toFixed(6),
              capture_s: +span.toFixed(6), silent_windows: silentTail, windows: MON_WINDOWS } });
          return;
        }
      }
      var direction = {};
      present.forEach(function (i) {
        var ratio = baseline ? rates[i] / baseline : 0;
        if (ratio > 1 + MON_RATE_TOLERANCE) direction[i] = 1;
        else if (ratio < 1 - MON_RATE_TOLERANCE) direction[i] = -1;
      });
      var runs = [], k = 0;
      while (k < MON_WINDOWS) {
        var sign = direction[k] || 0;
        if (!sign) { k++; continue; }
        var runStart = k;
        while (k < MON_WINDOWS && (direction[k] || 0) === sign) k++;
        runs.push([runStart, k - runStart, sign]);
      }
      var sustained = runs.filter(function (r) { return r[1] >= MON_SUSTAINED; });
      if (sustained.length) {
        sustained.sort(function (a, b) { return b[1] - a[1]; });
        var chosen = sustained[0], indices = [];
        for (var n = chosen[0]; n < chosen[0] + chosen[1]; n++) {
          if (direction[n] === chosen[2]) indices.push(n);
        }
        var value = monMedian(indices.map(function (i) { return rates[i]; }));
        var word = chosen[2] > 0 ? 'faster' : 'slower';
        var held = chosen[1] >= MON_WINDOWS / 2 ? 'the rest of the capture' : 'baseline';
        findings.push({ kind: 'rate-change', id: '0x' + id.toString(16).toUpperCase(),
          detail: value.toFixed(2) + ' Hz for ' + chosen[1] + ' consecutive windows (from '
            + (chosen[0] + 1) + ' of ' + MON_WINDOWS + '), '
            + Math.round(Math.abs(value / baseline - 1) * 100) + '% ' + word + ' than the '
            + baseline.toFixed(2) + ' Hz it held for ' + held,
          evidence: { baseline_hz: +baseline.toFixed(3), window_hz: +value.toFixed(3),
            first_window: chosen[0] + 1, windows_agreeing: chosen[1], windows: MON_WINDOWS,
            ratio: +(value / baseline).toFixed(3) } });
        return;
      }
      var fastest = Math.max.apply(null, present.map(function (i) { return rates[i]; }));
      var slowest = Math.min.apply(null, present.map(function (i) { return rates[i]; }));
      var spread = slowest ? fastest / slowest : Infinity;
      if (spread > 3 || baseline <= 0) {
        summaries[summaries.length - 1] = { id: '0x' + id.toString(16).toUpperCase(),
          frames: group.length, first_s: +first.toFixed(6), last_s: +last.toFixed(6),
          baseline_hz: +baseline.toFixed(3), evaluated: false,
          reason: 'cadence varies by ' + spread.toFixed(1) + 'x between windows without any '
            + 'sustained shift - this identifier is not periodic, so a rate change cannot be '
            + 'told from its normal behaviour' };
      }
    });

    return { schema: 'guzzionboard.can-monitor/v1', frames: usable.length,
      span_seconds: +span.toFixed(3), windows: MON_WINDOWS, min_frames: MON_MIN_FRAMES,
      ids: summaries, evaluated: summaries.filter(function (s2) { return s2.evaluated; }).length,
      findings: findings, limits: MON_LIMITS };
  }
  var MON_LIMITS = [
    'This is a statement about a log, not about a motorcycle: a silent identifier may be a sensor that is not fitted, a node that booted before the capture began, or a real failure - one capture cannot tell them apart.',
    'Cadence is compared with each identifier\'s own baseline inside the same capture, so a fault present from the first frame looks like normal behaviour. Compare against a known-good capture of the same bike instead.',
    'Only identifiers with a periodic presence are judged. Event-driven and user-input frames are reported as unevaluated rather than as faults.',
    'Nothing here decodes a payload, identifies a vehicle, or authorises transmission. A rate change says a counter moved, not what it means.'
  ];

  /* Keep keys aligned with guzzionboard.canlog.OFFLINE_DECODERS (pinned by tests/test_canlog.py). */
  var DEMO_OFFLINE_DECODERS = {
    bmw_r1200gs_k25_can: decodeBmwR1200gsK25CanCapture,
    cfmoto_450mt_can: decodeCfmoto450mtCanCapture,
    ducati_panigale_mitsubishi: decodeDucatiCapture,
    energica_bms_can: decodeEnergicaBmsCanCapture,
    harley_hdlan_community: decodeHarleyHdlanCapture,
    indian_springfield_can: decodeIndianSpringfieldCanCapture,
    kawasaki_kds3_can: decodeKds3CanCapture,
    kawasaki_ninja7_can: decodeNinja7CanCapture,
    ktm_1390_can: decodeKtm1390CanCapture,
    ktm_690_can: decodeKtm690CanCapture,
    triumph_can: decodeTriumphCanCapture,
    yamaha_cp3_can: decodeYamahaCp3CanCapture,
    yamaha_r9_2026: decodeYamahaR9Capture,
    zero_can: decodeZeroCanCapture,
    zero_sr_battery_can: decodeZeroSrBatteryCanCapture,
  };

  D.register('POST', '/api/tools/canlog', function (body) {
    if (body.path && !body.text) {
      throw bad('the hosted demo has no disk: paste the capture lines instead '
        + 'of giving a path (the local workstation reads candump, SavvyCAN '
        + 'CSV and CRTD files).');
    }
    var decoderFn = (body.decoder === undefined || body.decoder === '') ? null : (Object.prototype.hasOwnProperty.call(DEMO_OFFLINE_DECODERS, body.decoder) ? DEMO_OFFLINE_DECODERS[body.decoder] : undefined);
    if (decoderFn === undefined) throw bad('unknown offline telemetry decoder');
    if (body.byte_stats !== undefined && typeof body.byte_stats !== 'boolean') throw bad('byte statistics setting must be true or false');
    if (body.monitor_cadence !== undefined && typeof body.monitor_cadence !== 'boolean') throw bad('cadence monitoring setting must be true or false');
    if (body.byte_stats && (typeof body.filter_ids !== 'string' || !body.filter_ids.trim())) throw bad('byte statistics require an explicit CAN ID filter');
    var parsed = parseCanText(String(body.text || ''));
    var total = parsed.frames.length, filter = body.filter_ids || '';
    if (typeof filter !== 'string' || filter.length > 1000) throw bad('CAN ID filter must be a short string');
    if (filter.trim()) {
      var tokens = filter.split(',');
      if (tokens.length > 50 || tokens.some(function (token) { return !/^(?:0x)?[0-9a-f]{1,8}$/i.test(token.trim()) || parseInt(token.trim().replace(/^0x/i, ''), 16) > 0x1fffffff; })) throw bad('CAN ID filter expects up to 50 comma-separated hexadecimal IDs within the 29-bit limit');
      var ids = tokens.map(function (token) { return parseInt(token.trim().replace(/^0x/i, ''), 16); });
      parsed.frames = parsed.frames.filter(function (frame) { return ids.indexOf(frame.id) !== -1; });
      if (!parsed.frames.length) throw bad('no capture frames match the CAN ID filter');
      parsed.warnings.push('ID filter applied before analysis; omitted traffic may change or invalidate candidate pairs. IDs match either frame format.');
    }
    var result = analyseCanFrames(parsed.frames);
    var counts = {};
    parsed.frames.forEach(function (frame) {
      var key = frame.id + ':' + (frame.extended ? '1' : '0');
      if (!counts[key]) counts[key] = { id: '0x' + frame.id.toString(16).toUpperCase(), extended: !!frame.extended, frames: 0, number: frame.id };
      counts[key].frames++;
    });
    result.traffic = Object.values(counts).sort(function (a, b) { return b.frames - a.frames || a.number - b.number || Number(a.extended) - Number(b.extended); }).map(function (item) { delete item.number; return item; });
    result.capture_frames = total; result.filter_ids = filter;
    if (decoderFn) result.decoder = decoderFn(parsed.frames);
    if (body.byte_stats) result.byte_stats = summarizeCanBytes(parsed.frames);
    if (body.monitor_cadence) result.monitor = monitorCadence(parsed.frames);
    result.format = parsed.format;
    result.notes = parsed.warnings.concat(result.notes);
    result.analysed_in = 'browser';
    return [200, result];
  });

  /* -- K-Line capture analysis ----------------------------------------- */
  /* A reduced port: the hosted version characterises which local
   * identifiers answered and how their bytes behaved, which is the half of
   * klinelog.py that needs no files. Solving scalings against the other
   * tool's CSV needs that second file, so it stays with the workstation. */

  D.register('POST', '/api/tools/klinelog', function (body) {
    if (body.path && !body.text) {
      throw bad('the hosted demo has no disk: paste the capture instead of '
        + 'giving a path.');
    }
    var text = String(body.text || '');
    if (!text.trim()) throw bad("a capture 'path' or pasted 'text' is required");

    /* One frame a line: an optional timestamp and tx/rx marker, then the
     * raw KWP2000 bytes. The header walk is the one in klinelog.py. */
    var frames = [];
    text.split(/\r?\n/).forEach(function (line) {
      var raw = (line.match(/\b[0-9a-fA-F]{2}\b/g) || [])
        .map(function (token) { return parseInt(token, 16); });
      if (raw.length < 3) return;
      var fmt = raw[0];
      var length = fmt & 0x3F;
      var header = (fmt & 0x80) ? 3 : 1;
      var target = (fmt & 0x80) ? raw[1] : null;
      var source = (fmt & 0x80) ? raw[2] : null;
      if (length === 0) {
        length = raw[header];
        header += 1;
      }
      var payload = raw.slice(header, header + length);
      if (!payload.length) return;
      frames.push({ raw: raw, payload: payload, source: source, target: target });
    });
    if (!frames.length) {
      throw bad('no hex frames recognised. Paste lines of hex bytes, one '
        + 'frame per line (anything else on the line is ignored).');
    }

    var ids = {};
    var services = {};
    var identification = [];
    var refused = 0;
    var pendingRequest = null;
    frames.forEach(function (frame) {
      var body2 = frame.payload;
      var sid = body2[0];
      if (sid === 0x21 && body2.length > 1) {
        pendingRequest = body2[1];
        services['0x21'] = 'read data by local identifier';
        return;
      }
      if (sid === 0x1A && body2.length > 1) {
        pendingRequest = null;
        services['0x1A'] = 'read ECU identification';
        return;
      }
      if (sid === 0x7F) {
        refused++;
        pendingRequest = null;
        return;
      }
      if (sid === 0x5A) {
        var ascii = '';
        body2.slice(2).forEach(function (b) {
          ascii += (b >= 32 && b < 127) ? String.fromCharCode(b) : '';
        });
        if (ascii.trim()) identification.push({ ascii: ascii.trim() });
        return;
      }
      if (sid === 0x61 && body2.length > 1) {
        var localId = body2[1];
        var payload = body2.slice(2);
        if (!payload.length) return;
        var entry = ids[localId];
        if (!entry) {
          entry = ids[localId] = {
            local_id: localId,
            hex: '0x' + H.hex2(localId).toUpperCase(),
            length: payload.length,
            samples: 0, values: [],
          };
        }
        var value = 0;
        payload.forEach(function (b) { value = value * 256 + b; });
        entry.samples++;
        entry.values.push(value);
        pendingRequest = null;
      }
    });

    var identifiers = Object.keys(ids).map(Number).sort(function (a, b) { return a - b; })
      .map(function (localId) {
        var entry = ids[localId];
        var min = Math.min.apply(null, entry.values);
        var max = Math.max.apply(null, entry.values);
        return {
          local_id: entry.local_id, hex: entry.hex, length: entry.length,
          answers: true, samples: entry.samples,
          min: min, max: max,
          moved: max !== min,
          always_zero: max === 0 && min === 0,
        };
      });

    var answered = identifiers.length;
    var summary = {
      answered: answered,
      moved: identifiers.filter(function (e) { return e.moved; }).length,
      always_zero: identifiers.filter(function (e) { return e.always_zero; }).length,
      refused: refused,
    };

    return [200, {
      frames: frames.length,
      summary: summary,
      identifiers: identifiers,
      matches: [],
      identification: identification,
      services_seen: Object.keys(services).map(function (sid) {
        return { service: sid, name: services[sid] };
      }),
      draft: {
        note: 'A draft catalog fragment: every identifier that answered, with '
          + 'the width and range seen. Nothing here is a scaling — in the '
          + 'hosted demo no reference log can be loaded, so no scaling is '
          + 'solved and nothing may be called verified-capture. Run the local '
          + 'workstation with the other tool\'s CSV to solve them.',
        family: String(body.family || 'unknown'),
        parameters: identifiers.map(function (entry) {
          return {
            local_id: entry.local_id, length: entry.length,
            observed_min: entry.min, observed_max: entry.max,
            confidence: 'unknown',
          };
        }),
      },
      note: answered
        ? 'Characterised in the browser: which identifiers answered and how '
          + 'their bytes behaved. Scalings are solved only by the local '
          + 'workstation, against the reference CSV.'
        : 'No 0x61 responses were found. Paste a capture of a diagnostic '
          + 'session, one frame of hex bytes per line.',
      analysed_in: 'browser',
    }];
  });

  /* -- virtual adapter pre-flight --------------------------------------- */

  var demoAdapterLatency = 1;
  D.register('GET', '/api/adapter', function () {
    var healthy = demoAdapterLatency === 1;
    return [200, {
      ports: [{
        device: 'demo://virtual-kline',
        description: 'GuzziOnBoard virtual K-Line connector',
        vid: 0x0403, pid: 0x6001, serial_number: 'DEMO-FTDI-01',
        likely_adapter: true, simulated: true,
      }],
      report: {
        port: 'demo://virtual-kline',
        likely_adapter: true,
        latency_ms: demoAdapterLatency,
        simulated: true,
        driver: {
          os: 'browser demo', bundle_available: true,
          bundle_path: 'virtual://drivers/ftdi',
          hint: 'Virtual FTDI driver loaded; no host driver or USB device is required.',
        },
      },
      text: [
        '[SIMULATED CONNECTOR — no USB device opened]',
        'port       demo://virtual-kline',
        'adapter    FTDI FT232 + virtual K-Line transceiver',
        'loopback   pass',
        'echo       pass',
        'ground     pass (virtual)',
        'latency    ' + demoAdapterLatency + ' ms' + (healthy ? ' — ready' : ' — use the button to tune it'),
        healthy ? 'result     virtual adapter ready' : 'result     tune latency before the demo backup',
      ].join('\n'),
      simulated: true,
      demo: true,
    }];
  });

  D.register('POST', '/api/adapter/latency', function () {
    demoAdapterLatency = 1;
    return [200, {
      ok: true,
      latency_ms: demoAdapterLatency,
      simulated: true,
      note: 'Changed on the virtual demo adapter only.',
    }];
  });

  /* ======================================================================
   * 15. What the page says about itself
   * ======================================================================
   * Every view below now does something, so the "local workstation only"
   * notices would be lies. They are replaced by notices that say what is
   * simulated and what the compression is — the honesty requirement does
   * not go away just because the demo got better.
   */

  var V = D.views;
  Object.keys(V).forEach(function (key) { delete V[key]; });

  V.firmware = '<b>Simulated, and time-compressed.</b> The image is '
    + 'synthesised in your browser from the selected ECU family, not read off '
    + 'a bike. A read that takes about twenty minutes over K-Line at 10.4 '
    + 'kBaud here takes a few seconds — the progress, block counts and '
    + 'timings are scaled, and every result says so. Checksums, backups, '
    + 'validation and verify-after-write are the real algorithms on the '
    + 'simulated image.';
  V.procedures = '<b>Simulated, and time-compressed.</b> The steps, wording '
    + 'and verdict rules are the real ones; the observation windows run '
    + 'against the simulated engine at about ' + OBSERVE_COMPRESSION + 'x, so '
    + 'a ten-second watch takes roughly a second. Actuator steps still go '
    + 'through the safety gate.';
  V.sessions = '<b>Simulated.</b> Recording, replay, CSV/JSON export and the '
    + 'before/after comparison all work, in memory — two pre-recorded demo '
    + 'sessions are loaded so there is something to compare. Nothing is '
    + 'written to disk; the local workstation keeps JSONL files.';
  V.report = '<b>Simulated.</b> The report is built from this browser '
    + 'session: simulated samples, simulated faults, the real derived '
    + 'channels, plausibility rules and safety audit. The local workstation '
    + 'writes the same thing to text, JSON and PDF.';
  V.tools = '<b>Real arithmetic, no bike needed.</b> Gearing, the '
    + 'Zeitronix→DIF conversion, the bench RPM WAV and the CAN capture '
    + 'analysis are the shipping algorithms, running here. They read pasted '
    + 'text rather than files, and the WAV arrives through your browser\'s '
    + 'downloads. K-Line captures are characterised but scalings are not '
    + 'solved: that needs a reference log from disk.';
  V.discovery = '<b>Demo fixtures are preloaded.</b> Identifier sweeps use the '
    + 'virtual ECU, and the CAN/K-Line analyzers start with short sample logs. '
    + 'The connector and adapter pre-flight are simulated too; no hardware is '
    + 'available or required on this page.';

  D.ui.banner = '<b>Hosted demo</b> — the whole workstation with a virtual '
    + 'motorcycle, ECU, cable, adapter, files, and workshop session in this '
    + 'browser. Memory reads and flashes are time-compressed (seconds, not '
    + 'twenty minutes), maps use bundled definitions on a synthesised image, '
    + 'and guided tests run at ' + OBSERVE_COMPRESSION + 'x. Nothing here can '
    + 'connect to real hardware. The installed app handles real bikes. '
    + '<a href="../index.html">About GuzziOnBoard</a>';

  var MAPS_NOTE = '<b>Simulated.</b> Tables are rendered through the '
    + "project's bundled XDF definitions, applied to the synthesised image "
    + 'above. The parser, the axis maths and the diff are the shipping ones; '
    + 'the bytes underneath them are not from a motorcycle.';

  function labNotice(html) {
    var note = document.createElement('div');
    note.className = 'notice warn';
    note.setAttribute('style', [
      'margin:0 0 16px', 'padding:8px 12px', 'border-radius:8px',
      'background:#2a2118', 'border:1px solid #6b4f24', 'color:#f0d9a8',
    ].join(';'));
    note.innerHTML = html;
    /* Same fold as the view-level notes: headline stays, detail is one
     * labelled click away. */
    if (D.ui && typeof D.ui.foldNote === 'function') D.ui.foldNote(note);
    return note;
  }

  function decorateLab() {
    if (typeof document === 'undefined') return;
    /* The maps panel lives inside the firmware view, so it needs its own
     * notice rather than a view-level one. */
    var mapsOut = document.getElementById('mapsOut');
    var mapsPanel = mapsOut && mapsOut.closest ? mapsOut.closest('.panel') : null;
    if (mapsPanel) mapsPanel.insertBefore(labNotice(MAPS_NOTE), mapsPanel.firstChild);
    var drop = document.getElementById('simDrop');
    var panel = drop && drop.closest ? drop.closest('.panel') : null;
    if (panel) {
      var note = document.createElement('p');
      note.className = 'muted small';
      note.innerHTML = '<b>Simulated wire.</b> There is no K-Line here, so '
        + 'these sliders spoil the simulated one instead: dropped frames come '
        + 'back as timeouts, corrupted ones as checksum errors, '
        + 'responsePending adds a wait, and the latency slider really does '
        + 'delay your live data. The faults are drawn from a seeded generator '
        + 'so a given setting behaves the same way twice.';
      panel.appendChild(note);
    }
  }

  /* ------------------------------------------- hosted-only honest answers
   *
   * Three families of server route used to fall through to "no route" in the
   * hosted demo, which reads as a broken build rather than "this page has no
   * native shell". They are answered here instead, with the same shapes the
   * real handlers return and an explicit statement of the difference.
   */
  D.register('GET', '/api/desktop', function () {
    return [200, {
      available: false,
      host: 'browser',
      app: 'GuzziOnBoard',
      reason: 'This page is a hosted demo, so there is no desktop shell to ask: '
        + 'no window to raise, no folder to open and no question to answer. '
        + 'Run the desktop app for those routes.',
      demo: true,
    }];
  });

  D.register('GET', '/api/desktop/ping', function () {
    return [200, { ok: false, host: 'browser', desktop: false, demo: true,
      note: 'No desktop shell is listening; this page is the hosted demo.' }];
  });

  /* The shell routes cannot exist here. Each one says so, in the refusal
   * shape app.js already renders, rather than 404ing. */
  ['/api/desktop/raise', '/api/desktop/save', '/api/desktop/save-binary',
    '/api/desktop/print', '/api/desktop/quit', '/api/desktop/open-external',
    '/api/desktop/open-folder'].forEach(function (path) {
    D.register('POST', path, function () {
      throw httpError(501,
        "This needs the desktop app's own process - there is no shell behind a "
        + "hosted page to raise, save to, print from or open a folder with. "
        + "Downloads here use the browser's own folder.",
        'demo_local_only');
    });
  });

  /* A J2534 pass-thru is a Windows DLL on this machine; a page cannot see it. */
  D.register('GET', '/api/adapter/j2534', function () {
    return [200, {
      demo: true,
      available: false,
      simulated: true,
      devices: [],
      note: 'Nothing here can connect to real hardware. J2534 devices are DLLs '
        + 'on a local Windows install; the hosted demo can only show the '
        + 'virtual adapter.',
    }];
  });

  /* The bus-sniffing tools need a physical interface and a capture file.
   * Refused with a reason, not faked, because their output would be
   * indistinguishable from a real recording of someone's motorcycle. */
  var physicalTools = {
    '/api/tools/harley-hdlan-listen': 'Harley-Davidson H-DLAN capture',
    '/api/tools/jetdrive': 'Dynojet Power Vision capture',
    '/api/tools/bikestudio': 'BikeStudio capture',
    '/api/tools/buell-ddfi': 'Buell DDFI tool',
    '/api/tools/rusefi-read': 'rusEFI read',
    '/api/tools/yamaha-mt03-listen': 'Yamaha MT-03 capture',
    '/api/tools/harley-memory': 'Harley-Davidson memory read',
  };
  Object.keys(physicalTools).forEach(function (path) {
    D.register('POST', path, function () {
      throw httpError(501,
        physicalTools[path] + ' needs a physical adapter attached to a real '
        + 'motorcycle; the hosted demo has neither, and inventing a capture '
        + 'would be indistinguishable from a real one. Run the local '
        + 'workstation with the bike connected.',
        'demo_local_only');
    });
  });

  // The hosted demo has no server-side PE32/ADX inspector. Never forward a
  // selected file to a remote service or pretend that it was inspected.
  D.register('POST', '/api/tools/ecu-tune', function () {
    throw httpError(501, 'Path-based .cdat inspection needs a local workstation. Use the local file picker in the aftermarket .cdat editor; files are never uploaded.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/triumph-hex', function () {
    throw httpError(501, 'Triumph Keihin TuneECU .hex inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/m3c-tpi', function () {
    throw httpError(501, 'Continental M3C TPI inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/suzuki-denso', function () {
    throw httpError(501, 'Suzuki Denso M32R 1 MiB inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/suzuki-denso-sh', function () {
    throw httpError(501, 'Suzuki Denso SH7052/SH7055 256 KiB inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/suzuki-denso-rh850', function () {
    throw httpError(501, 'Suzuki Denso RH850 (R7F701201) 2 MiB inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/yamaha-denso-rh850', function () {
    throw httpError(501, 'Yamaha Denso RH850 (Aerox 155 BBP-H594A) 1 MiB inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-shindengen', function () {
    throw httpError(501, 'Honda Shindengen ACG V850/RH850 (30400-*) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-k64', function () {
    throw httpError(501, 'Honda Keihin CBR250RR MC51 (1 MiB SH7058, 38770-K64-N01/N04/ND1) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mkf', function () {
    throw httpError(501, 'Honda Keihin CBR1000RR SC77 (1 MiB SH7058, 38770-MKF-D43/L13/TK2, MKFA-D72) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mge', function () {
    throw httpError(501, 'Honda Keihin VFR1200F SC63 (1 MiB SH7058, 38770-MGE-701/773/D41) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-sc59', function () {
    throw httpError(501, 'Honda Keihin CBR1000RR SC59 (256 KiB M32R, 23 MFL/MGP IDs) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-sc57', function () {
    throw httpError(501, 'Honda Keihin CBR1000RR SC57 (256 KiB M32R, 9 MEL IDs) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-cbr600rr', function () {
    throw httpError(501, 'Honda Keihin CBR600RR PC37/PC40/PC40E (256 KiB M32R, 9 MEE/MFJ/MJC IDs across 5 layouts incl. n1a) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-cb650', function () {
    throw httpError(501, 'Honda Keihin CB650F/CBR650F & CB650R/CBR650R (256/512 KiB MPC560x, 7 MJE/MKN IDs) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-cb500', function () {
    throw httpError(501, 'Honda Keihin CB500F/CB500X/CBR500R (256 KiB MPC560x, 9 MGZ/MJW IDs) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mfn', function () {
    throw httpError(501, 'Honda Keihin CB1000R SC60 (256 KiB M32R, 38770-MFN-D01/F01) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mgm', function () {
    throw httpError(501, 'Honda Keihin CB600F/CBR600F PC41 (256 KiB M32R, 38770-MGM-D11) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mgj', function () {
    throw httpError(501, 'Honda Keihin CBF1000F SC64 (256 KiB M32R, 38770-MGJ-D02) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-men', function () {
    throw httpError(501, 'Honda Keihin CRF450R PE05 (256 KiB half-populated M32R, 38770-MEN-E21) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mkh', function () {
    throw httpError(501, 'Honda Keihin X-ADV 750 RC95 (512 KiB MPC560x, 38770-MKH-D42) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-mjm', function () {
    throw httpError(501, 'Honda Keihin VFR800F RC79 (512 KiB MPC560x, 38770-MJM-D14) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-k61', function () {
    throw httpError(501, 'Honda Keihin BeAT POP eSP (256 KiB MPC560x, 30400-K61-601) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-h8c', function () {
    throw httpError(501, 'Honda Keihin small-bike H8/300H (56 KiB, 7 IDs) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/honda-keihin-m16c', function () {
    throw httpError(501, 'Honda Keihin small-bike M16C/R8C (48/64/96 KiB, 30 IDs) inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/harley-delphi', function () {
    throw httpError(501, 'Harley-Davidson Delphi CAN/J1850 & Centurion .ori inspection, extraction and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/ktm-hex', function () {
    throw httpError(501, 'KTM Keihin TuneECU .hex inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/sagem-hex', function () {
    throw httpError(501, 'Sagem MC1000/MC2000 TuneECU .hex inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/delphi-mt05', function () {
    throw httpError(501, 'Delphi MT05.2 256 KiB .bin inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/aracer-amx', function () {
    throw httpError(501, 'aRacer RC X-series .amx/.asx tune inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files or handle encryption keys.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/fardriver-heb', function () {
    throw httpError(501, 'FarDriver 696-byte .heb parameter backup inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/votol-ini', function () {
    throw httpError(501, 'VOTOL EM-series 119-line .ini parameter backup inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/vesc-xml', function () {
    throw httpError(501, 'VESC Tool XML inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/tunerstudio-msq', function () {
    throw httpError(501, 'TunerStudio .msq tune inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/bazzaz-zfm', function () {
    throw httpError(501, 'Bazzaz Z-Fi .zfm1 fuel map inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/canopen-dcf', function () {
    throw httpError(501, 'CANopen CiA 306 .dcf inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/emublack-xml', function () {
    throw httpError(501, 'ECUMaster EMU / EMU Black XML inspection, diffing, offline editing and .emubt export need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/maxxecu-save', function () {
    throw httpError(501, 'MaxxECU .MaxxECU-save XML inspection, diffing and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/walbro-hex', function () {
    throw httpError(501, 'Walbro ECUA-1 (Benelli) TuneECU .hex inspection and offline editing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/yamaha-rl78', function () {
    throw httpError(501, 'Yamaha RL78/F13 R5F10PLH 27,648-byte read-only slice inspection and XDF export need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/romraider-xml', function () {
    throw httpError(501, 'RomRaider / EcuFlash XML inspection, ROM identification, and XDF conversion need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/hex-image', function () {
    throw httpError(501, 'Intel HEX / Motorola S-Record conversion and diffing need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/asam-a2l', function () {
    throw httpError(501, 'ASAM MCD-2 MC (.a2l) inspection and XDF conversion need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/denso-draft', function () {
    throw httpError(501, 'Denso SuperH/M32R descriptor scanning and draft XDF export need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/winols-csv', function () {
    throw httpError(501, 'WinOLS map-list CSV <-> XDF conversion needs a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/xdf-tools', function () {
    throw httpError(501, 'Local XDF audit, decrypt, diff, relocation, and SUM1.0 verification need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/bin-patch', function () {
    throw httpError(501, 'Binary patch creation, inspection, and application need a local workstation; the hosted demo does not read or upload local files.', 'demo_local_only');
  });

  D.register('POST', '/api/tools/offline-editors', function (body) {
    var action = body && body.action;
    if (action === 'list') {
      return [200, data().offline_editors || {
        schema: 'guzzionboard.offline-editors/v1',
        counts: { total: 0, oem: 0, aftermarket: 0, utility: 0, oem_editable_map_ids: 0 },
        editors: [],
      }];
    }
    if (action === 'detect') {
      throw httpError(501, 'Offline editor auto-detection reads a local file path and requires the local workstation backend; the hosted demo does not read or upload local files.', 'demo_local_only');
    }
    throw httpError(400, 'action must be one of: list, detect');
  });

  D.register('POST', '/api/tools/tunerpro', function () {
    throw httpError(501, 'TunerPro file inspection needs a connected local workstation; the hosted demo does not inspect or upload files.', 'demo_local_only');
  });

  /* Research *exports* write files beside the XDF library on disk, which
   * /api/maps/research-preview above deliberately does not do. */
  ['/api/maps/research-export', '/api/maps/harley-research-export', '/api/tools/ecu-checksum'].forEach(function (path) {
    D.register('POST', path, function () {
      throw httpError(501,
        'A research export writes files next to the XDF library on this '
        + 'machine, and the hosted demo has no disk. Preview and build maps '
        + 'here; run the local workstation to export.',
        'demo_local_only');
    });
  });

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', decorateLab);
    } else {
      decorateLab();
    }
  }

  /* Exposed for the Node test harness (tests/demo_browser_check.mjs) so the
   * ports above can be compared against the Python originals. */
  D.lab = {
    md5: md5, sha256: sha256, checksums: checksums, roundLog: roundLog,
    entropyEstimate: entropyEstimate, looksLikeVectorTable: looksLikeVectorTable,
    hardwareStrings: hardwareStrings, parseXml: parseXml, parseXdf: parseXdf,
    renderXdf: renderXdf, diffXdf: diffXdf, applyXdfChanges: applyXdfChanges, suggestAddressBase: suggestAddressBase,
    parseCanText: parseCanText, analyseCanFrames: analyseCanFrames,
    monitorCadence: monitorCadence,
    tyreCircumference: tyreCircumference, renderTriggerWav: renderTriggerWav,
    buildReport: buildReport, reportText: reportText, verdicts: VERDICTS,
    plausibility: plausibility, applyComms: applyComms,
    sessions: SESSIONS, seedSessions: seedSessions, replayFrames: replayFrames,
    compareSessions: compareSessions, sessionCsv: sessionCsv, sweepsOf: sweepsOf,
    fs: FS, job: function () { return JOB; }, validateImage: validateImage,
    synthesiseImage: synthesiseImage, enrichFuel: enrichFuel, xdfForEcu: xdfForEcu,
  };
}());
