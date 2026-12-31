#!/usr/bin/env python3
"""Exercise production queue leases, rollback and repeated scan storage reuse."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[2]
backend=(root/'src/output_lcd/render_lcd.c').read_text()
start=backend.index('void lcd_do_update(RenderContext_t* ctx) {')
lease=backend[start:backend.index('    if (s_scan_lock == NULL)',start)].replace('void lcd_do_update(', 'static void acquire_update(')+'}\n'
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "output_common/line_queue.h"
#include "esp_heap_caps.h"
int lease_live,allocation_attempts,fail_at;
void* heap_caps_aligned_alloc(size_t align,size_t size,int caps) {
 assert(align==16 && caps==(MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA));
 ++allocation_attempts;
 if(allocation_attempts==fail_at)return NULL;
 assert(size==104*304);void* p=malloc(size);assert(p);++lease_live;return p;
}
void heap_caps_free(void* p){if(p){assert(lease_live>0);--lease_live;free(p);}}
void* heap_caps_calloc(size_t count,size_t size,int caps){
 assert(caps==(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));return calloc(count,size);
}
enum {NUM_RENDER_THREADS=2,EPD_DRAW_FAILED_ALLOC=128};
typedef struct {LineQueue_t line_queues[2];int error;} RenderContext_t;
'''+lease+r'''
int main(void){
 RenderContext_t ctx={0};
 for(int i=0;i<2;++i){ctx.line_queues[i]=lq_init(104,304);assert(!ctx.line_queues[i].bufs[0]);}
 assert(!lease_live && !allocation_attempts);
 for(int run=0;run<100;++run){
  acquire_update(&ctx);assert(!ctx.error && lease_live==2);
  for(int t=0;t<2;++t){
   LineQueue_t* q=&ctx.line_queues[t];assert(atomic_load(&q->current)==0 && atomic_load(&q->last)==0);
   int before=allocation_attempts;assert(lq_acquire_buffers(q));assert(allocation_attempts==before);
   for(int row=0;row<688;++row){
    uint8_t* p=lq_current(q);assert(p);memset(p,row&255,304);lq_commit(q);
    uint8_t out[304];assert(!lq_read(q,out));for(int x=0;x<304;++x)assert(out[x]==(row&255));
   }
  }
  for(int t=0;t<2;++t){lq_release_buffers(&ctx.line_queues[t]);lq_release_buffers(&ctx.line_queues[t]);}
  assert(!lease_live);
 }
 for(int which=1;which<=2;++which){
  fail_at=allocation_attempts+which;ctx.error=0;acquire_update(&ctx);
  assert(ctx.error==EPD_DRAW_FAILED_ALLOC && !lease_live);
  for(int t=0;t<2;++t)assert(!ctx.line_queues[t].bufs[0]);
 }
 fail_at=0;ctx.error=0;acquire_update(&ctx);assert(!ctx.error && lease_live==2);
 for(int t=0;t<2;++t)lq_free(&ctx.line_queues[t]);assert(!lease_live);
 puts("Queue leases: no idle scan storage; 100 cycles preserve row data/order; either allocation failure rolls back; full cleanup and recovery pass");
}
'''
with tempfile.TemporaryDirectory(prefix='queue-lease-') as d:
 p=Path(d);(p/'test.c').write_text(code)
 (p/'sdkconfig.h').write_text('#define CONFIG_IDF_TARGET_ESP32S31 1\n')
 (p/'esp_attr.h').write_text('#define IRAM_ATTR\n')
 (p/'esp_log.h').write_text('#define ESP_LOGD(...) ((void)0)\n')
 (p/'esp_heap_caps.h').write_text('''#pragma once
#include <stddef.h>
#define MALLOC_CAP_INTERNAL 1
#define MALLOC_CAP_DMA 2
#define MALLOC_CAP_SPIRAM 4
#define MALLOC_CAP_8BIT 8
void* heap_caps_aligned_alloc(size_t,size_t,int);
void* heap_caps_calloc(size_t,size_t,int);
void heap_caps_free(void*);
''')
 subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-DFREEINK_DEVICE_METALIO_EINK4_PLUS=1','-fsanitize=address,undefined','-I'+str(p),'-I'+str(root/'src'),str(p/'test.c'),str(root/'src/output_common/line_queue.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
# Release must occur after callbacks detach and output is parked. Both normal
# and error paths above this tail acknowledge every started feeder; a second
# failed cancellation join aborts rather than returning/freeing live rows.
body=backend[start:backend.index('// S31 uses C LUT feeding',start)]
release=body.rindex('lq_release_buffers(')
assert release>body.index('epd_lcd_line_source_cb(NULL, NULL);')
assert release>body.index('epd_lcd_frame_done_cb(NULL, NULL);')
assert release>body.index('epd_set_mode(0);')
assert release>body.index('feed %d failed to stop; retaining live buffers')
print('Lease release ordering: callbacks detached and output off after feeder joins; fatal stuck feeder does not release live buffers')
