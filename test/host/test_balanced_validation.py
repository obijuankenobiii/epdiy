#!/usr/bin/env python3
"""Exercise the real draw-entry validation with spatial and balanced flags together."""
from pathlib import Path
import subprocess,tempfile

root=Path(__file__).resolve().parents[2]
source=(root/'src/render.c').read_text()
header=(root/'src/epdiy.h').read_text()
def enum(name):
 start=header.index('enum '+name+' {')
 return header[start:header.index('};',start)+2]
def function(name):
 start=source.index(name);end=source.index('{',start)+1;depth=1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]
start=source.index('enum EpdDrawError IRAM_ATTR epd_draw_base(')
preflight=source[start:source.index('    LutFunctionPair lut_functions',start)]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#define IRAM_ATTR
#define ESP_LOGI(...) ((void)0)
#define CONFIG_IDF_TARGET_ESP32S31 1
#define RENDER_METHOD_LCD 1
typedef struct {int x,y,width,height;} EpdRect;
typedef struct {int phases;} EpdWaveformPhases;
typedef struct {int type;const EpdWaveformPhases** range_data;} EpdWaveformMode;
typedef struct {int num_modes;const EpdWaveformMode** mode_data;} EpdWaveform;
int epd_width(void){return 1216;}int epd_height(void){return 684;}
static struct {int conversion_lut_size;} render_context={1024};
int waveform_temp_range_index(const EpdWaveform* w,int t){(void)w;(void)t;return 0;}
'''+enum('EpdDrawMode')+'\n'+enum('EpdDrawError')+'\n'+function('static int get_waveform_index(')+'\n'+preflight+r'''
    return EPD_DRAW_SUCCESS;
}
int main(void){
 const EpdWaveformPhases phases={48};const EpdWaveformPhases* ranges[]={&phases};
 const EpdWaveformMode mode={MODE_GL16,ranges};const EpdWaveformMode* modes[]={&mode};
 const EpdWaveform wave={1,modes};const EpdRect full={0,0,1216,684},window={0,100,1216,80};
 const int balanced=MODE_GL16|MODE_PACKING_1PPB_DIFFERENCE|MODE_BALANCED_FEED;
 assert(epd_draw_base(full,NULL,full,balanced,25,NULL,NULL,&wave,NULL)==EPD_DRAW_SUCCESS);
 for(int orientation=0;orientation<4;++orientation){
  int flags=balanced|MODE_SPATIAL_WIPE_GL|(orientation<<13);
  assert(epd_draw_base(full,NULL,full,flags,25,NULL,NULL,&wave,NULL)==EPD_DRAW_SUCCESS);
  assert(epd_draw_base(full,NULL,full,flags,25,NULL,NULL,&wave,&window)==EPD_DRAW_INVALID_CROP);
  for(int field=0;field<4;++field){
   EpdRect invalid=full;
   if(field==0)invalid.x=1;if(field==1)invalid.y=1;
   if(field==2)--invalid.width;if(field==3)--invalid.height;
   assert(epd_draw_base(invalid,NULL,full,flags,25,NULL,NULL,&wave,NULL)==EPD_DRAW_INVALID_CROP);
   assert(epd_draw_base(full,NULL,invalid,flags,25,NULL,NULL,&wave,NULL)==EPD_DRAW_INVALID_CROP);
  }
 }
 assert(epd_draw_base(full,NULL,full,MODE_GL16|MODE_PACKING_8PPB|MODE_BALANCED_FEED,
                     25,NULL,NULL,&wave,NULL)==EPD_DRAW_INVALID_CROP);
 puts("Draw-entry validation: balanced spatial AA accepted in all four orientations; full-frame, packing and no-window restrictions preserved");
}
'''
with tempfile.TemporaryDirectory(prefix='balanced-validation-') as d:
 path=Path(d);(path/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                 '-Wno-unused-but-set-variable','-fsanitize=address,undefined',
                 str(path/'test.c'),'-o',str(path/'test')],check=True)
 subprocess.run([str(path/'test')],check=True)
