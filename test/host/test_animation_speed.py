#!/usr/bin/env python3
"""Verify concurrent endpoint cleanup and differential AA without a white prepass."""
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
    assert(my_waveform_wipe_gl(-1)==slow && my_waveform_wipe_gl(3)==slow);
    const int counts[]={48,42,37,37},leads[]={11,5,0,0};
    const EpdWaveformPhases* clean=mode(my_waveform_conditioned_du(),1);
    const EpdWaveformPhases* gray=mode(my_waveform_fast(),5);
    assert(gray && gray->phases==37);
    int historySensitive=0;
    for(int speed=0;speed<4;++speed) {
        const EpdWaveform* wave=speed==3?my_waveform_text_aa_none():my_waveform_wipe_gl(speed);
        const EpdWaveformPhases* p=mode(wave,5);
        assert(wave->num_modes==1 && !mode(wave,1) && !mode(wave,2));
        assert(p && p->phases==counts[speed]);
        for(int f=0;f<p->phases;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old) {
            const int local=f-leads[speed];
            int expected=0;
            if(local>=0 && local<37) {
                const int source=speed<3?local-15:(to==15 && local==33?18:local);
                expected=to==0 || to==15?(source>=0 && source<20?action(clean,source,to,old):0):action(gray,local,to,old);
                if(speed==3 && to==15 && local==18)expected=0;
                if(to>0 && to<15 && old!=15 && action(gray,local,to,old)!=action(gray,local,to,15))++historySensitive;
            }
            assert(action(p,f,to,old)==expected);
            if(to==15)assert(action(p,f,to,old)!=1);
        }
        for(int to=0;to<=15;to+=15)for(int old=0;old<16;++old) {
            int original[20],actual[64],a=0,b=0;
            for(int f=0;f<20;++f)if(action(clean,f,to,old))original[a++]=action(clean,f,to,old);
            for(int f=0;f<p->phases;++f)if(action(p,f,to,old))actual[b++]=action(p,f,to,old);
            assert(a==b && !memcmp(original,actual,a*sizeof(int)));
        }
        for(int f=p->phases-3;f<p->phases;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
            assert(!action(p,f,to,old));
        int white=0;for(int f=0;f<p->phases;++f)white+=action(p,f,15,15)==2;
        assert(white==10 && action(p,p->phases-4,15,15)==2);
        // Distinct native gray targets remain, including from-white edge tones.
        for(int a=0;a<16;++a)for(int b=0;b<a;++b) {
            int different=0;for(int f=0;f<p->phases;++f)different|=action(p,f,a,15)!=action(p,f,b,15);
            assert(different);
        }
        printf("AA profile %d: %d phases; endpoint cleanup ends with native old-to-new gray drawing\n",speed,p->phases);
    }
    assert(historySensitive>0);
    const EpdWaveformPhases* fast=mode(my_waveform_wipe_gl(2),5);
    const EpdWaveformPhases* none=mode(my_waveform_text_aa_none(),5);
    assert(fast->phases==none->phases);
    for(int f=0;f<37;++f)for(int to=1;to<15;++to)for(int old=0;old<16;++old)
        assert(action(fast,f,to,old)==action(none,f,to,old));
    // Reconstruct the old from-white animation for its frozen hash. Original
    // tables and gray rendering remain available, without editing source LUTs.
    uint8_t original[45][16][4]={0};
    const EpdWaveformPhases* shortDu=mode(my_waveform_short_du(),1);
    for(int f=0;f<8;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        original[f][to][old/4]|=action(shortDu,f,15,old)<<(6-2*(old&3));
    for(int f=0;f<37;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        original[8+f][to][old/4]|=action(gray,f,to,15)<<(6-2*(old&3));
    FILE* out=fopen(argv[1],"wb");assert(out);
    assert(fwrite(original,1,sizeof(original),out)==sizeof(original));assert(fclose(out)==0);
    assert(mode(&MY_WAVEFORM,1)->phases==20);
    assert(mode(&MY_WAVEFORM,2)->phases==48 && mode(&MY_WAVEFORM,5)->phases==48);
    puts("AA direct transitions: strong endpoint cleanup, no all-white prepass; native gray history, levels and release holds retained");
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
    print('Original source LUTs still reconstruct the frozen pre-cleanup Fast animation hash')
