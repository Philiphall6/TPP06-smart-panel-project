#include "vnc_view.h"
#include "esphome/components/display/display_color_utils.h"
#include "esphome/core/hal.h"
#include "esphome/core/application.h"
#include "esphome/core/log.h"

namespace esphome::tpp06_vnc_view {
static const char *const TAG = "tpp06.web_view";

void VncView::setup() {
  // Setup precedes the first main loop. Do not connect just because the device boots.
  client_->disconnect();
  client_->add_on_connect_callback([this]() {
    if (state_.active) state_.connected = true;
  });
  client_->add_on_disconnect_callback([this]() { state_.lost(); });
}

void VncView::dump_config() {
  ESP_LOGCONFIG(TAG, "Optional browser viewport: 320x424 + %upx local Return bar", return_bar_height_);
  ESP_LOGCONFIG(TAG, "Framebuffer and physical touch remain owned by LVGL");
  ESP_LOGCONFIG(TAG, "Changed regions only; duplicate pixels and stationary pointer events skipped");
  ESP_LOGCONFIG(TAG, "Frame/quiet-period presentation; minimum interval 16ms (not a network FPS guarantee)");
  ESP_LOGCONFIG(TAG, "Main-loop sleep capped at 8ms while open; restored on local return");
}

void VncView::bind_opener(lv_obj_t *logo) {
  if (!logo || opener_) return;
  opener_ = logo;
  lv_obj_set_clickable(logo, true);
  lv_obj_set_ext_click_area(logo, 8);
  lv_obj_add_event_cb(logo, open_event_, LV_EVENT_CLICKED, this);
}

void VncView::open_event_(lv_event_t *event) {
  static_cast<VncView *>(lv_event_get_user_data(event))->open();
}

void VncView::close_event_(lv_event_t *event) {
  // Defer until the next component loop; never re-enter the VNC parser/LVGL event dispatch.
  static_cast<VncView *>(lv_event_get_user_data(event))->state_.close_pending = true;
}

bool VncView::build_overlay_() {
  if (overlay_) return true;
  if (ui_->get_width() != 320 || ui_->get_height() != 480 || !surface_.allocate()) {
    ESP_LOGW(TAG, "Browser requires 320x480 and a 271360-byte buffer; staying local");
    return false;
  }
  descriptor_.header.magic = LV_IMAGE_HEADER_MAGIC;
  descriptor_.header.cf = LV_COLOR_FORMAT_RGB565;
  descriptor_.header.w = Surface::WIDTH;
  descriptor_.header.h = Surface::HEIGHT;
  descriptor_.header.stride = Surface::WIDTH * 2;
  descriptor_.data_size = Surface::BYTES;
  descriptor_.data = surface_.data();

  overlay_ = lv_obj_create(lv_display_get_layer_top(ui_->get_disp()));
  lv_obj_remove_style_all(overlay_);
  lv_obj_set_pos(overlay_, 0, 0);
  lv_obj_set_size(overlay_, 320, 480);
  lv_obj_set_style_bg_color(overlay_, lv_color_hex(0x10131B), 0);
  lv_obj_set_style_bg_opa(overlay_, LV_OPA_COVER, 0);
  lv_obj_set_scrollable(overlay_, false);
  lv_obj_set_clickable(overlay_, true);
  lv_obj_set_hidden(overlay_, true);

  image_ = lv_image_create(overlay_);
  lv_image_set_src(image_, &descriptor_);
  lv_obj_set_pos(image_, 0, 0);
  lv_obj_set_clickable(image_, true);
  lv_obj_set_scrollable(image_, false);
  lv_obj_set_gesture_bubble(image_, false);
  lv_obj_add_event_cb(image_, pointer_event_, LV_EVENT_PRESSED, this);
  lv_obj_add_event_cb(image_, pointer_event_, LV_EVENT_PRESSING, this);
  lv_obj_add_event_cb(image_, pointer_event_, LV_EVENT_RELEASED, this);
  lv_obj_add_event_cb(image_, pointer_event_, LV_EVENT_PRESS_LOST, this);

  message_ = lv_label_create(overlay_);
  lv_label_set_text(message_, "Connexion Home Assistant...\nRetour disponible en bas");
  lv_obj_set_width(message_, 292);
  lv_obj_set_pos(message_, 14, 160);
  lv_obj_set_style_text_color(message_, lv_color_hex(0xF5F6FA), 0);
  lv_obj_set_style_text_align(message_, LV_TEXT_ALIGN_CENTER, 0);
  lv_obj_set_clickable(message_, false);

  auto *back = lv_button_create(overlay_);
  lv_obj_set_pos(back, 0, 424);
  // Default: one compact line. Existing installations can retain their 56px
  // button. Neither geometry covers browser pixels or forwards Return to HA.
  lv_obj_set_size(back, 320, return_bar_height_);
  lv_obj_set_style_radius(back, 0, 0);
  lv_obj_set_style_bg_color(back, lv_color_hex(0x245A88), 0);
  lv_obj_set_scrollable(back, false);
  lv_obj_set_gesture_bubble(back, false);
  auto *label = lv_label_create(back);
  lv_label_set_text(label, LV_SYMBOL_LEFT "  Retour ESPHome");
  lv_obj_center(label);
  lv_obj_add_event_cb(back, close_event_, LV_EVENT_CLICKED, this);
  return true;
}

void VncView::open() {
  if (state_.active || !ui_ || !client_ || ui_->is_paused() || !build_overlay_()) return;
  if (!state_.open(millis())) return;
  loop_budget_.acquire(App);
  surface_.clear();
  frame_pacer_.reset();
  first_frame_pending_ = false;
  lv_obj_set_hidden(message_, false);
  lv_obj_set_hidden(overlay_, false);
  lv_obj_move_foreground(overlay_);
  lv_obj_invalidate(image_);
  // The finger that opens the view must not also press a remote HA control.
  if (auto *input = lv_indev_active()) lv_indev_wait_release(input);
  client_->connect();
  ESP_LOGI(TAG, "Browser opened; local controls keep running");
}

void VncView::release_pointer_() {
  pointer_.cancel([this](int x, int y, uint8_t buttons) { return client_->send_pointer(x, y, buttons); });
}

void VncView::close() {
  if (!state_.active) return;
  release_pointer_();
  state_.close();  // Before disconnect: its callback must not schedule another close.
  frame_pacer_.reset();
  client_->disconnect();
  loop_budget_.release(App);
  first_frame_pending_ = false;
  surface_.take_damage();
  lv_obj_set_hidden(overlay_, true);
  if (auto *input = lv_indev_active()) lv_indev_wait_release(input);
  ESP_LOGI(TAG, "Returned to local ESPHome interface");
}

void VncView::loop() {
  if (state_.must_close(millis(), ui_->is_paused())) { close(); return; }
  // Upstream may defer update() during its display-startup grace period or
  // when configured to batch animations. Keep visible progress/first-frame
  // handling independent of that policy, but coalesce arriving chunks until
  // a quiet interval. This is a single surface, not atomic double buffering.
  if (state_.active && (first_frame_pending_ || surface_.has_damage()) &&
      uint32_t(millis() - last_receive_ms_) >= FramePacer::MIN_INTERVAL_MS)
    frame_pacer_.request();
  present_();
}

void VncView::update() {
  // Called by the VNC client after it has decoded a framebuffer update.
  // Do not redraw LVGL for every chunk/row that arrives from the network.
  if (!state_.active || !image_ || (!first_frame_pending_ && !surface_.has_damage())) return;
  frame_pacer_.request();
  present_();
}

void VncView::present_() {
  if (!state_.active || !image_ || !frame_pacer_.take(millis())) return;
  const bool first_frame = !state_.frame_seen;
  first_frame_pending_ = false;
  state_.frame_seen = true;
  if (first_frame) lv_obj_set_hidden(message_, true);
  lv_area_t origin;
  lv_obj_get_coords(image_, &origin);
  const auto damage = surface_.take_damage();
  for (size_t i = 0; i < damage.count; ++i) {
    const auto &rect = damage.rects[i];
    const lv_area_t area{origin.x1 + rect.x1, origin.y1 + rect.y1,
                         origin.x1 + rect.x2, origin.y1 + rect.y2};
    lv_obj_invalidate_area(image_, &area);
  }
}

void VncView::draw_pixel_at(int x, int y, Color color) {
  if (!state_.active) return;
  if (surface_.pixel(x, y, display::ColorUtil::color_to_565(color))) {
    last_receive_ms_ = App.get_loop_component_start_time();
    if (!state_.frame_seen) first_frame_pending_ = true;
  }
}

void VncView::draw_pixels_internal(int x, int y, int w, int h, const uint8_t *ptr,
                                 display::ColorBitness bitness, bool big_endian,
                                 int x_offset, int y_offset, int x_pad) {
  if (!state_.active) return;
  if (bitness != display::COLOR_BITNESS_565) {
    Display::draw_pixels_internal(x, y, w, h, ptr, bitness, big_endian, x_offset, y_offset, x_pad);
    return;
  }
  if (surface_.block(x, y, w, h, ptr, big_endian, x_offset, y_offset, x_pad)) {
    last_receive_ms_ = App.get_loop_component_start_time();
    if (!state_.frame_seen) first_frame_pending_ = true;
  }
}

void VncView::pointer_event_(lv_event_t *event) {
  auto *self = static_cast<VncView *>(lv_event_get_user_data(event));
  auto code = lv_event_get_code(event);
  auto send = [self](int x, int y, uint8_t buttons) { return self->client_->send_pointer(x, y, buttons); };
  if (code == LV_EVENT_PRESS_LOST) {
    self->release_pointer_();
    return;
  }
  if (code == LV_EVENT_RELEASED) {
    if (self->state_.connected && !self->state_.close_pending) self->pointer_.release(send);
    else self->release_pointer_();
    return;
  }
  auto *input = lv_event_get_indev(event);
  if (!input) return;
  lv_point_t point;
  lv_indev_get_point(input, &point);
  lv_area_t rect;
  lv_obj_get_coords(self->image_, &rect);
  int x = point.x - rect.x1, y = point.y - rect.y1;
  if (!self->state_.can_point(x, y)) { self->release_pointer_(); return; }
  // Re-entry after leaving the viewport requires a new press. No tap is emitted
  // while deciding whether the user intends to scroll the page.
  if (code == LV_EVENT_PRESSED) self->pointer_.press(x, y, millis(), send);
  else if (code == LV_EVENT_PRESSING) self->pointer_.move(x, y, millis(), send);
}
}  // namespace esphome::tpp06_vnc_view
