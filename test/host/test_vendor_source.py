#!/usr/bin/env python3
"""Verify the complete pinned vendor engine and the bounded build adaptations."""
from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parents[2]
manifest = json.loads((root / 'vendor-metalio.json').read_text())
assert manifest['commit'] == '76d3793abf81f0bf9a7c1818495cd76d7679314f'
assert len(manifest['files']) == 81
assert manifest['waveform_commit'] == '8c3359f45a3ce88080d84ea584dce69afa112ff4'
assert sum(e.get('commit') == manifest['waveform_commit'] for e in manifest['files']) == 19
assert hashlib.sha256((root / 'library.json').read_bytes()).hexdigest() == manifest['library_json_sha256']
assert {p.relative_to(root / 'src').as_posix() for p in (root / 'src').rglob('*') if p.is_file()} == {e['destination'] for e in manifest['files']}
for entry in manifest['files']:
    data = (root / 'src' / entry['destination']).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry['installed_sha256'], entry['destination']

renderer = (root / 'src/output_lcd/render_lcd.c').read_text()
assert 'prepare_context_for_next_frame' in renderer and 'start_scan' in renderer
assert 'static int s_prefill_lines = 192;' in renderer
assert '#define EPD_MIN_PHASE_US 12000' in renderer
bridge = (root.parent / 'FreeInkDisplay/src/driver/EpdiyDriver.cpp').read_text()
for removed in ('g_powerOffTimer', 'setVcomActive(', 'my_waveform_matrix(', 'epd_push_pixels(', 'epd_set_leading_skip('):
    assert removed not in bridge, removed
assert 'EPD_LUT_64K' in bridge and 'Fast-DU20Clean' in bridge
assert 'my_waveform_conditioned_du()' in bridge
assert 'my_waveform_fast_paper_finish()' in bridge
assert 'my_waveform_strong_du()' not in bridge
assert 'epd_hl_update_screen_full(&g_hl,MODE_DU,25)' in bridge
assert 'my_waveform_fast_du()' not in bridge
print('81 pinned vendor files verified; vendor scheduler/queues and LUT path active; Fast-only unchanged-white control selected; AA reference and local-timer exclusions retained')
