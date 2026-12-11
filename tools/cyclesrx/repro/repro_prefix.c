/* Минимальный репродьюсер падения amdhip64+0x3a8d72.
 *
 * Задача: воспроизвести падение БЕЗ Blender и БЕЗ рендера — только загрузка
 * нашего gfx803-код-объекта и один запуск kernel_gpu_prefix_sum. Один процесс
 * занимает ~1 c, поэтому серия из 200 запусков даёт разрешение ±3 п.п., а не
 * ±35, как серия по 8 полных рендеров.
 *
 * Все точки входа берутся через GetProcAddress, чтобы можно было указать любой
 * amdhip64*.dll (--dll=...), в том числе рантайм из другого пакета.
 *
 * Ключи:
 *   --elf=PATH        код-объект (по умолчанию build/tmp/kernel_gfx803_elf.fatbin)
 *   --dll=PATH        рантайм (по умолчанию C:\Windows\System32\amdhip64.dll)
 *   --n=N             num_values в kernarg (по умолчанию 0; при 0 тело ядра
 *                     не исполняется — безопасно)
 *   --extra=SIZE      запуск через extra (упакованный kernarg) размером SIZE
 *                     байт: 20 (как есть), 24, 32 (с паддингом нулями)
 *   --funcs=all       сначала получить все 78 функций модуля (порядок как в Cycles)
 *   --first=NAME      какую функцию получить первой (по умолчанию prefix_sum)
 *   --retry=N         ловить AV через __try/__except и повторять запуск до N раз
 *   --stage=load      остановиться сразу после загрузки модуля
 *   --stage=get       остановиться после hipModuleGetFunction
 *   --iter=K          повторить запуск K раз подряд
 *
 * Код возврата: 0 — всё прошло; 2 — ошибка HIP; 3 — не найден файл/символ;
 * иначе — код исключения Windows (0xC0000005 при AV).
 */

#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef void *hipStream_t;
typedef void *hipModule_t;
typedef void *hipFunction_t;
typedef unsigned long long hipDeviceptr_t;

/* Значения из hip_runtime_api.h (в этой сборке заголовков HIP нет). */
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
      printf("НЕТ СИМВОЛА %s\n", #sym);                                \
      return 3;                                                        \
    }                                                                  \
  } while (0)

/* ---------------------------------------------------------------- VEH-разбор
 * Ловим AV внутри драйвера и печатаем регистры + стек, развёрнутый по .pdata
 * через RtlVirtualUnwind (символы не нужны — получаем module+offset).
 * Для листовой функции (release() без пролога) адрес возврата лежит в [rsp].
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

/* Хирургический обход: драйвер в teardown аргументов вызывает release() для
 * записи массива, у которой обнулён младший dword (мусорный указатель).
 * Такую запись всё равно нельзя освободить — пропускаем вызов: подменяем RIP на
 * адрес возврата из release() и снимаем со стека возвратный адрес. Освобождать
 * там нечего (указатель мусорный), поэтому пропуск безопасен. */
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
          ep->ExceptionRecord->ExceptionInformation[0] ? "ЗАПИСЬ" : "чтение",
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
    fprintf(stderr, "  (стек недоступен)\n");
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
  return EXCEPTION_CONTINUE_SEARCH; /* процесс всё равно падает — считаем */
}

static unsigned char *read_file(const char *path, size_t *out_size)
{
  FILE *f = fopen(path, "rb");
  if (!f) {
    printf("НЕ ОТКРЫТ ФАЙЛ %s\n", path);
    return NULL;
  }
  fseek(f, 0, SEEK_END);
  const long n = ftell(f);
  fseek(f, 0, SEEK_SET);
  if (n <= 0) {
    fclose(f);
    printf("ПУСТОЙ ФАЙЛ %s\n", path);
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
    printf("КОРОТКОЕ ЧТЕНИЕ %s\n", path);
    return NULL;
  }
  fclose(f);
  *out_size = (size_t)n;
  return buf;
}

int main(int argc, char **argv)
{
  /* Подавить диалог WER при падении, иначе серия запусков встанет. */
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
    fprintf(stderr, "VEH установлен (база amdhip64=0x%llX, skipbad=%d)\n",
            (unsigned long long)g_amdhip_base, g_skip_bad);
  }

  g_lib = LoadLibraryA(dll_path);
  if (!g_lib) {
    printf("НЕ ЗАГРУЖЕН РАНТАЙМ %s (err=%lu)\n", dll_path, GetLastError());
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
  printf("модуль загружен (%zu Б)\n", elf_size);
  fflush(stdout);
  if (!strcmp(stage, "load")) {
    printf("СТАДИЯ load: падений нет\n");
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
    printf("получено функций: %d\n", got);
  }
  printf("функция %s = %p\n", first_fn, (void *)fn);
  fflush(stdout);
  if (!strcmp(stage, "get")) {
    printf("СТАДИЯ get: падений нет\n");
    return 0;
  }

  if (!strcmp(stage, "sync")) {
    /* Только синхронизация, без запуска ядра: проверяем сам путь ожидания. */
    for (int i = 0; i < 5; i++) {
      int sr = 0;
      if (p_hipStreamSynchronize) sr = p_hipStreamSynchronize(NULL);
      printf("hipStreamSynchronize(NULL) -> %d\n", sr);
      fflush(stdout);
    }
    printf("СТАДИЯ sync: падений нет\n");
    return 0;
  }

  void *d_counter = NULL;
  void *d_sums = NULL;
  if (sleep_ms > 0) {
    Sleep((DWORD)sleep_ms);
  }
  if (p_hipMalloc(&d_counter, 4096) != 0 || p_hipMalloc(&d_sums, 4096) != 0) {
    printf("hipMalloc не удался\n");
    return 2;
  }
  p_hipMemsetD8((hipDeviceptr_t)d_counter, 0, 4096);
  p_hipMemsetD8((hipDeviceptr_t)d_sums, 0, 4096);
  if (verify) {
    /* Маркер: если ядро не запишет out[] (например, не смогло прочитать
     * приватную память и упало/не выполнилось), увидим 0xEFEFEFEF. */
    p_hipMemsetD8((hipDeviceptr_t)d_sums, 0xEF, 4096);
  }

  hipDeviceptr_t a0 = (hipDeviceptr_t)d_counter;
  hipDeviceptr_t a1 = (hipDeviceptr_t)d_sums;
  int a2 = n_values;

  /* Упакованный kernarg для варианта --extra: layout (ptr, ptr, int) = 20 Б,
   * дальше паддинг нулями до запрошенного размера. Буфер выровнен на 16. */
  unsigned char *packed = NULL;
  size_t extra_size_sz = (size_t)extra_size; /* HIP ждёт size_t*, а не int*: */
                                            /* 4-байтовый int читается как 8 байт, */
                                            /* старшая половина — мусор из стека. */
  if (extra_size > 0) {
    packed = (unsigned char *)_aligned_malloc((size_t)extra_size, 256);
    memset(packed, 0, (size_t)extra_size);
    memcpy(packed, &a0, 8);
    memcpy(packed + 8, &a1, 8);
    memcpy(packed + 16, &a2, 4);
    if (fill_hidden && extra_size >= 280) {
      /* Раскладка hidden-аргументов kernel_gpu_prefix_sum из метаданных:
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
    printf("ПОЙМАНО ИСКЛЮЧЕНИЕ 0x%08X (повтор %s)\n", crash_code,
           retry > 0 ? "использован" : "не запрошен");
    fflush(stdout);
    return (int)crash_code;
  }

  p_hipDeviceSynchronize();
  printf("OK последний hipModuleLaunchKernel=%d (пропущено мусорных release: %d)\n", last_r,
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
    printf("СТРОГИЙ РЕЖИМ: запуск вернул %d\n", last_r);
    return 4;
  }
  p_hipFree(d_sums);
  p_hipFree(d_counter);
  free(elf);
  return 0;
}
