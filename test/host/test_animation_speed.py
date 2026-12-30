#!/usr/bin/env python3
"""Verify new Slow equals old Fast and quicker profiles remove only neutral gaps."""
from pathlib import Path
import hashlib
import subprocess
import tempfile
root=Path(__file__).resolve().parents[2]
code=r'''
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
static int action(const EpdWaveformPhases* p,int f,int to,int old) {
    return (p->luts[(f*16+to)*4+old/4]>>(6-2*(old&3)))&3;
}
int main(int argc,char** argv) {
    assert(argc==2);my_waveform_init();
    const EpdWaveform* slow=my_waveform_wipe_gl(0);
    const EpdWaveformPhases* reference=mode(slow,5);assert(reference && reference->phases==45);
    assert(my_waveform_wipe_gl(-1)==slow && my_waveform_wipe_gl(3)==slow);
    const int counts[]={45,39,34},skips[]={0,6,11};
    // The old Fast GL section's first 11 phases are neutral for every target
    // and history. The changed profiles remove only some/all of this gap.
    for(int f=8;f<19;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        assert(action(reference,f,to,old)==0);
    for(int speed=0;speed<3;++speed) {
        const EpdWaveform* wave=my_waveform_wipe_gl(speed);
        const EpdWaveformPhases* p=mode(wave,5);
        assert(wave->num_modes==1 && !mode(wave,1) && !mode(wave,2));
        assert(p && p->phases==counts[speed] && my_waveform_wipe_gl(speed)==wave);
        for(int f=0;f<p->phases;++f) {
            const int original=f<8?f:f+skips[speed];
            assert(memcmp(p->luts+f*64,reference->luts+original*64,64)==0);
        }
        for(int to=0;to<16;++to)for(int old=0;old<16;++old) {
            // Every driven action, in order, is identical across all speeds.
            int r=0;
            for(int f=0;f<p->phases;++f)if(action(p,f,to,old)) {
                while(r<45 && !action(reference,r,to,old))++r;
                assert(r<45 && action(p,f,to,old)==action(reference,r,to,old));++r;
            }
            while(r<45 && !action(reference,r,to,old))++r;
            assert(r==45);
            for(int f=p->phases-3;f<p->phases;++f)assert(!action(p,f,to,old));
        }
        // All 16 target gray sequences stay distinct, including gray edge levels.
        for(int a=0;a<16;++a)for(int b=0;b<a;++b) {
            int different=0;for(int f=8;f<p->phases;++f)different|=action(p,f,a,15)!=action(p,f,b,15);
            assert(different);
        }
    }
    FILE* out=fopen(argv[1],"wb");assert(out);
    assert(fwrite(reference->luts,1,45*64,out)==45*64);assert(fclose(out)==0);
    assert(mode(&MY_WAVEFORM,1)->phases==20);
    assert(mode(&MY_WAVEFORM,2)->phases==48 && mode(&MY_WAVEFORM,5)->phases==48);
    puts("Animation speeds: Slow=old Fast byte-for-byte; Normal/Fast remove only 6/11 neutral phases; all drive actions, 16 gray targets and closing holds retained");
}
'''
with tempfile.TemporaryDirectory(prefix='animation-speed-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('#include <stdlib.h>\n#define MALLOC_CAP_SPIRAM 1\n#define MALLOC_CAP_8BIT 2\nstatic inline void* heap_caps_malloc(size_t n,int caps){(void)caps;return malloc(n);}\n')
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-Wno-pointer-type-mismatch','-Wno-unused-const-variable',
                    '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                    str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                    '-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test'),str(path/'lut.bin')],check=True)
    # Frozen hash of the previously working Fast animation before rebasing.
    assert hashlib.sha256((path/'lut.bin').read_bytes()).hexdigest() == '64d3ed230f72d0418452332e1439c90e45332b1b637082ce689cbddfc9a9eaa4'
    print('Slow LUT matches the previous Fast animation hash')
