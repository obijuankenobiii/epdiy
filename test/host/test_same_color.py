#!/usr/bin/env python3
"""Verify vendor GL's white tick leaves every other transition unchanged."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[2];s=(root/'src/waveforms/my_waveform.c').read_text()
def fn(sig):
 a=s.index(sig);b=s.index('{',a)+1;depth=1
 while depth:
  depth+=(s[b]=='{')-(s[b]=='}');b+=1
 return s[a:b]+'\n'
code='#include <assert.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\n#include "my_waveform_gc.h"\n#include "my_waveform_gl.h"\n#include "my_waveform_trim.h"\n'
for sig in ['static inline void lut_or(','static inline int lut_get(','static void gl16_white_tick(']:code+=fn(sig)
code+=r"""
static uint8_t original[48][16][4],changed[48][16][4];
int main(){
 const my_waveform_trim_t trim={11,5,0,3};
 for(int profile=0;profile<2;++profile){int frames=48;
  if(profile==0)memcpy(original,my_gl_25_0_data,sizeof(original));
  else{frames=my_waveform_trim(&my_gl_25_0,&trim,original);assert(frames==37);}
  memcpy(changed,original,sizeof(changed));gl16_white_tick(changed,frames);int ticks=0;
  for(int f=0;f<frames;++f)for(int to=0;to<16;++to)for(int from=0;from<16;++from){
   int before=lut_get(original,f,to,from),after=lut_get(changed,f,to,from);
   if(to==15 && from==15)assert(after!=1); // no black reset of retained paper
   if(before!=after){assert(to==15 && from==15 && after==2);++ticks;}
  }assert(ticks==1);
 }
 assert(my_waveform_trim(&my_gc_25_0,&trim,changed)==36);
 puts("Vendor GL: one retained-white tick in full and balanced tables; other transitions unchanged; GC trim has 36 phases");
}
"""
with tempfile.TemporaryDirectory(prefix='vendor-same-color-') as tmp:
 p=Path(tmp);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-I'+str(root/'src'),'-I'+str(root/'src/waveforms'),str(p/'test.c'),str(root/'src/waveforms/my_waveform_trim.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
