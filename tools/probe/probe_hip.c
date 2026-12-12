/*
 * probe_hip.c - reconnaissance of the HIP runtime (amdhip64.dll) on this machine.
 *
 * The question we answer: does the installed HIP 5.7 runtime see Polaris (gfx803), and with
 * which attributes. This directly decides whether the "patch HIP/ROCm" path is alive as
 * opposed to the "write an OpenCL backend from scratch" path.
 *
 * The DLL is loaded dynamically so that hip_runtime_api.h is not required.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>

typedef int hipError_t;
typedef struct { size_t pad[64]; } hip_props_blob; /* deliberately larger than hipDeviceProp_t */

static const char *hip_err(hipError_t e)
{
    switch (e) {
    case 0: return "hipSuccess";
    case 100: return "hipErrorNoDevice";
    case 101: return "hipErrorInvalidDevice";
    case 200: return "hipErrorNotSupported";
    case 209: return "hipErrorNoBinaryForGpu";
    case 303: return "hipErrorSharedObjectInitFailed";
    default: break;
    }
    return "?";
}

int main(void)
{
    const char *cands[] = {
        "C:\\Windows\\System32\\amdhip64.dll",
        "amdhip64.dll",
        "C:\\Program Files\\AMD\\ROCm\\5.7\\bin\\amdhip64.dll",
    };
    HMODULE h = NULL;
    for (int i = 0; i < 3 && !h; ++i) {
        h = LoadLibraryA(cands[i]);
        printf("LoadLibrary(\"%s\") -> %s\n", cands[i], h ? "OK" : "fail");
    }
    if (!h) return 1;

    hipError_t (*pInit)(unsigned) = (void *)GetProcAddress(h, "hipInit");
    hipError_t (*pCount)(int *) = (void *)GetProcAddress(h, "hipGetDeviceCount");
    hipError_t (*pRtVer)(int *) = (void *)GetProcAddress(h, "hipRuntimeGetVersion");
    hipError_t (*pDrvVer)(int *) = (void *)GetProcAddress(h, "hipDriverGetVersion");
    hipError_t (*pName)(char *, int, int) = (void *)GetProcAddress(h, "hipDeviceGetName");
    hipError_t (*pAttr)(int *, int, int) = (void *)GetProcAddress(h, "hipDeviceGetAttribute");
    hipError_t (*pMem)(size_t *, int) = (void *)GetProcAddress(h, "hipDeviceTotalMem");
    hipError_t (*pGetProps)(void *, int) = (void *)GetProcAddress(h, "hipGetDeviceProperties");

    if (!pInit || !pCount) { printf("core symbols missing (not a HIP runtime?)\n"); return 1; }

    int ver = -1, dver = -1;
    if (pInit) printf("hipInit -> %s\n", hip_err(pInit(0)));
    if (pRtVer) { pRtVer(&ver); printf("hipRuntimeGetVersion -> %d\n", ver); }
    if (pDrvVer) { pDrvVer(&dver); printf("hipDriverGetVersion  -> %d\n", dver); }

    int n = -1;
    hipError_t e = pCount(&n);
    printf("hipGetDeviceCount -> %s (%d)\n", hip_err(e), n);
    if (e != 0) return 2;

    for (int i = 0; i < n; ++i) {
        char name[256] = {0};
        printf("\n-- hip device %d --\n", i);
        if (pName) printf("  name              : %s (%s)\n", hip_err(pName(name, sizeof(name), i)), name);
        size_t mem = 0;
        if (pMem) { pMem(&mem, i); printf("  total mem         : %.2f GiB\n", (double)mem / 1073741824.0); }

        /* Some enums match CUDA: 10=warpSize, 16=multiProcessorCount,
           61=clockRate(kHz), 75/76=ccMajor/ccMinor in CUDA; in HIP the values
           differ, so the raw numbers are printed and interpreted with care. */
        int attrs[] = {10, 16, 61, 75, 76};
        const char *anames[] = {"attr10(warpSize?)", "attr16(mpCount?)", "attr61(clockRate?)", "attr75(ccMajor?)", "attr76(ccMinor?)"};
        if (pAttr) {
            for (int a = 0; a < 5; ++a) {
                int v = -12345;
                hipError_t ea = pAttr(&v, attrs[a], i);
                printf("  %-18s: %s %d\n", anames[a], hip_err(ea), v);
            }
        }
        if (pGetProps) {
            hip_props_blob *blob = (hip_props_blob *)calloc(1, sizeof(hip_props_blob));
            hipError_t ep = pGetProps(blob, i);
            printf("  hipGetDeviceProperties -> %s\n", hip_err(ep));
            if (ep == 0) printf("  props.name (offset 0) : %.256s\n", (char *)blob);
            free(blob);
        }
    }
    return 0;
}
