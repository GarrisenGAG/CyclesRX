/* host_launch_loop.c - repeated launches of a kernel from an HSACO (stability check).
 * usage: host_launch_loop.exe <hsaco> <kernel> <iters> [work] [blocks] [threads]
 * Kernel arguments: (int *path_index, float *buf, int work).
 */
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>

typedef int hipError_t;
typedef void *hipModule_t;
typedef void *hipFunction_t;

int main(int argc, char **argv)
{
    if (argc < 4) { printf("usage: %s <hsaco> <kernel> <iters> [work] [blocks] [threads]\n", argv[0]); return 2; }
    int iters = atoi(argv[3]);
    int work = (argc > 4) ? atoi(argv[4]) : 0;
    int blocks = (argc > 5) ? atoi(argv[5]) : 1;
    int threads = (argc > 6) ? atoi(argv[6]) : 64;

    HMODULE h = LoadLibraryA("C:\\Windows\\System32\\amdhip64.dll");
    hipError_t (*pInit)(unsigned) = (void *)GetProcAddress(h, "hipInit");
    hipError_t (*pLoad)(hipModule_t *, const void *) = (void *)GetProcAddress(h, "hipModuleLoadData");
    hipError_t (*pFunc)(hipFunction_t *, hipModule_t, const char *) = (void *)GetProcAddress(h, "hipModuleGetFunction");
    hipError_t (*pMalloc)(void **, size_t) = (void *)GetProcAddress(h, "hipMalloc");
    hipError_t (*pMemset)(void *, int, size_t) = (void *)GetProcAddress(h, "hipMemset");
    hipError_t (*pLaunch)(hipFunction_t, unsigned, unsigned, unsigned, unsigned, unsigned, unsigned,
                          unsigned, void *, void **, void **) = (void *)GetProcAddress(h, "hipModuleLaunchKernel");
    hipError_t (*pSync)(void) = (void *)GetProcAddress(h, "hipDeviceSynchronize");

    printf("init=%d\n", pInit(0));
    FILE *f = fopen(argv[1], "rb");
    if (!f) { printf("open fail\n"); return 1; }
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    void *blob = malloc((size_t)sz);
    fread(blob, 1, (size_t)sz, f); fclose(f);

    hipModule_t mod = NULL;
    printf("load=%d\n", pLoad(&mod, blob));
    hipFunction_t fn = NULL;
    printf("func(%s)=%d\n", argv[2], pFunc(&fn, mod, argv[2]));
    if (!fn) return 3;

    int *d_path = NULL;
    float *d_buf = NULL;
    size_t path_bytes = (size_t)(work > 0 ? work : 1) * sizeof(int);
    pMalloc((void **)&d_path, path_bytes);
    pMemset(d_path, 0, path_bytes);
    pMalloc((void **)&d_buf, 64u * 1024u * 1024u);
    pMemset(d_buf, 0, 64u * 1024u * 1024u);

    void *args[] = {&d_path, &d_buf, &work};
    for (int i = 0; i < iters; i++) {
        hipError_t rc = pLaunch(fn, blocks, 1, 1, threads, 1, 1, 0, NULL, args, NULL);
        if (rc != 0) { printf("launch %d -> %d\n", i, rc); return 4; }
        rc = pSync();
        if (rc != 0) { printf("sync %d -> %d\n", i, rc); return 5; }
        if ((i % 50) == 0) { printf("iter %d ok\n", i); fflush(stdout); }
    }
    printf("VERDICT: %d iterations survived (kernel=%s work=%d blocks=%d threads=%d)\n",
           iters, argv[2], work, blocks, threads);
    return 0;
}
