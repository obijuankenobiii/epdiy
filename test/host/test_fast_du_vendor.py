#!/usr/bin/env python3
"""Check original vendor Fast transitions, neutral closing phases and unchanged AA."""
from pathlib import Path
import subprocess
import tempfile
root=Path(__file__).resolve().parents[2]
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "waveforms/my_waveform.h"
extern const uint8_t my_du_25_0_data[20][16][4];
static const EpdWaveformPhases* mode(const EpdWaveform* wave,int type) {
    for(int i=0;i<wave->num_modes;++i)
        if(wave->mode_data[i]->type==type)return wave->mode_data[i]->range_data[0];
    return NULL;
}
static int action(const EpdWaveformPhases* p,int frame,int to,int old) {
    return (p->luts[(frame*16+to)*4+old/4]>>(6-2*(old&3)))&3;
}
int main(void) {
    const EpdWaveform* wave=my_waveform_vendor_du();
    my_waveform_init();
    const EpdWaveformPhases* p=mode(wave,1);
    assert(wave->num_modes==1 && p && p->phases==20 && !mode(wave,2) && !mode(wave,5));
    assert(my_waveform_vendor_du()==wave);
    // Every action must be the original table, without endpoint conditioning.
    assert(p->luts == (const uint8_t*)my_du_25_0_data);
    for(int to=0;to<16;++to)for(int old=0;old<16;++old)for(int f=0;f<20;++f) {
        const int expected=(my_du_25_0_data[f][to][old/4]>>(6-2*(old&3)))&3;
        assert(action(p,f,to,old)==expected);
        if(f>=18)assert(action(p,f,to,old)==0);
    }
    for(int f=0;f<20;++f) {
        assert(action(p,f,15,15)==0 && action(p,f,0,0)==0);
    }
    // Actual B/W transitions still drive each endpoint, including gray sources.
    for(int old=0;old<16;++old) {
        int white=0,black=0;
        for(int f=0;f<20;++f) {
            white+=action(p,f,15,old)==2;
            black+=action(p,f,0,old)==1;
        }
        assert((old==15)==(white==0));
        assert((old==0)==(black==0));
    }
    assert(mode(&MY_WAVEFORM,1)->phases==20);
    assert(mode(&MY_WAVEFORM,2)->phases==48 && mode(&MY_WAVEFORM,5)->phases==48);
    const int wipe[]={45,39,34};
    for(int speed=0;speed<3;++speed)assert(mode(my_waveform_wipe_gl(speed),5)->phases==wipe[speed]);
    puts("Original vendor DU: all 256 transitions/20 phases match; unchanged endpoints and closing phases neutral; GC/GL unchanged; animation profile lengths verified");
}
'''
with tempfile.TemporaryDirectory(prefix='fast-du-vendor-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('#include <stdlib.h>\n#define MALLOC_CAP_SPIRAM 1\n#define MALLOC_CAP_8BIT 2\nstatic inline void* heap_caps_malloc(size_t n,int caps){(void)caps;return malloc(n);}\n')
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-Wno-pointer-type-mismatch','-Wno-unused-const-variable',
                    '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                    str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                    '-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
