/*
 * host_hip_module.c - the decisive experiment for the "reuse the Cycles HIP backend" strategy.
 *
 * Hypothesis: the HIP runtime from the AMD driver (amdhip64.dll, version 5.7, already present
 * in System32 and seeing the RX 580 as gfx803) can load and execute a precompiled gfx803 code
 * object, even though official ROCm does not support these cards.
 *
 * If the hypothesis holds, the Cycles HIP backend can be revived for Polaris without rewriting
 * the kernels (only a compiler that knows gfx803 is needed: LLVM <= 17, plus removal of the
 * "cc >= 10.1" gate).
 * If it does not, the only path is the OpenCL backend (as in Cycles 2.93).
 *
 * Build: cl /O2 /Fe:host_hip_module.exe host_hip_module.c
 * Run:   host_hip_module.exe <kernel.hsaco>
 */
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>

typedef int hipError_t;
typedef void *hipModule_t;
typedef void *hipFunction_t;
typedef void *hipStream_t;

#define HIP_SUCCESS 0

static const char *err_name(int e)
{
    switch (e) {
    case 0: return "hipSuccess";
    case 100: return "hipErrorNoDevice";
    case 101: return "hipErrorInvalidDevice";
    case 200: return "hipErrorInvalidValue";
    case 209: return "hipErrorNoBinaryForGpu";
    case 301: return "hipErrorFileNotFound";
    case 303: return "hipErrorSharedObjectInitFailed";
    case 400: return "hipErrorInvalidResourceHandle";
    case 401: return "hipErrorIllegalState";
    case 719: return "hipErrorLaunchFailure";
    default: return "(see HIP enum)";
    }
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        printf("usage: %s <kernel.hsaco>\n", argv[0]);
        return 2;
    }

    HMODULE h = LoadLibraryA("C:\\Windows\\System32\\amdhip64.dll");
    if (!h) {
        printf("FAIL: amdhip64.dll did not load\n");
        return 1;
    }

    hipError_t (*pInit)(unsigned) = (void *)GetProcAddress(h, "hipInit");
    hipError_t (*pLoad)(hipModule_t *, const void *) = (void *)GetProcAddress(h, "hipModuleLoadData");
    hipError_t (*pFunc)(hipFunction_t *, hipModule_t, const char *) = (void *)GetProcAddress(h, "hipModuleGetFunction");
    hipError_t (*pMalloc)(void **, size_t) = (void *)GetProcAddress(h, "hipMalloc");
    hipError_t (*pMemcpy)(void *, const void *, size_t, int) = (void *)GetProcAddress(h, "hipMemcpy");
    hipError_t (*pLaunch)(hipFunction_t, unsigned, unsigned, unsigned, unsigned, unsigned, unsigned,
                          unsigned, hipStream_t, void **, void **) = (void *)GetProcAddress(h, "hipModuleLaunchKernel");
    hipError_t (*pSync)(void) = (void *)GetProcAddress(h, "hipDeviceSynchronize");
    hipError_t (*pLast)(void) = (void *)GetProcAddress(h, "hipGetLastError");

    printf("symbols: init=%d load=%d func=%d malloc=%d memcpy=%d launch=%d sync=%d\n",
           !!pInit, !!pLoad, !!pFunc, !!pMalloc, !!pMemcpy, !!pLaunch, !!pSync);
    if (!pInit || !pLoad || !pFunc || !pMalloc || !pMemcpy || !pLaunch || !pSync) {
        printf("FAIL: not all HIP module symbols were found\n");
        return 1;
    }

    int rc = pInit(0);
    printf("hipInit -> %s\n", err_name(rc));

    /* read the code object */
    FILE *f = fopen(argv[1], "rb");
    if (!f) {
        printf("FAIL: cannot open %s\n", argv[1]);
        return 1;
    }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    void *blob = malloc((size_t)sz);
    fread(blob, 1, (size_t)sz, f);
    fclose(f);
    printf("code object: %ld bytes\n", sz);

    hipModule_t mod = NULL;
    rc = pLoad(&mod, blob);
    printf("hipModuleLoadData -> %s (%d)  <-- the key test\n", err_name(rc), rc);
    if (rc != HIP_SUCCESS) {
        printf("VERDICT: the driver HIP runtime does NOT accept a gfx803 code object\n");
        return 3;
    }

    hipFunction_t fn = NULL;
    const char *fn_name = (argc > 2) ? argv[2] : "k";
    rc = pFunc(&fn, mod, fn_name);
    printf("hipModuleGetFunction(\"%s\") -> %s\n", fn_name, err_name(rc));
    if (rc != HIP_SUCCESS) return 3;

    if (strcmp(fn_name, "k") != 0) {
        printf("VERDICT: module loaded, function found (no launch performed)\n");
        return 0;
    }

    float *d = NULL;
    rc = pMalloc((void **)&d, sizeof(float));
    printf("hipMalloc -> %s\n", err_name(rc));
    if (rc != HIP_SUCCESS) return 3;

    void *args[] = {&d};
    rc = pLaunch(fn, 1, 1, 1, 1, 1, 1, 0, NULL, args, NULL);
    printf("hipModuleLaunchKernel -> %s (%d)\n", err_name(rc), rc);
    if (rc != HIP_SUCCESS) return 3;

    rc = pSync();
    printf("hipDeviceSynchronize -> %s (%d)\n", err_name(rc), rc);
    if (pLast) {
        int le = pLast();
        if (le != 0) printf("hipGetLastError -> %s (%d)\n", err_name(le), le);
    }
    if (rc != HIP_SUCCESS) return 3;

    float host = -1.0f;
    rc = pMemcpy(&host, d, sizeof(float), 2 /*DeviceToHost*/);
    printf("hipMemcpy back -> %s\n", err_name(rc));
    printf("result = %f (expected 42.0)\n", host);

    if (host == 42.0f) {
        printf("VERDICT: OK - the driver executes gfx803 code objects, the HIP path is viable\n");
        return 0;
    }
    printf("VERDICT: the code loaded but the result is wrong, needs analysis\n");
    return 4;
}
