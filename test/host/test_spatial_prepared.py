#!/usr/bin/env python3
"""Check prepared spatial rows against every pixel's original waveform action."""
from pathlib import Path
import subprocess
import tempfile
root = Path(__file__).resolve().parents[2]
code = r'''
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "output_common/spatial_wipe.h"
#include "waveforms/my_waveform.h"
static uint8_t data[3][16][4],luts[2560],bands[1216];
typedef struct {
    atomic_bool feed_cancelled;
    const uint8_t* data_ptr;
    uint8_t *spatial_frame,*spatial_luts,*spatial_bands;
    int display_width,spatial_by_y,spatial_changed;
} RenderContext_t;
static atomic_int s_spatial_next_row;
static atomic_uint s_spatial_pack_rows[2];
static atomic_bool first_worker_finished;
static int test_height;
static bool delay_second,asymmetric_tested;
int epd_height(void){return test_height;}
#ifndef IRAM_ATTR
#define IRAM_ATTR
#endif
static void checked_rows(const uint8_t* input,uint8_t* output,int width,int first,int end,
    const uint8_t* luts,const uint8_t* bands,int by_y,uint16_t changed){
    assert(first>=0 && end>first && end<=test_height && (first*(width/4))%64==0);
    epd_spatial_prepare_rows(input,output,width,first,end,luts,bands,by_y,changed);
}
#define epd_spatial_prepare_rows checked_rows
/* PRODUCTION_WORKER */
#undef epd_spatial_prepare_rows
struct Job {const uint8_t* input;uint8_t* output;int width,height;const uint8_t* luts;const uint8_t* bands;int by_y;uint16_t changed;int worker;};
static void* prepare_worker(void* arg) {
    const struct Job* j=arg;
    RenderContext_t ctx={.data_ptr=j->input,.spatial_frame=j->output,
        .spatial_luts=(uint8_t*)j->luts,.spatial_bands=(uint8_t*)j->bands,
        .display_width=j->width,.spatial_by_y=j->by_y,.spatial_changed=j->changed};
    atomic_init(&ctx.feed_cancelled,false);
    if(j->worker==1 && delay_second)
        while(!atomic_load(&first_worker_finished))sched_yield();
    prepare_spatial_rows(&ctx,j->worker);
    if(j->worker==0)atomic_store(&first_worker_finished,true);
    return NULL;
}
static void verify_parallel_prepare(const uint8_t* input,uint8_t* output,int width,int height,
    const uint8_t* luts,const uint8_t* bands,int by_y,uint16_t changed) {
    const int size=width/4*height;
    uint8_t* reference=malloc(size);assert(reference);memcpy(reference,output,size);
    epd_spatial_prepare_frame(input,reference,width,height,luts,bands,by_y,changed);
    test_height=height;
    atomic_store(&s_spatial_next_row,0);
    atomic_store(&s_spatial_pack_rows[0],0);atomic_store(&s_spatial_pack_rows[1],0);
    atomic_store(&first_worker_finished,false);
    delay_second=!asymmetric_tested && width==1216 && changed;
    if(delay_second)asymmetric_tested=true;
    struct Job jobs[2];pthread_t threads[2];
    for(int i=0;i<2;++i) {
        jobs[i]=(struct Job){input,output,width,height,luts,bands,by_y,changed,i};
        assert(!pthread_create(&threads[i],NULL,prepare_worker,&jobs[i]));
    }
    for(int i=0;i<2;++i)assert(!pthread_join(threads[i],NULL));
    assert(!memcmp(reference,output,size));free(reference);
    assert(atomic_load(&s_spatial_pack_rows[0])+atomic_load(&s_spatial_pack_rows[1])==(unsigned)height);
    if(delay_second)assert(atomic_load(&s_spatial_pack_rows[0])==(unsigned)height && !atomic_load(&s_spatial_pack_rows[1]));
}

// Independent scalar schedule: all gray/black actions remain band-local;
// each band's final paper action moves to the common last drive scan.
static int raw(const EpdWaveformPhases* p,int f,int to,int old) {
    return (p->luts[(f*16+to)*4+old/4]>>(6-2*(old&3)))&3;
}
static void last_phases(const EpdWaveformPhases* p,int* white,int* drive) {
    *white=*drive=-1;
    for(int f=0;f<p->phases;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        if(raw(p,f,to,old)) {*drive=f;if(to==15)*white=f;}
}
static int expected(const EpdWaveformPhases* p,int frame,int band,int pair,int white,int drive) {
    const int local=frame-band,to=pair>>4,old=pair&15;
    int action=local>=0 && local<p->phases?raw(p,local,to,old):0;
    if(to==15 && white>=0) {
        const int paperLocal=old==15?frame-9:local;
        if(old==15)action=paperLocal>=0 && paperLocal<p->phases?raw(p,paperLocal,to,old):0;
        if(paperLocal==white)action=0;
        if(frame==drive+9)action=raw(p,white,to,old);
    }
    return action;
}
static void verify_dose(const EpdWaveformPhases* p) {
    int white,drive;last_phases(p,&white,&drive);
    assert(white>=0 && drive+9<p->phases+9-3);
    uint8_t table[2560]={0};uint16_t doses[10][256][4]={0};
    for(int f=0;f<p->phases+9;++f) {
        epd_spatial_build(table,p,f);
        for(int band=0;band<10;++band)for(int pair=0;pair<256;++pair) {
            const int value=table[band*256+pair];
            if(value)++doses[band][pair][value];
            if((pair>>4)!=15) {
                const int local=f-band;
                assert(value==(local>=0 && local<p->phases?raw(p,local,pair>>4,pair&15):0));
            }
            if(pair==255)assert(value==table[255]);
            if((pair>>4)==15 && f==drive+9)assert(value==raw(p,white,15,pair&15));
            if(f>=p->phases+9-3)assert(value==0);
        }
    }
    for(int pair=0;pair<256;++pair)for(int action=1;action<4;++action) {
        int count=0;for(int f=0;f<p->phases;++f)count+=raw(p,f,pair>>4,pair&15)==action;
        for(int band=0;band<10;++band)assert(doses[band][pair][action]==count);
    }

    for(int pair=0;pair<256;++pair)for(int band=0;band<10;++band) {
        int source[256],shown[256],ns=0,na=0;
        for(int f=0;f<p->phases;++f)if(raw(p,f,pair>>4,pair&15))source[ns++]=raw(p,f,pair>>4,pair&15);
        for(int f=0;f<p->phases+9;++f) {
            const int action=expected(p,f,band,pair,white,drive);
            if(action)shown[na++]=action;
            if(f>=p->phases+9-3)assert(action==0);
        }
        assert(ns==na && !memcmp(source,shown,ns*sizeof(int)));
        if(pair>>4==15)assert(expected(p,drive+9,band,pair,white,drive)==raw(p,white,15,pair&15));
    }
}

static void verify_profiles(void) {
    enum { W=64,H=40 };
    uint8_t input[W*H];_Alignas(64) uint8_t output[W/4*H];
    my_waveform_init();
    for(int pattern=0;pattern<3;++pattern) {
    for(int i=0;i<W*H;++i)input[i]=pattern==2 || (pattern==1 && i%97>13)?255:(i*29+i/W*37)&255;
    for(int speed=0;speed<3;++speed) {
      const EpdWaveform* waveform=my_waveform_wipe_gl(speed);assert(waveform);
      const EpdWaveformPhases* phases=waveform->mode_data[0]->range_data[0];
      const int frames=phases->phases+9;
      int white,drive;last_phases(phases,&white,&drive);verify_dose(phases);
      int dirty_bands=0;
      for(int by_y=0;by_y<2;++by_y)for(int reverse=0;reverse<2;++reverse) {
        memset(luts,0,sizeof(luts));memset(output,0,sizeof(output));
        epd_spatial_bands(bands,by_y?H:W,reverse);
        for(int frame=0;frame<=frames;++frame) {
          const uint16_t changed=epd_spatial_build(luts,phases,frame);
          if(!by_y && !reverse)dirty_bands+=__builtin_popcount(changed);
          verify_parallel_prepare(input,output,W,H,luts,bands,by_y,changed);
          for(int y=0;y<H;++y)for(int x=0;x<W;++x) {
            const int pair=input[y*W+x];
            const int action=expected(phases,frame,bands[by_y?y:x],pair,white,drive);
            assert(((output[y*(W/4)+x/4]>>(6-2*(x&3)))&3)==action);
          }
        }
      }
      assert(dirty_bands<frames*10);
      printf("Pattern %d speed %d: %d/%d band conversions; all cached output pixels match\n",pattern,speed,dirty_bands,frames*10);
    }
    }
}
int main(void) {
    enum { W=1216,H=684 };
    uint8_t* input=malloc(W*H);uint8_t* output=aligned_alloc(64,W/4*H);assert(input && output);
    for(int f=0;f<3;++f)for(int to=0;to<16;++to)for(int old=0;old<16;++old)
        data[f][to][old/4]|=((f+to+old*2)%3)<<(6-2*(old&3));
    for(int i=0;i<W*H;++i)input[i]=(i*29+i/W*37)&255;
    EpdWaveformPhases phases={.phases=3,.luts=(const uint8_t*)data};
    int white,drive;last_phases(&phases,&white,&drive);
    for(int by_y=0;by_y<2;++by_y)for(int reverse=0;reverse<2;++reverse) {
      memset(luts,0,sizeof(luts));memset(output,0,W/4*H);
      for(int step=0;step<26;++step) {
        const int frame=step<13?step:25-step;
        const uint16_t changed=epd_spatial_build(luts,&phases,frame);
        const int axis=by_y?H:W;epd_spatial_bands(bands,axis,reverse);
        verify_parallel_prepare(input,output,W,H,luts,bands,by_y,changed);
        for(int y=0;y<H;++y)for(int x=0;x<W;++x) {
            const int band=bands[by_y?y:x],pixel=input[y*W+x];
            const int action=expected(&phases,frame,band,pixel,white,drive);
            assert(((output[y*(W/4)+x/4]>>(6-2*(x&3)))&3)==action);
        }
        assert(epd_spatial_build(luts,&phases,frame)==0);
        verify_parallel_prepare(input,output,W,H,luts,bands,by_y,0);
      }
    }
    free(input);free(output);
    verify_profiles();
    puts("Spatial finish: white pixels finish together; all pulse counts/order and gray/black timing preserved; cached rows match both axes/directions and neutral release holds");
}
'''
backend=(root/'src/output_lcd/render_lcd.c').read_text()
start=backend.index('static void IRAM_ATTR prepare_spatial_rows(')
end=backend.index('{',start)+1;depth=1
while depth:
    depth+=(backend[end]=='{')-(backend[end]=='}');end+=1
code=code.replace('/* PRODUCTION_WORKER */',backend[start:end])
with tempfile.TemporaryDirectory(prefix='spatial-prepared-') as directory:
    path=Path(directory);(path/'test.c').write_text(code)
    (path/'esp_log.h').write_text('#define ESP_LOGW(...) ((void)0)\n')
    (path/'esp_heap_caps.h').write_text('#include <stdlib.h>\n#define MALLOC_CAP_SPIRAM 1\n#define MALLOC_CAP_8BIT 2\nstatic inline void* heap_caps_malloc(size_t n,int caps){(void)caps;return malloc(n);}\n')
    subprocess.run(['cc','-std=c11','-pthread','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-Wno-pointer-type-mismatch','-Wno-unused-const-variable',
                    '-I'+str(path),'-I'+str(root/'src'),str(path/'test.c'),
                    str(root/'src/waveforms/my_waveform.c'),str(root/'src/waveforms/my_waveform_trim.c'),
                    '-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
