"""Real-artifact regression checks, not ECU or Windows runtime verification."""
import unittest
from pathlib import Path

from audit import audit, require_coverage
from native_axis import inspect_axis
from vendor_artifacts import reason


@unittest.skipUnless(not reason(), reason() or 'vendor installers present')
class InstallerEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = audit(Path(__file__).resolve().parents[2], disassemble=True)['installers']

    def payload(self, installer_index, name):
        matches = [p for p in self.items[installer_index]['payloads']
                   if p['path'].rsplit('/', 1)[-1] == name]
        self.assertEqual(len(matches), 1)
        return matches[0]

    def test_complete_payload_counts(self):
        self.assertEqual([len(i['payloads']) for i in self.items[:4]], [79, 28, 29, 46])

    def test_rexxer_checksum_is_external_not_recovered_algorithm(self):
        imports = self.payload(1, 'PWGChecksum.dll')['managed']['pinvoke']
        for name in ('get_marelli_iaw15M', 'get_marelli_iaw7SM', 'get_KTM', 'get_triumph_all'):
            rows = [r for r in imports if r['method'] == name]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['module'], 'Cktrl.dll')
            self.assertEqual(rows[0]['rva'], 0)
        self.assertFalse(any(p['path'].lower().endswith('/cktrl.dll')
                             for p in self.items[1]['payloads']))

    def test_tunerpro_dlls_have_equal_code_not_equal_files(self):
        for name in ('XDFEditor.dll', 'TPChecksumPlugin.dll'):
            free, rt = self.payload(2, name), self.payload(3, name)
            self.assertNotEqual(free['sha256'], rt['sha256'])
            free_sections = {s['name']: s for s in free['sections']}
            rt_sections = {s['name']: s for s in rt['sections']}
            self.assertEqual(free_sections['.text'], rt_sections['.text'])
            self.assertNotEqual(free_sections['.rdata'], rt_sections['.rdata'])

    def test_ftecu_is_a_download_path(self):
        methods = self.items[4]['managed']['methods']
        strings = [i['operand'] for m in methods for i in m['instructions'] if i['op'] == 'ldstr']
        self.assertIn('https://ftecu.com/Downloads/FlashTune/FTECU Tuning Suite.application', strings)
        calls = [i['operand']['name'] for m in methods for i in m['instructions']
                 if i['op'] in ('call', 'callvirt')]
        self.assertIn('GetManifestAsync', calls)
        self.assertIn('DownloadApplicationAsync', calls)

    def test_ecmspy_status_checks_and_length_adjustment(self):
        method, = [m for m in self.payload(0, 'SerialLibrary.dll')['managed']['methods']
                   if m['method'] == 'SendRequest']
        self.assertEqual(method['token'], '0x06000033')
        instructions = {i['offset']: i for i in method['instructions']}
        for offset, op, value in (
            ('0x02fe', 'ldc.i4.7', None),
            ('0x0444', 'ldc.i4.7', None),
            ('0x066b', 'ldc.i4', 255),
            ('0x069d', 'ldc.i4.6', None),
            ('0x06ab', 'ldc.i4.5', None),
            ('0x06d9', 'ldc.i4.s', 21),
        ):
            self.assertEqual(instructions[offset]['op'], op)
            self.assertEqual(instructions[offset]['operand'], value)

    def method(self, payload, token):
        method, = [m for m in self.payload(0, payload)['managed']['methods']
                   if m['token'] == token]
        return method

    def test_evidence_owners_must_be_present_and_unambiguous(self):
        for observed in ({}, {'owner': 0}, {'owner': 2}):
            with self.subTest(observed=observed), self.assertRaisesRegex(ValueError, 'expected 1'):
                require_coverage({'owner': 1}, observed, 'fixture')
        require_coverage({'overload': 2}, {'overload': 2}, 'fixture')
        with self.assertRaises(ValueError):
            require_coverage({'overload': 2}, {'overload': 1}, 'fixture')

    def test_full_body_provenance_and_exception_regions(self):
        for item in self.items:
            records = [item] if 'managed' in item else item['payloads']
            for record in records:
                for method in record.get('managed', {}).get('methods', []):
                    self.assertRegex(method['body_sha256'], r'^[0-9a-f]{64}$')
                    self.assertGreater(method['code_size'], 0)
                    for region in method['exception_handlers']:
                        self.assertLess(region['try_start'], region['try_end'])
                        self.assertLess(region['handler_start'], region['handler_end'])
                        self.assertLessEqual(region['handler_end'], method['code_size'])
        read = self.method('Eeprom.dll', '0x0600012b')
        self.assertIn('TimeoutException', [r['catch_type']['name']
                                          for r in read['exception_handlers']])

    def test_source_checksum_error_case_mismatch_is_not_hidden(self):
        send = self.method('SerialLibrary.dll', '0x06000033')
        fetch = self.method('Eeprom.dll', '0x0600012b')
        producer = next(i['operand'] for i in send['instructions'] if i['offset'] == '0x0600')
        consumer = next(i['operand'] for i in fetch['instructions'] if i['offset'] == '0x0374')
        self.assertEqual(producer, 'Checksum Error')
        self.assertEqual(consumer, 'Checksum error')
        self.assertNotIn(consumer, producer)  # CLR String.Contains(string) is case-sensitive.
        self.assertEqual(consumer.lower(), producer.lower())

    def test_retry_and_partial_read_publication_anchors(self):
        fetch = self.method('Eeprom.dll', '0x0600012b')
        ins = {i['offset']: i for i in fetch['instructions']}
        # Timeout retry branches to FetchBytes without revisiting set_BytesExpected.
        self.assertEqual(ins['0x0416']['operand'], 0x026b)
        self.assertEqual(ins['0x024f']['operand']['name'], 'set_BytesExpected')
        # Cancellation at final publication bypasses the new EEPROM assignment.
        self.assertEqual(ins['0x0897']['operand'], 0x09d9)
        self.assertEqual(ins['0x08b0']['operand']['name'], '_eeprom')
        builder = self.method('SerialLibrary.dll', '0x06000030')
        bi = {i['offset']: i for i in builder['instructions']}
        self.assertEqual(bi['0x0081']['operand']['name'], '_bytesExpected')
        self.assertEqual(bi['0x00ce']['operand'], 9)
        self.assertEqual(bi['0x00d1']['operand']['name'], '_bytesExpected')


    def test_axis_numeric_accessor_prefers_link_for_type_three(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            strings = {s['va']: s['text'] for s in evidence['writer_strings']}
            self.assertEqual(strings[0x100c5514], 'embedinfo')
            self.assertEqual(strings[0x100c54f4], 'type')
            self.assertEqual(strings[0x100c5534], 'linkobjid')
            self.assertEqual([s['text'] for s in evidence['reader_strings']],
                             ['embedinfo', 'type', 'linkobjid'])
            windows = {w['label']: w for w in evidence['windows']}
            numeric = {i['va']: (i['op'], i['operand'])
                       for i in windows['numeric_accessor']['instructions']}
            self.assertEqual(numeric[0x1009d55e], ('mov', 'eax, dword ptr [edx + 0x5ec]'))
            self.assertEqual(numeric[0x1009d579], ('je', '0x1009d5f0'))
            self.assertEqual(numeric[0x1009d5f0], ('mov', 'ecx, dword ptr [edx + 0x5f0]'))
            self.assertEqual(numeric[0x1009d5fe], ('jne', '0x1009d618'))
            self.assertEqual(numeric[0x1009d60d], ('call', '0x1008ddc0'))
            self.assertEqual(numeric[0x1009d683], ('call', '0x1009caa0'))
            self.assertEqual(evidence['formatting_dispatch_targets'],
                             [0x1009d3ea, 0x1009d4b0, 0x1009d420, 0x1009d470])


    def test_axis_id_resolution_and_missing_link_paths(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            windows = {w['label']: {i['va']: (i['op'], i['operand'])
                                   for i in w['instructions']} for w in evidence['windows']}
            resolver = windows['axis_link_resolver']
            self.assertEqual(resolver[0x10014023], ('mov', 'eax, dword ptr [esi + 0x5f4]'))
            self.assertEqual(resolver[0x1001402b], ('je', '0x10014049'))
            self.assertEqual(resolver[0x10014033], ('je', '0x10014049'))
            self.assertEqual(resolver[0x1001403c], ('push', '1'))
            self.assertEqual(resolver[0x1001403e], ('call', '0x1009a0d0'))
            self.assertEqual(resolver[0x10014043], ('mov', 'dword ptr [esi + 0x5f0], eax'))
            lookup = windows['id_lookup_mode_one']
            self.assertEqual(lookup[0x1009a0f4], ('lea', 'ecx, [esi + 0x26f0]'))
            self.assertEqual(lookup[0x1009a0fa], ('call', '0x1000e350'))
            self.assertEqual(lookup[0x1009a103], ('cmp', 'eax, dword ptr [esi + 0x26f4]'))
            self.assertEqual(lookup[0x1009a10b], ('mov', 'ebp, dword ptr [eax + 0xc]'))
            table = windows['table_axis_resolution']
            for address in (0x1009ea1d, 0x1009ea30):
                self.assertEqual(table[address], ('call', 'dword ptr [eax + 8]'))

    def test_axis_and_parent_resolver_rtti_ownership(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            rtti = {r['label']: r for r in evidence['rtti_vtables']}
            for label, name, method in (
                ('calculated_axis', '.?AVMMAxisCalculated@@', 0x10014020),
                ('function', '.?AVMMXDFFunction@@', 0x100141d0),
                ('table', '.?AVMMXDFTable@@', 0x1009e9e0),
            ):
                self.assertEqual(rtti[label]['decorated_name'], name)
                self.assertEqual(rtti[label]['slots'][2], method)
                self.assertEqual(rtti[label]['locator_fields'][0:3], [0, 0, 0])

    def test_native_labels_reject_unpinned_inputs_before_parsing(self):
        for data in (b'', b'MZ', b'unsupported assembly'):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, 'Unsupported XDFEditor SHA-256'):
                inspect_axis(data)


    def test_id_registration_reuses_existing_slot_and_compares_full_key(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            windows = {w['label']: {i['va']: (i['op'], i['operand'])
                                   for i in w['instructions']} for w in evidence['windows']}
            slot = windows['id_map_slot']
            self.assertEqual(slot[0x100110f1], ('jne', '0x100111ad'))
            self.assertEqual(slot[0x100111ad], ('add', 'eax, 0xc'))
            register = windows['object_registration']
            self.assertEqual(register[0x1009936d], ('je', '0x10099379'))
            self.assertEqual(register[0x1009936f], ('call', '0x1008f180'))
            self.assertEqual(register[0x100993ec], ('call', '0x10011080'))
            self.assertEqual(register[0x100993f1], ('mov', 'dword ptr [eax], esi'))
            find = windows['id_bucket_find']
            self.assertEqual(find[0x1000437f], ('cmp', 'ecx, dword ptr [eax + 8]'))
            self.assertEqual(find[0x10004388], ('mov', 'eax, dword ptr [eax + 4]'))
            self.assertEqual(find[0x1000438b], ('cmp', 'ecx, dword ptr [eax + 8]'))
            self.assertEqual([t['text'] for t in evidence['registration_tags']],
                             ['XDFTABLE', 'XDFFUNCTION'])
            for label, address in (('table_close_registration', 0x100a203e),
                                   ('function_close_registration', 0x100a0e08)):
                self.assertEqual(windows[label][address], ('call', '0x10099350'))

    def test_definition_reset_dispatches_destructors_then_clears_index(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            windows = {w['label']: {i['va']: (i['op'], i['operand'])
                                   for i in w['instructions']} for w in evidence['windows']}
            reset = windows['definition_object_reset']
            self.assertEqual(reset[0x10092adb], ('call', 'dword ptr [eax]'))
            self.assertEqual(reset[0x10092b18], ('lea', 'ecx, [esi + 0x26f0]'))
            self.assertEqual(reset[0x10092b1f], ('jmp', '0x10011000'))
            clear = windows['id_map_clear']
            self.assertEqual(clear[0x1001101d], ('call', '0x10011e10'))
            self.assertEqual(clear[0x10011057], ('mov', 'dword ptr [edi + 8], 0'))


    def test_type_one_falls_through_to_formula_not_linked_object_branch(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            windows = {w['label']: {i['va']: (i['op'], i['operand'])
                                   for i in w['instructions']} for w in evidence['windows']}
            numeric = windows['numeric_accessor']
            for address, expected in (
                (0x1009d564, ('sub', 'eax, 0')),
                (0x1009d567, ('je', '0x1009d673')),
                (0x1009d56d, ('sub', 'eax, 2')),
                (0x1009d570, ('je', '0x1009d622')),
                (0x1009d576, ('sub', 'eax, 1')),
                (0x1009d579, ('je', '0x1009d5f0')),
                (0x1009d59d, ('lea', 'eax, [edx + 0x260]')),
                (0x1009d5c2, ('lea', 'ecx, [edx + 0x280]')),
                (0x1009d5e1, ('call', '0x1008b0e0')),
            ):
                self.assertEqual(numeric[address], expected)
            self.assertEqual(evidence['formula_default']['text'], 'X')
            initial = windows['axis_formula_initialisation']
            self.assertEqual(initial[0x1009c45f], ('call', '0x1008bf20'))

    def test_formula_guard_and_variable_read_paths_are_retained(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            windows = {w['label']: {i['va']: (i['op'], i['operand'])
                                   for i in w['instructions']} for w in evidence['windows']}
            evaluate = windows['math_evaluation']
            self.assertEqual(evaluate[0x1008b1c3], ('je', '0x1008b37a'))
            self.assertEqual(evaluate[0x1008b37e], ('mov', 'dword ptr [eax], 3'))
            self.assertEqual(evaluate[0x1008b384], ('mov', 'dword ptr [eax + 4], 0x80004005'))
            self.assertEqual(evaluate[0x1008b2f2], ('call', '0x10094fa0'))
            self.assertEqual(evaluate[0x1008b360], ('call', '0x10033d10'))
            self.assertEqual(evaluate[0x1008b3bb], ('btr', 'eax, esi'))
            self.assertEqual(windows['variable_data_read'][0x100950b8], ('call', '0x10031ad0'))



    def test_float_startbit_and_bounded_read_anchors(self):
        for installer in (2, 3):
            evidence = self.payload(installer, 'XDFEditor.dll')['axis_evidence']
            windows = {w['label']: {i['va']: (i['op'], i['operand'])
                                   for i in w['instructions']} for w in evidence['windows']}
            self.assertEqual(evidence['unsigned_conversion_bias'], [0.0, 4294967296.0])
            for label, address, expected in (
                ('raw_numeric_conversion', 0x10031af4, ('test', 'dword ptr [edi], 0x10000')),
                ('raw_numeric_conversion', 0x10031b08, ('cvtps2pd', 'xmm0, xmm0')),
                ('raw_numeric_conversion', 0x10031b2d, ('shr', 'edx, cl')),
                ('raw_storage_read', 0x10031bc8, ('mov', 'dword ptr [esp + 0x10], 0')),
                ('raw_storage_read', 0x10031c09, ('cmp', 'esi, 4')),
                ('raw_storage_read', 0x10031c21, ('call', '0x100319a0')),
                ('raw_storage_read', 0x10031c5f, ('call', '0x10030080')),
            ):
                self.assertEqual(windows[label][address], expected)


    def test_15m_selector_and_native_argument_contract(self):
        managed = self.payload(1, 'PWGChecksum.dll')['managed']
        method, = [m for m in managed['methods'] if m['method'] == 'CalcolaChecksum']
        self.assertEqual(method['signature_hex'], '200508081d051d050802')
        self.assertEqual([p['name'] for p in method['parameters']],
                         ['Formula', 'Mod', 'Ori', 'Length', 'RequestModify'])
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x000c']['op'], 'ldarg.1')
        self.assertEqual(code['0x000d']['op'], 'switch')
        self.assertEqual(code['0x000d']['operand'][3], 0x019a)
        self.assertEqual([code[f'0x{x:04x}']['op'] for x in (0x19a, 0x19b, 0x19d, 0x19f)],
                         ['ldarg.2', 'ldarg.s', 'ldarg.s', 'call'])
        self.assertEqual(code['0x019f']['operand']['name'], 'get_marelli_iaw15M')
        self.assertEqual(code['0x06a9']['op'], 'ldc.i4.m1')
        native, = [i for i in managed['pinvoke'] if i['method'] == 'get_marelli_iaw15M']
        self.assertEqual(native['signature_hex'], '0003081d050802')
        self.assertEqual(native['module'], 'Cktrl.dll')
        self.assertTrue(native['stdcall'])
        self.assertEqual(native['rva'], 0)

    def test_rexxer_dependency_download_and_publish_boundary(self):
        managed = self.payload(1, 'PWGResources.dll')['managed']
        methods = {m['method']: {i['offset']: i for i in m['instructions']}
                   for m in managed['methods']}
        download = methods['DownloadDLLs']
        for address, value in (('0x0023', 'PWG3dll'), ('0x008d', 'PWGChecksum.dll'),
                               ('0x00a0', 'Cktrl.dll')):
            self.assertEqual(download[address]['operand'], value)
        self.assertEqual(download['0x0120']['operand']['name'], 'DownloadFile')
        self.assertEqual(download['0x0151']['operand']['name'], 'WriteAllBytes')
        correction = methods['ChecksumCorrection']
        self.assertEqual(correction['0x0017']['operand'], '\\DLL\\')
        self.assertEqual(correction['0x0043']['operand']['name'], 'CalcolaChecksum')
        self.assertEqual(correction['0x004a']['op'], 'ble.s')
        self.assertEqual(correction['0x004a']['operand'], 0x54)
        self.assertEqual(correction['0x0053']['op'], 'stind.ref')
        wrapper = self.payload(1, 'PWGChecksum.dll')['managed']
        path, = [m for m in wrapper['methods'] if m['method'] == 'SetDLLPath']
        self.assertEqual(len(path['exception_handlers']), 1)
        self.assertEqual(path['instructions'][1]['operand']['name'], 'SetDLLPath_DS')


    def test_buell_geometry_reads_declared_pages_into_indexed_array(self):
        evidence = self.payload(0, 'Eeprom.dll')['managed']
        method, = [m for m in evidence['methods'] if m['type'] == 'Ecm'
                   and m['method'] == 'ReadDatabase' and m['token'] == '0x060000fd']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x0586']['operand'], 'pages')
        self.assertEqual(code['0x059a']['operand']['name'], '_numPages')
        self.assertEqual(code['0x068b']['operand']['name'], '_pageSizes')
        self.assertEqual(code['0x070b']['operand'], 'page')
        self.assertEqual(code['0x0721']['operand'], 'size')
        self.assertEqual(code['0x0735']['op'], 'stelem.i4')

    def test_buell_backup_minute_name_and_nonexclusive_open_are_retained(self):
        methods = self.payload(0, 'Eeprom.dll')['managed']['methods']
        backup, = [m for m in methods if m['method'] == 'BackupFetchedEeprom']
        code = {i['offset']: i for i in backup['instructions']}
        self.assertEqual(code['0x004a']['operand'], 'yyyyMMdd-HHmm')
        self.assertEqual(code['0x008e']['operand']['name'], 'WriteFile')
        opened, = [m for m in methods if m['token'] == '0x06000021']
        code = {i['offset']: i for i in opened['instructions']}
        self.assertEqual([code[f'0x{i:04x}']['op'] for i in (0x20, 0x21, 0x22)],
                         ['ldc.i4.4', 'ldc.i4.3', 'ldc.i4.0'])
        self.assertEqual(code['0x0023']['operand']['name'], 'Open')
        written, = [m for m in methods if m['method'] == 'WriteBinary']
        code = {i['offset']: i for i in written['instructions']}
        self.assertEqual(code['0x008c']['operand']['name'], 'Write')
        self.assertEqual(code['0x00f8']['operand']['name'], 'Close')


    def test_buell_identity_request_template_and_fixed_name_slices(self):
        serial = self.payload(0, 'SerialLibrary.dll')['managed']
        template, = serial['static_data']
        self.assertEqual(template['field_token'], '0x04000024')
        self.assertEqual(template['hex'], '01004202ff025603e8')
        method, = [m for m in serial['methods'] if m['method'] == 'FetchEcmType']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x001f']['operand']['token'], '0x04000024')
        self.assertEqual(code['0x0082']['operand'], 26)
        ecm = self.payload(0, 'Eeprom.dll')['managed']
        method, = [m for m in ecm['methods'] if m['method'] == 'FetchEcmType']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x00cb']['op'], 'ldc.i4.7')
        self.assertEqual(code['0x00fb']['operand'], 12)
        self.assertEqual(code['0x010e']['op'], 'ldc.i4.7')
        self.assertEqual(code['0x013e']['operand'], 15)
        self.assertEqual(code['0x017b']['operand'], 'ddfi')
        self.assertEqual(code['0x0180']['operand']['name'], 'QueryString')

    def test_unsupported_reader_extra_buffer_index_equals_allocation_length(self):
        methods = self.payload(0, 'Eeprom.dll')['managed']['methods']
        method, = [m for m in methods if m['method'] == 'FetchUnsupportedEeprom']
        code = {i['offset']: i for i in method['instructions']}
        # Both expressions are xsize - size; this is IL evidence, not vendor execution.
        for start in (0x00d1, 0x0451):
            self.assertEqual(code[f'0x{start:04x}']['operand'], 'local(0x0005)')
            self.assertEqual(code[f'0x{start + 2:04x}']['operand'], 'local(0x0004)')
            self.assertEqual(code[f'0x{start + 4:04x}']['op'], 'sub')
        self.assertEqual(code['0x00d6']['op'], 'newarr')
        self.assertEqual(code['0x00db']['operand'], 'local(0x000D)')
        self.assertEqual(code['0x0456']['operand'], 'local(0x000A)')
        self.assertEqual(code['0x05b6']['operand'], 'local(0x000D)')
        self.assertEqual(code['0x05b8']['operand'], 'local(0x000A)')
        self.assertEqual(code['0x05c8']['op'], 'stelem.i1')
        self.assertEqual(code['0x05d6']['operand'], 'local(0x000A)')
        # No intervening assignment repairs A before the first successful store.
        self.assertFalse(any(i['op'].startswith('stloc') and i['operand'] == 'local(0x000A)'
                             for i in method['instructions']
                             if 0x0456 < int(i['offset'], 16) < 0x05c8))

    def test_unsupported_publication_uses_template_array_lengths(self):
        methods = self.payload(0, 'Eeprom.dll')['managed']['methods']
        method, = [m for m in methods if m['method'] == 'FetchUnsupportedEeprom']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x0057']['op'], 'ldarg.1')
        self.assertEqual(code['0x0073']['operand'], 'size')
        self.assertEqual(code['0x008d']['operand'], 'xsize')
        self.assertEqual(code['0x01e6']['operand'], 21)
        self.assertEqual(code['0x06b1']['operand'], 'local(0x000C)')
        self.assertEqual(code['0x06b3']['op'], 'ldlen')
        self.assertEqual(code['0x06b9']['operand'], 'local(0x000D)')
        self.assertEqual(code['0x06bb']['op'], 'ldlen')
        self.assertEqual(code['0x06c3']['operand']['name'], '_eeprom')
        self.assertFalse(any(i['op'].startswith('b') for i in method['instructions']
                             if 0x069c < int(i['offset'], 16) < 0x06c3))


    def test_unsupported_ui_saves_after_void_return_without_freshness_gate(self):
        methods = self.payload(0, 'ecmspy_mono.exe')['managed']['methods']
        method, = methods
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x0040']['operand']['name'], 'get_LinkedName')
        self.assertEqual(code['0x0045']['operand']['name'], 'FetchUnsupportedEeprom')
        self.assertEqual(code['0x004a']['op'], 'leave')
        self.assertEqual(code['0x004a']['operand'], 0x96)
        self.assertEqual(code['0x009d']['operand']['name'], 'WriteFile')
        self.assertFalse(any(i['op'].startswith('b') for i in method['instructions']
                             if 0x96 <= int(i['offset'], 16) < 0x9d))
        underlying = self.payload(0, 'Eeprom.dll')['managed']['methods']
        fetch, = [m for m in underlying if m['method'] == 'FetchUnsupportedEeprom']
        code = {i['offset']: i for i in fetch['instructions']}
        self.assertEqual(code['0x0136']['operand']['name'], '_stopped')
        self.assertEqual(code['0x014a']['op'], 'ret')
        self.assertEqual(code['0x0431']['operand']['name'], '_stopped')
        self.assertEqual(code['0x0445']['op'], 'ret')


    def test_buell_verification_failure_can_reach_success_message(self):
        methods = self.payload(0, 'Eeprom.dll')['managed']['methods']
        method, = [m for m in methods if m['method'] == 'BurnDiffs']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x00fb']['operand']['name'], 'BurnByte')
        self.assertEqual(code['0x0102']['operand']['name'], 'FetchByte')
        self.assertEqual(code['0x0107']['op'], 'beq')
        self.assertEqual(code['0x0107']['operand'], 0x122)
        self.assertEqual(code['0x011d']['op'], 'leave')
        self.assertEqual(code['0x011d']['operand'], 0x216)
        self.assertEqual(code['0x0325']['operand'], 0x340)
        self.assertEqual(code['0x033b']['op'], 'leave')
        self.assertEqual(code['0x033b']['operand'], 0x440)
        self.assertEqual(code['0x044f']['operand'], 'INFO: Successfully burnt EEPROM changes into ECM\n')
        self.assertFalse(any(i['op'].startswith('b') for i in method['instructions']
                             if 0x440 <= int(i['offset'], 16) < 0x44f))

    def test_buell_byte_burn_returns_requested_value_not_a_checksum(self):
        methods = self.payload(0, 'Eeprom.dll')['managed']['methods']
        method, = [m for m in methods if m['token'] == '0x06000123']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x00b1']['operand']['name'], 'SendBytes')
        self.assertEqual(code['0x00b6']['op'], 'pop')
        self.assertEqual(code['0x0127']['op'], 'ldarg.2')
        self.assertEqual(code['0x0128']['op'], 'ret')


    def test_buell_send_path_transport_xor_and_payload_limit(self):
        methods = self.payload(0, 'SerialLibrary.dll')['managed']['methods']
        method, = [m for m in methods if m['token'] == '0x06000032']
        code = {i['offset']: i for i in method['instructions']}
        self.assertEqual(code['0x0063']['operand'], 16)
        self.assertEqual(code['0x017a']['op'], 'xor')
        self.assertEqual(code['0x01a5']['operand'], 9)
        self.assertEqual(code['0x01bd']['operand']['name'], 'SendRequest')

    def test_binary_import_discards_actual_read_count(self):
        method = self.method('Eeprom.dll', '0x06000023')
        ins = {i['offset']: i for i in method['instructions']}
        self.assertEqual(ins['0x009f']['op'], 'newarr')
        self.assertEqual(ins['0x00cc']['operand']['name'], 'Read')
        self.assertEqual(ins['0x00d1']['op'], 'pop')
        self.assertEqual(ins['0x00d2']['operand'], 0x0148)
        read = self.method('Eeprom.dll', '0x060000fe')
        ri = {i['offset']: i for i in read['instructions']}
        self.assertEqual(ri['0x00c5']['operand']['name'], 'ReadBinary')
        self.assertEqual(ri['0x00cb']['op'], 'ldc.i4.1')
        self.assertEqual(ri['0x00cc']['operand']['name'], '_fromFile')

    def test_text_import_narrows_parsed_integer_without_range_guard(self):
        method = self.method('Eeprom.dll', '0x06000024')
        ins = {i['offset']: i for i in method['instructions']}
        self.assertEqual(ins['0x027a']['operand'], 515)
        self.assertEqual(ins['0x027f']['operand']['name'], 'Parse')
        self.assertEqual(ins['0x0290']['op'], 'ldloc.1')
        self.assertEqual(ins['0x0291']['op'], 'conv.u1')
        self.assertEqual(ins['0x0292']['op'], 'stelem.i1')


    def test_primary_map_recomputes_elements_and_preserves_row_skip(self):
        method = self.method('Eeprom.dll', '0x06000092')
        ins = {i['offset']: i for i in method['instructions']}
        self.assertEqual(ins['0x0589']['operand']['name'], '_rows')
        self.assertEqual(ins['0x058f']['operand']['name'], '_columns')
        self.assertEqual(ins['0x0594']['op'], 'mul')
        self.assertEqual(ins['0x0595']['operand']['name'], '_elements')
        self.assertEqual(ins['0x075a']['operand']['name'], 'Copy')
        self.assertEqual(ins['0x07f1']['operand']['name'], '_columns')
        self.assertEqual(ins['0x07f7']['operand']['name'], '_skip')
        self.assertEqual(ins['0x07fc']['op'], 'add')
        self.assertEqual(ins['0x07fd']['op'], 'add')
        self.assertEqual(ins['0x0805']['operand']['name'], '_rows')

    def test_primary_map_word_axis_is_unsigned_little_endian(self):
        method = self.method('Eeprom.dll', '0x06000092')
        ins = {i['offset']: i for i in method['instructions']}
        for offset in ('0x03bc', '0x03da'):
            self.assertEqual(ins[offset]['op'], 'ldelem.u1')
        self.assertEqual(ins['0x03db']['operand'], 256)
        self.assertEqual(ins['0x03e0']['op'], 'mul')
        self.assertEqual(ins['0x03e1']['op'], 'add')
        self.assertEqual(ins['0x0472']['op'], 'ble')
        self.assertEqual(ins['0x0484']['operand']['name'], '_reverseX')
        self.assertEqual(ins['0x0262']['operand']['name'], '_reverseY')

    def test_mapfile_overload_uses_row_count_for_x_endpoint(self):
        method = self.method('Eeprom.dll', '0x06000094')
        ins = {i['offset']: i for i in method['instructions']}
        self.assertEqual(ins['0x0259']['operand']['name'], '_xAxis')
        self.assertEqual(ins['0x025f']['operand']['name'], '_rows')
        self.assertEqual(ins['0x0264']['op'], 'ldc.i4.1')
        self.assertEqual(ins['0x0265']['op'], 'sub')
        self.assertEqual(ins['0x0266']['op'], 'ldelem.i4')


if __name__ == '__main__':
    unittest.main()
