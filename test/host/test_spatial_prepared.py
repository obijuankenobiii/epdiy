#!/usr/bin/env python3
"""Check prepared spatial rows against every pixel's original waveform action."""
from pathlib import Path
import subprocess
import tempfile
root = Path(__file__).resolve().parents[2]
code = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "output_common/spatial_wipe.h"
#include "waveforms/my_waveform.h"
static uint8_t data[3][16][4],luts[2560],bands[1216];
static void verify_profiles(void) {
    enum { W=64,H=40 };
    uint8_t input[W*H],output[W/4*H];
    for(int i=0;i<W*H;++i)input[i]=(i*29+i/W*37)&255;
    my_waveform_init();
    for(int speed=0;speed<3;++speed) {
      const EpdWaveform* waveform=my_waveform_wipe_gl(speed);assert(waveform);
      const EpdWaveformPhases* phases=waveform->mode_data[0]->range_data[0];
      const int frames=phases->phases+9;
      int dirty_bands=0;
      for(int by_y=0;by_y<2;++by_y)for(int reverse=0;reverse<2;++reverse) {
        memset(luts,0,sizeof(luts));memset(output,0,sizeof(output));
        epd_spatial_bands(bands,by_y?H:W,reverse);
        for(int frame=0;frame<=frames;++frame) {
          const uint16_t changed=epd_spatial_build(luts,phases,frame);
          if(!by_y && !reverse)dirty_bands+=__builtin_popcount(changed);
          epd_spatial_prepare_frame(input,output,W,H,luts,bands,by_y,changed);
          for(int y=0;y<H;++y)for(int x=0;x<W;++x) {
            const int local=frame-bands[by_y?y:x],pair=input[y*W+x],to=pair>>4,old=pair&15;
            int action=0;
            if(local>=0 && local<phases->phases && !(to==15 && old==15))
              action=(phases->luts[(local*16+to)*4+old/4]>>(6-2*(old&3)))&3;
            assert(((output[y*(W/4)+x/4]>>(6-2*(x&3)))&3)==action);
          }
        }
      }
      assert(dirty_bands<frames*10);
      printf("Vendor animation speed %d: %d/%d band conversions; all cached output pixels match\n",speed,dirty_bands,frames*10);
    }
}
int main(void) {
    enum { W=1216,H=684 };
    uint8_t* input=malloc(W*H);uint8_t* output=malloc(W/4*H);assert(input && output);
    for(int f=0;f<3;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        data[f][to][old/4]|=((f+to+old*2)%3)<<(6-2*(old&3));
    for(int i=0;i<W*H;++i)input[i]=(i*29+i/W*37)&255;
    EpdWaveformPhases phases={.phases=3,.luts=(const uint8_t*)data};
    for(int by_y=0;by_y<2;++by_y)for(int reverse=0;reverse<2;++reverse) {
      memset(luts,0,sizeof(luts));memset(output,0,W/4*H);
      for(int step=0;step<26;++step) {
        const int frame=step<13?step:25-step;
        const uint16_t changed=epd_spatial_build(luts,&phases,frame);
        const int axis=by_y?H:W;epd_spatial_bands(bands,axis,reverse);
        epd_spatial_prepare_frame(input,output,W,H,luts,bands,by_y,changed);
        for(int y=0;y<H;++y)for(int x=0;x<W;++x) {
            const int band=bands[by_y?y:x],local=frame-band;
            const int pixel=input[y*W+x],to=pixel>>4,old=pixel&15;
            int action=0;
            if(local>=0 && local<3 && !(to==15 && old==15))
                action=(data[local][to][old/4]>>(6-2*(old&3)))&3;
            assert(((output[y*(W/4)+x/4]>>(6-2*(x&3)))&3)==action);
        }
        assert(epd_spatial_build(luts,&phases,frame)==0);
        epd_spatial_prepare_frame(input,output,W,H,luts,bands,by_y,0);
      }
    }
    free(input);free(output);
    verify_profiles();
    puts("Cached spatial rows match all scalar pixels across phase changes/repeats, both axes and directions at panel size");
}
'''
with tempfile.TemporaryDirectory(prefix='spatial-prepared-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('#include <stdlib.h>\n#define MALLOC_CAP_SPIRAM 1\n#define MALLOC_CAP_8BIT 2\nstatic inline void* heap_caps_malloc(size_t n,int caps){(void)caps;return malloc(n);}\n')
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-Wno-pointer-type-mismatch','-Wno-unused-const-variable',
                    '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                    str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                    '-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
