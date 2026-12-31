#!/usr/bin/env python3
"""Run production spatial allocation/release with a slow-internal-heap model."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[2]
source=(root/'src/render.c').read_text()
def function(signature):
 start=source.index(signature);end=source.index('{',start)+1;depth=1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]
start=source.index('#if FREEINK_DEVICE_METALIO_EINK4_PLUS\n        if(axis>')
allocation=source[start:source.index('        epd_spatial_bands(',start)]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define MALLOC_CAP_INTERNAL 1
#define MALLOC_CAP_8BIT 2
#define MALLOC_CAP_SPIRAM 4
#define EPD_DRAW_INVALID_CROP 64
#define EPD_DRAW_FAILED_ALLOC 128
static struct {uint8_t *spatial_luts,*spatial_bands,*spatial_frame;} render_context;
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
/* PRODUCTION_TABLES */
#endif
static int internal_allocs,frame_allocs,frees;
static bool fail_frame;
int epd_width(void){return 1216;}int epd_height(void){return 684;}
void* heap_caps_calloc(size_t n,size_t size,int caps){
 assert(caps==(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT));++internal_allocs;return calloc(n,size);
}
void* heap_caps_malloc(size_t size,int caps){
 assert(caps==(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT));++internal_allocs;return malloc(size);
}
void* heap_caps_aligned_calloc(size_t alignment,size_t n,size_t size,int caps){
 assert(alignment==64 && n==304 && size==684 && caps==(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
 ++frame_allocs;return fail_frame?NULL:calloc(n,size);
}
static void checked_free(void* p){if(p){++frees;free(p);}}
#define free checked_free
'''+function('static inline void release_spatial_buffers(')+r'''
static int prepare(int axis) {
'''+allocation+r'''
 return 0;
}
int main(void){
 for(int run=0;run<3;++run) {
  assert(prepare(run&1?684:1216)==0);
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
  assert(render_context.spatial_luts==spatial_fast_luts && render_context.spatial_bands==spatial_fast_bands);
  assert(internal_allocs==0); // Never request hot tables from the LP-capable heap.
#endif
  for(int i=0;i<2560;++i)assert(render_context.spatial_luts[i]==0);
  memset(render_context.spatial_luts,0xff,2560);
  release_spatial_buffers();
  assert(!render_context.spatial_frame && !render_context.spatial_luts && !render_context.spatial_bands);
 }
 fail_frame=true;assert(prepare(1216)==EPD_DRAW_FAILED_ALLOC);
 assert(!render_context.spatial_frame && !render_context.spatial_luts && !render_context.spatial_bands);
 assert(frame_allocs==4);
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
 assert(internal_allocs==0 && frees==3);
 assert(prepare(1217)==EPD_DRAW_INVALID_CROP && frame_allocs==4);
#else
 assert(internal_allocs==8 && frees==11);
#endif
 puts("Spatial tables: repeated draws reset LUTs; HP static tables never enter the LP-capable heap; frame failure releases only owned allocations");
}
'''
tables=source[source.index('static uint8_t spatial_fast_luts['):source.index('#endif',source.index('static uint8_t spatial_fast_luts['))]
code=code.replace('/* PRODUCTION_TABLES */',tables)
with tempfile.TemporaryDirectory(prefix='spatial-memory-') as d:
 p=Path(d);(p/'test.c').write_text(code)
 for metalio in (0,1):
  subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',f'-DFREEINK_DEVICE_METALIO_EINK4_PLUS={metalio}',str(p/'test.c'),'-o',str(p/'test')],check=True)
  subprocess.run([str(p/'test')],check=True)
