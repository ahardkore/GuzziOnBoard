#!/usr/bin/env python3
"""Extract an Inno Setup 7.x single-file installer without running it.

Why this exists: the two TunerPro 6.0.540 setups are Inno Setup 7.0.0.3
(`SetupID` ``Inno Setup Setup Data (7.0.0.3)``). innoextract 1.9/1.10 stop at
Inno Setup 6.4, so they refuse these files. Rather than patch a C++ tool, this
script reads the format directly from the compiler's own structures in
`jrsoftware/issrc` tag ``is-7_0_2`` (``Projects/Src/Shared.Struct.pas``) and
reproduces the reader side of `Projects/Src/Compression.Base.pas`.

Layout it understands (single-file installers, no disk spanning, no password):

    [stub PE]
    [setup-1.bin: 'zlb'#26 + zlib chunk] ... one chunk per file or file piece
    [setup-0.bin: SetupID(64) + EncryptionHeaderCRC(4) + TSetupEncryptionHeader(49)
                  + LZMA block: TSetupHeader and every entry table
                  + LZMA block: the file-location table]
    [setup.e32 compressed with LZMA]

Each block is ``HdrCRC(4) + StoredSize(Int64) + Compressed(Boolean)`` followed by
``StoredSize`` bytes of ``CRC(4) + up to 4096 data bytes`` chunks. A compressed
block starts with the LZMA1 properties byte and a little-endian dictionary size.
A ``setup-1`` chunk is a plain zlib stream behind the ``zlb``#26 marker.

Two details decide whether the output is byte-exact:

* ``TCompressionHandler.CompressFile`` applies ``TransformCallInstructions`` to
  each 64 KiB buffer of an x86/x64 payload, encoding relative CALL/JMP
  displacements against the file start. ``TFileExtractor.DecompressFile``
  reverses it with the same 64 KiB block size, so the decoder here must too -
  a whole-file pass produces a file that differs in a handful of bytes.
* ``TSetupFileLocationEntry`` stores one entry per *file*, and
  ``StartOffset``/``ChunkSuboffset`` locate its bytes inside the chunk stream.

Verification is built in: every extracted file is hashed and compared with the
``SHA256Sum`` the installer itself carries. A mismatch is reported, never
silenced. No part of this touches the network, executes the installer, or needs
anything outside the Python standard library.
"""
import hashlib
import json
import lzma
import os
import struct
import sys
import zlib

SIG = b'Inno Setup Setup Data ('
CHUNK_ID = b'zlb\x1a'
BLOCK = 4100  # 4-byte CRC + 4096 data

class R:
    def __init__(self, b): self.b = b; self.p = 0
    def u8(self): v = self.b[self.p]; self.p += 1; return v
    def i16(self): v, = struct.unpack_from('<h', self.b, self.p); self.p += 2; return v
    def u16(self): v, = struct.unpack_from('<H', self.b, self.p); self.p += 2; return v
    def i32(self): v, = struct.unpack_from('<i', self.b, self.p); self.p += 4; return v
    def u32(self): v, = struct.unpack_from('<I', self.b, self.p); self.p += 4; return v
    def i64(self): v, = struct.unpack_from('<q', self.b, self.p); self.p += 8; return v
    def raw(self, n): v = self.b[self.p:self.p+n]; self.p += n; return v
    def s(self):
        n = self.i32()
        if n < 0 or self.p + n > len(self.b): raise ValueError(f'string length {n} at {self.p-4}')
        return self.raw(n).decode('utf-16le', 'replace')
    def a(self):
        n = self.i32()
        if n < 0 or self.p + n > len(self.b): raise ValueError(f'ansistring length {n} at {self.p-4}')
        return self.raw(n).decode('cp1252', 'replace')
    def vd(self): return {'win': self.u32(), 'nt': self.u32(), 'sp': self.u16()}

HEADER_STRINGS = """AppName AppVerName AppId AppCopyright AppPublisher AppPublisherURL AppSupportPhone
AppSupportURL AppUpdatesURL AppVersion DefaultDirName DefaultGroupName BaseFilename UninstallFilesDir
UninstallDisplayName UninstallDisplayIcon AppMutex DefaultUserInfoName DefaultUserInfoOrg
DefaultUserInfoSerial AppReadmeFile AppContact AppComments AppModifyPath CreateUninstallRegKey
Uninstallable CloseApplicationsFilter SetupMutex ChangesEnvironment ChangesAssociations
ArchitecturesAllowed ArchitecturesInstallIn64BitMode CloseApplicationsFilterExcludes
SevenZipLibraryName UsePreviousAppDir UsePreviousGroup UsePreviousSetupType UsePreviousTasks
UsePreviousUserInfo""".split()
HEADER_ANSI = ['LicenseText', 'InfoBeforeText', 'InfoAfterText', 'CompiledCodeText']
HEADER_COUNTS = """NumLanguageEntries NumCustomMessageEntries NumPermissionEntries NumTypeEntries
NumComponentEntries NumTaskEntries NumDirEntries NumISSigKeyEntries NumFileEntries
NumFileLocationEntries NumIconEntries NumIniEntries NumRegistryEntries NumInstallDeleteEntries
NumUninstallDeleteEntries NumRunEntries NumUninstallRunEntries""".split()


def parse_block(buf, off):
    hcrc, = struct.unpack_from('<i', buf, off)
    stored, = struct.unpack_from('<q', buf, off+4)
    compressed = buf[off+12]
    if (zlib.crc32(buf[off+4:off+13]) & 0xffffffff) != (hcrc & 0xffffffff):
        raise ValueError(f'block header CRC mismatch at {off:#x}')
    body = buf[off+13:off+13+stored]
    if len(body) != stored:
        raise ValueError('truncated block')
    parts = []
    i = 0
    while i < len(body):
        crc, = struct.unpack_from('<i', body, i)
        chunk = body[i+4:i+BLOCK]
        if (zlib.crc32(chunk) & 0xffffffff) != (crc & 0xffffffff):
            raise ValueError(f'block chunk CRC mismatch at {off:#x}+{i}')
        parts.append(chunk); i += 4 + len(chunk)
    raw = b''.join(parts)
    if not compressed:
        return raw, off + 13 + stored
    misc = raw[0]; ds, = struct.unpack_from('<I', raw, 1)
    lc = misc % 9; rest = misc // 9; lp = rest % 5; pb = rest // 5
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        {'id': lzma.FILTER_LZMA1, 'dict_size': ds, 'lc': lc, 'lp': lp, 'pb': pb}])
    return dec.decompress(raw[5:]), off + 13 + stored


def parse_header(r):
    H = {}
    for name in HEADER_STRINGS: H[name] = r.s()
    for name in HEADER_ANSI: H[name] = r.a()
    for name in HEADER_COUNTS: H[name] = r.i32()
    H['CompiledCodeVersion'] = r.u32()
    H['MinVersion'] = r.vd(); H['OnlyBelowVersion'] = r.vd()
    H['WizardSizePercentX'] = r.i32(); H['WizardSizePercentY'] = r.i32()
    H['WizardDarkStyle'] = r.u8(); H['WizardImageAlphaFormat'] = r.u8()
    for k in ('WizardImageBackColor', 'WizardSmallImageBackColor', 'WizardBackColor',
              'WizardImageBackColorDynamicDark', 'WizardSmallImageBackColorDynamicDark',
              'WizardBackColorDynamicDark'):
        H[k] = r.i32()
    H['WizardImageOpacity'] = r.u8(); H['WizardBackImageOpacity'] = r.u8()
    H['WizardLightControlStyling'] = r.u8()
    H['ExtraDiskSpaceRequired'] = r.i64(); H['SlicesPerDisk'] = r.i32()
    for k in ('UninstallLogMode', 'DirExistsWarning', 'PrivilegesRequired',
              'PrivilegesRequiredOverridesAllowed', 'ShowLanguageDialog',
              'LanguageDetectionMethod', 'CompressMethod', 'DisableDirPage',
              'DisableProgramGroupPage'):
        H[k] = r.u8()
    H['UninstallDisplaySize'] = r.i64()
    H['Options'] = r.raw(8).hex()
    return H


def parse_tables(r, H):
    E = {}
    E['languages'] = []
    for _ in range(H['NumLanguageEntries']):
        e = {'Name': r.s(), 'LanguageName': r.s(), 'DialogFontName': r.s(), 'WelcomeFontName': r.s()}
        e['Data'] = r.a(); e['LicenseText'] = r.a(); e['InfoBeforeText'] = r.a(); e['InfoAfterText'] = r.a()
        e['LanguageID'] = r.u16(); e['DialogFontSize'] = r.i32()
        e['DialogFontBaseScaleHeight'] = r.i32(); e['DialogFontBaseScaleWidth'] = r.i32()
        e['WelcomeFontSize'] = r.i32(); e['RightToLeft'] = r.u8()
        E['languages'].append(e)
    E['custom_messages'] = [{'Name': r.s(), 'Value': r.s(), 'LangIndex': r.i32()}
                            for _ in range(H['NumCustomMessageEntries'])]
    E['permissions'] = [{'Permissions': r.a()} for _ in range(H['NumPermissionEntries'])]
    E['types'] = []
    for _ in range(H['NumTypeEntries']):
        e = {'Name': r.s(), 'Description': r.s(), 'Languages': r.s(), 'CheckOnce': r.s()}
        e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd()
        e['Options'] = r.u8(); e['Typ'] = r.u8(); e['Size'] = r.i64()
        E['types'].append(e)
    E['components'] = []
    for _ in range(H['NumComponentEntries']):
        e = {'Name': r.s(), 'Description': r.s(), 'Types': r.s(), 'Languages': r.s(), 'CheckOnce': r.s()}
        e['ExtraDiskSpaceRequired'] = r.i64(); e['Level'] = r.u8(); e['Used'] = r.u8()
        e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd(); e['Options'] = r.u8(); e['Size'] = r.i64()
        E['components'].append(e)
    E['tasks'] = []
    for _ in range(H['NumTaskEntries']):
        e = {'Name': r.s(), 'Description': r.s(), 'GroupDescription': r.s(), 'Components': r.s(),
             'Languages': r.s(), 'Check': r.s()}
        e['Level'] = r.u8(); e['Used'] = r.u8(); e['MinVersion'] = r.vd()
        e['OnlyBelowVersion'] = r.vd(); e['Options'] = r.u8()
        E['tasks'].append(e)
    E['dirs'] = []
    for _ in range(H['NumDirEntries']):
        e = {'DirName': r.s(), 'Components': r.s(), 'Tasks': r.s(), 'Languages': r.s(), 'Check': r.s(),
             'AfterInstall': r.s(), 'BeforeInstall': r.s()}
        e['Attribs'] = r.i32(); e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd()
        e['PermissionsEntry'] = r.i16(); e['Options'] = r.u8()
        E['dirs'].append(e)
    E['issigkeys'] = [{'PublicX': r.s(), 'PublicY': r.s(), 'RuntimeID': r.s()}
                      for _ in range(H['NumISSigKeyEntries'])]
    E['files'] = []
    for _ in range(H['NumFileEntries']):
        e = {k: r.s() for k in ('SourceFilename', 'DestName', 'InstallFontName', 'StrongAssemblyName',
                                'Components', 'Tasks', 'Languages', 'Check', 'AfterInstall',
                                'BeforeInstall', 'Excludes', 'DownloadISSigSource', 'DownloadUserName',
                                'DownloadPassword', 'ExtractArchivePassword')}
        e['ISSigAllowedKeys'] = r.a(); e['Hash'] = r.raw(32).hex(); e['VerificationType'] = r.u8()
        e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd(); e['LocationEntry'] = r.i32()
        e['Attribs'] = r.i32(); e['ExternalSize'] = r.i64(); e['PermissionsEntry'] = r.i16()
        e['Bitness'] = r.u8(); e['Options'] = r.raw(8).hex(); e['FileType'] = r.u8()
        E['files'].append(e)
    E['icons'] = []
    for _ in range(H['NumIconEntries']):
        e = {k: r.s() for k in ('IconName', 'Filename', 'Parameters', 'WorkingDir', 'IconFilename',
                                'Comment', 'Components', 'Tasks', 'Languages', 'Check', 'AfterInstall',
                                'BeforeInstall', 'AppUserModelID')}
        e['ToastGUID'] = r.raw(16).hex(); e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd()
        e['IconIndex'] = r.i32(); e['ShowCmd'] = r.i32(); e['CloseOnExit'] = r.u8()
        e['HotKey'] = r.u16(); e['Options'] = r.u8()
        E['icons'].append(e)
    E['ini'] = []
    for _ in range(H['NumIniEntries']):
        e = {k: r.s() for k in ('Filename', 'Section', 'Entry', 'Value', 'Components', 'Tasks',
                                'Languages', 'Check', 'AfterInstall', 'BeforeInstall')}
        e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd(); e['Options'] = r.u8()
        E['ini'].append(e)
    E['registry'] = []
    for _ in range(H['NumRegistryEntries']):
        e = {k: r.s() for k in ('Subkey', 'ValueName', 'ValueData', 'Components', 'Tasks', 'Languages',
                                'Check', 'AfterInstall', 'BeforeInstall')}
        e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd(); e['RootKey'] = r.u32()
        e['PermissionsEntry'] = r.i16(); e['Typ'] = r.u8(); e['Bitness'] = r.u8(); e['Options'] = r.u16()
        E['registry'].append(e)
    def deletes(n):
        out = []
        for _ in range(n):
            e = {k: r.s() for k in ('Name', 'Components', 'Tasks', 'Languages', 'Check',
                                    'AfterInstall', 'BeforeInstall')}
            e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd(); e['DeleteType'] = r.u8()
            out.append(e)
        return out
    E['install_delete'] = deletes(H['NumInstallDeleteEntries'])
    E['uninstall_delete'] = deletes(H['NumUninstallDeleteEntries'])
    def runs(n):
        out = []
        for _ in range(n):
            e = {k: r.s() for k in ('Name', 'Parameters', 'WorkingDir', 'RunOnceId', 'StatusMsg', 'Verb',
                                    'Description', 'Components', 'Tasks', 'Languages', 'Check',
                                    'AfterInstall', 'BeforeInstall', 'OnLog')}
            e['MinVersion'] = r.vd(); e['OnlyBelowVersion'] = r.vd(); e['ShowCmd'] = r.i32()
            e['Wait'] = r.u8(); e['Bitness'] = r.u8(); e['Options'] = r.u16()
            out.append(e)
        return out
    E['run'] = runs(H['NumRunEntries'])
    E['uninstall_run'] = runs(H['NumUninstallRunEntries'])
    wiz = {}
    for name in ('WizardImages', 'WizardSmallImages', 'WizardBackImages', 'WizardImagesDynamicDark',
                 'WizardSmallImagesDynamicDark', 'WizardBackImagesDynamicDark'):
        n = r.i32()
        if n == -1:
            wiz[name] = 'reuses previous group'; continue
        sizes = []
        for _ in range(n):
            sz = r.u32(); r.raw(sz); sizes.append(sz)
        wiz[name] = sizes
    E['wizard_images'] = wiz
    if H['CompressMethod'] in (1, 2):
        sz = r.u32(); E['decompressor_dll_size'] = sz; r.raw(sz)
    if H['SevenZipLibraryName']:
        sz = r.u32(); E['sevenzip_dll_size'] = sz; r.raw(sz)
    return E


def decode_block(buf, addr_offset):
    p = bytearray(buf); size = len(p) - 4; i = 0
    while i < size:
        if p[i] in (0xE8, 0xE9):
            i += 1
            if p[i+3] in (0x00, 0xFF):
                addr = (addr_offset + i + 4) & 0xFFFFFF
                rel = p[i] | (p[i+1] << 8) | (p[i+2] << 16)
                rel = (rel - addr) & 0xFFFFFFFF
                if rel & 0x800000:
                    p[i+3] ^= 0xFF
                p[i] = rel & 0xFF; p[i+1] = (rel >> 8) & 0xFF; p[i+2] = (rel >> 16) & 0xFF
            i += 4
        else:
            i += 1
    return bytes(p)


def decode_calls(buf):
    out = bytearray()
    for off in range(0, len(buf), 65536):
        out += decode_block(buf[off:off+65536], off)
    return bytes(out)


def extract(exe_path, out_dir):
    d = open(exe_path, 'rb').read()
    off0 = d.rfind(SIG)
    if off0 < 0:
        raise SystemExit('no setup-0 signature: not an Inno Setup 7 single-file installer')
    version = d[off0:off0+64].split(b'\x00')[0].decode()
    b0, after0 = parse_block(d, off0 + 64 + 4 + 49)
    r = R(b0); H = parse_header(r); E = parse_tables(r, H)
    if r.p != len(b0):
        raise SystemExit(f'setup-0 not fully consumed: {r.p} of {len(b0)}')
    b1, after1 = parse_block(d, after0)
    locs = []
    for i in range(0, len(b1), 89):
        e = b1[i:i+89]
        if len(e) < 89: break
        first, last = struct.unpack_from('<ii', e, 0)
        so, sub, osz, csz = struct.unpack_from('<qqqq', e, 8)
        locs.append({'first_slice': first, 'last_slice': last, 'start_offset': so,
                     'chunk_suboffset': sub, 'original_size': osz,
                     'chunk_compressed_size': csz, 'sha256': e[40:72].hex(), 'flags': e[88]})
    payloads = {}
    pos = d.find(CHUNK_ID)
    base = pos
    while d[pos:pos+4] == CHUNK_ID:
        dec = zlib.decompressobj(15)
        buf = d[pos+4:]
        out = dec.decompress(buf); out += dec.flush()
        consumed = len(buf) - len(dec.unused_data)
        payloads[pos-base] = out
        pos = pos + 4 + consumed
    order = sorted(payloads)
    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    for idx, f in enumerate(E['files']):
        li = f['LocationEntry']
        rec = {'dest': f['DestName'], 'source': f['SourceFilename'], 'location_entry': li}
        if li < 0:
            rec['note'] = 'no stored data'; manifest.append(rec); continue
        L = locs[li]
        src = order.index(L['start_offset'])
        out = bytearray(); need = L['original_size']; sub = L['chunk_suboffset']
        while need > 0:
            take = payloads[order[src]][sub:][:need]
            out += take; need -= len(take); src += 1; sub = 0
        data = bytes(out)
        if L['flags'] & 4:
            data = decode_calls(data)
        name = os.path.basename(f['DestName'].replace('\\', '/')) or f'file{idx}'
        path = os.path.join(out_dir, name)
        open(path, 'wb').write(data)
        ok = hashlib.sha256(data).hexdigest() == L['sha256']
        rec.update({'file': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                    'sha_ok': ok, 'call_optimized': bool(L['flags'] & 4)})
        manifest.append(rec)
    meta = {'installer': os.path.abspath(exe_path), 'installer_sha256': hashlib.sha256(d).hexdigest(),
            'setup_data_version': version, 'compress_method': H['CompressMethod'],
            'chunks': len(payloads), 'files': E['files'], 'header': H,
            'registry': E['registry'], 'run': E['run'], 'types': E['types'],
            'components': E['components'], 'icons': E['icons'], 'manifest': manifest,
            'all_sha_ok': all(m.get('sha_ok') for m in manifest if 'sha_ok' in m)}
    json.dump(meta, open(os.path.join(out_dir, '_installer.json'), 'w'), indent=1)
    bad = [m['dest'] for m in manifest if m.get('sha_ok') is False]
    print(f'{version}: {len(manifest)} file entries, {len(payloads)} chunks, '
          f'{sum(1 for m in manifest if m.get("sha_ok"))} SHA-256 verified, {len(bad)} unverified')
    for b in bad: print('  UNVERIFIED', b)
    return meta


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[0])
        print('usage: extract_inno7_installer.py SETUP.EXE OUTDIR')
        return 2
    meta = extract(argv[1], argv[2] if len(argv) > 2 else 'extracted')
    return 0 if meta['all_sha_ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
