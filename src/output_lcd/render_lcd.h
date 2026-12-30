#pragma once

#include "../output_common/render_context.h"

/**
 * Lighten / darken picels using the LCD driving method.
 */
void epd_push_pixels_lcd(RenderContext_t* ctx, short time, int color);

/**
 * Do a full update cycle with a configured context.
 */
void lcd_do_update(RenderContext_t* ctx);

/**
 * Worker thread for output calculation.
 * In LCD mode, both threads do the same thing.
 */
void lcd_calculate_frame(RenderContext_t* ctx, int thread_id);

#if FREEINK_DEVICE_METALIO_EINK4_PLUS
enum { EPD_LCD_SPATIAL_PREP_JOB=2 };
void lcd_run_spatial_job(RenderContext_t* ctx,int worker,uint32_t job);
#endif
