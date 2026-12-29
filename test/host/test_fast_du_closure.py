#!/usr/bin/env python3
"""Verify the actual vendor's complete, Fast and short DU waveform tables."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[2]
s=(root/'src/waveforms/my_waveform.c').read_text()
def fn(sig):
 a=s.index(sig);b=s.index('{',a)+1;depth=1
 while depth:
  depth+=(s[b]=='{')-(s[b]=='}');b+=1
 return s[a:b]+'\n'
code='#include <assert.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\n#include "my_waveform_du.h"\n#define MY_FULL_DU_FRAMES 20\n'
code+='static uint8_t s_du_data[20][16][4],s_fast_du_data[14][16][4],s_short_du_data[8][16][4];\n'
for sig in ['static inline void lut_or(','static inline int lut_get(','static void complete_du_build(','static void short_du_build(void) {']:code+=fn(sig)
code+=r"""
int main(){
 complete_du_build();short_du_build();
 for(int to=0;to<16;++to)for(int from=0;from<16;++from){
  for(int f=0;f<20;++f){int expected=lut_get(my_du_25_0_data,f,to<8?0:15,from);if(to==0 && from==0 && f>=16)expected|=1;assert(lut_get(s_du_data,f,to,from)==expected);}
  for(int f=0;f<14;++f){int expected=to!=from && f<(to<8?13:14)?(to<8?1:2):0;if(to==0 && from==0 && f>=10)expected|=1;assert(lut_get(s_fast_du_data,f,to,from)==expected);}
  for(int f=0;f<8;++f){int expected=to!=from && f<(to<8?7:8)?(to<8?1:2):0;if(to==0 && from==0 && f>=4)expected|=1;assert(lut_get(s_short_du_data,f,to,from)==expected);}
 }
 puts("Vendor DU: all 256 transitions across 20 complete, 14 Fast and 8 short phases match");
}
"""
with tempfile.TemporaryDirectory(prefix='vendor-waveform-') as tmp:
 p=Path(tmp);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-I'+str(root/'src'),'-I'+str(root/'src/waveforms'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
