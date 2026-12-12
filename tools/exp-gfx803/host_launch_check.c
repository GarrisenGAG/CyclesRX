/*
  * host_launch_check.c: isolated launch of an arbitrary kernel from an HSACO.
 *
 * usage: host_launch_check.exe <kernel.hsaco> <kernel_name> [work_size] [blocks] [threads]
 *
  * Loads the code object through the driver amdhip64.dll and runs the given kernel
  * with three arguments, the way Cycles does for shade_background:
 *   (const int *path_index_array, float *render_buffer, int work_size)
  * Every device buffer is allocated and zeroed, so the test checks the launch
  * mechanics (resources, geometry, scratch) and not scene data.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>

typedef int hipError_t;
typedef void *hipModule_t;
typedef void *hipFunction_t;
typedef void *hipStream_t;

#define HIP_SUCCESS 0

int main(int argc, char **argv)
{
    if (argc < 3) {
        printf("usage: %s <kernel.hsaco> <kernel_name> [work_size] [blocks] [threads]\n", argv[0]);
        return 2;
    }
    int work_size = (argc > 3) ? atoi(argv[3]) : 1;
    int blocks_req = (argc > 4) ? atoi(argv[4]) : 0;
    int threads = (argc > 5) ? atoi(argv[5]) : 1024;

    HMODULE h = LoadLibraryA("C:\\Windows\\System32\\amdhip64.dll");
    if (!h) { printf("FAIL: amdhip64.dll\n"); return 1; }

    hipError_t (*pInit)(unsigned) = (void *)GetProcAddress(h, "hipInit");
    hipError_t (*pLoad)(hipModule_t *, const void *) = (void *)GetProcAddress(h, "hipModuleLoadData");
    hipError_t (*pFunc)(hipFunction_t *, hipModule_t, const char *) = (void *)GetProcAddress(h, "hipModuleGetFunction");
    hipError_t (*pMalloc)(void **, size_t) = (void *)GetProcAddress(h, "hipMalloc");
    hipError_t (*pFree)(void *) = (void *)GetProcAddress(h, "hipFree");
    hipError_t (*pMemset)(void *, int, size_t) = (void *)GetProcAddress(h, "hipMemset");
    hipError_t (*pLaunch)(hipFunction_t, unsigned, unsigned, unsigned, unsigned, unsigned, unsigned,
                          unsigned, hipStream_t, void **, void **) = (void *)GetProcAddress(h, "hipModuleLaunchKernel");
    hipError_t (*pSync)(void) = (void *)GetProcAddress(h, "hipDeviceSynchronize");
    hipError_t (*pLast)(void) = (void *)GetProcAddress(h, "hipGetLastError");
    if (!pInit || !pLoad || !pFunc || !pMalloc || !pMemset || !pLaunch || !pSync) {
        printf("FAIL: symbols missing\n"); return 1;
    }

    printf("hipInit -> %d\n", pInit(0));

    FILE *f = fopen(argv[1], "rb");
    if (!f) { printf("FAIL: open %s\n", argv[1]); return 1; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    void *blob = malloc((size_t)sz);
    fread(blob, 1, (size_t)sz, f); fclose(f);

    hipModule_t mod = NULL;
    printf("loadData(%ld) -> %d\n", sz, pLoad(&mod, blob));
    hipFunction_t fn = NULL;
    printf("getFunction(%s) -> %d\n", argv[2], pFunc(&fn, mod, argv[2]));
    if (!fn) return 3;

    int *d_path = NULL;
    float *d_buf = NULL;
    size_t path_bytes = (size_t)(work_size > 0 ? work_size : 1) * sizeof(int);
    if (pMalloc((void **)&d_path, path_bytes)) { printf("FAIL malloc path\n"); return 3; }
    pMemset(d_path, 0, path_bytes);
    if (pMalloc((void **)&d_buf, 64u * 1024u * 1024u)) { printf("FAIL malloc buf\n"); return 3; }
    pMemset(d_buf, 0, 64u * 1024u * 1024u);

    int blocks = blocks_req > 0 ? blocks_req : (work_size + threads - 1) / threads;
    printf("launch blocks=%d threads=%d work=%d\n", blocks, threads, work_size);
    fflush(stdout);
    void *args[] = {&d_path, &d_buf, &work_size};
    int rc = pLaunch(fn, blocks, 1, 1, threads, 1, 1, 0, NULL, args, NULL);
    printf("launch -> %d (%s)\n", rc, rc == 0 ? "ok" : "err");
    fflush(stdout);
    rc = pSync();
    printf("sync -> %d\n", rc);
    if (pLast) printf("lastError -> %d\n", pLast());
    printf("VERDICT: survived\n");
    return 0;
}
