#pragma once
#include "epd_internals.h"
#include <stdint.h>

// Actual target/old gray pairs remain intact. Each band starts one phase later.
static inline uint16_t epd_spatial_build(uint8_t* luts,const EpdWaveformPhases* phases,int frame) {
    int lastWhite=-1,lastDrive=-1;
    for(int f=phases->phases-1;f>=0 && (lastWhite<0 || lastDrive<0);--f) {
        const uint8_t* phase=phases->luts+f*64;
        if(lastWhite<0) for(int i=0;i<4;++i) if(phase[15*4+i]) {lastWhite=f;break;}
        if(lastDrive<0) for(int i=0;i<64;++i) if(phase[i]) {lastDrive=f;break;}
    }
    uint16_t changed=0;
    for(int band=0;band<10;++band) for(int target=0;target<16;++target) for(int old=0;old<16;++old) {
        const int local=frame-band;
        int action=0;
        if(local>=0 && local<phases->phases)
            action=(phases->luts[(local*16+target)*4+old/4]>>(6-2*(old&3)))&3;
        const int paperLocal=old==15 ? frame-9 : local;
        if(target==15 && old==15) {
            action=paperLocal>=0 && paperLocal<phases->phases ?
                (phases->luts[(paperLocal*16+15)*4+old/4]>>(6-2*(old&3)))&3 : 0;
        }
        // All paper pixels finish together, as in a non-spatial draw. Without
        // this, early bands remain neutral while later bands still drive.
        // Move the existing final white pulse, rather than adding a scan/dose.
        if(target==15 && lastWhite>=0) {
            if(paperLocal==lastWhite) action=0;
            if(frame==lastDrive+9)
                action=(phases->luts[(lastWhite*16+15)*4+old/4]>>(6-2*(old&3)))&3;
        }
        uint8_t* entry=luts+band*256+target*16+old;
        if(*entry!=action)changed|=(uint16_t)(1u<<band);
        *entry=action;
    }
    return changed;
}

static inline void epd_spatial_bands(uint8_t* bands,int size,int reverse) {
    for(int i=0;i<size;++i) bands[i]=(reverse ? size-1-i : i)*10/size;
}
// Expand four packed target/old pairs with one aligned PSRAM load. S31 consumes
// the first pixel in the high bits. Force inline into the IRAM/O3 feeder rather
// than outlining this hot loop into a size-optimized flash function.
static inline __attribute__((always_inline)) uint8_t epd_spatial_lookup4(uint32_t in,const uint8_t* lut) {
    if(in==UINT32_MAX)return lut[255]*0x55u;
    return (lut[in&255]<<6)|(lut[(in>>8)&255]<<4)|(lut[(in>>16)&255]<<2)|lut[in>>24];
}
static inline __attribute__((always_inline)) void epd_spatial_span(const uint8_t* input,uint8_t* output,
                                                               int words,const uint8_t* lut) {
    const uint32_t* src=(const uint32_t*)input;
    int i=0;
    const uint8_t paper=lut[255]*0x55u;
    for(;i+4<=words;i+=4) {
        const uint32_t a=src[i],b=src[i+1],c=src[i+2],d=src[i+3];
        if((a&b&c&d)==UINT32_MAX) {
            output[i]=paper;output[i+1]=paper;output[i+2]=paper;output[i+3]=paper;
        } else {
            output[i]=epd_spatial_lookup4(a,lut);
            output[i+1]=epd_spatial_lookup4(b,lut);
            output[i+2]=epd_spatial_lookup4(c,lut);
            output[i+3]=epd_spatial_lookup4(d,lut);
        }
    }
    for(;i<words;++i) output[i]=epd_spatial_lookup4(src[i],lut);
}
static inline __attribute__((always_inline)) void epd_spatial_line(const uint8_t* input,uint8_t* output,int width,
                                                               const uint8_t* luts,const uint8_t* bands,int by_y,int row) {
    if(by_y) {
        epd_spatial_span(input,output,width/4,luts+bands[row]*256);
        return;
    }
    // Landscape: bulk-convert aligned spans; only the nine band boundaries
    // need individual per-pixel LUT selection. No extra internal buffer.
    int x=0;
    while(x<width) {
        const int band=bands[x];
        int end=x;
        while(end+4<=width && bands[end]==band && bands[end+3]==band) end+=4;
        if(end>x) {
            epd_spatial_span(input+x,output+x/4,(end-x)/4,luts+band*256);
            x=end;
        } else {
            output[x/4]=(luts[bands[x]*256+input[x]]<<6)|
                (luts[bands[x+1]*256+input[x+1]]<<4)|
                (luts[bands[x+2]*256+input[x+2]]<<2)|luts[bands[x+3]*256+input[x+3]];
            x+=4;
        }
    }
}
static inline void epd_spatial_prepare_rows(const uint8_t* input,uint8_t* output,int width,int first,int end_row,
                                           const uint8_t* luts,const uint8_t* bands,int by_y,uint16_t changed) {
    if(!changed)return;
    if(by_y) {
        for(int row=first;row<end_row;++row)
            if(changed&(1u<<bands[row]))
                epd_spatial_span(input+row*width,output+row*(width/4),width/4,luts+bands[row]*256);
        return;
    }
    // Work out horizontal spans once per phase, rather than for every row.
    for(int x=0;x<width;) {
        const int band=bands[x];
        int end=x;
        while(end+4<=width && bands[end]==band && bands[end+3]==band)end+=4;
        if(end>x) {
            if(changed&(1u<<band))
                for(int row=first;row<end_row;++row)
                    epd_spatial_span(input+row*width+x,output+row*(width/4)+x/4,(end-x)/4,luts+band*256);
            x=end;
        } else {
            const unsigned mask=(1u<<bands[x])|(1u<<bands[x+1])|(1u<<bands[x+2])|(1u<<bands[x+3]);
            if(changed&mask)for(int row=first;row<end_row;++row) {
                const uint8_t* pixels=input+row*width+x;
                output[row*(width/4)+x/4]=(luts[bands[x]*256+pixels[0]]<<6)|
                    (luts[bands[x+1]*256+pixels[1]]<<4)|
                    (luts[bands[x+2]*256+pixels[2]]<<2)|luts[bands[x+3]*256+pixels[3]];
            }
            x+=4;
        }
    }
}

static inline void epd_spatial_prepare_frame(const uint8_t* input,uint8_t* output,int width,int height,
                                           const uint8_t* luts,const uint8_t* bands,int by_y,uint16_t changed) {
    epd_spatial_prepare_rows(input,output,width,0,height,luts,bands,by_y,changed);
}
static inline void epd_spatial_prepare_worker(const uint8_t* input,uint8_t* output,int width,int height,
    const uint8_t* luts,const uint8_t* bands,int by_y,uint16_t changed,int worker) {
    // The output is 64-byte aligned; pick a contiguous split with the same
    // alignment so the two workers never write the same cache line.
    int block=1;
    while((block*(width/4))&63)block*=2;
    const int split=((height/2)/block)*block;
    epd_spatial_prepare_rows(input,output,width,worker?split:0,worker?height:split,luts,bands,by_y,changed);
}
