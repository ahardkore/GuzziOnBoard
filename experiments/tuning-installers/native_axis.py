"""Narrow, reproducible x86 windows; labels describe observations, not symbols.

No sweeping negative claim is made from linear disassembly. Fixed ranges begin
at verified instruction boundaries and are pinned by the parent payload hash.
"""
import hashlib
import struct

import capstone
import pefile

# The addresses below are version-specific evidence, not a generic PE analyzer.
SUPPORTED_SHA256 = frozenset({
    '50750b91ddf0cc148160c0e2fcda0d5dd543901e20454cbaa3817397f3dcade2',
    'b414b999a9b3c2ba784e6e9783a086317224d115c8a0ab3c0a9d96eb067c87c9',
})
RTTI_VTABLES = {
    'calculated_axis': (0xc7bb8, 5),
    'function': (0xc7c00, 5),
    'table': (0xc7c30, 5),
}

WINDOWS = {
    'id_bucket_find': (0x4350, 0x43b2),
    'id_map_slot': (0x11080, 0x111c4),
    'object_registration': (0x99350, 0x99410),
    'table_close_registration': (0xa200f, 0xa2043),
    'function_close_registration': (0xa0dd9, 0xa0e0d),
    'definition_object_reset': (0x92ab0, 0x92b24),
    'id_map_clear': (0x11000, 0x1107b),
    'axis_link_resolver': (0x14020, 0x14065),
    'id_lookup_mode_one': (0x9a0d0, 0x9a117),
    'id_map_lookup': (0xe350, 0xe3b3),
    'function_axis_resolution': (0x141d0, 0x141ff),
    'table_axis_resolution': (0x9e9e0, 0x9ea39),
    'object_list_resolution': (0x96b98, 0x96bd4),
    'embedinfo_attribute_reader': (0xa1833, 0xa18de),
    'embedinfo_attribute_writer': (0x9bb50, 0x9bbc3),
    'axis_formula_initialisation': (0x9c381, 0x9c464),
    'math_evaluation': (0x8b0e0, 0x8b3ce),
    'variable_data_read': (0x94fa0, 0x950cf),
    'storage_element_offset': (0x319a0, 0x31a84),
    'raw_numeric_conversion': (0x31ad0, 0x31b75),
    'raw_storage_read': (0x31bc0, 0x31c71),
    'storage_descriptor_defaults': (0x31c80, 0x31cb8),
    'numeric_accessor': (0x9d510, 0x9d698),
    'formatting_dispatch': (0x9d3b0, 0x9d4f5),
}


def inspect_axis(data):
    if hashlib.sha256(data).hexdigest() not in SUPPORTED_SHA256:
        raise ValueError('Unsupported XDFEditor SHA-256: refusing version-specific axis labels')
    pe = pefile.PE(data=data)
    try:
        base = pe.OPTIONAL_HEADER.ImageBase
        if base != 0x10000000 or pe.FILE_HEADER.Machine != 0x14c:
            raise ValueError('Axis evidence requires the pinned x86 XDFEditor layout')
        decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        windows = []
        for label, (start, end) in WINDOWS.items():
            raw = pe.get_data(start, end - start)
            instructions = list(decoder.disasm(raw, base + start))
            if sum(i.size for i in instructions) != end - start:
                raise ValueError(f'{label}: incomplete instruction coverage')
            windows.append({'label': label, 'start_rva': start, 'end_rva': end,
                            'sha256': hashlib.sha256(raw).hexdigest(),
                            'instructions': [{'va': i.address, 'op': i.mnemonic,
                                              'operand': i.op_str} for i in instructions]})
        rtti = []
        for label, (rva, count) in RTTI_VTABLES.items():
            locator_va, = struct.unpack('<I', pe.get_data(rva - 4, 4))
            locator = struct.unpack('<5I', pe.get_data(locator_va - base, 20))
            type_va = locator[3]
            rtti.append({'label': label, 'vtable_va': base + rva,
                         'locator_va': locator_va, 'locator_fields': list(locator),
                         'type_descriptor_va': type_va,
                         'decorated_name': pe.get_string_at_rva(type_va - base + 8).decode('ascii'),
                         'slots': list(struct.unpack(f'<{count}I', pe.get_data(rva, count * 4)))})
        return {'image_base': base, 'windows': windows, 'rtti_vtables': rtti,
                'formatting_dispatch_targets': list(struct.unpack('<4I', pe.get_data(0x9d4f8, 16))),
                'reader_strings': [
                    {'va': va, 'text': pe.get_data(va - base, 64).decode('utf-16-le').split('\0', 1)[0]}
                    for va in (0x100c667c, 0x100c6644, 0x100c6650)
                ],
                'unsigned_conversion_bias': list(struct.unpack('<2d', pe.get_data(0xc8030, 16))),
                'formula_default': {'va': 0x100c5474,
                                    'text': pe.get_string_at_rva(0xc5474).decode('ascii')},
                'registration_tags': [
                    {'va': va, 'text': pe.get_data(va - base, 64).decode('utf-16-le').split('\0', 1)[0]}
                    for va in (0x100c67b8, 0x100c6a24)
                ],
                'writer_strings': [
                    {'va': va, 'text': pe.get_string_at_rva(va - base).decode('ascii')}
                    for va in (0x100c5514, 0x100c54f4, 0x100c5534)
                ]}
    finally:
        pe.close()
