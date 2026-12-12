/* Minimal reproducer for the amdhip64+0x3a8d72 crash.
 *
 * Goal: reproduce the crash with no Blender and no render. We only load
 * our gfx803 code object and launch kernel_gpu_prefix_sum once. One process
 * takes ~1 s, so 200 runs resolve to +-3 p.p., not the +-35 of a series of
 * 8 full renders.
 *
 * All entry points come from GetProcAddress, so you can point at any
 * amdhip64*.dll (--dll=...), including a runtime from another package.
 *
 * Options:
 *   --elf=PATH        code object (default build/tmp/kernel_gfx803_elf.fatbin)
 *   --dll=PATH        runtime (default C:\Windows\System32\amdhip64.dll)
 *   --n=N             num_values in the kernarg (default 0; at 0 the kernel body
 *                     does not execute, which is safe)
 *   --extra=SIZE      launch via extra (packed kernarg) of SIZE bytes:
 *                     20 (as is), 24, 32 (with zero padding)
 *   --funcs=all       first obtain all 78 module functions (order as in Cycles)
 *   --first=NAME      which function to obtain first (default prefix_sum)
 *   --retry=N         catch AV via __try/__except and retry the launch up to N times
 *   --stage=load      stop right after the module loads
 *   --stage=get       stop after hipModuleGetFunction
 *   --iter=K          repeat the launch K times in a row
 *
 * Exit code: 0 - everything passed; 2 - HIP error; 3 - file/symbol not found;
 * otherwise the Windows exception code (0xC0000005 on AV).
 */

#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef void *hipStream_t;
typedef void *hipModule_t;
typedef void *hipFunction_t;
typedef unsigned long long hipDeviceptr_t;

/* Values from hip_runtime_api.h (this build has no HIP headers). */
#define HIP_LAUNCH_PARAM_END ((void *)0x00)
#define HIP_LAUNCH_PARAM_BUFFER_POINTER ((void *)0x01)
#define HIP_LAUNCH_PARAM_BUFFER_SIZE ((void *)0x02)

static HMODULE g_lib;
static int (*p_hipInit)(unsigned int);
static int (*p_hipModuleLoadData)(hipModule_t *, const void *);
static int (*p_hipModuleGetFunction)(hipFunction_t *, hipModule_t, const char *);
static int (*p_hipModuleLaunchKernel)(hipFunction_t, unsigned int, unsigned int,
                                      unsigned int, unsigned int, unsigned int,
                                      unsigned int, unsigned int, hipStream_t,
                                      void **, void **);
static int (*p_hipMalloc)(void **, size_t);
static int (*p_hipFree)(void *);
static int (*p_hipMemsetD8)(hipDeviceptr_t, unsigned char, size_t);
static int (*p_hipMemcpyDtoH)(void *, hipDeviceptr_t, size_t);
static int (*p_hipDeviceSynchronize)(void);
static int (*p_hipStreamSynchronize)(hipStream_t);

static const char *g_last_err = "?";

#define NEED(sym)                                                     \
  do {                                                                \
    *(FARPROC *)&p_##sym = GetProcAddress(g_lib, #sym);                \
    if (!p_##sym) {                                                    \
      printf("NO SYMBOL %s\n", #sym);                                \
      return 3;                                                        \
    }                                                                  \
  } while (0)

/* ------------------------------------------------------------- VEH analysis
 * Catch an AV inside the driver, print the registers and the stack unwound
 * through .pdata with RtlVirtualUnwind (no symbols needed, we get module+offset).
 * For a leaf function (release() with no prologue) the return address is in [rsp].
 */
static void rx_modoff(DWORD64 addr, char *out, size_t out_n)
{
  HMODULE hm = NULL;
  char path[MAX_PATH] = {0};
  if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                             GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                         (LPCSTR)(ULONG_PTR)addr, &hm) &&
      hm) {
    GetModuleFileNameA(hm, path, sizeof(path));
    const char *leaf = strrchr(path, '\\');
    leaf = leaf ? leaf + 1 : path;
    _snprintf_s(out, out_n, _TRUNCATE, "%s+0x%llX", leaf,
                (unsigned long long)(addr - (DWORD64)(ULONG_PTR)hm));
  }
  else {
    _snprintf_s(out, out_n, _TRUNCATE, "?+0x%llX", (unsigned long long)addr);
  }
}

static int g_veh_done = 0;

/* Targeted workaround: during argument teardown the driver calls release() for
 * an array entry whose low dword has been zeroed (a garbage pointer).
 * Such an entry cannot be freed anyway, so we skip the call: we replace RIP with
 * the return address from release() and pop that return address off the stack.
 * There is nothing to free there (the pointer is garbage), so the skip is safe. */
static DWORD64 g_amdhip_base = 0;
static int g_skip_bad = 0;
static int g_skipped = 0;

static LONG CALLBACK rx_veh_skip(PEXCEPTION_POINTERS ep)
{
  if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION) {
    return EXCEPTION_CONTINUE_SEARCH;
  }
  CONTEXT *c = ep->ContextRecord;
  const ULONG_PTR addr = ep->ExceptionRecord->ExceptionInformation[1];
  fprintf(stderr, "skip-veh: base=0x%llX rip=0x%llX delta=0x%llX addr=0x%llX write=%d\n",
          (unsigned long long)g_amdhip_base, (unsigned long long)c->Rip,
          (unsigned long long)(g_amdhip_base ? (DWORD64)c->Rip - g_amdhip_base : 0),
          (unsigned long long)addr,
          (int)ep->ExceptionRecord->ExceptionInformation[0]);
  if (ep->ExceptionRecord->ExceptionInformation[0] == 1 && (addr & 0xFFFFFFFFull) == 8 &&
      g_amdhip_base && (DWORD64)c->Rip == g_amdhip_base + 0x3A8D72) {
    DWORD64 ret = 0;
    __try {
      ret = *(DWORD64 *)(ULONG_PTR)c->Rsp;
    }
    __except (EXCEPTION_EXECUTE_HANDLER) {
      return EXCEPTION_CONTINUE_SEARCH;
    }
    c->Rip = ret;
    c->Rsp += 8;
    c->Rax = 0;
    g_skipped++;
    return EXCEPTION_CONTINUE_EXECUTION;
  }
  return EXCEPTION_CONTINUE_SEARCH;
}

static LONG CALLBACK rx_veh(PEXCEPTION_POINTERS ep)
{
  if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION)
    return EXCEPTION_CONTINUE_SEARCH;
  if (g_veh_done)
    return EXCEPTION_CONTINUE_SEARCH;
  g_veh_done = 1;

  CONTEXT *c = ep->ContextRecord;
  char b[300];
  rx_modoff((DWORD64)c->Rip, b, sizeof(b));
  fprintf(stderr, "VEH: AV %s addr=0x%llX rip=%s\n",
          ep->ExceptionRecord->ExceptionInformation[0] ? "WRITE" : "read",
          (unsigned long long)ep->ExceptionRecord->ExceptionInformation[1], b);
  fprintf(stderr, "  rax=%016llX rbx=%016llX rcx=%016llX rdx=%016llX\n",
          (unsigned long long)c->Rax, (unsigned long long)c->Rbx,
          (unsigned long long)c->Rcx, (unsigned long long)c->Rdx);
  fprintf(stderr, "  rsi=%016llX rdi=%016llX r8=%016llX r9=%016llX\n",
          (unsigned long long)c->Rsi, (unsigned long long)c->Rdi,
          (unsigned long long)c->R8, (unsigned long long)c->R9);
  fprintf(stderr, "  r10=%016llX r11=%016llX r12=%016llX r13=%016llX\n",
          (unsigned long long)c->R10, (unsigned long long)c->R11,
          (unsigned long long)c->R12, (unsigned long long)c->R13);
  fprintf(stderr, "  r14=%016llX r15=%016llX rsp=%016llX rbp=%016llX\n",
          (unsigned long long)c->R14, (unsigned long long)c->R15,
          (unsigned long long)c->Rsp, (unsigned long long)c->Rbp);

  __try {
    DWORD64 ret = *(DWORD64 *)(ULONG_PTR)c->Rsp;
    rx_modoff(ret, b, sizeof(b));
    fprintf(stderr, "  return@[rsp] = %s\n", b);
    DWORD64 sp = (DWORD64)c->Rsp;
    for (int k = 0; k < 6; k++) {
      DWORD64 v = *(DWORD64 *)(ULONG_PTR)(sp + 8 * k);
      rx_modoff(v, b, sizeof(b));
      fprintf(stderr, "  [rsp+0x%02X] = %016llX  %s\n", 8 * k, (unsigned long long)v, b);
    }
  }
  __except (EXCEPTION_EXECUTE_HANDLER) {
    fprintf(stderr, "  (stack unavailable)\n");
  }

  CONTEXT cc = *c;
  for (int i = 0; i < 20; i++) {
    DWORD64 base = 0;
    PRUNTIME_FUNCTION rf = RtlLookupFunctionEntry((DWORD64)cc.Rip, &base, NULL);
    if (!rf) {
      DWORD64 ret = 0;
      __try {
        ret = *(DWORD64 *)(ULONG_PTR)cc.Rsp;
      }
      __except (EXCEPTION_EXECUTE_HANDLER) {
        ret = 0;
      }
      if (!ret) break;
      cc.Rip = ret;
      cc.Rsp += 8;
    }
    else {
      PVOID handler = NULL;
      DWORD64 establisher = 0;
      RtlVirtualUnwind(UNW_FLAG_NHANDLER, base, (DWORD64)cc.Rip, rf, &cc, &handler,
                       &establisher, NULL);
    }
    if (!cc.Rip) break;
    rx_modoff((DWORD64)cc.Rip, b, sizeof(b));
    fprintf(stderr, "  #%02d %s\n", i + 1, b);
  }
  fflush(stderr);
  return EXCEPTION_CONTINUE_SEARCH; /* the process crashes anyway, so count it */
}

static unsigned char *read_file(const char *path, size_t *out_size)
{
  FILE *f = fopen(path, "rb");
  if (!f) {
    printf("FILE NOT OPENED %s\n", path);
    return NULL;
  }
  fseek(f, 0, SEEK_END);
  const long n = ftell(f);
  fseek(f, 0, SEEK_SET);
  if (n <= 0) {
    fclose(f);
    printf("EMPTY FILE %s\n", path);
    return NULL;
  }
  unsigned char *buf = (unsigned char *)malloc((size_t)n);
  if (!buf) {
    fclose(f);
    return NULL;
  }
  if (fread(buf, 1, (size_t)n, f) != (size_t)n) {
    free(buf);
    fclose(f);
    printf("SHORT READ %s\n", path);
    return NULL;
  }
  fclose(f);
  *out_size = (size_t)n;
  return buf;
}

int main(int argc, char **argv)
{
  /* Suppress the WER dialog on a crash, or the run series stalls. */
  SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
  const char *elf_path = "build/tmp/kernel_gfx803_elf.fatbin";
  const char *dll_path = "C:\\Windows\\System32\\amdhip64.dll";
  const char *first_fn = "kernel_gpu_prefix_sum";
  const char *stage = "launch";
  int n_values = 0;
  int extra_size = 0;
  int do_all_funcs = 0;
  int retry = 0;
  int iter = 1;
  int sleep_ms = 0;
  int use_veh = 0;
  int fill_hidden = 0;
  int strict = 0;
  int verify = 0;
  int block = 1024;

  for (int i = 1; i < argc; i++) {
    if (!strncmp(argv[i], "--elf=", 6)) elf_path = argv[i] + 6;
    else if (!strncmp(argv[i], "--dll=", 6)) dll_path = argv[i] + 6;
    else if (!strncmp(argv[i], "--n=", 4)) n_values = atoi(argv[i] + 4);
    else if (!strncmp(argv[i], "--extra=", 8)) extra_size = atoi(argv[i] + 8);
    else if (!strncmp(argv[i], "--first=", 8)) first_fn = argv[i] + 8;
    else if (!strncmp(argv[i], "--stage=", 8)) stage = argv[i] + 8;
    else if (!strcmp(argv[i], "--funcs=all")) do_all_funcs = 1;
    else if (!strncmp(argv[i], "--retry=", 8)) retry = atoi(argv[i] + 8);
    else if (!strncmp(argv[i], "--iter=", 7)) iter = atoi(argv[i] + 7);
    else if (!strncmp(argv[i], "--sleep=", 8)) sleep_ms = atoi(argv[i] + 8);
    else if (!strcmp(argv[i], "--veh")) use_veh = 1;
    else if (!strcmp(argv[i], "--hidden")) fill_hidden = 1;
    else if (!strcmp(argv[i], "--skipbad")) g_skip_bad = 1;
    else if (!strcmp(argv[i], "--strict")) strict = 1;
    else if (!strcmp(argv[i], "--verify")) verify = 1;
    else if (!strncmp(argv[i], "--block=", 8)) block = atoi(argv[i] + 8);
  }

  if (use_veh || g_skip_bad) {
    HMODULE hm = GetModuleHandleA("amdhip64.dll");
    g_amdhip_base = (DWORD64)(ULONG_PTR)hm;
    AddVectoredExceptionHandler(1, rx_veh_skip);
    if (use_veh) {
      AddVectoredExceptionHandler(1, rx_veh);
    }
    fprintf(stderr, "VEH installed (amdhip64 base=0x%llX, skipbad=%d)\n",
            (unsigned long long)g_amdhip_base, g_skip_bad);
  }

  g_lib = LoadLibraryA(dll_path);
  if (!g_lib) {
    printf("RUNTIME NOT LOADED %s (err=%lu)\n", dll_path, GetLastError());
    return 3;
  }
  g_amdhip_base = (DWORD64)(ULONG_PTR)g_lib;
  NEED(hipInit);
  NEED(hipModuleLoadData);
  NEED(hipModuleGetFunction);
  NEED(hipModuleLaunchKernel);
  NEED(hipMalloc);
  NEED(hipFree);
  NEED(hipMemsetD8);
  NEED(hipMemcpyDtoH);
  NEED(hipDeviceSynchronize);
  *(FARPROC *)&p_hipStreamSynchronize = GetProcAddress(g_lib, "hipStreamSynchronize");

  int r = p_hipInit(0);
  if (r != 0) {
    printf("hipInit=%d\n", r);
    return 2;
  }

  size_t elf_size = 0;
  unsigned char *elf = read_file(elf_path, &elf_size);
  if (!elf) return 3;

  hipModule_t mod = NULL;
  r = p_hipModuleLoadData(&mod, elf);
  if (r != 0 || !mod) {
    printf("hipModuleLoadData=%d\n", r);
    return 2;
  }
  printf("module loaded (%zu B)\n", elf_size);
  fflush(stdout);
  if (!strcmp(stage, "load")) {
    printf("STAGE load: no crashes\n");
    return 0;
  }

  hipFunction_t fn = NULL;
  r = p_hipModuleGetFunction(&fn, mod, first_fn);
  if (r != 0 || !fn) {
    printf("hipModuleGetFunction(%s)=%d\n", first_fn, r);
    return 2;
  }
  if (do_all_funcs) {
    static const char *names[] = {
#include "kernel_names.h"
    };
    int got = 0;
    for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
      hipFunction_t f = NULL;
      if (p_hipModuleGetFunction(&f, mod, names[i]) == 0 && f) got++;
    }
    printf("functions obtained: %d\n", got);
  }
  printf("function %s = %p\n", first_fn, (void *)fn);
  fflush(stdout);
  if (!strcmp(stage, "get")) {
    printf("STAGE get: no crashes\n");
    return 0;
  }

  if (!strcmp(stage, "sync")) {
    /* Synchronization only, no kernel launch: the wait path itself is tested. */
    for (int i = 0; i < 5; i++) {
      int sr = 0;
      if (p_hipStreamSynchronize) sr = p_hipStreamSynchronize(NULL);
      printf("hipStreamSynchronize(NULL) -> %d\n", sr);
      fflush(stdout);
    }
    printf("STAGE sync: no crashes\n");
    return 0;
  }

  void *d_counter = NULL;
  void *d_sums = NULL;
  if (sleep_ms > 0) {
    Sleep((DWORD)sleep_ms);
  }
  if (p_hipMalloc(&d_counter, 4096) != 0 || p_hipMalloc(&d_sums, 4096) != 0) {
    printf("hipMalloc failed\n");
    return 2;
  }
  p_hipMemsetD8((hipDeviceptr_t)d_counter, 0, 4096);
  p_hipMemsetD8((hipDeviceptr_t)d_sums, 0, 4096);
  if (verify) {
    /* Marker: if the kernel never writes out[] (it could not read
     * private memory and crashed or did not run), we see 0xEFEFEFEF. */
    p_hipMemsetD8((hipDeviceptr_t)d_sums, 0xEF, 4096);
  }

  hipDeviceptr_t a0 = (hipDeviceptr_t)d_counter;
  hipDeviceptr_t a1 = (hipDeviceptr_t)d_sums;
  int a2 = n_values;

  /* Packed kernarg for the --extra variant: layout (ptr, ptr, int) = 20 B,
   * then zero padding up to the requested size. The buffer is aligned to 16. */
  unsigned char *packed = NULL;
  size_t extra_size_sz = (size_t)extra_size; /* HIP expects size_t*, not int*: */
                                            /* a 4-byte int is read as 8 bytes, */
                                            /* the upper half is stack garbage. */
  if (extra_size > 0) {
    packed = (unsigned char *)_aligned_malloc((size_t)extra_size, 256);
    memset(packed, 0, (size_t)extra_size);
    memcpy(packed, &a0, 8);
    memcpy(packed + 8, &a1, 8);
    memcpy(packed + 16, &a2, 4);
    if (fill_hidden && extra_size >= 280) {
      /* hidden-argument layout of kernel_gpu_prefix_sum from the metadata:
       * 24/28/32 block_count(u32), 36/38/40 group_size(u16), 42/44/46 remainder(u16),
       * 64/72/80 global_offset(u64), 88 grid_dims(u16). */
      unsigned int bc[3] = {1, 1, 1};
      unsigned short gs[3] = {1024, 1, 1};
      unsigned short rem[3] = {0, 0, 0};
      unsigned long long go[3] = {0, 0, 0};
      unsigned short gd = 3;
      memcpy(packed + 24, bc, 12);
      memcpy(packed + 36, gs, 6);
      memcpy(packed + 42, rem, 6);
      memcpy(packed + 64, go, 24);
      memcpy(packed + 88, &gd, 2);
    }
  }

  volatile int crashed = 0;
  volatile unsigned int crash_code = 0;
  int last_r = 0;
  const int attempts = retry > 0 ? retry : 1;

  for (int it = 0; it < iter; it++) {
    int done = 0;
    for (int att = 0; att < attempts && !done; att++) {
      if (extra_size > 0) {
        void *extra[] = {HIP_LAUNCH_PARAM_BUFFER_POINTER, packed,
                         HIP_LAUNCH_PARAM_BUFFER_SIZE, &extra_size_sz,
                         HIP_LAUNCH_PARAM_END};
        __try {
          last_r = p_hipModuleLaunchKernel(fn, 1, 1, 1, (unsigned)block, 1, 1, 0, NULL, NULL,
                                           (void **)extra);
          done = 1;
        }
        __except (EXCEPTION_EXECUTE_HANDLER) {
          crashed = 1;
          crash_code = GetExceptionCode();
        }
      }
      else {
        void *params[3];
        params[0] = &a0;
        params[1] = &a1;
        params[2] = &a2;
        __try {
          last_r = p_hipModuleLaunchKernel(fn, 1, 1, 1, (unsigned)block, 1, 1, 0, NULL, params,
                                           NULL);
          done = 1;
        }
        __except (EXCEPTION_EXECUTE_HANDLER) {
          crashed = 1;
          crash_code = GetExceptionCode();
        }
      }
    }
    if (crashed) break;
  }

  if (crashed) {
    printf("EXCEPTION CAUGHT 0x%08X (retry %s)\n", crash_code,
           retry > 0 ? "used" : "not requested");
    fflush(stdout);
    return (int)crash_code;
  }

  p_hipDeviceSynchronize();
  printf("OK last hipModuleLaunchKernel=%d (garbage releases skipped: %d)\n", last_r,
         g_skipped);
  if (verify) {
    int host[8] = {0};
    const int cr = p_hipMemcpyDtoH(host, (hipDeviceptr_t)d_sums, sizeof(host));
    printf("verify(memcpy=%d):", cr);
    for (int i = 0; i < 8; i++) {
      printf(" %d", host[i]);
    }
    printf("\n");
  }
  if (strict && last_r != 0) {
    printf("STRICT MODE: launch returned %d\n", last_r);
    return 4;
  }
  p_hipFree(d_sums);
  p_hipFree(d_counter);
  free(elf);
  return 0;
}
