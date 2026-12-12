/* Offline checksum comparisons for captured frame bytes. No ECU I/O. */
'use strict';

function researchFrameBytes(text) {
  const input = String(text).trim();
  if (!input || !/^(?:[0-9a-fA-F]{2})(?:\s+[0-9a-fA-F]{2})*$/.test(input)) {
    throw new Error('Enter complete two-digit hex bytes separated by spaces.');
  }
  const bytes = input.split(/\s+/).map((part) => parseInt(part, 16));
  if (bytes.length > 256) throw new Error('Maximum 256 bytes.');
  return bytes;
}

function researchFrameChecksum(bytes, algorithm) {
  if (algorithm === 'sum8') return bytes.reduce((sum, byte) => (sum + byte) & 255, 0);
  if (algorithm === 'xor') return bytes.reduce((sum, byte) => sum ^ byte, 0);
  if (algorithm === 'j1850') {
    let crc = 0xff;
    for (const byte of bytes) {
      crc ^= byte;
      for (let i = 0; i < 8; i++) crc = ((crc << 1) ^ (crc & 0x80 ? 0x1d : 0)) & 255;
    }
    return crc ^ 0xff;
  }
  throw new Error('Choose a checksum algorithm.');
}

function researchFrameCompare(text, algorithm, start, end, position) {
  const bytes = researchFrameBytes(text);
  if (![start, end, position].every(Number.isInteger) || start < 0 || end < start ||
      end >= bytes.length || position < 0 || position >= bytes.length ||
      (position >= start && position <= end)) {
    throw new Error('Choose valid zero-based inclusive range and a checksum byte outside that range.');
  }
  const calculated = researchFrameChecksum(bytes.slice(start, end + 1), algorithm);
  return { calculated, observed: bytes[position], matches: calculated === bytes[position] };
}

if (typeof module !== 'undefined') module.exports = { researchFrameBytes, researchFrameChecksum, researchFrameCompare };
if (typeof document !== 'undefined') {
  const button = document.getElementById('frameChecksumCompare');
  if (button) button.addEventListener('click', () => {
    const out = document.getElementById('frameChecksumOut');
    try {
      const readIndex = (id) => {
        const value = document.getElementById(id).value;
        return /^\d+$/.test(value) ? Number(value) : NaN;
      };
      const result = researchFrameCompare(document.getElementById('frameChecksumBytes').value,
        document.getElementById('frameChecksumAlgorithm').value,
        readIndex('frameChecksumStart'), readIndex('frameChecksumEnd'), readIndex('frameChecksumPosition'));
      const hex = (n) => n.toString(16).toUpperCase().padStart(2, '0');
      out.textContent = `Calculated ${hex(result.calculated)} · observed ${hex(result.observed)} · ${result.matches ? 'match' : 'mismatch'}. A match does not identify a protocol or validate an ECU image.`;
    } catch (error) { out.textContent = error.message; }
  });
}
