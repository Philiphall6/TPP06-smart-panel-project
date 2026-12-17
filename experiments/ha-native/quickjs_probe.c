/* Minimal QuickJS embedding for ARMv5 feasibility tests. No DOM, file, network,
 * device, process or native-module bindings are exposed to JavaScript. */
#define _POSIX_C_SOURCE 200809L
#include "quickjs.h"
#include "bounded_allocator.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>

static unsigned long long started_ms;
static unsigned long long now_ms(void) {
  struct timespec ts;
  if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
    perror("clock_gettime");
    exit(2);
  }
  return (unsigned long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}
static int interrupt(JSRuntime *rt, void *opaque) {
  (void)rt;
  (void)opaque;
  return now_ms() - started_ms > 5000;
}
static int exception(JSContext *ctx) {
  JSValue e = JS_GetException(ctx);
  const char *s = JS_ToCString(ctx, e);
  fprintf(stderr, "JavaScript exception: %s\n", s ? s : "unknown");
  JS_FreeCString(ctx, s);
  JS_FreeValue(ctx, e);
  return 1;
}
int main(int argc, char **argv) {
  if (argc != 2) {
    fprintf(stderr, "Usage: %s capabilities.js\n", argv[0]);
    return 2;
  }
  struct rlimit cpu = {6, 6};
  struct rlimit address = {32 * 1024 * 1024, 32 * 1024 * 1024};
  if (setrlimit(RLIMIT_CPU, &cpu) || setrlimit(RLIMIT_AS, &address)) {
    perror("setrlimit");
    return 2;
  }
  FILE *file = fopen(argv[1], "rb");
  if (!file) { perror("fopen"); return 2; }
  if (fseek(file, 0, SEEK_END) != 0) { fclose(file); return 2; }
  long length = ftell(file);
  if (length < 0 || length > 1024 * 1024 || fseek(file, 0, SEEK_SET) != 0) {
    fclose(file); return 2;
  }
  char *script = malloc((size_t)length + 1);
  if (!script) { fclose(file); return 2; }
  size_t read_count = fread(script, 1, (size_t)length, file);
  fclose(file);
  if (read_count != (size_t)length) { free(script); return 2; }
  script[length] = 0;
  started_ms = now_ms();
  JSRuntime *rt = JS_NewRuntime2(&tpp06_allocator, NULL);
  if (!rt) { free(script); return 2; }
  JS_SetMemoryLimit(rt, 12 * 1024 * 1024);
  JS_SetMaxStackSize(rt, 512 * 1024);
  JS_SetInterruptHandler(rt, interrupt, NULL);
  JSContext *ctx = JS_NewContext(rt);
  if (!ctx) { free(script); JS_FreeRuntime(rt); return 2; }
  const char *module_source = "globalThis.tpp06NativeModule = await Promise.resolve(42); export const ok = true;";
  JSValue module = JS_Eval(ctx, module_source, strlen(module_source), "module-smoke.mjs", JS_EVAL_TYPE_MODULE);
  if (JS_IsException(module)) {
    exception(ctx); JS_FreeValue(ctx, module); free(script); JS_FreeContext(ctx); JS_FreeRuntime(rt); return 1;
  }
  JSContext *module_context;
  int module_jobs = 0, module_job_status;
  while ((module_job_status = JS_ExecutePendingJob(rt, &module_context)) > 0) {
    if (++module_jobs > 100 || interrupt(rt, NULL)) break;
  }
  JSValue global = JS_GetGlobalObject(ctx);
  JSValue module_result = JS_GetPropertyStr(ctx, global, "tpp06NativeModule");
  int32_t module_number = 0;
  int module_ok = module_job_status == 0 && module_jobs <= 100 && !interrupt(rt, NULL) &&
                  JS_ToInt32(ctx, &module_number, module_result) == 0 && module_number == 42;
  JS_FreeValue(ctx, module_result);
  JS_FreeValue(ctx, global);
  JS_FreeValue(ctx, module);
  if (!module_ok) {
    fprintf(stderr, "Module/top-level-await smoke test failed\n");
    free(script); JS_FreeContext(ctx); JS_FreeRuntime(rt); return 1;
  }
  JSValue value = JS_Eval(ctx, script, (size_t)length, "capabilities.js", JS_EVAL_TYPE_GLOBAL);
  free(script);
  int status = 0;
  if (JS_IsException(value)) { status = exception(ctx); goto cleanup; }
  JS_FreeValue(ctx, value);
  value = JS_Eval(ctx, "JSON.stringify(tpp06NativeProbe)",
                  strlen("JSON.stringify(tpp06NativeProbe)"), "report", JS_EVAL_TYPE_GLOBAL);
  if (JS_IsException(value)) { status = exception(ctx); goto cleanup; }
  const char *json = JS_ToCString(ctx, value);
  if (!json) { status = exception(ctx); goto cleanup; }
  puts(json);
  JS_FreeCString(ctx, json);
  JSContext *job_context;
  int jobs = 0, job_status;
  while ((job_status = JS_ExecutePendingJob(rt, &job_context)) > 0) {
    if (++jobs > 100 || interrupt(rt, NULL)) { status = 1; break; }
  }
  if (job_status < 0) status = exception(job_context);
  JSMemoryUsage mem;
  JS_ComputeMemoryUsage(rt, &mem);
  struct rusage usage;
  if (getrusage(RUSAGE_SELF, &usage) != 0) { perror("getrusage"); status = 2; }
  else printf("{\"engine\":\"QuickJS\",\"elapsed_ms\":%llu,\"engine_allocated_bytes\":%lld,"
              "\"peak_rss_kib\":%ld,\"module_with_top_level_await\":true,\"ha_dashboard_rendered\":false}\n",
              now_ms() - started_ms, (long long)mem.malloc_size, usage.ru_maxrss);
cleanup:
  JS_FreeValue(ctx, value);
  JS_FreeContext(ctx);
  JS_FreeRuntime(rt);
  return status;
}
