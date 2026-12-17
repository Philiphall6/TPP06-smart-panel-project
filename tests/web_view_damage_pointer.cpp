#include <cassert>
#include <climits>
#include <cstring>
#include <random>
#include <tuple>
#include <vector>
#include "surface.h"
#include "pointer.h"
using namespace esphome::tpp06_vnc_view;
using Event = std::tuple<int, int, int>;

static bool covers(const Damage::Batch &batch, int x, int y) {
  for (size_t i = 0; i < batch.count; ++i) {
    const auto &r = batch.rects[i];
    assert(r.x1 >= 0 && r.y1 >= 0 && r.x2 < 320 && r.y2 < 424);
    if (r.x1 <= x && x <= r.x2 && r.y1 <= y && y <= r.y2) return true;
  }
  return false;
}

int main() {
  Surface s;
  assert(s.allocate());
  assert(!s.has_damage());
  assert(s.pixel(1, 1, 0)); // valid all-black first frame, but no pixel difference
  assert(!s.has_damage());
  assert(s.pixel(1, 1, 0xffff));
  auto batch = s.take_damage();
  assert(batch.count == 1 && covers(batch, 1, 1));
  assert(batch.rects[0].x2 == 15 && batch.rects[0].y2 == 15);
  assert(s.pixel(1, 1, 0xffff) && !s.has_damage());
  assert(s.pixel(319, 423, 7));
  batch = s.take_damage();
  assert(batch.count == 1 && batch.rects[0].y2 == 423 && covers(batch, 319, 423));
  assert(!s.pixel(-1, 0, 0) && !s.has_damage());
  s.clear();
  std::vector<uint8_t> row(640, 0);
  row[250] = 1;
  assert(s.block(0, 10, 320, 1, row.data(), false, 0, 0, 0));
  batch = s.take_damage();
  assert(batch.count == 1 && batch.rects[0].x1 == 112 && batch.rects[0].x2 == 127);
  assert(s.block(0, 10, 320, 1, row.data(), false, 0, 0, 0) && !s.has_damage());
  const uint8_t be[] = {0x12, 0x34, 0x56, 0x78};
  assert(s.block(25, 25, 2, 1, be, true, 0, 0, 0));
  assert(s.take_damage().count > 0);
  assert(s.block(25, 25, 2, 1, be, true, 0, 0, 0) && !s.has_damage());
  assert(s.pixel(0, 0, 1)); s.clear();
  assert(!s.has_damage());

  // Random damage, including fragmentation fallback: every changed pixel must
  // remain covered and the invalidation count must stay bounded.
  std::mt19937 rng(42);
  for (int round = 0; round < 1000; ++round) {
    Damage damage;
    std::vector<std::pair<int, int>> points;
    for (unsigned i = 0, n = 1 + rng() % 100; i < n; ++i) {
      int x = rng() % 320, y = rng() % 424;
      points.emplace_back(x, y);
      damage.mark(x, y, x, y);
    }
    auto got = damage.take();
    assert(got.count > 0 && got.count <= Damage::MAX_RECTS && damage.empty());
    for (auto p : points) assert(covers(got, p.first, p.second));
    assert(damage.take().count == 0);
  }
  Damage full;
  full.mark(0, 0, 319, 423);
  batch = full.take();
  assert(batch.count == 1 && covers(batch, 0, 0) && covers(batch, 319, 423));

  PointerGesture p;
  std::vector<Event> events;
  auto send = [&events](int x, int y, uint8_t mask) { events.emplace_back(x, y, mask); return true; };
  p.press(100, 100, 0, send);
  p.move(103, 102, 100, send);
  assert(events.empty());
  p.release(send);
  assert((events == std::vector<Event>{{100,100,1}, {100,100,0}}));
  events.clear();
  p.press(100, 200, 0, send);
  p.move(102, 150, 100, send); // finger up -> wheel down, no left click
  p.release(send);
  assert((events == std::vector<Event>{{100,200,16},{100,200,0},{100,200,16},{100,200,0}}));
  events.clear();
  p.press(100, 100, 0, send);
  p.move(100, 150, 100, send);
  p.release(send);
  assert(events.size() == 4 && std::get<2>(events[0]) == 8);
  events.clear();
  p.press(100, 100, 0, send);
  p.move(160, 103, 100, send); // horizontal: HA drag starts at original point
  for (int i = 0; i < 20; ++i) p.move(160, 103, 120+i, send);
  p.move(180, 105, 200, send);
  p.release(send);
  assert((events == std::vector<Event>{{100,100,1},{160,103,1},{180,105,1},{180,105,0}}));
  events.clear();
  p.press(100, 100, UINT32_MAX - 100, send);
  p.move(100, 100, 300, send); // timer wrap; hold activates native mouse dragging
  p.move(100, 160, 350, send); // can drag vertical sliders after hold
  p.cancel(send);
  assert((events == std::vector<Event>{{100,100,1},{100,160,1},{100,160,0}}));
  events.clear();
  p.press(1, 1, 0, send);
  p.cancel(send); // leaving viewport/press lost must not click
  p.release(send);
  p.move(2, 2, 100, send);
  assert(events.empty() && !p.active());
  auto fail = [](int, int, uint8_t) { return false; };
  p.press(10,10,0,send);
  p.move(40,10,100,fail);
  p.release(send);
  assert(events.empty());
  // One wheel release can fail; retry it before the next press, no replay.
  p.press(100,200,0,send);
  int calls = 0;
  auto flaky = [&](int x, int y, uint8_t mask) {
    if (++calls == 2) return false;
    return send(x,y,mask);
  };
  p.move(100,176,100,flaky);
  p.move(100,152,150,send);
  p.release(send);
  assert((events == std::vector<Event>{{100,200,16},{100,200,0},{100,200,16},{100,200,0}}));
}
