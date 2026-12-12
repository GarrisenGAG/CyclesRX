/* host_stress.c - 500 launches of a simple kernel through the driver HIP.
 * Checks whether the amdhip64 5.7 runtime itself is stable on gfx803 outside Cycles. */
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>

typedef int hipError_t;
typedef void *hipModule_t;
typedef void *hipFunction_t;

int main(int argc, char **argv)
{
    if (argc < 2) { printf("usage: %s <hello.hsaco> [iters]\n", argv[0]); return 2; }
    int iters = (argc > 2) ? atoi(argv[2]) : 500;

    HMODULE h = LoadLibraryA("C:\\Windows\\System32\\amdhip64.dll");
    hipError_t (*pInit)(unsigned) = (void *)GetProcAddress(h, "hipInit");
    hipError_t (*pLoad)(hipModule_t *, const void *) = (void *)GetProcAddress(h, "hipModuleLoadData");
    hipError_t (*pFunc)(hipFunction_t *, hipModule_t, const char *) = (void *)GetProcAddress(h, "hipModuleGetFunction");
    hipError_t (*pMalloc)(void **, size_t) = (void *)GetProcAddress(h, "hipMalloc");
    hipError_t (*pMemcpy)(void *, const void *, size_t, int) = (void *)GetProcAddress(h, "hipMemcpy");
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
    printf("func=%d\n", pFunc(&fn, mod, "k"));
    if (!fn) return 3;

    float *d = NULL;
    printf("malloc=%d\n", pMalloc((void **)&d, sizeof(float)));
    void *args[] = {&d};

    for (int i = 0; i < iters; i++) {
        hipError_t rc = pLaunch(fn, 1, 1, 1, 64, 1, 1, 0, NULL, args, NULL);
        if (rc != 0) { printf("launch %d -> %d\n", i, rc); return 4; }
        if ((i % 10) == 0) {
            rc = pSync();
            if (rc != 0) { printf("sync %d -> %d\n", i, rc); return 5; }
            float host = -1.0f;
            pMemcpy(&host, d, sizeof(float), 2);
            if (host != 42.0f) { printf("bad result %d: %f\n", i, host); return 6; }
        }
        if ((i % 100) == 0) { printf("iter %d ok\n", i); fflush(stdout); }
    }
    printf("sync final=%d\n", pSync());
    printf("VERDICT: %d iterations survived\n", iters);
    return 0;
}
