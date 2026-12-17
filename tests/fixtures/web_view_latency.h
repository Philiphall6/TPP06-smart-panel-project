#pragma once
#include <chrono>
#include <cstdio>
#include <cstring>
#include "lvgl.h"

// Real LVGL software flush, only into this test observer. No device writes.
namespace web_view_latency {
inline uint32_t flushes = 0;
inline uint16_t seen = 0;
inline void flush(lv_display_t *display, const lv_area_t *area, uint8_t *pixels) {
  ++flushes;
  // Last pixel of the remote viewport: a fragmented full frame must reach its
  // last row, not merely display its first arriving bytes, to count as shown.
  if (area->x1 <= 319 && area->x2 >= 319 && area->y1 <= 423 && area->y2 >= 423) {
    uint16_t pixel;
    const size_t offset = (423-area->y1)*(area->x2-area->x1+1)+(319-area->x1);
    std::memcpy(&pixel, pixels+offset*2, 2);
    if (pixel > 0x1000 && pixel <= 0x1040 && pixel != seen) {
      seen = pixel;
      auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
          std::chrono::steady_clock::now().time_since_epoch()).count();
      std::printf("PERF_FRAME %u %lld %u\n", unsigned(pixel-0x1000), (long long)ns, flushes);
      std::fflush(stdout);
    }
  }
  lv_display_flush_ready(display);
}
}
