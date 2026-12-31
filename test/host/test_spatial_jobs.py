#!/usr/bin/env python3
"""Check the production spatial worker dispatch and pre-scan completion barrier."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root/'src/output_lcd/render_lcd.c').read_text()


def function(signature):
    start = source.index(signature)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end] + '\n'


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <stdio.h>
#define IRAM_ATTR
#define ESP_LOGE(...) ((void)0)
#define pdMS_TO_TICKS(ms) (ms)
enum {NUM_RENDER_THREADS=2,EPD_LCD_SPATIAL_PREP_JOB=2,eSetValueWithOverwrite=3,
      pdTRUE=1,EPD_DRAW_SUCCESS=0,EPD_DRAW_EMPTY_LINE_QUEUE=0x400};
typedef struct {
    atomic_bool feed_cancelled;
    int error,display_width,spatial_by_y,spatial_changed;
    uint8_t *data_ptr,*spatial_frame,*spatial_luts,*spatial_bands;
    int feed_tasks[2],feed_done_smphr[2];
} RenderContext_t;
static int pending[2],acks[2],packed[2],scans,fail=-1,failed;
static atomic_int s_spatial_next_row;
static atomic_uint s_spatial_pack_rows[NUM_RENDER_THREADS];
static int executing_worker;
static RenderContext_t* active;
int epd_height(void){return 684;}
void epd_spatial_prepare_rows(const uint8_t* in,uint8_t* out,int width,int first,int end,
    const uint8_t* lut,const uint8_t* bands,int by_y,uint16_t changed) {
    (void)in;(void)out;(void)lut;(void)bands;(void)by_y;
    assert(width==1216 && first>=0 && end>first && end<=684 && changed==0x3FF);
    assert((first*304)%64==0);++packed[executing_worker];
}
void lcd_calculate_frame(RenderContext_t* ctx,int worker){
    (void)ctx;(void)worker;
    assert(!pending[0] && !pending[1] && acks[0] && acks[1]);++scans;
}
void lcd_run_spatial_job(RenderContext_t*,int,uint32_t);
void xTaskNotify(int worker,uint32_t job,int kind){
    assert(kind==eSetValueWithOverwrite && !pending[worker]);pending[worker]=job;
}
int xSemaphoreTake(int worker,int timeout){
    assert(timeout==2000);
    if(worker==fail && !failed){failed=1;return 0;}
    assert(pending[worker]==EPD_LCD_SPATIAL_PREP_JOB);
    executing_worker=worker;lcd_run_spatial_job(active,worker,pending[worker]);pending[worker]=0;++acks[worker];return pdTRUE;
}
'''
for signature in ('static void IRAM_ATTR prepare_spatial_rows(', 'void lcd_run_spatial_job(',
                  'static bool prepare_spatial_phase('):
    code += function(signature)
code += r'''
int main(void){
    RenderContext_t ctx={.display_width=1216,.spatial_changed=0x3FF,
        .feed_tasks={0,1},.feed_done_smphr={0,1}};active=&ctx;
    atomic_init(&ctx.feed_cancelled,false);
    assert(prepare_spatial_phase(&ctx));
    assert(packed[0]>0 && packed[1]==0 && scans==0);
    assert(atomic_load(&s_spatial_pack_rows[0])==684 && atomic_load(&s_spatial_pack_rows[1])==0);
    lcd_run_spatial_job(&ctx,0,1);lcd_run_spatial_job(&ctx,1,1);assert(scans==2);
    for(int f=0;f<2;++f){
        fail=f;failed=0;ctx.error=0;atomic_store(&ctx.feed_cancelled,false);
        acks[0]=acks[1]=packed[0]=packed[1]=scans=0;
        assert(!prepare_spatial_phase(&ctx));
        assert(ctx.error==EPD_DRAW_EMPTY_LINE_QUEUE && atomic_load(&ctx.feed_cancelled));
        assert(acks[0]==1 && acks[1]==1 && !pending[0] && !pending[1] && scans==0);
    }
    puts("Spatial jobs: both owners complete before scan; exact job dispatch; either timeout cancels and acknowledges both owners without scanning");
}
'''
with tempfile.TemporaryDirectory(prefix='spatial-jobs-') as directory:
    path = Path(directory)
    (path/'test.c').write_text(code)
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror',
                    '-fsanitize=address,undefined',str(path/'test.c'),'-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
