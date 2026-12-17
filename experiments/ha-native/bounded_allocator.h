#ifndef TPP06_BOUNDED_ALLOCATOR_H
#define TPP06_BOUNDED_ALLOCATOR_H
#include "quickjs.h"
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>

/* uClibc on this target has no malloc_usable_size. Account requested memory
 * plus our aligned header instead. This is NOT an RSS or libc-overhead count;
 * the probe also has an independent process address-space limit. */
typedef union {
  max_align_t alignment;
  size_t requested;
} Tpp06Allocation;

static size_t tpp06_usable(const void *ptr) {
  return ptr ? (((const Tpp06Allocation *)ptr) - 1)->requested : 0;
}
static void *tpp06_malloc(JSMallocState *s, size_t size) {
  if (!size || size > SIZE_MAX - sizeof(Tpp06Allocation)) return NULL;
  size_t total = size + sizeof(Tpp06Allocation);
  if (s->malloc_size > s->malloc_limit || total > s->malloc_limit - s->malloc_size) return NULL;
  Tpp06Allocation *p = malloc(total);
  if (!p) return NULL;
  p->requested = size;
  s->malloc_size += total;
  s->malloc_count++;
  return p + 1;
}
static void tpp06_free(JSMallocState *s, void *ptr) {
  if (!ptr) return;
  Tpp06Allocation *p = ((Tpp06Allocation *)ptr) - 1;
  s->malloc_size -= p->requested + sizeof(Tpp06Allocation);
  s->malloc_count--;
  free(p);
}
static void *tpp06_realloc(JSMallocState *s, void *ptr, size_t size) {
  if (!ptr) return tpp06_malloc(s, size);
  if (!size) { tpp06_free(s, ptr); return NULL; }
  if (size > SIZE_MAX - sizeof(Tpp06Allocation)) return NULL;
  Tpp06Allocation *old = ((Tpp06Allocation *)ptr) - 1;
  size_t retained = s->malloc_size - old->requested - sizeof(Tpp06Allocation);
  size_t total = size + sizeof(Tpp06Allocation);
  if (retained > s->malloc_limit || total > s->malloc_limit - retained) return NULL;
  Tpp06Allocation *p = realloc(old, total);
  if (!p) return NULL;
  p->requested = size;
  s->malloc_size = retained + total;
  return p + 1;
}
static const JSMallocFunctions tpp06_allocator = {
  tpp06_malloc, tpp06_free, tpp06_realloc, tpp06_usable
};
#endif
