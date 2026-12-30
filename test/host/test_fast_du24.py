#!/usr/bin/env python3
"""Verify the real 24-phase Fast profile and preservation of vendor profiles."""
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
static const EpdWaveformPhases* mode(const EpdWaveform* wave,int type) {
    for(int i=0;i<wave->num_modes;++i)
        if(wave->mode_data[i]->type==type)return wave->mode_data[i]->range_data[0];
    return NULL;
}
static int action(const EpdWaveformPhases* phases,int frame,int to,int old) {
    return (phases->luts[(frame*16+to)*4+old/4]>>(6-2*(old&3)))&3;
}
int main(void) {
    const EpdWaveform* strong=my_waveform_strong_du();
    my_waveform_init();
    const EpdWaveformPhases* du=mode(my_waveform_vendor_du(),1),*extended=mode(strong,1);
    assert(strong->num_modes==1 && extended && extended->phases==24 && du->phases==20);
    assert(!mode(strong,2) && !mode(strong,5) && my_waveform_strong_du()==strong);
    assert(memcmp(extended->luts,du->luts,18*64)==0);
    assert(memcmp(extended->luts+22*64,du->luts+18*64,2*64)==0);
    for(int to=0;to<16;++to)for(int old=0;old<16;++old)for(int f=0;f<24;++f) {
        const int original=f<18?f:f<22?17:f-4;
        assert(action(extended,f,to,old)==action(du,original,to,old));
    }
    int toward_black=0,toward_white=0;
    for(int f=0;f<24;++f) {
        toward_black+=action(extended,f,0,15)==1;
        toward_white+=action(extended,f,15,0)==2;
    }
    assert(toward_black==22 && toward_white==22);
    // Extra drive reaches every changed gray-to-endpoint transition, while
    // unchanged pixels and the final two phases receive no added bias.
    for(int old=0;old<16;++old)for(int to=0;to<=15;to+=15) {
        int base=0,boosted=0;
        for(int f=0;f<20;++f)base+=action(du,f,to,old)!=0;
        for(int f=0;f<24;++f)boosted+=action(extended,f,to,old)!=0;
        assert(boosted==base+(old==to?0:4));
    }
    for(int f=0;f<24;++f)
        assert(action(extended,f,0,0)==0 && action(extended,f,15,15)==0);
    for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        assert(action(extended,22,to,old)==0 && action(extended,23,to,old)==0);
    assert(mode(&MY_WAVEFORM,1)->phases==20);
    assert(mode(&MY_WAVEFORM,2)->phases==48 && mode(&MY_WAVEFORM,5)->phases==48);
    assert(mode(my_waveform_fast_du(),1)->phases==14);
    assert(mode(my_waveform_short_du(),1)->phases==8);
    const int expected_wipe_phases[]={48,42,37};
    for(int speed=0;speed<3;++speed)
        assert(mode(my_waveform_wipe_gl(speed),5)->phases==expected_wipe_phases[speed]);
    puts("Fast DU24: four extra drive phases for every changed endpoint; unchanged pixels and final two phases neutral; GC/GL and current animation profiles preserved");
}
'''
with tempfile.TemporaryDirectory(prefix='fast-du24-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('#include <stdlib.h>\n#define MALLOC_CAP_SPIRAM 1\n#define MALLOC_CAP_8BIT 2\nstatic inline void* heap_caps_malloc(size_t n,int caps){(void)caps;return malloc(n);}\n')
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-Wno-pointer-type-mismatch','-Wno-unused-const-variable',
                    '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                    str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                    '-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
