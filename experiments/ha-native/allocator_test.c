#include "bounded_allocator.h"
#include <assert.h>
#include <string.h>
int main(void) {
  JSMallocState s = {0, 0, 1024, NULL};
  assert(tpp06_malloc(&s, 0) == NULL);
  assert(tpp06_malloc(&s, SIZE_MAX) == NULL);
  assert(tpp06_malloc(&s, 1024) == NULL);
  unsigned char *p = tpp06_malloc(&s, 32);
  assert(p && (uintptr_t)p % _Alignof(max_align_t) == 0);
  memset(p, 0xa5, 32);
  size_t count = s.malloc_size;
  assert(tpp06_realloc(&s, p, SIZE_MAX) == NULL);
  assert(tpp06_realloc(&s, p, 1024) == NULL);
  assert(s.malloc_size == count && s.malloc_count == 1);
  for (unsigned i = 0; i < 32; ++i) assert(p[i] == 0xa5);
  p = tpp06_realloc(&s, p, 512);
  assert(p && tpp06_usable(p) == 512 && s.malloc_count == 1);
  for (unsigned i = 0; i < 32; ++i) assert(p[i] == 0xa5);
  p = tpp06_realloc(&s, p, 8);
  assert(p && tpp06_usable(p) == 8);
  assert(tpp06_realloc(&s, p, 0) == NULL);
  assert(s.malloc_count == 0 && s.malloc_size == 0);
  void *blocks[64];
  size_t n = 0;
  while (n < 64 && (blocks[n] = tpp06_malloc(&s, 37))) n++;
  assert(n > 0 && n < 64 && s.malloc_size <= s.malloc_limit);
  while (n) tpp06_free(&s, blocks[--n]);
  tpp06_free(&s, NULL);
  assert(s.malloc_count == 0 && s.malloc_size == 0);
  /* A lowered limit must still allow frees, never wrap unsigned arithmetic. */
  p = tpp06_malloc(&s, 100);
  s.malloc_limit = 1;
  assert(tpp06_malloc(&s, 1) == NULL);
  assert(tpp06_realloc(&s, p, 1) == NULL);
  tpp06_free(&s, p);
  assert(s.malloc_count == 0 && s.malloc_size == 0);
  return 0;
}
