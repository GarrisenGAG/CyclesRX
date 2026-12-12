/* CyclesRX HIP shim - `amdhip64_6.dll` wrapping the HIP 5.7 driver.
 *
 * Why: Cycles in Blender 5.x is built against HIP 6 (hipew6). It loads
 * `amdhip64_6.dll`, expects the version 6 layout of `hipDeviceProp_t` and the symbol
 * `hipGetDevicePropertiesR0600`, which HIP 5.7 does not have. The driver runtime on
 * old Radeons is HIP 5.7 (`C:\Windows\System32\amdhip64.dll`), and it runs
 * gfx803 code objects fine.
 *
 * What the shim does:
 *   * 109 functions - pure forwarders to the real amdhip64.dll (see gen/shim_exports.def);
 *   * hipGetDevicePropertiesR0600 - maps HIP 5 to HIP 6 field by field;
 *   * hipDeviceGetAttribute - returns values from the device properties and sets
 *     compute capability to 10.0 for gfx80x (otherwise the upstream check `major >= 10`
 *     drops Polaris from the device list);
 *   * hipDriverGetVersion - raises the driver version to the minimum accepted by
 *     Cycles (60241512); the real version goes to the log;
 *   * compatibility mode (on by default): synchronous copies, a regular
 *     stream instead of non-blocking, and polling instead of hipStreamSynchronize -
 *     the same setup that keeps renders stable on gfx803 in the
 *     standalone CyclesRX build (the HIP 5.7 driver has a race in the completion path).
 *
 * Environment variables:
 *   CYCLESRX_HIP_COMPAT=0|1     compatibility mode (default 1)
 *   CYCLESRX_HIP_SERIALIZE=0|1  serialize launches/copies with a mutex (0)
 *   CYCLESRX_HIP_LOG=0|1|2      log to %TEMP%\cyclesrx-hip.log (1)
 *   CYCLESRX_HIP_CC_SPOOF=0|1   spoof compute capability for gfx80x (1)
 *   CYCLESRX_HIP_DRV_FLOOR=N    minimum driver version (60241512)
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <intrin.h>

#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gen/rx_attrs.h"
#include "rx_props.h"

/* HIP codes (int). */
#define RXE_OK 0
#define RXE_INVALID 1
#define RXE_NO_DEVICE 100
#define RXE_NOT_READY 600
#define RXE_NOTSUP 801

/* HIP 6 types from the generated header (no extern pointer declarations).
 * The same header gives hip_Memcpy2D / HIP_MEMCPY3D / hipPointerAttribute_t, needed
 * to map hipMemoryType from HIP 6 to HIP 5 (the enums differ!). */
#include "gen/rx_api6.h"

#define RX_EXPORT __declspec(dllexport)

/* From props5_tu.c / props6_tu.c. */
size_t rx5_props_size(void);
void rx5_props_read(const void *props5, rx_props *out);
size_t rx6_props_size(void);
void rx6_props_write(void *props6, const rx_props *in);

/* ------------------------------------------------------------------ */
/* Settings from the environment                                      */
/* ------------------------------------------------------------------ */

static int rx_env_int(const char *name, int def)
{
  char buf[64];
  DWORD n = GetEnvironmentVariableA(name, buf, sizeof(buf));
  if (n == 0 || n >= sizeof(buf)) {
    return def;
  }
  return atoi(buf);
}

static int g_compat;
static int g_serialize;
static int g_log_level;
static int g_cc_spoof;
static int g_drv_floor;
static int g_single_stream;
static int g_no_hostmap;
static int g_warmup;
static int g_no_lmem_resize;
static int g_sync_launch;
static int g_warm_kernels;
static int g_warm_prefix;
static int g_emu_prefix;

static FARPROC rx_sym(const char *name);
void rx_log(int level, const char *fmt, ...);

/* ------------------------------------------------- release() hook in the driver
 * Why it crashes: during kernel argument teardown the driver walks the array of
 * memory objects and calls release() for an entry whose low dword is zeroed
 * (a garbage pointer). We check the pointer on entry to release() and for a
 * clearly invalid one return 0 without touching memory.
 *
 * release() (amdhip64+0x3A8D60 in this build) starts with
 *   48 89 5C 24 08   mov [rsp+8], rbx
 *   57               push rdi
 *   48 83 EC 20      sub  rsp, 0x20
 * The first 5 bytes are a whole instruction, so this is patch-safe: we put an E9 rel32 to
 * a "gateway" next to the driver, and the gateway does an absolute jmp to our handler.
 * Trampoline = the copied 5 bytes + an absolute jmp to fn+5.
 */
static int (*g_release_tramp)(void *);
static int g_hook_release;
static int g_want_hook_release;
static long g_hook_skipped;
static long g_hook_recovered;
static DWORD g_hook_offset;
static const char *g_hook_match = "none";
static unsigned char *g_hook_fn;      /* patched release() */
static unsigned char g_hook_orig[5];  /* its original 5 bytes */

/* Fingerprint of release() from amdhip64.dll 10.0.3584.0 (RVA 0x3A8D60).
 * 48 bytes; it occurs exactly once in the .text of this driver (verified
 * by a byte-wise search over the file). The first 5 bytes are a whole instruction
 * `mov [rsp+8], rbx`, so the trampoline copies exactly 5 bytes. */
static const unsigned char g_release_fp[48] = {
    0x48, 0x89, 0x5C, 0x24, 0x08, 0x57, 0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B,
    0xD9, 0xBF, 0xFF, 0xFF, 0xFF, 0xFF, 0xF0, 0x0F, 0xC1, 0x79, 0x08, 0x83,
    0xEF, 0x01, 0x75, 0x16, 0x48, 0x8B, 0x11, 0xFF, 0x52, 0x08, 0x84, 0xC0,
    0x74, 0x0C, 0x4C, 0x8B, 0x03, 0x8D, 0x57, 0x01, 0x48, 0x8B, 0xCB, 0x41};

/* Hook status in %TEMP%\cyclesrx-hook.status: read by the installer and the soak test.
 * Written on install, on the first skips and then every 256 - to avoid
 * depending on atexit/DllMain (loader lock forbids file I/O there). */
static void rx_status_write(void)
{
  char path[MAX_PATH];
  DWORD n = GetEnvironmentVariableA("TEMP", path, sizeof(path));
  if (n == 0 || n >= sizeof(path) || strlen(path) + 24 >= sizeof(path)) {
    return;
  }
  strcat(path, "\\cyclesrx-hook.status");
  FILE *f = fopen(path, "w");
  if (!f) {
    return;
  }
  fprintf(f, "installed=%d offset=0x%lX match=%s skipped=%ld recovered=%ld\n", g_hook_release,
          (unsigned long)g_hook_offset, g_hook_match, g_hook_skipped, g_hook_recovered);
  fclose(f);
}

__declspec(dllexport) int __cdecl CyclesRxGetHookStats(int *installed, long *skipped,
                                                       unsigned int *offset)
{
  if (installed) {
    *installed = g_hook_release;
  }
  if (skipped) {
    *skipped = g_hook_skipped;
  }
  if (offset) {
    *offset = (unsigned int)g_hook_offset;
  }
  return 0;
}

static void *rx_alloc_near(void *target, size_t size)
{
  SYSTEM_INFO si;
  GetSystemInfo(&si);
  const DWORD64 gran = si.dwAllocationGranularity ? si.dwAllocationGranularity : 0x10000;
  const DWORD64 t = (DWORD64)(ULONG_PTR)target;
  for (DWORD64 delta = gran; delta < 0x3F000000ULL; delta += gran) {
    void *r = VirtualAlloc((void *)(ULONG_PTR)(t - delta), size, MEM_COMMIT | MEM_RESERVE,
                           PAGE_EXECUTE_READWRITE);
    if (r) {
      return r;
    }
    r = VirtualAlloc((void *)(ULONG_PTR)(t + delta), size, MEM_COMMIT | MEM_RESERVE,
                     PAGE_EXECUTE_READWRITE);
    if (r) {
      return r;
    }
  }
  return NULL;
}

/* Diagnostics for the garbage release(): who calls it, what is on the caller stack
 * and whether a real pointer is nearby (with the same high dword of the address).
 * Enabled by CYCLESRX_HIP_HOOK_DIAG=1, writes the first 40 skips. */
static int g_hook_diag;
static DWORD64 g_regs[12]; /* caller registers on entry to release() */

static void rx_diag_bad_release(DWORD64 v)
{
  typedef USHORT(WINAPI * rx_capture_fn)(ULONG, ULONG, PVOID *, PULONG);
  static rx_capture_fn cap;
  HMODULE drv = GetModuleHandleA("amdhip64.dll");
  const DWORD64 base = (DWORD64)(ULONG_PTR)drv;
  void *frames[16];
  USHORT n = 0;
  unsigned i;
  if (!cap) {
    cap = (rx_capture_fn)GetProcAddress(GetModuleHandleA("kernel32.dll"),
                                        "RtlCaptureStackBackTrace");
  }
  if (cap) {
    n = cap(1, 16, frames, NULL);
  }
  rx_log(0, "REL_BAD ptr=0x%llX base=0x%llX frames=%u", (unsigned long long)v,
         (unsigned long long)base, (unsigned)n);
  for (i = 0; i < n; i++) {
    DWORD64 a = (DWORD64)(ULONG_PTR)frames[i];
    rx_log(0, "  REL frame[%u]=0x%llX (+0x%llX)", i, (unsigned long long)a,
           (unsigned long long)((base && a >= base) ? a - base : 0));
  }
  {
    static const char *rn[12] = {"rcx", "rdx", "r8 ", "r9 ", "rbx", "rsi",
                                 "rdi", "rbp", "r12", "r13", "r14", "r15"};
    int i;
    for (i = 0; i < 12; i++) {
      DWORD64 c = g_regs[i];
      MEMORY_BASIC_INFORMATION mbi;
      if ((c >> 32) != (v >> 32) || (c & 0xFFFFFFFFull) == 0) {
        continue;
      }
      if (!VirtualQuery((void *)(ULONG_PTR)c, &mbi, sizeof(mbi)) || mbi.State != MEM_COMMIT ||
          (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
        continue;
      }
      rx_log(0, "  REL reg %s=0x%llX vtable=0x%llX refc=%d", rn[i],
             (unsigned long long)c, (unsigned long long)*(volatile DWORD64 *)(ULONG_PTR)c,
             *(volatile int *)(ULONG_PTR)(c + 8));
    }
  }
  {
    /* r14 is often the base of the children array (see +0x3BED90: mov rcx,[r14+rax*8]).
     * We look for the slot holding our corrupted value and inspect the neighbors. */
    DWORD64 arr = g_regs[10];
    MEMORY_BASIC_INFORMATION mbi;
    if (arr && VirtualQuery((void *)(ULONG_PTR)arr, &mbi, sizeof(mbi)) &&
        mbi.State == MEM_COMMIT && !(mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
      int hit = -1;
      int k;
      for (k = 0; k < 64; k++) {
        if (*(volatile DWORD64 *)(ULONG_PTR)(arr + (DWORD64)k * 8) == v) {
          hit = k;
          break;
        }
      }
      rx_log(0, "  REL arr r14=0x%llX hit=%d", (unsigned long long)arr, hit);
      if (hit >= 0) {
        for (k = hit > 2 ? hit - 2 : 0; k <= hit + 2 && k < 64; k++) {
          DWORD64 e = *(volatile DWORD64 *)(ULONG_PTR)(arr + (DWORD64)k * 8);
          DWORD64 vt = 0;
          int rc = 0;
          if (e && VirtualQuery((void *)(ULONG_PTR)e, &mbi, sizeof(mbi)) &&
              mbi.State == MEM_COMMIT && !(mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
            vt = *(volatile DWORD64 *)(ULONG_PTR)e;
            rc = *(volatile int *)(ULONG_PTR)(e + 8);
          }
          rx_log(0, "    REL slot[%d]=0x%llX vtable=0x%llX refc=%d", k,
                 (unsigned long long)e, (unsigned long long)vt, rc);
        }
      }
    }
  }
  {
    ULONG_PTR *sp = (ULONG_PTR *)_AddressOfReturnAddress();
    int found = 0;
    int k;
    for (k = 0; k < 256 && found < 8; k++) {
      DWORD64 c = (DWORD64)sp[k];
      MEMORY_BASIC_INFORMATION mbi;
      DWORD64 vt;
      if ((c >> 32) != (v >> 32) || (c & 0xFFFFFFFFull) == 0) {
        continue;
      }
      if (!VirtualQuery((void *)(ULONG_PTR)c, &mbi, sizeof(mbi)) || mbi.State != MEM_COMMIT ||
          (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
        continue;
      }
      vt = *(volatile DWORD64 *)(ULONG_PTR)c;
      if (!VirtualQuery((void *)(ULONG_PTR)vt, &mbi, sizeof(mbi)) || mbi.State != MEM_COMMIT ||
          (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
        continue;
      }
      rx_log(0, "  REL cand[%d]=0x%llX vtable=0x%llX (+0x%llX) refc=%d", k,
             (unsigned long long)c, (unsigned long long)vt,
             (unsigned long long)((base && vt >= base) ? vt - base : 0),
             *(volatile int *)(ULONG_PTR)(c + 8));
      found++;
    }
    if (!found) {
      rx_log(0, "  REL cand: none on stack");
    }
  }
}

/* ---------------------------------------------------------------- path B
 *
 * Leak fix without patching the driver. If a slot in the children array is corrupted and
 * a valid neighbor of the same class sits nearby, search the heap for the only object
 * with that neighbor's vtable and refcount == 1, then free it.
 *
 * Why this is acceptable: the object in the slot is a child of the same class as the
 * neighbor; the destructor walks one children array. Refcount 1 means "the last
 * reference", and uniqueness by vtable+refcount in the heap arena makes a mistake
 * unlikely. If there are 0 candidates or more than one, we touch nothing
 * (as before: skip and grow memory), so the behavior stays safe.
 *
 * Enabled by CYCLESRX_HIP_LEAK_FIX=1 (off by default).
 */
static int g_leak_fix;
static long g_recover_skipped;

static int rx_ptr_readable(DWORD64 p)
{
  MEMORY_BASIC_INFORMATION mbi;
  if (!p) {
    return 0;
  }
  if (!VirtualQuery((void *)(ULONG_PTR)p, &mbi, sizeof(mbi))) {
    return 0;
  }
  if (mbi.State != MEM_COMMIT) {
    return 0;
  }
  if (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) {
    return 0;
  }
  if (mbi.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)) {
    return 0;
  }
  return 1;
}

static int rx_recover_child(DWORD64 bad)
{
  const DWORD64 arr = g_regs[10]; /* r14 = base of the children array (see +0x3BED90) */
  DWORD64 tmpl = 0;
  DWORD64 vtable = 0;
  DWORD64 found = 0;
  DWORD64 cand[8];
  int nfound = 0;
  int refc;
  int k;
  SYSTEM_INFO si;
  unsigned char *p;

  if (!g_release_tramp || !arr || !rx_ptr_readable(arr)) {
    return 0;
  }
  for (k = 0; k < 64; k++) {
    DWORD64 e = *(volatile DWORD64 *)(ULONG_PTR)(arr + (DWORD64)k * 8);
    if (e && e != bad && rx_ptr_readable(e)) {
      tmpl = e;
      break;
    }
  }
  if (!tmpl) {
    return 0;
  }
  vtable = *(volatile DWORD64 *)(ULONG_PTR)tmpl;
  if (!rx_ptr_readable(vtable)) {
    return 0;
  }
  refc = *(volatile int *)(ULONG_PTR)(tmpl + 8);
  if (refc < 1 || refc > 4) {
    return 0;
  }

  GetSystemInfo(&si);
  p = (unsigned char *)si.lpMinimumApplicationAddress;
  while (p < (unsigned char *)si.lpMaximumApplicationAddress) {
    MEMORY_BASIC_INFORMATION mbi;
    if (!VirtualQuery(p, &mbi, sizeof(mbi))) {
      break;
    }
    if (mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE &&
        ((DWORD64)(ULONG_PTR)mbi.BaseAddress >> 32) == (bad >> 32) &&
        !(mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD | PAGE_EXECUTE | PAGE_EXECUTE_READ |
                         PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY))) {
      DWORD64 a = ((DWORD64)(ULONG_PTR)mbi.BaseAddress + 7) & ~(DWORD64)7;
      const DWORD64 end = (DWORD64)(ULONG_PTR)mbi.BaseAddress + mbi.RegionSize;
      for (; a + 16 <= end; a += 8) {
        if (*(volatile DWORD64 *)(ULONG_PTR)a != vtable) {
          continue;
        }
        if (*(volatile int *)(ULONG_PTR)(a + 8) != 1) {
          continue;
        }
        if (nfound < (int)(sizeof(cand) / sizeof(cand[0]))) {
          cand[nfound] = a;
        }
        nfound++;
      }
    }
    p = (unsigned char *)mbi.BaseAddress + mbi.RegionSize;
    if (nfound >= (int)(sizeof(cand) / sizeof(cand[0])) * 4) {
      break;
    }
  }

  if (nfound >= 1) {
    /* Refine by structure: a real child has a field that points to the
     * container (or to the children array). Take the offset and the value of that field from
     * a valid template neighbor and require the same from the candidate. This is no longer
     * "a similar type" but a match of a specific field. */
    const DWORD64 rsi = g_regs[5];
    DWORD64 container = 0;
    DWORD64 want = 0;
    int off = -1;
    DWORD64 pick = 0;
    int hits = 0;
    int i;

    if (rsi && rx_ptr_readable(rsi)) {
      container = *(volatile DWORD64 *)(ULONG_PTR)rsi;
    }
    if (rx_ptr_readable(tmpl + 0x1F8)) {
      unsigned j;
      for (j = 0; j < 0x200; j += 8) {
        DWORD64 w = *(volatile DWORD64 *)(ULONG_PTR)(tmpl + j);
        if ((container && w == container) || (rsi && w == rsi) || (arr && w == arr)) {
          off = (int)j;
          want = w;
          break;
        }
      }
    }
    if (off < 0) {
      g_recover_skipped++;
      if (g_recover_skipped <= 5) {
        rx_log(1, "release(): neighbor has no container reference - skip (vtable=0x%llX)",
               (unsigned long long)vtable);
      }
      return 0;
    }
    for (i = 0; i < nfound && i < (int)(sizeof(cand) / sizeof(cand[0])); i++) {
      if (!rx_ptr_readable(cand[i] + (DWORD64)off)) {
        continue;
      }
      if (*(volatile DWORD64 *)(ULONG_PTR)(cand[i] + (DWORD64)off) == want) {
        pick = cand[i];
        hits++;
      }
    }
    if (hits == 1) {
      found = pick;
    }
    else {
      g_recover_skipped++;
      if (g_recover_skipped <= 5) {
        rx_log(1, "release(): %d candidates, %d matched field +0x%X - skip",
               nfound, off, hits);
      }
      return 0;
    }
  }
  else {
    g_recover_skipped++;
    if (g_recover_skipped <= 5) {
      rx_log(1, "release(): no candidates (vtable=0x%llX) - skip, as before",
             (unsigned long long)vtable);
    }
    return 0;
  }

  g_release_tramp((void *)(ULONG_PTR)found);
  g_hook_recovered++;
  if (g_hook_recovered <= 5 || (g_hook_recovered & 0xFF) == 0) {
    rx_log(1, "release(): freed restored object 0x%llX (vtable=0x%llX), total %ld",
           (unsigned long long)found, (unsigned long long)vtable, g_hook_recovered);
  }
  rx_status_write();
  return 1;
}

static int rx_release_hook(void *p)
{
  const DWORD64 v = (DWORD64)(ULONG_PTR)p;
  int bad = 0;
  if (v == 0 || (v & 0xFFFFFFFFull) == 0) {
    bad = 1; /* exactly our signature: 0x<hi32>00000000 */
  }
  else {
    MEMORY_BASIC_INFORMATION mbi;
    if (!VirtualQuery(p, &mbi, sizeof(mbi)) || mbi.State != MEM_COMMIT ||
        (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) {
      bad = 1;
    }
  }
  if (bad) {
    if (g_leak_fix && rx_recover_child(v)) {
      return 0;
    }
    g_hook_skipped++;
    if (g_hook_skipped <= 5) {
      rx_log(1, "release(): skipped garbage pointer 0x%llX (total %ld)",
             (unsigned long long)v, g_hook_skipped);
    }
    if (g_hook_skipped <= 8 || (g_hook_skipped & 0xFF) == 0) {
      rx_status_write();
    }
    if (g_hook_diag && g_hook_skipped <= 40) {
      rx_diag_bad_release(v);
    }
    return 0;
  }
  return g_release_tramp ? g_release_tramp(p) : 0;
}

/* Search for release() in the driver .text by fingerprint. Returns a pointer to
 * the first match and the number of matches; the offset is from the module base. */
static unsigned char *rx_scan_release(void *dll, int *hits)
{
  unsigned char *base = (unsigned char *)dll;
  *hits = 0;
  IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)base;
  if (dos->e_magic != IMAGE_DOS_SIGNATURE) {
    return NULL;
  }
  IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(base + dos->e_lfanew);
  if (nt->Signature != IMAGE_NT_SIGNATURE) {
    return NULL;
  }
  IMAGE_SECTION_HEADER *sec = IMAGE_FIRST_SECTION(nt);
  unsigned char *found = NULL;
  for (unsigned i = 0; i < nt->FileHeader.NumberOfSections; i++) {
    if (memcmp(sec[i].Name, ".text", 5) != 0) {
      continue;
    }
    unsigned char *p = base + sec[i].VirtualAddress;
    const size_t sz = sec[i].Misc.VirtualSize;
    if (sz < sizeof(g_release_fp)) {
      continue;
    }
    for (size_t k = 0; k + sizeof(g_release_fp) <= sz; k++) {
      if (p[k] != g_release_fp[0]) {
        continue;
      }
      if (memcmp(p + k, g_release_fp, sizeof(g_release_fp)) != 0) {
        continue;
      }
      (*hits)++;
      if (!found) {
        found = p + k;
      }
    }
  }
  return found;
}

static void rx_install_release_hook(void *dll)
{
  int hits = 0;
  unsigned char *fn = rx_scan_release(dll, &hits);
  if (!fn) {
    g_hook_match = "missing";
    rx_log(0, "release hook: fingerprint not found in .text (another driver build?), "
              "hook not installed");
    rx_status_write();
    return;
  }
  if (hits != 1) {
    g_hook_match = "ambiguous";
    rx_log(0, "release hook: fingerprint found %d times instead of one, hook not installed", hits);
    rx_status_write();
    return;
  }
  g_hook_offset = (DWORD)(fn - (unsigned char *)dll);
  g_hook_match = "scan";
  rx_log(1, "release hook: found by fingerprint +0x%lX", (unsigned long)g_hook_offset);

  unsigned char *page = (unsigned char *)rx_alloc_near(fn, 0x1000);
  if (!page) {
    rx_log(0, "release hook: failed to allocate a page next to the driver");
    return;
  }
  /* gateway: save the caller registers in g_regs and jump to the handler.
   * This way we see rcx/rdx/r8/r9/rbx/rsi/rdi/rbp/r12-r15 ON ENTRY to release(),
   * before the C function prologue clobbers them. r11 is volatile scratch under the ABI. */
  {
    unsigned char *q = page;
    const DWORD64 regs_addr = (DWORD64)(ULONG_PTR)&g_regs;
    const DWORD64 handler_addr = (DWORD64)(ULONG_PTR)&rx_release_hook;
    /* mov r11, imm64 */
    *q++ = 0x49; *q++ = 0xBB; memcpy(q, &regs_addr, 8); q += 8;
    static const unsigned char save_ops[] = {
        0x49, 0x89, 0x0B,             /* mov [r11], rcx      (3) */
        0x49, 0x89, 0x53, 0x08,       /* mov [r11+8], rdx    (4) */
        0x4D, 0x89, 0x43, 0x10,       /* mov [r11+0x10], r8  (4) */
        0x4D, 0x89, 0x4B, 0x18,       /* mov [r11+0x18], r9  (4) */
        0x49, 0x89, 0x5B, 0x20,       /* mov [r11+0x20], rbx (4) */
        0x49, 0x89, 0x73, 0x28,       /* mov [r11+0x28], rsi (4) */
        0x49, 0x89, 0x7B, 0x30,       /* mov [r11+0x30], rdi (4) */
        0x49, 0x89, 0x6B, 0x38,       /* mov [r11+0x38], rbp (4) */
        0x4D, 0x89, 0x63, 0x40,       /* mov [r11+0x40], r12 (4) */
        0x4D, 0x89, 0x6B, 0x48,       /* mov [r11+0x48], r13 (4) */
        0x4D, 0x89, 0x73, 0x50,       /* mov [r11+0x50], r14 (4) */
        0x4D, 0x89, 0x7B, 0x58,       /* mov [r11+0x58], r15 (4) */
    };
    memcpy(q, save_ops, sizeof(save_ops));
    q += sizeof(save_ops);
    *q++ = 0x49; *q++ = 0xBB; memcpy(q, &handler_addr, 8); q += 8; /* mov r11, handler */
    *q++ = 0x41; *q++ = 0xFF; *q++ = 0xE3;                        /* jmp r11 */
    if (q > page + 0x100) {
      rx_log(0, "release hook: gateway did not fit into the page");
      return;
    }
  }

  /* trampoline: 5 bytes of the prologue + an absolute jmp to fn+5 */
  unsigned char *tramp = page + 0x100;
  memcpy(tramp, fn, 5);
  tramp[5] = 0xFF;
  tramp[6] = 0x25;
  *(DWORD *)(tramp + 7) = 0;
  *(void **)(tramp + 11) = (void *)(fn + 5);
  g_release_tramp = (int (*)(void *))tramp;
  {
    char hex[3 * 24 + 1];
    int bi;
    for (bi = 0; bi < 24; bi++) {
      _snprintf_s(hex + bi * 3, 4, _TRUNCATE, "%02X ", (unsigned)page[bi]);
    }
    hex[3 * 24] = 0;
    rx_log(1, "release hook: gateway[%d] %s", (int)((ULONG_PTR)&g_regs ? 1 : 0), hex);
  }

  DWORD old = 0;
  if (!VirtualProtect(fn, 16, PAGE_EXECUTE_READWRITE, &old)) {
    g_hook_match = "protect";
    rx_log(0, "release hook: VirtualProtect failed (%lu)", (unsigned long)GetLastError());
    rx_status_write();
    return;
  }
  const DWORD64 rel = (DWORD64)(page) - ((DWORD64)(ULONG_PTR)fn + 5);
  memcpy(g_hook_orig, fn, 5);
  g_hook_fn = fn;
  fn[0] = 0xE9;
  *(DWORD *)(fn + 1) = (DWORD)rel;
  VirtualProtect(fn, 16, old, &old);
  FlushInstructionCache(GetCurrentProcess(), fn, 16);
  g_hook_release = 1;
  rx_status_write();
  rx_log(1, "release hook: installed (+0x%lX, fn=0x%p, gateway=0x%p)",
         (unsigned long)g_hook_offset, (void *)fn, (void *)page);
}

/* ------------------------------------------------------------ VEH logger
 * Catches AV inside the driver, writes the registers and the stack unwound via .pdata
 * (RtlVirtualUnwind) to the same log. Needed to learn where the driver
 * got the corrupted pointer from. Enabled by CYCLESRX_HIP_VEH=1.
 */
static void rx_veh_modoff(DWORD64 addr, char *out, size_t n)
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
    _snprintf_s(out, n, _TRUNCATE, "%s+0x%llX", leaf,
                (unsigned long long)(addr - (DWORD64)(ULONG_PTR)hm));
  }
  else {
    _snprintf_s(out, n, _TRUNCATE, "?+0x%llX", (unsigned long long)addr);
  }
}

static LONG CALLBACK rx_veh(PEXCEPTION_POINTERS ep)
{
  static LONG entered = 0;
  if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION || entered) {
    return EXCEPTION_CONTINUE_SEARCH;
  }
  entered = 1;

  char path[MAX_PATH];
  DWORD n = GetEnvironmentVariableA("TEMP", path, sizeof(path));
  if (n == 0 || n >= sizeof(path)) {
    return EXCEPTION_CONTINUE_SEARCH;
  }
  strncat(path, "\\cyclesrx-veh.log", sizeof(path) - strlen(path) - 1);
  FILE *f = fopen(path, "a");
  if (!f) {
    return EXCEPTION_CONTINUE_SEARCH;
  }

  CONTEXT *c = ep->ContextRecord;
  char b[300];
  rx_veh_modoff((DWORD64)c->Rip, b, sizeof(b));
  fprintf(f, "VEH: AV %s addr=0x%llX rip=%s\n",
          ep->ExceptionRecord->ExceptionInformation[0] ? "WRITE" : "read",
          (unsigned long long)ep->ExceptionRecord->ExceptionInformation[1], b);
  fprintf(f, "  rax=%016llX rbx=%016llX rcx=%016llX rdx=%016llX\n",
          (unsigned long long)c->Rax, (unsigned long long)c->Rbx,
          (unsigned long long)c->Rcx, (unsigned long long)c->Rdx);
  fprintf(f, "  rsi=%016llX rdi=%016llX r8=%016llX r9=%016llX r12=%016llX r13=%016llX\n",
          (unsigned long long)c->Rsi, (unsigned long long)c->Rdi,
          (unsigned long long)c->R8, (unsigned long long)c->R9,
          (unsigned long long)c->R12, (unsigned long long)c->R13);
  fprintf(f, "  rsp=%016llX rbp=%016llX\n", (unsigned long long)c->Rsp,
          (unsigned long long)c->Rbp);

  __try {
    DWORD64 ret = *(DWORD64 *)(ULONG_PTR)c->Rsp;
    rx_veh_modoff(ret, b, sizeof(b));
    fprintf(f, "  return@[rsp] = %s\n", b);
  }
  __except (EXCEPTION_EXECUTE_HANDLER) {
    fprintf(f, "  (stack unavailable)\n");
  }

  CONTEXT cc = *c;
  for (int i = 0; i < 16; i++) {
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
    rx_veh_modoff((DWORD64)cc.Rip, b, sizeof(b));
    fprintf(f, "  #%02d %s\n", i + 1, b);
  }
  fclose(f);
  return EXCEPTION_CONTINUE_SEARCH;
}

/* ------------------------------------------- emulation of kernel_gpu_prefix_sum
 * Reason: launching this particular kernel via `kernelParams` crashes the HIP 5.7 driver
 * (AV in amdhip64+0x3a8d72 - `release()` on a pointer whose low
 * dword is zeroed). It cannot be launched via `extra`: `kernarg_segment_size` = 280 B
 * includes hidden arguments (block_count, group_size, remainder, global_offset,
 * grid_dims, private_base, shared_base) that the driver fills in itself. With
 * `extra` they would have to be assembled by hand, and at size 20/24/32 the driver
 * returns hipErrorInvalidValue (verified).
 *
 * The kernel itself (src/kernel/device/gpu/parallel_prefix_sum.h) computes the exclusive
 * prefix sum of counter[0..n) into prefix_sum[] and zeroes counter[] - for any
 * block size the result is the same, so we compute it on the CPU.
 * n = sort_buckets (tens to hundreds of int), the cost is two synchronous copies.
 */
#ifdef CYCLESRX_ENABLE_EMU
static int rx_emu_prefix_sum(hipStream_t s, void **params)
{
  typedef int (*fn_sync)(hipStream_t);
  typedef int (*fn_memcpy)(void *, const void *, size_t, int);
  typedef int (*fn_memset)(void *, int, size_t);

  if (!params || !params[0] || !params[1] || !params[2]) {
    return RXE_INVALID;
  }
  const hipDeviceptr_t d_counter = *(const hipDeviceptr_t *)params[0];
  const hipDeviceptr_t d_sums = *(const hipDeviceptr_t *)params[1];
  const int n = *(const int *)params[2];
  if (n <= 0) {
    return RXE_OK; /* the kernel would have written nothing */
  }
  if (n > (1 << 20)) {
    return RXE_NOTSUP; /* safety net: this is not sort_buckets */
  }

  fn_sync fs = (fn_sync)rx_sym("hipStreamSynchronize");
  fn_memcpy fmc = (fn_memcpy)rx_sym("hipMemcpy");
  fn_memset fms = (fn_memset)rx_sym("hipMemset");
  if (!fs || !fmc || !fms) {
    return RXE_NOTSUP;
  }

  fs(s);
  rx_log(2, "emulation: sync before copies ok");
  int *cnt = (int *)malloc((size_t)n * sizeof(int));
  int *sum = (int *)malloc((size_t)n * sizeof(int));
  if (!cnt || !sum) {
    free(cnt);
    free(sum);
    return RXE_INVALID;
  }
  /* hipMemcpyKind: 1 = HostToDevice, 2 = DeviceToHost (HIP 5) */
  int r = fmc(cnt, (const void *)(uintptr_t)d_counter, (size_t)n * sizeof(int), 2);
  if (r == RXE_OK) {
    int off = 0;
    for (int i = 0; i < n; i++) {
      sum[i] = off;
      off += cnt[i];
    }
    r = fmc((void *)(uintptr_t)d_sums, sum, (size_t)n * sizeof(int), 1);
  }
  if (r == RXE_OK) {
    r = fms((void *)(uintptr_t)d_counter, 0, (size_t)n * sizeof(int));
  }
  free(cnt);
  free(sum);
  fs(s);
  return r;
}
#endif /* CYCLESRX_ENABLE_EMU: off by default - the experiment showed no
          * benefit (24 runs with emulation: 9 successes, 15 crashes, see docs/plans). */
static int g_launch_api; /* 0 = hipModuleLaunchKernel, 1 = hipExtModuleLaunchKernel, 2 = hipHccModuleLaunchKernel */
static char g_runtime_path[MAX_PATH];
static hipStream_t g_shared_stream;

/* ------------------------------------------------------------------ */
/* Log                                                                */
/* ------------------------------------------------------------------ */

void rx_log(int level, const char *fmt, ...)
{
  if (level > g_log_level) {
    return;
  }
  char path[MAX_PATH];
  DWORD n = GetEnvironmentVariableA("TEMP", path, sizeof(path));
  if (n == 0 || n >= sizeof(path)) {
    return;
  }
  strncat(path, "\\cyclesrx-hip.log", sizeof(path) - strlen(path) - 1);
  FILE *f = fopen(path, "a");
  if (!f) {
    return;
  }
  SYSTEMTIME st;
  GetLocalTime(&st);
  fprintf(f, "%02d:%02d:%02d.%03d [%lu] ", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds,
          (unsigned long)GetCurrentThreadId());
  va_list ap;
  va_start(ap, fmt);
  vfprintf(f, fmt, ap);
  va_end(ap);
  fputc('\n', f);
  fclose(f);
}

/* ------------------------------------------------------------------ */
/* Real runtime                                                       */
/* ------------------------------------------------------------------ */

typedef struct rx_api {
  HMODULE dll;

  int (*get_props5)(void *props, int dev);
  int (*attr)(int *pi, int attrib, int dev);
  int (*driver_version)(int *v);
  int (*runtime_version)(int *v);

  int (*stream_create)(hipStream_t *s);
  int (*stream_create_flags)(hipStream_t *s, unsigned int flags);
  int (*stream_sync)(hipStream_t s);
  int (*stream_query)(hipStream_t s);

  int (*htod)(hipDeviceptr_t dst, void *src, size_t n);
  int (*dtoh)(void *dst, hipDeviceptr_t src, size_t n);
  int (*dtod)(hipDeviceptr_t dst, hipDeviceptr_t src, size_t n);
  int (*htod_async)(hipDeviceptr_t dst, const void *src, size_t n, hipStream_t s);
  int (*dtoh_async)(void *dst, hipDeviceptr_t src, size_t n, hipStream_t s);
  int (*dtod_async)(hipDeviceptr_t dst, hipDeviceptr_t src, size_t n, hipStream_t s);
  int (*param2d)(const void *p);
  int (*param2d_async)(const void *p, hipStream_t s);
  int (*memcpy3d)(const void *p);
  int (*memcpy3d_async)(const void *p, hipStream_t s);

  int (*memset_d8)(hipDeviceptr_t dst, unsigned char v, size_t n);
  int (*memset_d16)(hipDeviceptr_t dst, unsigned short v, size_t n);
  int (*memset_d32)(hipDeviceptr_t dst, unsigned int v, size_t n);
  int (*memset_d8_async)(hipDeviceptr_t dst, unsigned char v, size_t n, hipStream_t s);
  int (*memset_d16_async)(hipDeviceptr_t dst, unsigned short v, size_t n, hipStream_t s);
  int (*memset_d32_async)(hipDeviceptr_t dst, unsigned int v, size_t n, hipStream_t s);

  int (*launch)(hipFunction_t f, unsigned int gx, unsigned int gy, unsigned int gz, unsigned int bx,
                unsigned int by, unsigned int bz, unsigned int shared, hipStream_t s,
                void **params, void **extra);
  int (*module_load_data)(hipModule_t *m, const void *image);
} rx_api;

static rx_api g_api;
static INIT_ONCE g_once = INIT_ONCE_STATIC_INIT;
static CRITICAL_SECTION g_serial_cs;
static int g_serial_cs_ready;

static FARPROC rx_sym(const char *name)
{
  return g_api.dll ? GetProcAddress(g_api.dll, name) : NULL;
}

/* ---------------------------------------------------------- runtime loading
 * The shim may be named amdhip64.dll (standalone build) or amdhip64_6.dll
 * (Blender). In the first case LoadLibraryA("amdhip64.dll") would return the shim
 * itself and every forwarder would recurse - so the system file is loaded
 * only by an absolute path (or explicitly via CYCLESRX_HIP_RUNTIME).
 */
static char g_self_path[MAX_PATH];
static HMODULE g_self_mod;

static void rx_init_self(void)
{
  HMODULE hm = NULL;
  /* GET_MODULE_HANDLE_EX_FLAG_PIN: on exit hipew does FreeLibrary(shim),
   * after which the driver still finishes teardown and calls release(). If the shim
   * is unloaded by then, the patch jumps into freed memory (AV on
   * exit after a successful render). We pin the module for the whole process. */
  if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                             GET_MODULE_HANDLE_EX_FLAG_PIN,
                         (LPCSTR)(const void *)&rx_init_self, &hm) &&
      hm) {
    g_self_mod = hm;
    GetModuleFileNameA(hm, g_self_path, sizeof(g_self_path));
  }
}

static int rx_is_self(HMODULE hm)
{
  return hm && g_self_mod && hm == g_self_mod;
}

static HMODULE rx_load_system_driver(void)
{
  char path[MAX_PATH];
  UINT n = GetSystemDirectoryA(path, sizeof(path));
  if (n > 0 && n < sizeof(path)) {
    strncat(path, "\\amdhip64.dll", sizeof(path) - strlen(path) - 1);
    if (GetFileAttributesA(path) != INVALID_FILE_ATTRIBUTES) {
      HMODULE hm = LoadLibraryExA(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
                                                 LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
      if (rx_is_self(hm)) {
        FreeLibrary(hm);
        hm = NULL;
      }
      if (hm) {
        rx_log(1, "runtime: %s", path);
        return hm;
      }
      rx_log(0, "LoadLibraryEx(%s) failed (%lu)", path, (unsigned long)GetLastError());
    }
    else {
      rx_log(0, "file not found: %s", path);
    }
  }

  HMODULE hm = LoadLibraryExA("amdhip64.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
  if (rx_is_self(hm)) {
    FreeLibrary(hm);
    hm = NULL;
  }
  if (hm) {
    char real[MAX_PATH] = {0};
    GetModuleFileNameA(hm, real, sizeof(real));
    rx_log(1, "runtime: %s (via LOAD_LIBRARY_SEARCH_SYSTEM32)", real);
  }
  return hm;
}

static BOOL CALLBACK rx_init_once(PINIT_ONCE once, PVOID param, PVOID *ctx)
{
  (void)once;
  (void)param;
  (void)ctx;

  g_compat = rx_env_int("CYCLESRX_HIP_COMPAT", 1);
  rx_init_self();
  g_serialize = rx_env_int("CYCLESRX_HIP_SERIALIZE", 0);
  g_log_level = rx_env_int("CYCLESRX_HIP_LOG", 1);
  g_cc_spoof = rx_env_int("CYCLESRX_HIP_CC_SPOOF", 1);
  g_drv_floor = rx_env_int("CYCLESRX_HIP_DRV_FLOOR", 60241512);
  g_single_stream = rx_env_int("CYCLESRX_HIP_SINGLE_STREAM", 0);
  g_no_hostmap = rx_env_int("CYCLESRX_HIP_NO_HOSTMAP", 0);
  g_warmup = rx_env_int("CYCLESRX_HIP_WARMUP", 0);
  g_no_lmem_resize = rx_env_int("CYCLESRX_HIP_NO_LMEM_RESIZE", 0);
  g_hook_diag = rx_env_int("CYCLESRX_HIP_HOOK_DIAG", 0);
  g_leak_fix = rx_env_int("CYCLESRX_HIP_LEAK_FIX", 0);
  g_sync_launch = rx_env_int("CYCLESRX_HIP_SYNC_LAUNCH", 0);
  g_warm_kernels = rx_env_int("CYCLESRX_HIP_WARM_KERNELS", 0);
  g_warm_prefix = rx_env_int("CYCLESRX_HIP_WARM_PREFIX", 0);
  g_emu_prefix = rx_env_int("CYCLESRX_HIP_EMU_PREFIX", 0);
  g_want_hook_release = rx_env_int("CYCLESRX_HIP_HOOK_RELEASE", 1);
  if (rx_env_int("CYCLESRX_HIP_VEH", 0)) {
    AddVectoredExceptionHandler(1, rx_veh);
    rx_log(0, "VEH logger installed");
  }
  {
    char api[32];
    DWORD n = GetEnvironmentVariableA("CYCLESRX_HIP_LAUNCH_API", api, sizeof(api));
    g_launch_api = 0;
    if (n > 0 && n < sizeof(api)) {
      if (_stricmp(api, "ext") == 0) {
        g_launch_api = 1;
      }
      else if (_stricmp(api, "hcc") == 0) {
        g_launch_api = 2;
      }
    }
  }
  g_runtime_path[0] = 0;
  GetEnvironmentVariableA("CYCLESRX_HIP_RUNTIME", g_runtime_path, sizeof(g_runtime_path));

  if (g_serialize) {
    InitializeCriticalSection(&g_serial_cs);
    g_serial_cs_ready = 1;
  }

  if (g_runtime_path[0]) {
    /* Load the specified runtime and let it look for its dependent DLLs in its
     * own directory: HIP 6.x/7.x ships amd_comgr_2.dll and others next to it,
     * while the default Windows search looks in the app directory, not the DLL directory. */
    char dir[MAX_PATH];
    strncpy(dir, g_runtime_path, sizeof(dir) - 1);
    dir[sizeof(dir) - 1] = 0;
    char *slash = strrchr(dir, '\\');
    if (slash) {
      *slash = 0;
      /* AddDllDirectory accepts only a wide string; earlier a char* was passed here,
       * and the call silently did nothing (C4133). */
      wchar_t wdir[MAX_PATH];
      if (MultiByteToWideChar(CP_ACP, 0, dir, -1, wdir, MAX_PATH) > 0) {
        AddDllDirectory(wdir);
      }
    }
    g_api.dll = LoadLibraryExA(g_runtime_path, NULL,
                               LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
                                   LOAD_LIBRARY_SEARCH_DEFAULT_DIRS |
                                   LOAD_LIBRARY_SEARCH_USER_DIRS);
    if (!g_api.dll) {
      const DWORD le = GetLastError();
      g_api.dll = LoadLibraryA(g_runtime_path);
      rx_log(0, "LoadLibraryEx(%s) failed (%lu), trying plain LoadLibrary: 0x%p",
             g_runtime_path, (unsigned long)le, (void *)g_api.dll);
    }
    rx_log(1, "runtime set via CYCLESRX_HIP_RUNTIME: %s -> 0x%p", g_runtime_path,
           (void *)g_api.dll);
  }
  if (!g_api.dll) {
    g_api.dll = rx_load_system_driver();
  }
  if (!g_api.dll) {
    rx_log(0, "FATAL: failed to load the driver amdhip64.dll (%lu)", (unsigned long)GetLastError());
    return TRUE;
  }

  if (g_want_hook_release) {
    rx_install_release_hook(g_api.dll);
  }
  else {
    g_hook_match = "disabled";
    rx_status_write();
  }

  g_api.get_props5 = (int (*)(void *, int))rx_sym("hipGetDeviceProperties");
  g_api.attr = (int (*)(int *, int, int))rx_sym("hipDeviceGetAttribute");
  g_api.driver_version = (int (*)(int *))rx_sym("hipDriverGetVersion");
  g_api.runtime_version = (int (*)(int *))rx_sym("hipRuntimeGetVersion");

  g_api.stream_create = (int (*)(hipStream_t *))rx_sym("hipStreamCreate");
  g_api.stream_create_flags = (int (*)(hipStream_t *, unsigned int))rx_sym("hipStreamCreateWithFlags");
  g_api.stream_sync = (int (*)(hipStream_t))rx_sym("hipStreamSynchronize");
  g_api.stream_query = (int (*)(hipStream_t))rx_sym("hipStreamQuery");

  g_api.htod = (int (*)(hipDeviceptr_t, void *, size_t))rx_sym("hipMemcpyHtoD");
  g_api.dtoh = (int (*)(void *, hipDeviceptr_t, size_t))rx_sym("hipMemcpyDtoH");
  g_api.dtod = (int (*)(hipDeviceptr_t, hipDeviceptr_t, size_t))rx_sym("hipMemcpyDtoD");
  g_api.htod_async = (int (*)(hipDeviceptr_t, const void *, size_t, hipStream_t))rx_sym("hipMemcpyHtoDAsync");
  g_api.dtoh_async = (int (*)(void *, hipDeviceptr_t, size_t, hipStream_t))rx_sym("hipMemcpyDtoHAsync");
  g_api.dtod_async = (int (*)(hipDeviceptr_t, hipDeviceptr_t, size_t, hipStream_t))rx_sym("hipMemcpyDtoDAsync");
  g_api.param2d = (int (*)(const void *))rx_sym("hipMemcpyParam2D");
  g_api.param2d_async = (int (*)(const void *, hipStream_t))rx_sym("hipMemcpyParam2DAsync");
  g_api.memcpy3d = (int (*)(const void *))rx_sym("hipDrvMemcpy3D");
  g_api.memcpy3d_async = (int (*)(const void *, hipStream_t))rx_sym("hipDrvMemcpy3DAsync");

  g_api.memset_d8 = (int (*)(hipDeviceptr_t, unsigned char, size_t))rx_sym("hipMemsetD8");
  g_api.memset_d16 = (int (*)(hipDeviceptr_t, unsigned short, size_t))rx_sym("hipMemsetD16");
  g_api.memset_d32 = (int (*)(hipDeviceptr_t, unsigned int, size_t))rx_sym("hipMemsetD32");
  g_api.memset_d8_async = (int (*)(hipDeviceptr_t, unsigned char, size_t, hipStream_t))rx_sym("hipMemsetD8Async");
  g_api.memset_d16_async = (int (*)(hipDeviceptr_t, unsigned short, size_t, hipStream_t))rx_sym("hipMemsetD16Async");
  g_api.memset_d32_async = (int (*)(hipDeviceptr_t, unsigned int, size_t, hipStream_t))rx_sym("hipMemsetD32Async");

  g_api.launch = (int (*)(hipFunction_t, unsigned int, unsigned int, unsigned int, unsigned int,
                          unsigned int, unsigned int, unsigned int, hipStream_t, void **, void **))
      rx_sym("hipModuleLaunchKernel");
  g_api.module_load_data = (int (*)(hipModule_t *, const void *))rx_sym("hipModuleLoadData");

  int drv = 0;
  int rt = 0;
  if (g_api.driver_version) {
    g_api.driver_version(&drv);
  }
  if (g_api.runtime_version) {
    g_api.runtime_version(&rt);
  }
  rx_log(1, "init: amdhip64.dll=0x%p driver=%d runtime=%d compat=%d serialize=%d cc_spoof=%d "
            "single_stream=%d no_hostmap=%d",
         (void *)g_api.dll, drv, rt, g_compat, g_serialize, g_cc_spoof, g_single_stream,
         g_no_hostmap);
  return TRUE;
}

static void rx_ensure(void)
{
  InitOnceExecuteOnce(&g_once, rx_init_once, NULL, NULL);
}

/* ------------------------------------------------------------------ */
/* Device properties (cache)                                          */
/* ------------------------------------------------------------------ */

#define RX_MAX_DEVICES 16

static rx_props g_props[RX_MAX_DEVICES];
static int g_props_valid[RX_MAX_DEVICES];

static const rx_props *rx_get_props(int dev)
{
  rx_ensure();
  if (dev < 0 || dev >= RX_MAX_DEVICES || !g_api.get_props5) {
    return NULL;
  }
  if (!g_props_valid[dev]) {
    void *buf = calloc(1, rx5_props_size());
    if (!buf) {
      return NULL;
    }
    int r = g_api.get_props5(buf, dev);
    if (r == RXE_OK) {
      rx5_props_read(buf, &g_props[dev]);
      if (g_no_hostmap) {
        g_props[dev].can_map_host_memory = 0;
      }
      g_props_valid[dev] = 1;
      rx_log(1, "props[%d]: name='%s' arch='%s' cc=%d.%d cu=%d warp=%d l2=%d pitch_align=%lld",
             dev, g_props[dev].name, g_props[dev].gcn_arch_name, g_props[dev].major,
             g_props[dev].minor, g_props[dev].multi_processor_count, g_props[dev].warp_size,
             g_props[dev].l2_cache_size, g_props[dev].texture_pitch_alignment);
    }
    else {
      rx_log(0, "hipGetDeviceProperties(dev=%d) -> %d", dev, r);
    }
    free(buf);
  }
  return g_props_valid[dev] ? &g_props[dev] : NULL;
}

static int rx_arch_is_gfx8(const char *arch)
{
  return arch && strncmp(arch, "gfx80", 5) == 0;
}

/* Attributes that Cycles reads directly: take them from the device properties,
 * so we do not depend on attribute numbering or on whether
 * HIP 5.7 supports them at all. */
static int rx_attr_from_props(int attr, const rx_props *p, int *out)
{
  switch (attr) {
    case RX6_ATTR_ComputeCapabilityMajor:
      *out = (g_cc_spoof && rx_arch_is_gfx8(p->gcn_arch_name)) ? 10 : p->major;
      return 1;
    case RX6_ATTR_ComputeCapabilityMinor:
      *out = (g_cc_spoof && rx_arch_is_gfx8(p->gcn_arch_name)) ? 0 : p->minor;
      return 1;
    case RX6_ATTR_TexturePitchAlignment:
      *out = (int)p->texture_pitch_alignment;
      return 1;
    case RX6_ATTR_TextureAlignment:
      *out = (int)p->texture_alignment;
      return 1;
    case RX6_ATTR_CanMapHostMemory:
      *out = p->can_map_host_memory;
      return 1;
    case RX6_ATTR_KernelExecTimeout:
      *out = p->kernel_exec_timeout;
      return 1;
    case RX6_ATTR_MaxThreadsPerMultiProcessor:
      *out = p->max_threads_per_multiprocessor;
      return 1;
    case RX6_ATTR_MultiprocessorCount:
      *out = p->multi_processor_count;
      return 1;
    case RX6_ATTR_PciBusId:
      *out = p->pci_bus;
      return 1;
    case RX6_ATTR_PciDeviceId:
      *out = p->pci_device;
      return 1;
    case RX6_ATTR_PciDomainID:
      *out = p->pci_domain;
      return 1;
    case RX6_ATTR_MaxThreadsPerBlock:
      *out = p->max_threads_per_block;
      return 1;
    case RX6_ATTR_WarpSize:
      *out = p->warp_size;
      return 1;
    case RX6_ATTR_L2CacheSize:
      *out = p->l2_cache_size;
      return 1;
    case RX6_ATTR_ClockRate:
      *out = p->clock_rate;
      return 1;
    case RX6_ATTR_MemoryClockRate:
      *out = p->memory_clock_rate;
      return 1;
    case RX6_ATTR_MemoryBusWidth:
      *out = p->memory_bus_width;
      return 1;
    case RX6_ATTR_MaxPitch:
      *out = (int)p->mem_pitch;
      return 1;
    case RX6_ATTR_MaxSharedMemoryPerBlock:
      *out = (int)p->shared_mem_per_block;
      return 1;
    case RX6_ATTR_MaxSharedMemoryPerMultiprocessor:
      *out = (int)p->max_shared_mem_per_mp;
      return 1;
    case RX6_ATTR_SharedMemPerMultiprocessor:
      *out = (int)p->shared_mem_per_multiprocessor;
      return 1;
    case RX6_ATTR_Integrated:
      *out = p->integrated;
      return 1;
    case RX6_ATTR_ConcurrentKernels:
      *out = p->concurrent_kernels;
      return 1;
    case RX6_ATTR_EccEnabled:
      *out = p->ecc_enabled;
      return 1;
    case RX6_ATTR_ManagedMemory:
      *out = p->managed_memory;
      return 1;
    case RX6_ATTR_IsMultiGpuBoard:
      *out = p->is_multi_gpu_board;
      return 1;
    case RX6_ATTR_ComputeMode:
      *out = p->compute_mode;
      return 1;
    case RX6_ATTR_MaxThreadsDim:
      *out = p->max_threads_dim[0];
      return 1;
    case RX6_ATTR_MaxGridDimX:
      *out = p->max_grid_size[0];
      return 1;
    case RX6_ATTR_MaxGridDimY:
      *out = p->max_grid_size[1];
      return 1;
    case RX6_ATTR_MaxGridDimZ:
      *out = p->max_grid_size[2];
      return 1;
    case RX6_ATTR_MaxBlockDimX:
      *out = p->max_threads_dim[0];
      return 1;
    case RX6_ATTR_MaxBlockDimY:
      *out = p->max_threads_dim[1];
      return 1;
    case RX6_ATTR_MaxBlockDimZ:
      *out = p->max_threads_dim[2];
      return 1;
    case RX6_ATTR_MaxRegistersPerBlock:
      *out = p->regs_per_block;
      return 1;
    case RX6_ATTR_TotalConstantMemory:
      *out = (int)p->total_const_mem;
      return 1;
    case RX6_ATTR_MaxRegistersPerMultiprocessor:
      *out = p->regs_per_multiprocessor;
      return 1;
    default:
      return 0;
  }
}


/* Used by the generated forwarders (gen/shim_forward.c). */
void *rx_fw_lookup(const char *name)
{
  rx_ensure();
  return (void *)rx_sym(name);
}

void rx_missing(const char *name)
{
  static const char *reported[64];
  static int count = 0;
  for (int i = 0; i < count; i++) {
    if (reported[i] && strcmp(reported[i], name) == 0) {
      return;
    }
  }
  if (count < 64) {
    reported[count++] = name;
    rx_log(0, "function %s is missing in the driver HIP runtime", name);
  }
}

/* ------------------------------------------------------------------ */
/* Function names (for diagnostics: which kernel the driver crashes on) */
/* ------------------------------------------------------------------ */

#define RX_MAX_FUNCS 1024
static void *g_fn_ptr[RX_MAX_FUNCS];
static const char *g_fn_name[RX_MAX_FUNCS];
static int g_fn_count;

static void rx_fn_register(void *fn, const char *name)
{
  if (!fn || !name) {
    return;
  }
  if (g_fn_count >= RX_MAX_FUNCS) {
    return;
  }
  /* Cycles passes a pointer to a temporary buffer: copy the name, otherwise the log
   * gets garbage. Leaking 78 names is fine, we run until exit. */
  char *copy = _strdup(name);
  if (!copy) {
    return;
  }
  g_fn_ptr[g_fn_count] = fn;
  g_fn_name[g_fn_count] = copy;
  g_fn_count++;
}

static const char *rx_fn_lookup(const void *fn)
{
  for (int i = 0; i < g_fn_count; i++) {
    if (g_fn_ptr[i] == fn) {
      return g_fn_name[i];
    }
  }
  return "?";
}

/* ------------------------------------------------------------------ */
/* Local export implementations                                       */
/* ------------------------------------------------------------------ */

RX_EXPORT int hipGetDevicePropertiesR0600(void *props6, int dev)
{
  rx_ensure();
  if (!props6) {
    return RXE_INVALID;
  }
  const rx_props *p = rx_get_props(dev);
  if (!p) {
    return RXE_INVALID;
  }
  rx6_props_write(props6, p);
  return RXE_OK;
}

RX_EXPORT int hipDeviceGetAttribute(int *pi, int attr, int dev)
{
  rx_ensure();
  if (!pi) {
    return RXE_INVALID;
  }

  const rx_props *p = rx_get_props(dev);
  int value;
  if (p && rx_attr_from_props(attr, p, &value)) {
    *pi = value;
    return RXE_OK;
  }

  const int attr5 = rx5_attr_value(attr);
  if (attr5 < 0 || !g_api.attr) {
    /* HIP 5.7 does not know this attribute: return 0 without an error, otherwise Cycles
     * records a "device error" for no reason. */
    rx_log(2, "attr %s (%d) not in HIP 5.7 -> 0", rx6_attr_name(attr), attr);
    *pi = 0;
    return RXE_OK;
  }
  return g_api.attr(pi, attr5, dev);
}

RX_EXPORT int hipDriverGetVersion(int *v)
{
  rx_ensure();
  if (!v) {
    return RXE_INVALID;
  }
  int real = 0;
  if (g_api.driver_version) {
    g_api.driver_version(&real);
  }
  if (real < g_drv_floor) {
    rx_log(1, "hipDriverGetVersion: real %d < required %d, returning %d", real, g_drv_floor,
           g_drv_floor);
    *v = g_drv_floor;
  }
  else {
    *v = real;
  }
  return RXE_OK;
}

RX_EXPORT int hipInit(unsigned int flags)
{
  rx_ensure();
  typedef int (*fn_init)(unsigned int);
  fn_init f = (fn_init)rx_sym("hipInit");
  if (!f) {
    rx_missing("hipInit");
    return RXE_NOTSUP;
  }
  const int r = f(flags);
  rx_log(1, "hipInit(%u) -> %d", flags, r);

  if (r == RXE_OK && g_warmup) {
    /* Runtime warm-up: allocation + fill + sync force the
     * driver to do its lazy init before the first kernel launch. */
    typedef int (*fn_malloc)(unsigned long long *, size_t);
    typedef int (*fn_free)(unsigned long long);
    typedef int (*fn_memset)(unsigned long long, unsigned char, size_t);
    typedef int (*fn_dev_sync)(void);
    fn_malloc fm = (fn_malloc)rx_sym("hipMalloc");
    fn_free ff = (fn_free)rx_sym("hipFree");
    fn_memset fms = (fn_memset)rx_sym("hipMemsetD8");
    fn_dev_sync fs = (fn_dev_sync)rx_sym("hipDeviceSynchronize");
    if (fm && ff && fms && fs) {
      unsigned long long ptr = 0;
      int rr = fm(&ptr, 4u << 20);
      if (rr == RXE_OK) {
        fms(ptr, 0, 4u << 20);
        fs();
        ff(ptr);
        rx_log(1, "runtime warm-up done (malloc/memset/sync/free 4 MB)");
      }
      else {
        rx_log(0, "warm-up: hipMalloc -> %d", rr);
      }
    }
  }
  return r;
}

RX_EXPORT int hipCtxCreate(void **pctx, unsigned int flags, int dev)
{
  rx_ensure();
  typedef int (*fn_cctx)(void **, unsigned int, int);
  fn_cctx f = (fn_cctx)rx_sym("hipCtxCreate");
  if (!f) {
    rx_missing("hipCtxCreate");
    return RXE_NOTSUP;
  }
  unsigned int use_flags = flags;
  if (g_no_lmem_resize) {
    use_flags &= ~0x10u; /* hipDeviceLmemResizeToMax */
    if (use_flags != flags) {
      rx_log(1, "hipCtxCreate: dropped hipDeviceLmemResizeToMax flag (0x%x -> 0x%x)", flags, use_flags);
    }
  }
  const int r = f(pctx, use_flags, dev);
  rx_log(1, "hipCtxCreate(flags=0x%x, dev=%d) -> %d", use_flags, dev, r);
  return r;
}

RX_EXPORT int hipStreamCreate(hipStream_t *s)
{
  rx_ensure();
  if (!g_api.stream_create) {
    return RXE_INVALID;
  }
  if (g_single_stream) {
    if (!g_shared_stream) {
      int r = g_api.stream_create(&g_shared_stream);
      rx_log(1, "shared stream created (0x%p) -> %d", (void *)g_shared_stream, r);
      if (r != RXE_OK) {
        return r;
      }
    }
    if (s) {
      *s = g_shared_stream;
    }
    return RXE_OK;
  }
  int r = g_api.stream_create(s);
  rx_log(2, "hipStreamCreate -> %d stream=0x%p", r, s ? (void *)*s : NULL);
  return r;
}

RX_EXPORT int hipStreamCreateWithFlags(hipStream_t *s, unsigned int flags)
{
  rx_ensure();
  if (!g_api.stream_create_flags) {
    return RXE_INVALID;
  }
  if (g_single_stream) {
    return hipStreamCreate(s);
  }
  /* In compatibility mode always use a regular stream: with non-blocking, HIP 5.7
   * on gfx803 crashes more often in the completion path. */
  const unsigned int use_flags = g_compat ? 0u : flags;
  int r = g_api.stream_create_flags(s, use_flags);
  rx_log(2, "hipStreamCreateWithFlags(0x%x -> 0x%x) -> %d stream=0x%p", flags, use_flags, r,
         s ? (void *)*s : NULL);
  return r;
}

RX_EXPORT int hipStreamDestroy(hipStream_t s)
{
  rx_ensure();
  if (g_single_stream && s == g_shared_stream) {
    return RXE_OK;
  }
  typedef int (*fn_destroy)(hipStream_t);
  fn_destroy f = (fn_destroy)rx_sym("hipStreamDestroy");
  return f ? f(s) : RXE_INVALID;
}

RX_EXPORT int hipStreamSynchronize(hipStream_t s)
{
  rx_ensure();
  if (!g_api.stream_query || !g_api.stream_sync) {
    return RXE_INVALID;
  }
  if (!g_compat) {
    return g_api.stream_sync(s);
  }

  /* Polling instead of a blocking wait: the driver crash comes from the
   * completion path of hipStreamSynchronize. */
  long long spins = 0;
  for (;;) {
    const int r = g_api.stream_query(s);
    if (r == RXE_OK) {
      return RXE_OK;
    }
    if (r != RXE_NOT_READY) {
      rx_log(0, "hipStreamQuery -> %d (not NotReady), returning the error", r);
      return r;
    }
    if (++spins < 64) {
      SwitchToThread();
    }
    else {
      Sleep(1);
    }
    if (spins > 600000) {
      rx_log(0, "stream polling stuck >10 min, falling back to normal synchronize");
      return g_api.stream_sync(s);
    }
  }
}

RX_EXPORT int hipMemcpyHtoDAsync(hipDeviceptr_t dst, const void *src, size_t n, hipStream_t s)
{
  rx_ensure();
  if (g_compat && g_api.htod) {
    return g_api.htod(dst, (void *)src, n);
  }
  return g_api.htod_async ? g_api.htod_async(dst, src, n, s) : RXE_INVALID;
}

RX_EXPORT int hipMemcpyDtoHAsync(void *dst, hipDeviceptr_t src, size_t n, hipStream_t s)
{
  rx_ensure();
  if (g_compat && g_api.dtoh) {
    return g_api.dtoh(dst, src, n);
  }
  return g_api.dtoh_async ? g_api.dtoh_async(dst, src, n, s) : RXE_INVALID;
}

RX_EXPORT int hipMemcpyDtoDAsync(hipDeviceptr_t dst, hipDeviceptr_t src, size_t n, hipStream_t s)
{
  rx_ensure();
  if (g_compat && g_api.dtod) {
    return g_api.dtod(dst, src, n);
  }
  return g_api.dtod_async ? g_api.dtod_async(dst, src, n, s) : RXE_INVALID;
}

/* --- hipMemoryType mapping: HIP 6 -> HIP 5 ------------------------------ */
/* HIP 5: Host=0, Device=1, Array=2, Unified=3, Managed=4
 * HIP 6: Unregistered=0, Host=1, Device=2, Managed=3, Array=10, Unified=11 */
static int rx_memtype_to5(int t6)
{
  switch (t6) {
    case hipMemoryTypeHost:
      return 0;
    case hipMemoryTypeDevice:
      return 1;
    case hipMemoryTypeManaged:
      return 4;
    case hipMemoryTypeArray:
      return 2;
    case hipMemoryTypeUnified:
      return 3;
    default:
      return 0;
  }
}

static int rx_memtype_to6(int t5)
{
  switch (t5) {
    case 0:
      return hipMemoryTypeHost;
    case 1:
      return hipMemoryTypeDevice;
    case 2:
      return hipMemoryTypeArray;
    case 3:
      return hipMemoryTypeUnified;
    case 4:
      return hipMemoryTypeManaged;
    default:
      return hipMemoryTypeUnregistered;
  }
}

/* HIP 5 lays out HIP_MEMCPY3D with unsigned int instead of size_t and without contexts. */
typedef struct rx_memcpy3d5 {
  unsigned int srcXInBytes;
  unsigned int srcY;
  unsigned int srcZ;
  unsigned int srcLOD;
  int srcMemoryType;
  const void *srcHost;
  hipDeviceptr_t srcDevice;
  hArray srcArray;
  unsigned int srcPitch;
  unsigned int srcHeight;
  unsigned int dstXInBytes;
  unsigned int dstY;
  unsigned int dstZ;
  unsigned int dstLOD;
  int dstMemoryType;
  void *dstHost;
  hipDeviceptr_t dstDevice;
  hArray dstArray;
  unsigned int dstPitch;
  unsigned int dstHeight;
  unsigned int WidthInBytes;
  unsigned int Height;
  unsigned int Depth;
} rx_memcpy3d5;

static void rx_memcpy3d_to5(const HIP_MEMCPY3D *in, rx_memcpy3d5 *out)
{
  out->srcXInBytes = (unsigned int)in->srcXInBytes;
  out->srcY = (unsigned int)in->srcY;
  out->srcZ = (unsigned int)in->srcZ;
  out->srcLOD = (unsigned int)in->srcLOD;
  out->srcMemoryType = rx_memtype_to5((int)in->srcMemoryType);
  out->srcHost = in->srcHost;
  out->srcDevice = in->srcDevice;
  out->srcArray = in->srcArray;
  out->srcPitch = (unsigned int)in->srcPitch;
  out->srcHeight = (unsigned int)in->srcHeight;
  out->dstXInBytes = (unsigned int)in->dstXInBytes;
  out->dstY = (unsigned int)in->dstY;
  out->dstZ = (unsigned int)in->dstZ;
  out->dstLOD = (unsigned int)in->dstLOD;
  out->dstMemoryType = rx_memtype_to5((int)in->dstMemoryType);
  out->dstHost = in->dstHost;
  out->dstDevice = in->dstDevice;
  out->dstArray = in->dstArray;
  out->dstPitch = (unsigned int)in->dstPitch;
  out->dstHeight = (unsigned int)in->dstHeight;
  out->WidthInBytes = (unsigned int)in->WidthInBytes;
  out->Height = (unsigned int)in->Height;
  out->Depth = (unsigned int)in->Depth;
}

static void rx_memcpy2d_to5(const hip_Memcpy2D *in, hip_Memcpy2D *out)
{
  *out = *in;
  out->srcMemoryType = (hipMemoryType)rx_memtype_to5((int)in->srcMemoryType);
  out->dstMemoryType = (hipMemoryType)rx_memtype_to5((int)in->dstMemoryType);
}

RX_EXPORT int hipDrvMemcpy2DUnaligned(const hip_Memcpy2D *pCopy)
{
  rx_ensure();
  typedef int (*fn_t)(const hip_Memcpy2D *);
  fn_t f = (fn_t)rx_sym("hipDrvMemcpy2DUnaligned");
  if (!f) {
    rx_missing("hipDrvMemcpy2DUnaligned");
    return RXE_NOTSUP;
  }
  if (!pCopy) {
    return RXE_INVALID;
  }
  hip_Memcpy2D p;
  rx_memcpy2d_to5(pCopy, &p);
  const int r = f(&p);
  rx_log(r == RXE_OK ? 2 : 0, "hipDrvMemcpy2DUnaligned(%ux%u, src=%d dst=%d) -> %d", (unsigned)p.WidthInBytes,
         (unsigned)p.Height, p.srcMemoryType, p.dstMemoryType, r);
  return r;
}

RX_EXPORT int hipMemcpyParam2D(const hip_Memcpy2D *pCopy)
{
  rx_ensure();
  typedef int (*fn_t)(const hip_Memcpy2D *);
  fn_t f = (fn_t)rx_sym("hipMemcpyParam2D");
  if (!f) {
    rx_missing("hipMemcpyParam2D");
    return RXE_NOTSUP;
  }
  if (!pCopy) {
    return RXE_INVALID;
  }
  hip_Memcpy2D p;
  rx_memcpy2d_to5(pCopy, &p);
  return f(&p);
}

RX_EXPORT int hipDrvMemcpy3D(const HIP_MEMCPY3D *pCopy)
{
  rx_ensure();
  typedef int (*fn_t)(const void *);
  fn_t f = (fn_t)rx_sym("hipDrvMemcpy3D");
  if (!f) {
    rx_missing("hipDrvMemcpy3D");
    return RXE_NOTSUP;
  }
  if (!pCopy) {
    return RXE_INVALID;
  }
  rx_memcpy3d5 p;
  rx_memcpy3d_to5(pCopy, &p);
  return f(&p);
}

RX_EXPORT int hipPointerGetAttributes(hipPointerAttribute_t *attributes, const void *ptr)
{
  rx_ensure();
  typedef int (*fn_t)(hipPointerAttribute_t *, const void *);
  fn_t f = (fn_t)rx_sym("hipPointerGetAttributes");
  if (!f) {
    rx_missing("hipPointerGetAttributes");
    return RXE_NOTSUP;
  }
  const int r = f(attributes, ptr);
  if (r == RXE_OK && attributes) {
    attributes->memoryType = (hipMemoryType)rx_memtype_to6((int)attributes->memoryType);
  }
  return r;
}

RX_EXPORT int hipMemcpyParam2DAsync(const hip_Memcpy2D *pCopy, hipStream_t hStream)
{
  rx_ensure();
  if (g_compat) {
    return hipMemcpyParam2D(pCopy);
  }
  typedef int (*fn_t)(const hip_Memcpy2D *, hipStream_t);
  fn_t f = (fn_t)rx_sym("hipMemcpyParam2DAsync");
  if (!f || !pCopy) {
    return RXE_INVALID;
  }
  hip_Memcpy2D p;
  rx_memcpy2d_to5(pCopy, &p);
  return f(&p, hStream);
}

RX_EXPORT int hipDrvMemcpy3DAsync(const HIP_MEMCPY3D *pCopy, hipStream_t hStream)
{
  rx_ensure();
  if (g_compat) {
    return hipDrvMemcpy3D(pCopy);
  }
  typedef int (*fn_t)(const void *, hipStream_t);
  fn_t f = (fn_t)rx_sym("hipDrvMemcpy3DAsync");
  if (!f || !pCopy) {
    return RXE_INVALID;
  }
  rx_memcpy3d5 p;
  rx_memcpy3d_to5(pCopy, &p);
  return f(&p, hStream);
}

RX_EXPORT int hipMemsetD8Async(hipDeviceptr_t dst, unsigned char v, size_t n, hipStream_t s)
{
  rx_ensure();
  if (g_compat && g_api.memset_d8) {
    return g_api.memset_d8(dst, v, n);
  }
  return g_api.memset_d8_async ? g_api.memset_d8_async(dst, v, n, s) : RXE_INVALID;
}

RX_EXPORT int hipMemsetD16Async(hipDeviceptr_t dst, unsigned short v, size_t n, hipStream_t s)
{
  rx_ensure();
  if (g_compat && g_api.memset_d16) {
    return g_api.memset_d16(dst, v, n);
  }
  return g_api.memset_d16_async ? g_api.memset_d16_async(dst, v, n, s) : RXE_INVALID;
}

RX_EXPORT int hipMemsetD32Async(hipDeviceptr_t dst, unsigned int v, size_t n, hipStream_t s)
{
  rx_ensure();
  if (g_compat && g_api.memset_d32) {
    return g_api.memset_d32(dst, v, n);
  }
  return g_api.memset_d32_async ? g_api.memset_d32_async(dst, v, n, s) : RXE_INVALID;
}

/* --- Kernel launch API selection -------------------------------------- *
 * The driver has three entry points: hipModuleLaunchKernel (internally goes to
 * hipModuleLaunchKernelExt), plus the legacy hipExtModuleLaunchKernel and
 * hipHccModuleLaunchKernel. If the "ext" path has a bug on gfx803, the legacy one
 * may take a different code path. Switch: CYCLESRX_HIP_LAUNCH_API=hcc|ext. */
typedef int (*rx_fn_ext_launch)(hipFunction_t, unsigned int, unsigned int, unsigned int,
                                unsigned int, unsigned int, unsigned int, size_t, hipStream_t,
                                void **, void **, void *, void *, unsigned int);
typedef int (*rx_fn_hcc_launch)(hipFunction_t, unsigned int, unsigned int, unsigned int,
                                unsigned int, unsigned int, unsigned int, size_t, hipStream_t,
                                void **, void **, void *, void *);

static rx_fn_ext_launch g_fn_ext_launch;
static rx_fn_hcc_launch g_fn_hcc_launch;
static int g_launch_api_logged;

static int rx_launch_impl(hipFunction_t f, unsigned int gx, unsigned int gy, unsigned int gz,
                          unsigned int bx, unsigned int by, unsigned int bz, unsigned int shared,
                          hipStream_t s, void **params, void **extra)
{
  if (!g_launch_api_logged) {
    g_launch_api_logged = 1;
    rx_log(1, "kernel launch path: %s",
           g_launch_api == 1 ? "hipExtModuleLaunchKernel"
                             : (g_launch_api == 2 ? "hipHccModuleLaunchKernel" : "hipModuleLaunchKernel"));
  }
  if (g_launch_api == 1) {
    if (!g_fn_ext_launch) {
      g_fn_ext_launch = (rx_fn_ext_launch)rx_sym("hipExtModuleLaunchKernel");
    }
    if (g_fn_ext_launch) {
      return g_fn_ext_launch(
          f, gx, gy, gz, bx, by, bz, (size_t)shared, s, params, extra, NULL, NULL, 0u);
    }
    rx_missing("hipExtModuleLaunchKernel");
  }
  else if (g_launch_api == 2) {
    if (!g_fn_hcc_launch) {
      g_fn_hcc_launch = (rx_fn_hcc_launch)rx_sym("hipHccModuleLaunchKernel");
    }
    if (g_fn_hcc_launch) {
      return g_fn_hcc_launch(f, gx, gy, gz, bx, by, bz, (size_t)shared, s, params, extra, NULL, NULL);
    }
    rx_missing("hipHccModuleLaunchKernel");
  }
  if (!g_api.launch) {
    return RXE_INVALID;
  }
  return g_api.launch(f, gx, gy, gz, bx, by, bz, shared, s, params, extra);
}

RX_EXPORT int hipModuleLaunchKernel(hipFunction_t f, unsigned int gx, unsigned int gy, unsigned int gz,
                          unsigned int bx, unsigned int by, unsigned int bz, unsigned int shared,
                          hipStream_t s, void **params, void **extra)
{
  rx_ensure();
  if (!g_api.launch) {
    return RXE_INVALID;
  }
  rx_log(2, "launch %s f=0x%p grid=(%u,%u,%u) block=(%u,%u,%u) shared=%u stream=0x%p",
         rx_fn_lookup((void *)f), (void *)f, gx, gy, gz, bx, by, bz, shared, (void *)s);
  const int locked = (g_serialize && g_serial_cs_ready) ? 1 : 0;
  if (locked) {
    EnterCriticalSection(&g_serial_cs);
  }
  int r;
  const char *nm = rx_fn_lookup((void *)f);
#ifdef CYCLESRX_ENABLE_EMU
  if (g_emu_prefix && nm && strcmp(nm, "kernel_gpu_prefix_sum") == 0 && params && !extra) {
    /* Exact CPU emulation: do not launch the kernel, do not touch the driver. */
    const int er = rx_emu_prefix_sum(s, params);
    if (er == RXE_OK) {
      rx_log(2, "launch %s -> CPU emulation (%d values)", nm,
             params[2] ? *(const int *)params[2] : 0);
      if (locked) {
        LeaveCriticalSection(&g_serial_cs);
      }
      return RXE_OK;
    }
    rx_log(0, "emulation of %s failed (%d), launching on GPU", nm, er);
  }
#endif
  r = rx_launch_impl(f, gx, gy, gz, bx, by, bz, shared, s, params, extra);
  if (locked) {
    LeaveCriticalSection(&g_serial_cs);
  }
  if (g_sync_launch) {
    /* Diagnostic mode: wait for the kernel to finish while the enqueue() stack with
     * the argument values is still alive. If the driver reads kernelParams
     * asynchronously, this removes the source of garbage pointers. */
    hipStreamSynchronize(s);
  }
  if (r != RXE_OK) {
    rx_log(0, "hipModuleLaunchKernel(%s) -> %d (grid=%u block=%u shared=%u)",
           rx_fn_lookup((void *)f), r, gx, bx, shared);
  }
  return r;
}

RX_EXPORT int hipModuleGetFunction(hipFunction_t *hfunc, hipModule_t hmod, const char *name)
{
  rx_ensure();
  typedef int (*fn_get)(hipFunction_t *, hipModule_t, const char *);
  fn_get f = (fn_get)rx_sym("hipModuleGetFunction");
  if (!f) {
    rx_missing("hipModuleGetFunction");
    return RXE_NOTSUP;
  }
  const int r = f(hfunc, hmod, name);
  if (r == RXE_OK && hfunc) {
    rx_fn_register(*hfunc, name);
    rx_log(2, "kernel function: %s -> 0x%p", name, (void *)*hfunc);
    if (g_warm_prefix && strcmp(name, "kernel_gpu_prefix_sum") == 0) {
      /* Hypothesis H6: the crash is always on the first prefix_sum launch (7th position).
       * We warm the function as soon as we get it - before all other launches.
       * Safe: in the kernel everything is under `if (num_values >= local_size)`, at n = 0
       * the body does not run and memory is not touched. */
      typedef int (*fn_malloc)(unsigned long long *, size_t);
      typedef int (*fn_free)(unsigned long long);
      typedef int (*fn_memset)(unsigned long long, unsigned char, size_t);
      typedef int (*fn_dev_sync)(void);
      fn_malloc fm = (fn_malloc)rx_sym("hipMalloc");
      fn_free ff = (fn_free)rx_sym("hipFree");
      fn_memset fms = (fn_memset)rx_sym("hipMemsetD8");
      fn_dev_sync fs = (fn_dev_sync)rx_sym("hipDeviceSynchronize");
      if (fm && ff && fms && fs && g_api.launch) {
        unsigned long long counter = 0;
        unsigned long long sums = 0;
        if (fm(&counter, 4096) == RXE_OK) {
          if (fm(&sums, 4096) == RXE_OK) {
            fms(counter, 0, 4096);
            fms(sums, 0, 4096);
            int n = 0;
            void *args[3];
            args[0] = &counter;
            args[1] = &sums;
            args[2] = &n;
            const int wr = g_api.launch(*hfunc, 1, 1, 1, 1024, 1, 1, 0, NULL, args, NULL);
            fs();
            rx_log(1, "warm-up kernel_gpu_prefix_sum (n=0) -> %d", wr);
            ff(sums);
          }
          else {
            rx_log(0, "prefix_sum warm-up: second hipMalloc failed");
          }
          ff(counter);
        }
        else {
          rx_log(0, "prefix_sum warm-up: hipMalloc failed");
        }
      }
    }
    if (g_warm_kernels) {
      /* Hypothesis H3: lazy init of the per-function driver state.
       * Touch the function metadata right away without launching it. */
      typedef int (*fn_attr)(int *, int, hipFunction_t);
      typedef int (*fn_occ)(int *, int *, hipFunction_t, size_t, int);
      fn_attr fa = (fn_attr)rx_sym("hipFuncGetAttribute");
      fn_occ fo = (fn_occ)rx_sym("hipModuleOccupancyMaxPotentialBlockSize");
      int v = 0;
      if (fa) {
        fa(&v, 0 /* hipFuncAttributeMaxThreadsPerBlock */, *hfunc);
      }
      if (fo) {
        int min_grid = 0;
        int block = 0;
        fo(&min_grid, &block, *hfunc, 0, 0);
      }
    }
  }
  return r;
}

RX_EXPORT int hipModuleLoadData(hipModule_t *m, const void *image)
{
  rx_ensure();
  if (!g_api.module_load_data) {
    return RXE_INVALID;
  }
  const int r = g_api.module_load_data(m, image);
  const char *magic = (const char *)image;
  rx_log(r == RXE_OK ? 1 : 0, "hipModuleLoadData(0x%p) -> %d", (void *)image, r);
  if (magic && (unsigned char)magic[0] == 0x7f && magic[1] == 'E' && magic[2] == 'L' &&
      magic[3] == 'F') {
    rx_log(1, "  image is ELF (raw code object)");
  }
  else {
    rx_log(1, "  image is not ELF (first bytes: %02x %02x %02x %02x)", (unsigned char)magic[0],
           (unsigned char)magic[1], (unsigned char)magic[2], (unsigned char)magic[3]);
  }
  return r;
}

/* ------------------------------------------------------------------ DllMain
 * On shim unload we restore the original bytes of release(). Otherwise the patch
 * stays in the driver and the gateway jumps into already freed shim code, so the process
 * crashes on exit (observed: AV on execute after a successful render,
 * blender.crash.txt: exception address in the gateway, module gone).
 *
 * Only VirtualQuery/VirtualProtect/memcpy - no file I/O
 * under the loader lock.
 */
BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved)
{
  (void)inst;
  (void)reserved;
  if (reason == DLL_PROCESS_DETACH && g_hook_fn) {
    MEMORY_BASIC_INFORMATION mbi;
    if (VirtualQuery(g_hook_fn, &mbi, sizeof(mbi)) && mbi.State == MEM_COMMIT &&
        !(mbi.Protect & PAGE_NOACCESS)) {
      DWORD old = 0;
      if (VirtualProtect(g_hook_fn, 5, PAGE_EXECUTE_READWRITE, &old)) {
        memcpy(g_hook_fn, g_hook_orig, 5);
        VirtualProtect(g_hook_fn, 5, old, &old);
        FlushInstructionCache(GetCurrentProcess(), g_hook_fn, 5);
      }
    }
    g_hook_fn = NULL;
  }
  return TRUE;
}
