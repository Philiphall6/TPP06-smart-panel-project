#pragma once

// The mapping belongs to the standalone daemon, never to the connected UI.
// Build one explicitly identified variant; changing it requires a guarded
// service update. No GPIO probing or automatic wiring detection.
#ifndef TPP06_SERVICE_KEY_MAP
#define TPP06_SERVICE_KEY_MAP "123"
#endif
namespace tpp06_service {
inline constexpr char KEY_MAP[] = TPP06_SERVICE_KEY_MAP;
constexpr bool valid_key_map() {
  return sizeof(KEY_MAP) == 4 && KEY_MAP[0] >= '1' && KEY_MAP[0] <= '3' &&
         KEY_MAP[1] >= '1' && KEY_MAP[1] <= '3' && KEY_MAP[2] >= '1' && KEY_MAP[2] <= '3' &&
         KEY_MAP[0] != KEY_MAP[1] && KEY_MAP[0] != KEY_MAP[2] && KEY_MAP[1] != KEY_MAP[2];
}
static_assert(valid_key_map(), "Expected a permutation of 123 in F1/F2/F3 order");
template<class Engine> void apply_key_map(Engine &engine) {
  for (unsigned i = 0; i < 3; ++i) engine.set_key_channel(i, KEY_MAP[i] - '1');
}
}  // namespace tpp06_service
