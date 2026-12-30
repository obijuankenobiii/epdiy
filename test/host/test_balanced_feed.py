#!/usr/bin/env python3
"""Exercise real row claims, queues and ISR reads under asymmetric core load."""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]


def function(path, name, declaration):
    source = (root / path).read_text()
    start = re.search(r'\b' + name + r'\s*\(', source).start()
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return declaration + ' ' + source[start:end] + '\n'


code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "output_common/line_queue.h"
enum { N=688,Q=104,NUM_RENDER_THREADS=2,MODE_BALANCED_FEED=0x10000,pdFALSE=0 };
typedef int BaseType_t;
typedef struct {
    int mode,lines_total,lines_consumed,display_width,display_height,error;
    atomic_int lines_prepared;
    uint8_t* line_threads;
    LineQueue_t line_queues[2];
} RenderContext_t;
static int s_prefill_lines=192;
static void record_underflow(RenderContext_t* ctx,int reason,int owner) {
    (void)reason;(void)owner;ctx->error=1;
}
'''
for name, decl in (('lq_current', 'uint8_t*'), ('lq_commit', 'void'), ('lq_read', 'int')):
    code += function('src/output_common/line_queue.c', name, decl)
for name, decl in (('prepare_feed_claims', 'static void'), ('next_feed_line', 'static int'),
                   ('retrieve_line_isr', 'static bool')):
    code += function('src/output_lcd/render_lcd.c', name, decl)
code += r'''
typedef struct {int fixed,row,state,finish;} Producer;
static int simulate(int balanced,int pre0,int pre1,int cost0,int cost1) {
    uint8_t owners[N],ready[N]={0};
    uint32_t storage[2][Q];uint8_t* slots[2][Q];
    RenderContext_t ctx={.mode=balanced?MODE_BALANCED_FEED:0,
        .lines_total=N,.display_width=16,.display_height=N,.line_threads=owners};
    atomic_init(&ctx.lines_prepared,0);
    for(int row=0;row<N;++row)owners[row]=row%2;
    for(int t=0;t<2;++t) {
        LineQueue_t* q=&ctx.line_queues[t];q->size=Q;q->element_size=4;q->bufs=slots[t];
        atomic_init(&q->current,0);atomic_init(&q->last,0);
        for(int i=0;i<Q;++i)slots[t][i]=(uint8_t*)&storage[t][i];
    }
    prepare_feed_claims(&ctx);
    Producer p[2]={{.fixed=0},{.fixed=1}};
    int now=0,started=0,next_burst=0,start_time=0;
    const int pre[]={pre0,pre1},cost[]={cost0,cost1};
    for(int iterations=0;iterations<10000;++iterations) {
        for(int t=0;t<2;++t)if(p[t].state==2 && p[t].finish==now) {
            uint8_t* out=lq_current(&ctx.line_queues[t]);assert(out);
            uint32_t row=p[t].row;memcpy(out,&row,4);
            lq_commit(&ctx.line_queues[t]);ready[row]=1;p[t].state=0;
        }
        if(started && next_burst==now) {
            for(int i=0;i<8 && ctx.lines_consumed<N;++i) {
                uint32_t row=UINT32_MAX;int expected=ctx.lines_consumed;
                retrieve_line_isr(&ctx,(uint8_t*)&row);
                if(ctx.error)return 0;
                assert(row==(uint32_t)expected); // No duplicated, stale or reordered rows.
            }
            next_burst+=137;
        }
        for(int again=0;again<3;++again)for(int t=0;t<2;++t) {
            if(p[t].state==0) {
                p[t].row=next_feed_line(&ctx,&p[t].fixed);
                if(p[t].row>=N){p[t].state=3;continue;}
                __atomic_store_n(&owners[p[t].row],(uint8_t)t,__ATOMIC_RELEASE);
                p[t].state=1;
            }
            if(p[t].state!=1)continue;
            if(p[t].row==s_prefill_lines && !started) {
                int complete=1;
                for(int row=0;row<s_prefill_lines;++row)complete &= ready[row];
                if(!complete)continue;
                // Real driver primes two eight-row bounce buffers before the first EOF.
                for(int i=0;i<16;++i) {
                    uint32_t row=UINT32_MAX;int expected=ctx.lines_consumed;
                    retrieve_line_isr(&ctx,(uint8_t*)&row);assert(!ctx.error && row==(uint32_t)expected);
                }
                started=1;start_time=now;next_burst=now+137;
            }
            if(!lq_current(&ctx.line_queues[t]))continue;
            p[t].finish=now+(started?cost[t]:pre[t]);p[t].state=2;
        }
        if(ctx.lines_consumed==N) {
            assert(started && now-start_time<=12000);
            return 1;
        }
        int next=started?next_burst:1000000;
        for(int t=0;t<2;++t)if(p[t].state==2 && p[t].finish<next)next=p[t].finish;
        assert(next>now && next<1000000); // Includes prefill deadlock detection.
        now=next;
    }
    assert(!"simulation did not complete");return 0;
}
int main(void) {
    assert(s_prefill_lines/2<Q-1);
    // Timing scenarios are synthetic load models, not claimed hardware measurements.
    assert(simulate(0,21,21,21,21));assert(simulate(1,21,21,21,21));
    assert(!simulate(0,21,21,21,52));assert(simulate(1,21,21,21,52));
    assert(!simulate(0,21,21,18,64));assert(simulate(1,21,21,18,64));
    assert(simulate(1,3,80,21,52));assert(simulate(1,80,3,21,52));
    assert(!simulate(0,21,21,80,80));assert(!simulate(1,21,21,80,80));
    for(int a=8;a<=80;a+=4)for(int b=8;b<=80;b+=4) {
        int fixed=simulate(0,21,21,a,b),balanced=simulate(1,21,21,a,b);
        assert(!fixed || balanced);
    }
    puts("Feed balance: bounded fixed prefill, shared post-start claims, actual queue/ISR order; asymmetric-load failures reproduced and removed; genuine overload still reports underrun");
}
'''
with tempfile.TemporaryDirectory(prefix='balanced-feed-') as directory:
    path = Path(directory)
    (path / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-DCONFIG_IDF_TARGET_ESP32S31=1', '-fsanitize=address,undefined',
                    '-I'+str(root/'src'), str(path/'test.c'), '-o', str(path/'test')], check=True)
    subprocess.run([str(path/'test')], check=True)
    # Other LCD targets keep their original fixed row ownership, even if a
    # caller supplies the S31-specific hint. Compile with strict unused warnings.
    baseline = code[:code.index('int main(void) {')] + r"""
int main(void) {
    assert(simulate(0,21,21,21,21));
    assert(!simulate(0,21,21,21,52));
    assert(!simulate(1,21,21,21,52));
    puts("Other LCD targets: original fixed ownership retained");
}
"""
    (path / 'baseline.c').write_text(baseline)
    subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-I'+str(root/'src'),
                    str(path/'baseline.c'), '-o', str(path/'baseline')], check=True)
    subprocess.run([str(path/'baseline')], check=True)
