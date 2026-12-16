#pragma once
#include "esphome/components/display/display.h"
#include "esphome/components/lvgl/lvgl_esphome.h"
#include "esphome/components/vnc/vnc_client.h"
#include "surface.h"
#include "view_state.h"
#include "pointer.h"
#include "frame_pacer.h"
#include "loop_budget.h"

namespace esphome::tpp06_vnc_view {
class VncView : public display::Display {
 public:
  void set_client(vnc::VncClient *client) { client_ = client; }
  void set_ui(lvgl::LvglComponent *ui) { ui_ = ui; }
  void set_return_bar_height(uint16_t height) { return_bar_height_ = height; }
  void setup() override;
  void loop() override;
  void update() override;
  void on_shutdown() override { close(); }
  void dump_config() override;
  float get_setup_priority() const override { return -50.0f; }
  display::DisplayType get_display_type() override { return display::DISPLAY_TYPE_COLOR; }
  int get_width() override { return Surface::WIDTH; }
  int get_height() override { return Surface::HEIGHT; }
  void draw_pixel_at(int x, int y, Color color) override;
  void bind_opener(lv_obj_t *logo);
  void open();
  void close();
  bool is_open() const { return state_.active; }

 protected:
  int get_width_internal() override { return Surface::WIDTH; }
  int get_height_internal() override { return Surface::HEIGHT; }
  void draw_pixels_internal(int x, int y, int w, int h, const uint8_t *ptr,
                            display::ColorBitness bitness, bool big_endian,
                            int x_offset, int y_offset, int x_pad) override;
  bool build_overlay_();
  void release_pointer_();
  void present_();
  static void pointer_event_(lv_event_t *event);
  static void open_event_(lv_event_t *event);
  static void close_event_(lv_event_t *event);

  Surface surface_;
  ViewState state_;
  PointerGesture pointer_;
  FramePacer frame_pacer_;
  BrowserLoopBudget loop_budget_;
  vnc::VncClient *client_{nullptr};
  lvgl::LvglComponent *ui_{nullptr};
  lv_obj_t *opener_{nullptr};
  lv_obj_t *overlay_{nullptr};
  lv_obj_t *image_{nullptr};
  lv_obj_t *message_{nullptr};
  lv_image_dsc_t descriptor_{};
  bool first_frame_pending_{false};
  uint32_t last_receive_ms_{0};
  uint16_t return_bar_height_{32};
};
}  // namespace esphome::tpp06_vnc_view
