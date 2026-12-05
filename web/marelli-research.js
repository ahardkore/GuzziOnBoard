/* Offline transcriptions of the Marelli research package. No transport, file
 * output or ECU operations. Sources and limitations: reports/marelli-security/
 * COVERAGE.md, REPORT.md and 15x-file-preparation.md. */
(function (root) {
  'use strict';

  const rol = (x, n) => ((x << n) | (x >>> (32 - n))) >>> 0;
  const ror = (x, n) => ((x >>> n) | (x << (32 - n))) >>> 0;
  function schrage(value, divisor, multiplier, subtraction, modulus) {
    value &= 0xffff;
    const signed = value >= 0x8000 ? value - 0x10000 : value;
    const q = Math.trunc(signed / divisor);
    const rem = signed - q * divisor;
    let result = (multiplier * rem - subtraction * q) & 0xffff;
    if (result & 0x8000) result = (result + modulus) & 0xffff;
    return result;
  }
  function key(seed, variant) {
    if (!(seed instanceof Uint8Array) || seed.length !== 4) throw new Error('Seed must be exactly four bytes.');
    const [a, b, c, d] = seed;
    if (variant === '5x' || variant === 'mbc1-reader') {
      const divisor = variant === '5x' ? 0xa1 : 0xb1;
      return Uint8Array.of(Math.floor(((d << 8) | c) / divisor) & 255,
        ((a << 8) | b) % 0xc8, variant === '5x' ? 0x69 : 0x37, variant === '5x' ? 0x27 : 0x54);
    }
    if (variant === 'miug3-writer') {
      const f = x => schrage(x, 178, 170, 63, 30323);
      const g = x => schrage(x, 177, 171, 2, 30269);
      const mix = (x, constant) => (g((f(constant) + g(x)) & 0xffff) + f(x)) & 0xffff;
      const hi = mix((a << 8) | b, 0x1759), lo = mix((c << 8) | d, 0x1215);
      return Uint8Array.of(hi >>> 8, hi & 255, lo >>> 8, lo & 255);
    }
    let x = ((a * 0x1000000) + (b << 16) + (c << 8) + d) >>> 0;
    if (variant === '7sm-1') {
      for (let i = 0; i < 7; i++) {
        x = rol((x + 0x0ec253a8) >>> 0, 2);
        x = rol(x ^ 0x32269235, 1);
        if (x & 1) x = ror(x, 1) ^ 0x08a3e405;
        x = (x ^ 0x0a456b28) >>> 0;
      }
    } else if (variant === '7sm-2') {
      for (let i = 0; i < 13; i++) {
        x = ror((x + 0x3a70b52f) >>> 0, 14);
        x = (rol(x ^ 0x93257468, 11) ^ 0x84c1c072) >>> 0;
      }
    } else throw new Error('Unknown research variant.');
    return Uint8Array.of(x >>> 24, (x >>> 16) & 255, (x >>> 8) & 255, x & 255);
  }

  function inspect15x(bytes) {
    if (!(bytes instanceof Uint8Array) || bytes.length !== 0x10000) throw new Error('Expected exactly 65536 decoded bytes.');
    if (bytes[0xfffe] !== 0xfa || bytes[0xffff] !== 0x00) throw new Error('Decoded marker FA 00 missing at 0xFFFE; encoded files are not decoded here.');
    let first = 0x4000;
    for (let i = 0x1000; i < 0x4000; i++) if (bytes[i] !== 0xff) { first = i & 0xff80; break; }
    const lower = first & 0xff00;
    let sum = 0;
    for (let i = lower; i < 0x10000; i += 2) sum = (sum + (bytes[i] << 8) + bytes[i + 1]) & 0xffff;
    const target = (bytes[0xbffc] << 8) | bytes[0xbffd];
    const correction = (bytes[0xbffe] << 8) | bytes[0xbfff];
    return { start: first, lower, sum, target, correction, matches: sum === target };
  }
  const api = { key, inspect15x };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (!root.document) return;
  const $ = id => root.document.getElementById(id);
  const seed = $('marelliSeed'), variant = $('marelliVariant'), keyOut = $('marelliKeyOut');
  const image = $('marelli15xImage'), acknowledged = $('marelli15xDecoded'), imageOut = $('marelli15xOut');
  if (!seed || !variant || !keyOut || !image || !acknowledged || !imageOut) return;
  const hex = (n, width = 4) => '0x' + n.toString(16).toUpperCase().padStart(width, '0');
  const format = bytes => Array.from(bytes, x => x.toString(16).toUpperCase().padStart(2, '0')).join(' ');
  function clearKey() { keyOut.textContent = ''; }
  seed.addEventListener('input', clearKey); variant.addEventListener('change', clearKey);
  $('marelliKeyRun').addEventListener('click', () => {
    try {
      const value = seed.value.trim();
      if (!/^(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{2}(?:[\s:][0-9a-fA-F]{2}){3})$/.test(value)) throw new Error('Enter four hexadecimal bytes, in wire order.');
      const compact = value.replace(/[\s:]/g, '');
      const input = Uint8Array.from(compact.match(/../g), x => parseInt(x, 16));
      keyOut.textContent = `Candidate: ${format(key(input, variant.value))}\nSynthetic host-binary transcription, not independently ECU-confirmed. Selector is not a model ID; never use this result as flashing authorization.`;
    } catch (error) { keyOut.textContent = `Not calculated: ${error.message}`; }
  });
  let generation = 0;
  function clearImage() { generation++; imageOut.textContent = ''; }
  image.addEventListener('change', clearImage); acknowledged.addEventListener('change', clearImage);
  $('marelli15xRun').addEventListener('click', async () => {
    const token = ++generation; imageOut.textContent = '';
    try {
      if (!acknowledged.checked) throw new Error('Confirm that the input is already in decoded-buffer representation.');
      const file = image.files?.[0];
      if (!file || file.size !== 0x10000) throw new Error('Choose exactly 65536 bytes.');
      const bytes = new Uint8Array(await file.arrayBuffer());
      const result = inspect15x(bytes);
      if (token !== generation) return;
      imageOut.textContent = `${file.name} · ${bytes.length} bytes\nSource start: ${hex(result.start)}; checksum range ${hex(result.lower)}–0xFFFF\nTarget at 0xBFFC: ${hex(result.target)}; correction at 0xBFFE: ${hex(result.correction)}\nBE16 word sum: ${hex(result.sum)} · ${result.matches ? 'matches target' : 'differs from target'}\nNo file changed or exported. A match does not establish decoding, fitment, stock validity or flash readiness.`;
    } catch (error) { if (token === generation) imageOut.textContent = `Not inspected: ${error.message}`; }
  });
})(typeof globalThis !== 'undefined' ? globalThis : this);
