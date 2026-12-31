#!/usr/bin/env python3
"""Isolate repeated white drive without changing other cleanup or AA tables."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
code = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "waveforms/my_waveform.h"
int fail_alloc,allocations;
static const EpdWaveformPhases* du(const EpdWaveform* w) {
    assert(w && w->num_modes==1 && w->mode_data[0]->type==1);
    return w->mode_data[0]->range_data[0];
}
static int action(const EpdWaveformPhases* p,int f,int to,int old) {
    return (p->luts[(f*16+to)*4+old/4]>>(6-2*(old&3)))&3;
}
int main(void) {
    const EpdWaveform* reference=my_waveform_conditioned_du();
    const EpdWaveformPhases* original=du(reference);
    uint8_t frozen[20*64];memcpy(frozen,original->luts,sizeof(frozen));
    fail_alloc=1;int before=allocations;
    assert(my_waveform_fast_paper_finish()==reference);
    fail_alloc=0;
    const EpdWaveform* control=my_waveform_fast_paper_finish();
    const EpdWaveformPhases* p=du(control);
    assert(p->phases==20 && !p->phase_times);
    for(int f=0;f<20;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old) {
        int expected=action(original,f,to,old);
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
        if(to==15 && old==15)expected=f>=12 && f<=18 && !(f&1)?2:0;
#endif
        assert(action(p,f,to,old)==expected);
    }
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
    assert(control!=reference && allocations==before+2);
#else
    assert(control==reference && allocations==before);
#endif
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
    int pulses=0;
    for(int f=0;f<20;++f)pulses+=action(p,f,15,15)==2;
    assert(pulses==4 && action(p,19,15,15)==0);
#endif
    before=allocations;
    assert(my_waveform_fast_paper_finish()==control && allocations==before);
    assert(!memcmp(frozen,original->luts,sizeof(frozen)));
    my_waveform_init();
    for(int speed=0;speed<3;++speed)assert(my_waveform_wipe_gl(speed));
    assert(my_waveform_text_aa_none());
    assert(!memcmp(frozen,original->luts,sizeof(frozen)));
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
    puts("Metalio Fast paper finish: four white pulses; all other 255 transitions/20 phases preserved; immutable AA reference, cached PSRAM and allocation-failure fallback");
#else
    puts("Other boards: exact original profile, no additional allocation");
#endif
}
'''
with tempfile.TemporaryDirectory(prefix='fast-white-repeat-') as directory:
    path = Path(directory)
    (path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('''#include <stdlib.h>
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
extern int fail_alloc,allocations;
static inline void* heap_caps_malloc(size_t n,int caps){(void)caps;++allocations;return fail_alloc?NULL:malloc(n);}
''')
    for metalio in (0, 1):
        binary = path/f'test-{metalio}'
        subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror',
                        '-fsanitize=address,undefined','-Wno-pointer-type-mismatch',
                        '-Wno-unused-const-variable',f'-DFREEINK_DEVICE_METALIO_EINK4_PLUS={metalio}',
                        '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                        str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                        '-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)
