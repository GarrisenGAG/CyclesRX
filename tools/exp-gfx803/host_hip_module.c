/*
 * host_hip_module.c — решающий эксперимент для стратегии «переиспользуем HIP-бекенд Cycles».
 *
 * Гипотеза: HIP-рантайм из драйвера AMD (amdhip64.dll, версия 5.7, уже стоит в System32 и
 * видит RX 580 как gfx803) умеет грузить и исполнять заранее скомпилированный код-объект
 * gfx803, даже если официальный ROCm эти карты не поддерживает.
 *
 * Если гипотеза верна — Cycles HIP-бекенд можно оживить для Polaris, не переписывая ядра
 * (нужен только компилятор, умеющий gfx803: LLVM <= 17, и выпиливание гейта «cc >= 10.1»).
 * Если нет — единственный путь — OpenCL-бекенд (как в Cycles 2.93).
 *
 * Сборка: cl /O2 /Fe:host_hip_module.exe host_hip_module.c
 * Запуск: host_hip_module.exe <kernel.hsaco>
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
        printf("FAIL: amdhip64.dll не загрузился\n");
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
        printf("FAIL: не все символы HIP-модуля найдены\n");
        return 1;
    }

    int rc = pInit(0);
    printf("hipInit -> %s\n", err_name(rc));

    /* читаем код-объект */
    FILE *f = fopen(argv[1], "rb");
    if (!f) {
        printf("FAIL: не могу открыть %s\n", argv[1]);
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
    printf("hipModuleLoadData -> %s (%d)  <-- ключевой тест\n", err_name(rc), rc);
    if (rc != HIP_SUCCESS) {
        printf("VERDICT: драйверный HIP-рантайм НЕ принимает gfx803 код-объект\n");
        return 3;
    }

    hipFunction_t fn = NULL;
    const char *fn_name = (argc > 2) ? argv[2] : "k";
    rc = pFunc(&fn, mod, fn_name);
    printf("hipModuleGetFunction(\"%s\") -> %s\n", fn_name, err_name(rc));
    if (rc != HIP_SUCCESS) return 3;

    if (strcmp(fn_name, "k") != 0) {
        printf("VERDICT: модуль загружен, функция найдена (запуск не выполняем)\n");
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
    printf("result = %f (ожидаем 42.0)\n", host);

    if (host == 42.0f) {
        printf("VERDICT: OK — драйвер исполняет gfx803 код-объекты, HIP-путь жизнеспособен\n");
        return 0;
    }
    printf("VERDICT: код загрузился, но результат неверный — нужен разбор\n");
    return 4;
}
