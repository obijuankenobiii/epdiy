#!/usr/bin/env python3
"""Exercise real pad parking without LCD/RMT/DMA resource lifecycle calls."""
from pathlib import Path
import subprocess, tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'src/output_lcd/lcd_driver.c').read_text()

def fn(signature):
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
#include <stdio.h>
typedef int gpio_num_t;
enum { GPIO_MODE_OUTPUT=1, GPIO_FLOATING=0 };
static struct { struct { int bus_width; struct {
 int data[16],clock,ckv,leh,start_pulse,stv;
} bus; } config; } lcd;
static bool lcd_io_parked;
static int levels[64],routes[64],resets,restores,ckv_restores;
static const int pins[]={8,9,10,11,12,13,14,15,16,40,17,4,35};
#define ESP_ERROR_CHECK(result) assert((result)==0)
void gpio_reset_pin(int p){routes[p]=0;levels[p]=-1;++resets;}
void gpio_set_level(int p,int v){assert(routes[p]==0);levels[p]=v;}
void gpio_set_direction(int p,int d){assert(d==GPIO_MODE_OUTPUT && levels[p]==0);}
void gpio_set_pull_mode(int p,int mode){assert(levels[p]==0 && mode==GPIO_FLOATING);}
int init_bus_gpio(void){
 ++restores;
 for(unsigned i=0;i<sizeof(pins)/sizeof(pins[0]);++i){
  if(pins[i]!=40)routes[pins[i]]=1;
 }
 levels[35]=1;return 0;
}
void connect_ckv_gpio(void){routes[40]=2;++ckv_restores;}
''' + fn('static void park_gpio_low(') + fn('void epd_lcd_park_io(') + r'''
int main(void){
 lcd.config.bus_width=8;
 for(int i=0;i<16;++i)lcd.config.bus.data[i]=8+(i<8?i:7);
 lcd.config.bus.clock=16;lcd.config.bus.ckv=40;lcd.config.bus.leh=17;
 lcd.config.bus.start_pulse=4;lcd.config.bus.stv=35;
 for(unsigned i=0;i<sizeof(pins)/sizeof(pins[0]);++i)routes[pins[i]]=1;
 epd_lcd_park_io(false);assert(!resets && !restores);
 for(int cycle=0;cycle<25;++cycle){
  epd_lcd_park_io(true);assert(lcd_io_parked);
  for(unsigned i=0;i<sizeof(pins)/sizeof(pins[0]);++i)
   assert(routes[pins[i]]==0 && levels[pins[i]]==0);
  int count=resets;epd_lcd_park_io(true);assert(resets==count);
  epd_lcd_park_io(false);assert(!lcd_io_parked);
  assert(restores==cycle+1 && ckv_restores==cycle+1);
  for(unsigned i=0;i<sizeof(pins)/sizeof(pins[0]);++i)
   assert(routes[pins[i]]==(pins[i]==40?2:1));
  epd_lcd_park_io(false);assert(restores==cycle+1);
 }
 puts("LCD pad parking: 25 all-low/restore cycles, all data/control/CKV routes, idempotence; no peripheral allocation/reset/deinit dependency");
}
'''
with tempfile.TemporaryDirectory(prefix='lcd-idle-pads-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
