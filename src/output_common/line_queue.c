#include <assert.h>
#include <esp_attr.h>
#include <esp_heap_caps.h>
#include <esp_log.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "line_queue.h"
#include "render_method.h"

static inline int ceil_div(int x, int y) {
    return x / y + (x % y != 0);
}

/// Initialize the line queue and allocate memory.
LineQueue_t lq_init(int queue_len, int element_size) {
    LineQueue_t queue;
    queue.element_size = element_size;
    queue.size = queue_len;
    atomic_init(&queue.current, 0);
    atomic_init(&queue.last, 0);

    int elem_buf_size = ceil_div(element_size, 16) * 16;

    queue.bufs = calloc(queue.size, sizeof(uint8_t*));
    assert(queue.bufs != NULL);

    // The S31 LCD path copies each queued line into the internal DMA bounce
    // buffer before the peripheral consumes it. Its cached octal PSRAM is
    // therefore safe for the producer queue and keeps the large 1216-pixel
    // line store out of the internal heap. Keep the original internal-RAM
    // allocation for every other EPDiy target.
#if defined(CONFIG_IDF_TARGET_ESP32S31) && defined(RENDER_METHOD_LCD)
    const uint32_t queue_caps = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
#else
    const uint32_t queue_caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
#endif
    size_t line_q_bytes = 0;
    for (int i = 0; i < queue.size; i++) {
        queue.bufs[i] = heap_caps_aligned_alloc(16, elem_buf_size, queue_caps);
        assert(queue.bufs[i] != NULL);
        line_q_bytes += (size_t)elem_buf_size;
    }
#if defined(CONFIG_IDF_TARGET_ESP32S31) && defined(RENDER_METHOD_LCD)
    ESP_LOGD("epd_dram", "line_q elems=%d×%d=%u B PSRAM", queue.size, elem_buf_size,
             (unsigned)line_q_bytes);
#else
    ESP_LOGD("epd_dram", "line_q elems=%d×%d=%u B INTERNAL", queue.size, elem_buf_size,
             (unsigned)line_q_bytes);
#endif

    return queue;
}

/// Deinitialize the line queue and free memory.
void lq_free(LineQueue_t* queue) {
    for (int i = 0; i < queue->size; i++) {
        heap_caps_free(queue->bufs[i]);
    }

    free(queue->bufs);
}

uint8_t* IRAM_ATTR lq_current(LineQueue_t* queue) {
    int current = atomic_load_explicit(&queue->current, memory_order_acquire);
    int last = atomic_load_explicit(&queue->last, memory_order_acquire);

    if ((current + 1) % queue->size == last) {
        return NULL;
    }
    return queue->bufs[current];
}

void IRAM_ATTR lq_commit(LineQueue_t* queue) {
    int current = atomic_load_explicit(&queue->current, memory_order_acquire);
    int next = (current + 1) % queue->size;
    atomic_store_explicit(&queue->current, next, memory_order_release);
}

int IRAM_ATTR lq_read(LineQueue_t* queue, uint8_t* dst) {
    int current = atomic_load_explicit(&queue->current, memory_order_acquire);
    int last = atomic_load_explicit(&queue->last, memory_order_acquire);

    if (current == last) {
        return -1;
    }

    memcpy(dst, queue->bufs[last], queue->element_size);

    int next = (last + 1) % queue->size;
    atomic_store_explicit(&queue->last, next, memory_order_release);
    return 0;
}

void IRAM_ATTR lq_reset(LineQueue_t* queue) {
    atomic_store_explicit(&queue->current, 0, memory_order_relaxed);
    atomic_store_explicit(&queue->last, 0, memory_order_relaxed);
}
