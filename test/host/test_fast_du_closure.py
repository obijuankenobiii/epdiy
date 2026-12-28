#!/usr/bin/env python3
"""Check the real fast DU table closes before return, including with trimming."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
waveform = (root / 'src/waveforms/my_waveform.c').read_text()
du_header = (root / 'src/waveforms/my_waveform_du.h').read_text()
renderer = (root / 'src/render.c').read_text()
header = (root / 'src/epdiy.h').read_text()


def function(source, signature):
    start = source.index(signature)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end] + '\n'


start = waveform.index('static uint8_t s_short_du_data')
end = waveform.index('// Binary page navigation:', start)
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "epd_internals.h"
'''
code += header[header.index('typedef struct {'):header.index('} EpdRect;') + len('} EpdRect;')]
start_mode = header.index('enum EpdDrawMode {')
code += header[start_mode:header.index('};', start_mode) + 2]
code += r'''
static const EpdWaveformTempInterval my_waveform_intervals[] = {{0,50}};
#define MY_FULL_DU_FRAMES 20
static uint8_t s_present[256], s_first_active[256], s_last_active[256];
static const uint8_t* s_present_for;
'''
du_start = du_header.index('const uint8_t my_du_25_0_data')
du_end = du_header.index('};', du_start) + 2
code += du_header[du_start:du_end] + '\n'
code += function(waveform, 'static inline void lut_or(')
code += function(waveform, 'static inline int lut_get(')
code += waveform[start:end]
code += function(waveform, 'static void short_du_build(void) {')
code += function(waveform, 'static void strong_du_build(void) {')
code += function(renderer, 'static void build_first_active(')
code += function(renderer, 'static int leading_skip_frames(')
code += function(renderer, 'static int trailing_skip_frames(')
code += r'''
int main(void) {
    short_du_build();
    strong_du_build();
    const EpdWaveformPhases* phases = my_waveform_fast_du_clean()->mode_data[0]->range_data[0];
    assert(phases->phases == 26);
    // Changed pixels keep 13 black scans or the complete vendor white erase
    // plus six white tail scans. The final phase is neutral, so there is no
    // second cleanup refresh.
    for (int to=0; to<16; ++to) for (int from=0; from<16; ++from) {
        for (int f=0; f<26; ++f) {
            int expected=0;
            if (to!=from && to<8 && f < 13) expected=1;
            if (to!=from && to>=8 && f<20) expected=lut_get(my_du_25_0_data,f,15,from);
            if (to!=from && to>=8 && f>=18 && f<24) expected=2;
            if (to==0 && from==0 && f>=10 && f<14) expected=1;
            if (to==15 && from==15 && f>=20 && f<24) expected=2;
            assert(lut_get(s_fast_du_clean_data,f,to,from)==expected);
        }
        assert(lut_get(s_fast_du_clean_data,phases->phases-1,to,from)==0);
        // The independent short profile is unaffected by restoring cleanup.
        for (int f=0; f<8; ++f) {
            int expected=0;
            if (to!=from && f<(to<8 ? 7 : 8)) expected=to<8 ? 1 : 2;
            if (to==0 && from==0 && f>=4) expected=1;
            assert(lut_get(s_short_du_data,f,to,from)==expected);
        }
        // Exercise the actual leading/trailing optimizer for each transition,
        // both when unchanged pixels are included and when they are masked.
        for (int skip=0; skip<2; ++skip) {
            const uint8_t pair=(to<<4)|from;
            enum EpdDrawMode mode=MODE_DU | (skip ? MODE_SKIP_UNCHANGED : 0);
            int first=leading_skip_frames(phases,&pair,(EpdRect){0,0,1,1},mode);
            int tail=trailing_skip_frames(phases,mode);
            assert(first < phases->phases-tail);
            assert(lut_get(s_fast_du_clean_data,phases->phases-tail-1,to,from)==0);
        }
    }
    puts("Fast DU clean: vendor white erase plus six-phase white tail; final neutral survives; short profile unchanged");
}
'''
with tempfile.TemporaryDirectory(prefix='epdiy-du-closure-') as tmp:
    path = Path(tmp)
    (path / 'test.c').write_text(code)
    subprocess.run([
        'cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
        '-fsanitize=address,undefined', '-I' + str(root / 'src'),
        str(path / 'test.c'), '-o', str(path / 'test'),
    ], check=True)
    subprocess.run([str(path / 'test')], check=True)
