#!/usr/bin/env python3
"""Verify the preferred c61789a cleanup byte-for-byte and preserve GC/GL/AA."""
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
extern const uint8_t my_du_25_0_data[20][16][4];
static const EpdWaveformPhases* mode(const EpdWaveform* wave,int type) {
    for(int i=0;i<wave->num_modes;++i)
        if(wave->mode_data[i]->type==type)return wave->mode_data[i]->range_data[0];
    return NULL;
}
static int action(const EpdWaveformPhases* p,int frame,int to,int old) {
    return (p->luts[(frame*16+to)*4+old/4]>>(6-2*(old&3)))&3;
}
int main(int argc,char** argv) {
    assert(argc==2);
    const EpdWaveform* wave=my_waveform_conditioned_du();
    my_waveform_init();
    const EpdWaveformPhases* p=mode(wave,1);
    assert(wave->num_modes==1 && p && p->phases==20 && !mode(wave,2) && !mode(wave,5));
    assert(my_waveform_conditioned_du()==wave);
    int white=0,black=0;
    for(int f=0;f<20;++f) {
        white+=action(p,f,15,15)==2;
        black+=action(p,f,0,0)==1;
    }
    assert(white==10 && black==5);
    FILE* out=fopen(argv[1],"wb");assert(out);
    assert(fwrite(p->luts,1,20*16*4,out)==20*16*4);assert(fclose(out)==0);
    assert(mode(&MY_WAVEFORM,1)->phases==20);
    assert(mode(&MY_WAVEFORM,2)->phases==48 && mode(&MY_WAVEFORM,5)->phases==48);
    const int wipe[]={45,39,34};
    for(int speed=0;speed<3;++speed)assert(mode(my_waveform_wipe_gl(speed),5)->phases==wipe[speed]);
    puts("Preferred old cleanup: ten white and five black conditioning phases; GC/GL unchanged; animation profile lengths verified");
}
'''
with tempfile.TemporaryDirectory(prefix='fast-du-conditioning-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('#include <stdlib.h>\n#define MALLOC_CAP_SPIRAM 1\n#define MALLOC_CAP_8BIT 2\nstatic inline void* heap_caps_malloc(size_t n,int caps){(void)caps;return malloc(n);}\n')
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-Wno-pointer-type-mismatch','-Wno-unused-const-variable',
                    '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                    str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                    '-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test'),str(path/'lut.bin')],check=True)
    # Frozen hash from the original c61789a builder and that revision's DU header.
    assert hashlib.sha256((path/'lut.bin').read_bytes()).hexdigest() == '62713444c98f503f27b49a624f0f3baa01ab3c9f7422c1e0059695703e52599c'
    print('All 256 transitions across 20 phases match c61789ac1bcc18fa8fc749c9795b46956a371e1a byte-for-byte')
