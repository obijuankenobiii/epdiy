#!/usr/bin/env python3
"""Exercise the vendor's three-cycle recovery clear and every abort point."""
from pathlib import Path
import subprocess,tempfile
s=(Path(__file__).resolve().parents[2]/'src/render.c').read_text()
a=s.index('enum EpdDrawError epd_clear_checked(');b=s.index('void epd_renderer_init(',a)
code=r"""
#include <cassert>
#include <cstdio>
enum EpdDrawError{EPD_DRAW_SUCCESS,FAILED};
struct{EpdDrawError error;}render_context;
using EpdRect=int;constexpr int clear_cycle_time=15;
int calls=0,failAt=0;void epd_clear_area_cycles(EpdRect,int,int);
EpdRect epd_full_screen(){return 0;}
void epd_push_pixels(EpdRect,int time,int color){
 assert(time==15);int phase=calls%23;assert(color==(phase<10?0:phase<20?1:2));
 if(++calls==failAt)render_context.error=FAILED;
}
"""+s[a:b]+r"""
int main(){assert(epd_clear_checked()==EPD_DRAW_SUCCESS && calls==69);
for(int fault=1;fault<=69;++fault){calls=0;failAt=fault;assert(epd_clear_checked()==FAILED && calls==fault);}
puts("Vendor clear: three black/white/neutral cycles; all 69 fault positions propagate");}
"""
with tempfile.TemporaryDirectory(prefix='vendor-clear-') as tmp:
 p=Path(tmp);(p/'test.cpp').write_text(code)
 subprocess.run(['c++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',str(p/'test.cpp'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
