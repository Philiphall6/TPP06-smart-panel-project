// Offline real-LVGL render comparison. No sockets, devices or Home Assistant.
#include <lvgl.h>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <sys/resource.h>
#define Surface BaselineSurface
#include BASELINE_SURFACE_HEADER
#undef Surface
#include "surface.h"
using namespace esphome::tpp06_vnc_view;

extern "C" {
void lv_mem_init() {}
void lv_mem_deinit() {}
void *lv_malloc_core(size_t n) { return std::malloc(n); }
void lv_free_core(void *p) { std::free(p); }
void *lv_realloc_core(void *p, size_t n) { return std::realloc(p, n); }
void lv_mem_monitor_core(lv_mem_monitor_t *m) { std::memset(m, 0, sizeof(*m)); }
lv_result_t lv_mem_test_core() { return LV_RESULT_OK; }
}

struct Output {
  uint64_t pixels{0}, flushes{0};
  std::vector<uint8_t> screen = std::vector<uint8_t>(320 * 480 * 2, 0);
};
static void invalidate(BaselineSurface &, lv_obj_t *image) { lv_obj_invalidate(image); }
static void invalidate(Surface &surface, lv_obj_t *image) {
  auto batch = surface.take_damage();
  for (size_t i = 0; i < batch.count; ++i) {
    auto &r = batch.rects[i];
    lv_area_t area{r.x1, r.y1, r.x2, r.y2};
    lv_obj_invalidate_area(image, &area);
  }
}

template<class S> void run(const char *mode, const char *scenario, int frames) {
  S surface;
  assert(surface.allocate());
  Output output;
  std::vector<uint8_t> draw_buffer(320 * 480 * 2 / 4);
  auto *display = lv_display_create(320, 480);
  lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
  lv_display_set_buffers(display, draw_buffer.data(), nullptr, draw_buffer.size(), LV_DISPLAY_RENDER_MODE_PARTIAL);
  lv_display_set_user_data(display, &output);
  lv_display_set_flush_cb(display, [](lv_display_t *d, const lv_area_t *a, uint8_t *pixels) {
    auto *out = static_cast<Output *>(lv_display_get_user_data(d));
    assert(a->x1 >= 0 && a->y1 >= 0 && a->x2 < 320 && a->y2 < 480);
    const int width = a->x2 - a->x1 + 1, height = a->y2 - a->y1 + 1;
    out->pixels += width * height;
    out->flushes++;
    for (int row = 0; row < height; ++row)
      std::memcpy(out->screen.data() + ((a->y1 + row) * 320 + a->x1) * 2,
                  pixels + row * width * 2, width * 2);
    lv_display_flush_ready(d);
  });
  auto *root = lv_display_get_screen_active(display);
  lv_obj_remove_style_all(root);
  lv_obj_set_style_bg_color(root, lv_color_hex(0x10131b), 0);
  lv_obj_set_style_bg_opa(root, LV_OPA_COVER, 0);
  lv_image_dsc_t descriptor{};
  descriptor.header.magic = LV_IMAGE_HEADER_MAGIC;
  descriptor.header.cf = LV_COLOR_FORMAT_RGB565;
  descriptor.header.w = 320;
  descriptor.header.h = 424;
  descriptor.header.stride = 640;
  descriptor.data_size = S::BYTES;
  descriptor.data = surface.data();
  auto *image = lv_image_create(root);
  lv_image_set_src(image, &descriptor);
  lv_obj_set_pos(image, 0, 0);
  lv_refr_now(display);
  output.pixels = output.flushes = 0;
  std::vector<uint8_t> source(S::BYTES, 0);
  auto start = std::chrono::steady_clock::now();
  for (int frame = 0; frame < frames; ++frame) {
    int x = 0, y = 0, w = 320, h = 424;
    if (std::strcmp(scenario, "small_tile") == 0) { x = 48; y = 64; w = h = 32; }
    if (std::strcmp(scenario, "raw_one_pixel") == 0) {
      source[(75 * 320 + 90) * 2] = frame % 2 ? 0x1f : 0xff;
    } else if (std::strcmp(scenario, "duplicate_full") != 0) {
      std::memset(source.data(), frame % 2 ? 0x1f : 0xff, w * h * 2);
    }
    assert(surface.block(x, y, w, h, source.data(), false, 0, 0, 0));
    invalidate(surface, image);
    lv_refr_now(display);
    // Compare rendered pixels, not just dirty counters. This catches dropped updates.
    assert(std::memcmp(output.screen.data(), surface.data(), S::BYTES) == 0);
  }
  auto us = std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now() - start).count();
  std::printf("{\"mode\":\"%s\",\"scenario\":\"%s\",\"frames\":%d,\"flushed_pixels\":%llu,\"flushes\":%llu,\"elapsed_us\":%lld,\"pixels_verified\":true}\n",
              mode, scenario, frames, (unsigned long long)output.pixels,
              (unsigned long long)output.flushes, (long long)us);
  lv_display_delete(display);
}
int main(int argc, char **argv) {
  const int frames = argc == 2 ? std::atoi(argv[1]) : 200;
  if (frames < 1 || frames > 500) return 2;
  const rlimit cpu{20, 20}, address{32 * 1024 * 1024, 32 * 1024 * 1024};
  if (setrlimit(RLIMIT_CPU, &cpu) || setrlimit(RLIMIT_AS, &address)) return 2;
  lv_init();
  for (auto scenario : {"small_tile", "raw_one_pixel", "duplicate_full", "full_change"}) {
    run<BaselineSurface>("baseline", scenario, frames);
    run<Surface>("candidate", scenario, frames);
  }
}
