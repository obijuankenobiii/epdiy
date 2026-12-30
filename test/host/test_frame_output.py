#!/usr/bin/env python3
"""Exercise actual animated scan-end blanking and the GPIO-only board hook."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
lcd = (root / 'src/output_lcd/lcd_driver.c').read_text()
board = (root.parents[1] / 'hardware/MetalioPlusBoard/src/MetalioPlusEpdBoard.cpp').read_text()


def function(source, signature):
    start = source.index(signature)
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end] + '\n'


# Both physical start branches enable XOE only immediately before LCD starts.
start = function(lcd, 'void IRAM_ATTR epd_lcd_start_frame_at(')
assert start.count('frame_output_active(true);') == 2
assert start.count('frame_output_active(true);\n#endif\n') == 2
for segment in start.split('frame_output_active(true);')[1:]:
    assert segment.lstrip().startswith('#endif\n')
    assert segment.split('lcd_ll_start(lcd.hal.dev);', 1)[0].strip() == '#endif'

code = r'''
#define FREEINK_DEVICE_METALIO_EINK4_PLUS 1
#define IRAM_ATTR
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string>
namespace freeink { namespace metalioplus { constexpr int PIN_XOE=18; } }
int GPIO,level=1,writes=0,callbacks=0;
std::string calls;
void gpio_ll_set_level(int*,int pin,int value){assert(pin==18);level=value;++writes;calls+=value?'H':'L';}
constexpr int LCD_LL_EVENT_VSYNC_END=1,LCD_LL_EVENT_TRANS_DONE=2;
struct {bool frame_finishing=false;int64_t frame_t0_us=10,last_frame_us=0;
    void* line_source_cb=(void*)1;
    struct {int* dev=&GPIO;}hal;
    int dma_chan=7;
    void (*frame_done_cb)(void*)=nullptr;void* frame_cb_payload=nullptr;
}lcd;
static bool s_frame_output_blanking;
int64_t esp_timer_get_time(){return 90;}
void lcd_ll_enable_interrupt(int*,int mask,bool enabled){assert(mask==3 && !enabled);calls+='I';}
void lcd_ll_stop(int*){calls+='S';}
void gdma_stop(int channel){assert(channel==7);calls+='D';}
int lcd_ll_get_interrupt_status(int*){return 3;}
void lcd_ll_clear_interrupt_status(int*,int value){assert(value==3);calls+='C';}
void done(void*){assert(lcd.line_source_cb==nullptr);++callbacks;calls+='F';}
'''
code += function(board, 'extern "C" void IRAM_ATTR epd_metalio_frame_output(')
code += function(lcd, 'void epd_lcd_set_frame_output_blanking(')
code += function(lcd, 'static inline void IRAM_ATTR frame_output_active(')
code += function(lcd, 'static IRAM_ATTR void lcd_finish_frame_from_isr(')
code += function(lcd, 'void epd_lcd_abort_frame(')
code += r'''
int main(){
  lcd.frame_done_cb=done;
  epd_lcd_set_frame_output_blanking(false);
  frame_output_active(false);assert(level==1 && !writes);
  for(int phase=0;phase<57;++phase){
    epd_lcd_set_frame_output_blanking(true);assert(level==0);
    // Preparation and prefill keep XOE disabled; start then drives the phase.
    calls.clear();frame_output_active(true);assert(level==1 && calls=="H");
    lcd.frame_finishing=false;lcd.line_source_cb=(void*)1;calls.clear();
    lcd_finish_frame_from_isr();
    assert(level==0 && calls=="ISDLCF" && lcd.last_frame_us==80);
    int n=writes;lcd_finish_frame_from_isr();assert(writes==n); // late IRQ idempotence
    lcd.frame_finishing=false;calls.clear();lcd.frame_done_cb=nullptr;
    frame_output_active(true);epd_lcd_abort_frame();assert(level==0 && calls=="HISDLC");
    lcd.frame_done_cb=done;
  }
  epd_lcd_set_frame_output_blanking(false);int n=writes;
  frame_output_active(true);frame_output_active(false);assert(writes==n);
  puts("Animated output: GPIO-only hook; disabled during prep, enabled at scan start, disabled after DMA stop before callback; abort/late IRQ safe; normal modes untouched");
}
'''
with tempfile.TemporaryDirectory(prefix='frame-output-') as directory:
    path = Path(directory)
    (path / 'test.cpp').write_text(code)
    subprocess.run(['c++', '-std=c++20', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', str(path/'test.cpp'), '-o', str(path/'test')], check=True)
    subprocess.run([str(path/'test')], check=True)
