#pragma once
#include <cstddef>
#include <cstdint>

namespace esphome::tpp06_vnc_view {
// Fixed memory and bounded LVGL invalidation count. Coordinates are inclusive.
// 16px tiles match Hextile; raw updates use the same tracker.
class Damage {
 public:
  static constexpr int WIDTH = 320, HEIGHT = 424, TILE = 16;
  static constexpr int COLS = WIDTH / TILE, ROWS = (HEIGHT + TILE - 1) / TILE;
  static constexpr size_t MAX_RECTS = 8;
  struct Rect { int x1, y1, x2, y2; };
  struct Batch { Rect rects[MAX_RECTS]{}; size_t count{0}; };
  bool empty() const { return !pending_; }
  void clear() {
    for (auto &row : rows_) row = 0;
    pending_ = false;
  }
  void mark(int x1, int y1, int x2, int y2) {
    if (x1 < 0 || y1 < 0 || x2 >= WIDTH || y2 >= HEIGHT || x1 > x2 || y1 > y2) return;
    const uint32_t bits = ((uint32_t(1) << (x2 / TILE + 1)) - 1) &
                          ~((uint32_t(1) << (x1 / TILE)) - 1);
    for (int row = y1 / TILE; row <= y2 / TILE; ++row) rows_[row] |= bits;
    pending_ = true;
  }
  Batch take() {
    Batch batch;
    if (!pending_) return batch;
    Rect bounds{WIDTH, HEIGHT, -1, -1};
    bool overflow = false;
    for (int row = 0; row < ROWS; ++row) {
      for (int col = 0; col < COLS;) {
        if (!(rows_[row] & (uint32_t(1) << col))) { ++col; continue; }
        int start = col++;
        while (col < COLS && (rows_[row] & (uint32_t(1) << col))) ++col;
        Rect rect{start * TILE, row * TILE, col * TILE - 1, (row + 1) * TILE - 1};
        if (rect.y2 >= HEIGHT) rect.y2 = HEIGHT - 1;
        if (rect.x1 < bounds.x1) bounds.x1 = rect.x1;
        if (rect.y1 < bounds.y1) bounds.y1 = rect.y1;
        if (rect.x2 > bounds.x2) bounds.x2 = rect.x2;
        if (rect.y2 > bounds.y2) bounds.y2 = rect.y2;
        if (overflow) continue;
        bool merged = false;
        for (size_t i = 0; i < batch.count; ++i) {
          auto &previous = batch.rects[i];
          if (previous.x1 == rect.x1 && previous.x2 == rect.x2 && previous.y2 + 1 == rect.y1) {
            previous.y2 = rect.y2;
            merged = true;
            break;
          }
        }
        if (!merged) {
          if (batch.count == MAX_RECTS) overflow = true;
          else batch.rects[batch.count++] = rect;
        }
      }
    }
    // A pathological fragmented frame must not exhaust LVGL's invalidation list.
    if (overflow) { batch.rects[0] = bounds; batch.count = 1; }
    clear();
    return batch;
  }
 private:
  uint32_t rows_[ROWS]{};
  bool pending_{false};
};
}  // namespace esphome::tpp06_vnc_view
