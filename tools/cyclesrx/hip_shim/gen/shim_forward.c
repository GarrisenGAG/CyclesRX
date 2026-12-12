/* Сгенерировано gen_shim.py — не править вручную.
 *
 * Форвардеры на реальный драйверный amdhip64.dll (HIP 5.7).
 * Сигнатуры взяты из typedef'ов hipew.h, поэтому каждая проверяется
 * компилятором: несовпадение с заголовком = ошибка сборки.
 */
#include "rx_api6.h"

extern void *rx_fw_lookup(const char *name);
extern void rx_log(int level, const char *fmt, ...);
extern void rx_missing(const char *name);

typedef hipError_t (HIPAPI *rx_t_hipGetErrorName)(hipError_t error, const char** pStr);
static rx_t_hipGetErrorName rx_fw_hipGetErrorName;
__declspec(dllexport) hipError_t HIPAPI hipGetErrorName(hipError_t error, const char** pStr)
{
  if (!rx_fw_hipGetErrorName) {
    rx_fw_hipGetErrorName = (rx_t_hipGetErrorName)rx_fw_lookup("hipGetErrorName");
  }
  if (!rx_fw_hipGetErrorName) {
    rx_missing("hipGetErrorName");
    return hipErrorNotSupported;
  }
  return rx_fw_hipGetErrorName(error, pStr);
}

typedef const char* (HIPAPI *rx_t_hipGetErrorString)(hipError_t error);
static rx_t_hipGetErrorString rx_fw_hipGetErrorString;
__declspec(dllexport) const char* HIPAPI hipGetErrorString(hipError_t error)
{
  if (!rx_fw_hipGetErrorString) {
    rx_fw_hipGetErrorString = (rx_t_hipGetErrorString)rx_fw_lookup("hipGetErrorString");
  }
  if (!rx_fw_hipGetErrorString) {
    return "unavailable";
  }
  return rx_fw_hipGetErrorString(error);
}

typedef hipError_t (HIPAPI *rx_t_hipGetLastError)(hipError_t error);
static rx_t_hipGetLastError rx_fw_hipGetLastError;
__declspec(dllexport) hipError_t HIPAPI hipGetLastError(hipError_t error)
{
  if (!rx_fw_hipGetLastError) {
    rx_fw_hipGetLastError = (rx_t_hipGetLastError)rx_fw_lookup("hipGetLastError");
  }
  if (!rx_fw_hipGetLastError) {
    rx_missing("hipGetLastError");
    return hipErrorNotSupported;
  }
  return rx_fw_hipGetLastError(error);
}

typedef hipError_t (HIPAPI *rx_t_hipRuntimeGetVersion)(int* runtimeVersion);
static rx_t_hipRuntimeGetVersion rx_fw_hipRuntimeGetVersion;
__declspec(dllexport) hipError_t HIPAPI hipRuntimeGetVersion(int* runtimeVersion)
{
  if (!rx_fw_hipRuntimeGetVersion) {
    rx_fw_hipRuntimeGetVersion = (rx_t_hipRuntimeGetVersion)rx_fw_lookup("hipRuntimeGetVersion");
  }
  if (!rx_fw_hipRuntimeGetVersion) {
    rx_missing("hipRuntimeGetVersion");
    return hipErrorNotSupported;
  }
  return rx_fw_hipRuntimeGetVersion(runtimeVersion);
}

typedef hipError_t (HIPAPI *rx_t_hipGetDevice)(int* device);
static rx_t_hipGetDevice rx_fw_hipGetDevice;
__declspec(dllexport) hipError_t HIPAPI hipGetDevice(int* device)
{
  if (!rx_fw_hipGetDevice) {
    rx_fw_hipGetDevice = (rx_t_hipGetDevice)rx_fw_lookup("hipGetDevice");
  }
  if (!rx_fw_hipGetDevice) {
    rx_missing("hipGetDevice");
    return hipErrorNotSupported;
  }
  return rx_fw_hipGetDevice(device);
}

typedef hipError_t (HIPAPI *rx_t_hipGetDeviceCount)(int* count);
static rx_t_hipGetDeviceCount rx_fw_hipGetDeviceCount;
__declspec(dllexport) hipError_t HIPAPI hipGetDeviceCount(int* count)
{
  if (!rx_fw_hipGetDeviceCount) {
    rx_fw_hipGetDeviceCount = (rx_t_hipGetDeviceCount)rx_fw_lookup("hipGetDeviceCount");
  }
  if (!rx_fw_hipGetDeviceCount) {
    rx_missing("hipGetDeviceCount");
    return hipErrorNotSupported;
  }
  return rx_fw_hipGetDeviceCount(count);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceGet)(hipDevice_t* device, int ordinal);
static rx_t_hipDeviceGet rx_fw_hipDeviceGet;
__declspec(dllexport) hipError_t HIPAPI hipDeviceGet(hipDevice_t* device, int ordinal)
{
  if (!rx_fw_hipDeviceGet) {
    rx_fw_hipDeviceGet = (rx_t_hipDeviceGet)rx_fw_lookup("hipDeviceGet");
  }
  if (!rx_fw_hipDeviceGet) {
    rx_missing("hipDeviceGet");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceGet(device, ordinal);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceGetName)(char* name, int len, hipDevice_t dev);
static rx_t_hipDeviceGetName rx_fw_hipDeviceGetName;
__declspec(dllexport) hipError_t HIPAPI hipDeviceGetName(char* name, int len, hipDevice_t dev)
{
  if (!rx_fw_hipDeviceGetName) {
    rx_fw_hipDeviceGetName = (rx_t_hipDeviceGetName)rx_fw_lookup("hipDeviceGetName");
  }
  if (!rx_fw_hipDeviceGetName) {
    rx_missing("hipDeviceGetName");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceGetName(name, len, dev);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceGetLimit)(size_t* pValue, enum hipLimit_t limit);
static rx_t_hipDeviceGetLimit rx_fw_hipDeviceGetLimit;
__declspec(dllexport) hipError_t HIPAPI hipDeviceGetLimit(size_t* pValue, enum hipLimit_t limit)
{
  if (!rx_fw_hipDeviceGetLimit) {
    rx_fw_hipDeviceGetLimit = (rx_t_hipDeviceGetLimit)rx_fw_lookup("hipDeviceGetLimit");
  }
  if (!rx_fw_hipDeviceGetLimit) {
    rx_missing("hipDeviceGetLimit");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceGetLimit(pValue, limit);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceSetLimit)(enum hipLimit_t limit, size_t value);
static rx_t_hipDeviceSetLimit rx_fw_hipDeviceSetLimit;
__declspec(dllexport) hipError_t HIPAPI hipDeviceSetLimit(enum hipLimit_t limit, size_t value)
{
  if (!rx_fw_hipDeviceSetLimit) {
    rx_fw_hipDeviceSetLimit = (rx_t_hipDeviceSetLimit)rx_fw_lookup("hipDeviceSetLimit");
  }
  if (!rx_fw_hipDeviceSetLimit) {
    rx_missing("hipDeviceSetLimit");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceSetLimit(limit, value);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceComputeCapability)(int* major, int* minor, hipDevice_t dev);
static rx_t_hipDeviceComputeCapability rx_fw_hipDeviceComputeCapability;
__declspec(dllexport) hipError_t HIPAPI hipDeviceComputeCapability(int* major, int* minor, hipDevice_t dev)
{
  if (!rx_fw_hipDeviceComputeCapability) {
    rx_fw_hipDeviceComputeCapability = (rx_t_hipDeviceComputeCapability)rx_fw_lookup("hipDeviceComputeCapability");
  }
  if (!rx_fw_hipDeviceComputeCapability) {
    rx_missing("hipDeviceComputeCapability");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceComputeCapability(major, minor, dev);
}

typedef hipError_t (HIPAPI *rx_t_hipDevicePrimaryCtxRetain)(hipCtx_t* pctx, hipDevice_t dev);
static rx_t_hipDevicePrimaryCtxRetain rx_fw_hipDevicePrimaryCtxRetain;
__declspec(dllexport) hipError_t HIPAPI hipDevicePrimaryCtxRetain(hipCtx_t* pctx, hipDevice_t dev)
{
  if (!rx_fw_hipDevicePrimaryCtxRetain) {
    rx_fw_hipDevicePrimaryCtxRetain = (rx_t_hipDevicePrimaryCtxRetain)rx_fw_lookup("hipDevicePrimaryCtxRetain");
  }
  if (!rx_fw_hipDevicePrimaryCtxRetain) {
    rx_missing("hipDevicePrimaryCtxRetain");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDevicePrimaryCtxRetain(pctx, dev);
}

typedef hipError_t (HIPAPI *rx_t_hipDevicePrimaryCtxRelease)(hipDevice_t dev);
static rx_t_hipDevicePrimaryCtxRelease rx_fw_hipDevicePrimaryCtxRelease;
__declspec(dllexport) hipError_t HIPAPI hipDevicePrimaryCtxRelease(hipDevice_t dev)
{
  if (!rx_fw_hipDevicePrimaryCtxRelease) {
    rx_fw_hipDevicePrimaryCtxRelease = (rx_t_hipDevicePrimaryCtxRelease)rx_fw_lookup("hipDevicePrimaryCtxRelease");
  }
  if (!rx_fw_hipDevicePrimaryCtxRelease) {
    rx_missing("hipDevicePrimaryCtxRelease");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDevicePrimaryCtxRelease(dev);
}

typedef hipError_t (HIPAPI *rx_t_hipDevicePrimaryCtxSetFlags)(hipDevice_t dev, unsigned int flags);
static rx_t_hipDevicePrimaryCtxSetFlags rx_fw_hipDevicePrimaryCtxSetFlags;
__declspec(dllexport) hipError_t HIPAPI hipDevicePrimaryCtxSetFlags(hipDevice_t dev, unsigned int flags)
{
  if (!rx_fw_hipDevicePrimaryCtxSetFlags) {
    rx_fw_hipDevicePrimaryCtxSetFlags = (rx_t_hipDevicePrimaryCtxSetFlags)rx_fw_lookup("hipDevicePrimaryCtxSetFlags");
  }
  if (!rx_fw_hipDevicePrimaryCtxSetFlags) {
    rx_missing("hipDevicePrimaryCtxSetFlags");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDevicePrimaryCtxSetFlags(dev, flags);
}

typedef hipError_t (HIPAPI *rx_t_hipDevicePrimaryCtxGetState)(hipDevice_t dev, unsigned int* flags, int* active);
static rx_t_hipDevicePrimaryCtxGetState rx_fw_hipDevicePrimaryCtxGetState;
__declspec(dllexport) hipError_t HIPAPI hipDevicePrimaryCtxGetState(hipDevice_t dev, unsigned int* flags, int* active)
{
  if (!rx_fw_hipDevicePrimaryCtxGetState) {
    rx_fw_hipDevicePrimaryCtxGetState = (rx_t_hipDevicePrimaryCtxGetState)rx_fw_lookup("hipDevicePrimaryCtxGetState");
  }
  if (!rx_fw_hipDevicePrimaryCtxGetState) {
    rx_missing("hipDevicePrimaryCtxGetState");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDevicePrimaryCtxGetState(dev, flags, active);
}

typedef hipError_t (HIPAPI *rx_t_hipDevicePrimaryCtxReset)(hipDevice_t dev);
static rx_t_hipDevicePrimaryCtxReset rx_fw_hipDevicePrimaryCtxReset;
__declspec(dllexport) hipError_t HIPAPI hipDevicePrimaryCtxReset(hipDevice_t dev)
{
  if (!rx_fw_hipDevicePrimaryCtxReset) {
    rx_fw_hipDevicePrimaryCtxReset = (rx_t_hipDevicePrimaryCtxReset)rx_fw_lookup("hipDevicePrimaryCtxReset");
  }
  if (!rx_fw_hipDevicePrimaryCtxReset) {
    rx_missing("hipDevicePrimaryCtxReset");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDevicePrimaryCtxReset(dev);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxDestroy)(hipCtx_t ctx);
static rx_t_hipCtxDestroy rx_fw_hipCtxDestroy;
__declspec(dllexport) hipError_t HIPAPI hipCtxDestroy(hipCtx_t ctx)
{
  if (!rx_fw_hipCtxDestroy) {
    rx_fw_hipCtxDestroy = (rx_t_hipCtxDestroy)rx_fw_lookup("hipCtxDestroy");
  }
  if (!rx_fw_hipCtxDestroy) {
    rx_missing("hipCtxDestroy");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxDestroy(ctx);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxPushCurrent)(hipCtx_t ctx);
static rx_t_hipCtxPushCurrent rx_fw_hipCtxPushCurrent;
__declspec(dllexport) hipError_t HIPAPI hipCtxPushCurrent(hipCtx_t ctx)
{
  if (!rx_fw_hipCtxPushCurrent) {
    rx_fw_hipCtxPushCurrent = (rx_t_hipCtxPushCurrent)rx_fw_lookup("hipCtxPushCurrent");
  }
  if (!rx_fw_hipCtxPushCurrent) {
    rx_missing("hipCtxPushCurrent");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxPushCurrent(ctx);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxPopCurrent)(hipCtx_t* pctx);
static rx_t_hipCtxPopCurrent rx_fw_hipCtxPopCurrent;
__declspec(dllexport) hipError_t HIPAPI hipCtxPopCurrent(hipCtx_t* pctx)
{
  if (!rx_fw_hipCtxPopCurrent) {
    rx_fw_hipCtxPopCurrent = (rx_t_hipCtxPopCurrent)rx_fw_lookup("hipCtxPopCurrent");
  }
  if (!rx_fw_hipCtxPopCurrent) {
    rx_missing("hipCtxPopCurrent");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxPopCurrent(pctx);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxSetCurrent)(hipCtx_t ctx);
static rx_t_hipCtxSetCurrent rx_fw_hipCtxSetCurrent;
__declspec(dllexport) hipError_t HIPAPI hipCtxSetCurrent(hipCtx_t ctx)
{
  if (!rx_fw_hipCtxSetCurrent) {
    rx_fw_hipCtxSetCurrent = (rx_t_hipCtxSetCurrent)rx_fw_lookup("hipCtxSetCurrent");
  }
  if (!rx_fw_hipCtxSetCurrent) {
    rx_missing("hipCtxSetCurrent");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxSetCurrent(ctx);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxGetCurrent)(hipCtx_t* pctx);
static rx_t_hipCtxGetCurrent rx_fw_hipCtxGetCurrent;
__declspec(dllexport) hipError_t HIPAPI hipCtxGetCurrent(hipCtx_t* pctx)
{
  if (!rx_fw_hipCtxGetCurrent) {
    rx_fw_hipCtxGetCurrent = (rx_t_hipCtxGetCurrent)rx_fw_lookup("hipCtxGetCurrent");
  }
  if (!rx_fw_hipCtxGetCurrent) {
    rx_missing("hipCtxGetCurrent");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxGetCurrent(pctx);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxGetDevice)(hipDevice_t* device);
static rx_t_hipCtxGetDevice rx_fw_hipCtxGetDevice;
__declspec(dllexport) hipError_t HIPAPI hipCtxGetDevice(hipDevice_t* device)
{
  if (!rx_fw_hipCtxGetDevice) {
    rx_fw_hipCtxGetDevice = (rx_t_hipCtxGetDevice)rx_fw_lookup("hipCtxGetDevice");
  }
  if (!rx_fw_hipCtxGetDevice) {
    rx_missing("hipCtxGetDevice");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxGetDevice(device);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxGetFlags)(unsigned int* flags);
static rx_t_hipCtxGetFlags rx_fw_hipCtxGetFlags;
__declspec(dllexport) hipError_t HIPAPI hipCtxGetFlags(unsigned int* flags)
{
  if (!rx_fw_hipCtxGetFlags) {
    rx_fw_hipCtxGetFlags = (rx_t_hipCtxGetFlags)rx_fw_lookup("hipCtxGetFlags");
  }
  if (!rx_fw_hipCtxGetFlags) {
    rx_missing("hipCtxGetFlags");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxGetFlags(flags);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxSynchronize)(void);
static rx_t_hipCtxSynchronize rx_fw_hipCtxSynchronize;
__declspec(dllexport) hipError_t HIPAPI hipCtxSynchronize()
{
  if (!rx_fw_hipCtxSynchronize) {
    rx_fw_hipCtxSynchronize = (rx_t_hipCtxSynchronize)rx_fw_lookup("hipCtxSynchronize");
  }
  if (!rx_fw_hipCtxSynchronize) {
    rx_missing("hipCtxSynchronize");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxSynchronize();
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceSynchronize)(void);
static rx_t_hipDeviceSynchronize rx_fw_hipDeviceSynchronize;
__declspec(dllexport) hipError_t HIPAPI hipDeviceSynchronize()
{
  if (!rx_fw_hipDeviceSynchronize) {
    rx_fw_hipDeviceSynchronize = (rx_t_hipDeviceSynchronize)rx_fw_lookup("hipDeviceSynchronize");
  }
  if (!rx_fw_hipDeviceSynchronize) {
    rx_missing("hipDeviceSynchronize");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceSynchronize();
}

typedef hipError_t (HIPAPI *rx_t_hipCtxGetCacheConfig)(hipFuncCache_t* pconfig);
static rx_t_hipCtxGetCacheConfig rx_fw_hipCtxGetCacheConfig;
__declspec(dllexport) hipError_t HIPAPI hipCtxGetCacheConfig(hipFuncCache_t* pconfig)
{
  if (!rx_fw_hipCtxGetCacheConfig) {
    rx_fw_hipCtxGetCacheConfig = (rx_t_hipCtxGetCacheConfig)rx_fw_lookup("hipCtxGetCacheConfig");
  }
  if (!rx_fw_hipCtxGetCacheConfig) {
    rx_missing("hipCtxGetCacheConfig");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxGetCacheConfig(pconfig);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxSetCacheConfig)(hipFuncCache_t config);
static rx_t_hipCtxSetCacheConfig rx_fw_hipCtxSetCacheConfig;
__declspec(dllexport) hipError_t HIPAPI hipCtxSetCacheConfig(hipFuncCache_t config)
{
  if (!rx_fw_hipCtxSetCacheConfig) {
    rx_fw_hipCtxSetCacheConfig = (rx_t_hipCtxSetCacheConfig)rx_fw_lookup("hipCtxSetCacheConfig");
  }
  if (!rx_fw_hipCtxSetCacheConfig) {
    rx_missing("hipCtxSetCacheConfig");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxSetCacheConfig(config);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxGetSharedMemConfig)(hipSharedMemConfig* pConfig);
static rx_t_hipCtxGetSharedMemConfig rx_fw_hipCtxGetSharedMemConfig;
__declspec(dllexport) hipError_t HIPAPI hipCtxGetSharedMemConfig(hipSharedMemConfig* pConfig)
{
  if (!rx_fw_hipCtxGetSharedMemConfig) {
    rx_fw_hipCtxGetSharedMemConfig = (rx_t_hipCtxGetSharedMemConfig)rx_fw_lookup("hipCtxGetSharedMemConfig");
  }
  if (!rx_fw_hipCtxGetSharedMemConfig) {
    rx_missing("hipCtxGetSharedMemConfig");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxGetSharedMemConfig(pConfig);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxSetSharedMemConfig)(hipSharedMemConfig config);
static rx_t_hipCtxSetSharedMemConfig rx_fw_hipCtxSetSharedMemConfig;
__declspec(dllexport) hipError_t HIPAPI hipCtxSetSharedMemConfig(hipSharedMemConfig config)
{
  if (!rx_fw_hipCtxSetSharedMemConfig) {
    rx_fw_hipCtxSetSharedMemConfig = (rx_t_hipCtxSetSharedMemConfig)rx_fw_lookup("hipCtxSetSharedMemConfig");
  }
  if (!rx_fw_hipCtxSetSharedMemConfig) {
    rx_missing("hipCtxSetSharedMemConfig");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxSetSharedMemConfig(config);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxGetApiVersion)(hipCtx_t ctx, unsigned int* version);
static rx_t_hipCtxGetApiVersion rx_fw_hipCtxGetApiVersion;
__declspec(dllexport) hipError_t HIPAPI hipCtxGetApiVersion(hipCtx_t ctx, unsigned int* version)
{
  if (!rx_fw_hipCtxGetApiVersion) {
    rx_fw_hipCtxGetApiVersion = (rx_t_hipCtxGetApiVersion)rx_fw_lookup("hipCtxGetApiVersion");
  }
  if (!rx_fw_hipCtxGetApiVersion) {
    rx_missing("hipCtxGetApiVersion");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxGetApiVersion(ctx, version);
}

typedef hipError_t (HIPAPI *rx_t_hipModuleLoad)(hipModule_t* module, const char* fname);
static rx_t_hipModuleLoad rx_fw_hipModuleLoad;
__declspec(dllexport) hipError_t HIPAPI hipModuleLoad(hipModule_t* module, const char* fname)
{
  if (!rx_fw_hipModuleLoad) {
    rx_fw_hipModuleLoad = (rx_t_hipModuleLoad)rx_fw_lookup("hipModuleLoad");
  }
  if (!rx_fw_hipModuleLoad) {
    rx_missing("hipModuleLoad");
    return hipErrorNotSupported;
  }
  return rx_fw_hipModuleLoad(module, fname);
}

typedef hipError_t (HIPAPI *rx_t_hipModuleLoadDataEx)(hipModule_t* module, const void* image, unsigned int numOptions, hipJitOption* options, void** optionValues);
static rx_t_hipModuleLoadDataEx rx_fw_hipModuleLoadDataEx;
__declspec(dllexport) hipError_t HIPAPI hipModuleLoadDataEx(hipModule_t* module, const void* image, unsigned int numOptions, hipJitOption* options, void** optionValues)
{
  if (!rx_fw_hipModuleLoadDataEx) {
    rx_fw_hipModuleLoadDataEx = (rx_t_hipModuleLoadDataEx)rx_fw_lookup("hipModuleLoadDataEx");
  }
  if (!rx_fw_hipModuleLoadDataEx) {
    rx_missing("hipModuleLoadDataEx");
    return hipErrorNotSupported;
  }
  return rx_fw_hipModuleLoadDataEx(module, image, numOptions, options, optionValues);
}

typedef hipError_t (HIPAPI *rx_t_hipModuleUnload)(hipModule_t hmod);
static rx_t_hipModuleUnload rx_fw_hipModuleUnload;
__declspec(dllexport) hipError_t HIPAPI hipModuleUnload(hipModule_t hmod)
{
  if (!rx_fw_hipModuleUnload) {
    rx_fw_hipModuleUnload = (rx_t_hipModuleUnload)rx_fw_lookup("hipModuleUnload");
  }
  if (!rx_fw_hipModuleUnload) {
    rx_missing("hipModuleUnload");
    return hipErrorNotSupported;
  }
  return rx_fw_hipModuleUnload(hmod);
}

typedef hipError_t (HIPAPI *rx_t_hipModuleGetGlobal)(hipDeviceptr_t* dptr, size_t* bytes, hipModule_t hmod, const char* name);
static rx_t_hipModuleGetGlobal rx_fw_hipModuleGetGlobal;
__declspec(dllexport) hipError_t HIPAPI hipModuleGetGlobal(hipDeviceptr_t* dptr, size_t* bytes, hipModule_t hmod, const char* name)
{
  if (!rx_fw_hipModuleGetGlobal) {
    rx_fw_hipModuleGetGlobal = (rx_t_hipModuleGetGlobal)rx_fw_lookup("hipModuleGetGlobal");
  }
  if (!rx_fw_hipModuleGetGlobal) {
    rx_missing("hipModuleGetGlobal");
    return hipErrorNotSupported;
  }
  return rx_fw_hipModuleGetGlobal(dptr, bytes, hmod, name);
}

typedef hipError_t (HIPAPI *rx_t_hipModuleGetTexRef)(textureReference** pTexRef, hipModule_t hmod, const char* name);
static rx_t_hipModuleGetTexRef rx_fw_hipModuleGetTexRef;
__declspec(dllexport) hipError_t HIPAPI hipModuleGetTexRef(textureReference** pTexRef, hipModule_t hmod, const char* name)
{
  if (!rx_fw_hipModuleGetTexRef) {
    rx_fw_hipModuleGetTexRef = (rx_t_hipModuleGetTexRef)rx_fw_lookup("hipModuleGetTexRef");
  }
  if (!rx_fw_hipModuleGetTexRef) {
    rx_missing("hipModuleGetTexRef");
    return hipErrorNotSupported;
  }
  return rx_fw_hipModuleGetTexRef(pTexRef, hmod, name);
}

typedef hipError_t (HIPAPI *rx_t_hipMemGetInfo)(size_t* free, size_t* total);
static rx_t_hipMemGetInfo rx_fw_hipMemGetInfo;
__declspec(dllexport) hipError_t HIPAPI hipMemGetInfo(size_t* free, size_t* total)
{
  if (!rx_fw_hipMemGetInfo) {
    rx_fw_hipMemGetInfo = (rx_t_hipMemGetInfo)rx_fw_lookup("hipMemGetInfo");
  }
  if (!rx_fw_hipMemGetInfo) {
    rx_missing("hipMemGetInfo");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemGetInfo(free, total);
}

typedef hipError_t (HIPAPI *rx_t_hipMalloc)(hipDeviceptr_t* dptr, size_t bytesize);
static rx_t_hipMalloc rx_fw_hipMalloc;
__declspec(dllexport) hipError_t HIPAPI hipMalloc(hipDeviceptr_t* dptr, size_t bytesize)
{
  if (!rx_fw_hipMalloc) {
    rx_fw_hipMalloc = (rx_t_hipMalloc)rx_fw_lookup("hipMalloc");
  }
  if (!rx_fw_hipMalloc) {
    rx_missing("hipMalloc");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMalloc(dptr, bytesize);
}

typedef hipError_t (HIPAPI *rx_t_hipMemAllocPitch)(hipDeviceptr_t* dptr, size_t* pPitch, size_t WidthInBytes, size_t Height, unsigned int ElementSizeBytes);
static rx_t_hipMemAllocPitch rx_fw_hipMemAllocPitch;
__declspec(dllexport) hipError_t HIPAPI hipMemAllocPitch(hipDeviceptr_t* dptr, size_t* pPitch, size_t WidthInBytes, size_t Height, unsigned int ElementSizeBytes)
{
  if (!rx_fw_hipMemAllocPitch) {
    rx_fw_hipMemAllocPitch = (rx_t_hipMemAllocPitch)rx_fw_lookup("hipMemAllocPitch");
  }
  if (!rx_fw_hipMemAllocPitch) {
    rx_missing("hipMemAllocPitch");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemAllocPitch(dptr, pPitch, WidthInBytes, Height, ElementSizeBytes);
}

typedef hipError_t (HIPAPI *rx_t_hipFree)(hipDeviceptr_t dptr);
static rx_t_hipFree rx_fw_hipFree;
__declspec(dllexport) hipError_t HIPAPI hipFree(hipDeviceptr_t dptr)
{
  if (!rx_fw_hipFree) {
    rx_fw_hipFree = (rx_t_hipFree)rx_fw_lookup("hipFree");
  }
  if (!rx_fw_hipFree) {
    rx_missing("hipFree");
    return hipErrorNotSupported;
  }
  return rx_fw_hipFree(dptr);
}

typedef hipError_t (HIPAPI *rx_t_hipMemGetAddressRange)(hipDeviceptr_t* pbase, size_t* psize, hipDeviceptr_t dptr);
static rx_t_hipMemGetAddressRange rx_fw_hipMemGetAddressRange;
__declspec(dllexport) hipError_t HIPAPI hipMemGetAddressRange(hipDeviceptr_t* pbase, size_t* psize, hipDeviceptr_t dptr)
{
  if (!rx_fw_hipMemGetAddressRange) {
    rx_fw_hipMemGetAddressRange = (rx_t_hipMemGetAddressRange)rx_fw_lookup("hipMemGetAddressRange");
  }
  if (!rx_fw_hipMemGetAddressRange) {
    rx_missing("hipMemGetAddressRange");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemGetAddressRange(pbase, psize, dptr);
}

typedef hipError_t (HIPAPI *rx_t_hipHostMalloc)(void** pp, size_t bytesize, unsigned int flags);
static rx_t_hipHostMalloc rx_fw_hipHostMalloc;
__declspec(dllexport) hipError_t HIPAPI hipHostMalloc(void** pp, size_t bytesize, unsigned int flags)
{
  if (!rx_fw_hipHostMalloc) {
    rx_fw_hipHostMalloc = (rx_t_hipHostMalloc)rx_fw_lookup("hipHostMalloc");
  }
  if (!rx_fw_hipHostMalloc) {
    rx_missing("hipHostMalloc");
    return hipErrorNotSupported;
  }
  return rx_fw_hipHostMalloc(pp, bytesize, flags);
}

typedef hipError_t (HIPAPI *rx_t_hipHostFree)(void* p);
static rx_t_hipHostFree rx_fw_hipHostFree;
__declspec(dllexport) hipError_t HIPAPI hipHostFree(void* p)
{
  if (!rx_fw_hipHostFree) {
    rx_fw_hipHostFree = (rx_t_hipHostFree)rx_fw_lookup("hipHostFree");
  }
  if (!rx_fw_hipHostFree) {
    rx_missing("hipHostFree");
    return hipErrorNotSupported;
  }
  return rx_fw_hipHostFree(p);
}

typedef hipError_t (HIPAPI *rx_t_hipHostRegister)(void* p, size_t bytesize, unsigned int Flags);
static rx_t_hipHostRegister rx_fw_hipHostRegister;
__declspec(dllexport) hipError_t HIPAPI hipHostRegister(void* p, size_t bytesize, unsigned int Flags)
{
  if (!rx_fw_hipHostRegister) {
    rx_fw_hipHostRegister = (rx_t_hipHostRegister)rx_fw_lookup("hipHostRegister");
  }
  if (!rx_fw_hipHostRegister) {
    rx_missing("hipHostRegister");
    return hipErrorNotSupported;
  }
  return rx_fw_hipHostRegister(p, bytesize, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipHostGetDevicePointer)(hipDeviceptr_t* pdptr, void* p, unsigned int Flags);
static rx_t_hipHostGetDevicePointer rx_fw_hipHostGetDevicePointer;
__declspec(dllexport) hipError_t HIPAPI hipHostGetDevicePointer(hipDeviceptr_t* pdptr, void* p, unsigned int Flags)
{
  if (!rx_fw_hipHostGetDevicePointer) {
    rx_fw_hipHostGetDevicePointer = (rx_t_hipHostGetDevicePointer)rx_fw_lookup("hipHostGetDevicePointer");
  }
  if (!rx_fw_hipHostGetDevicePointer) {
    rx_missing("hipHostGetDevicePointer");
    return hipErrorNotSupported;
  }
  return rx_fw_hipHostGetDevicePointer(pdptr, p, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipHostGetFlags)(unsigned int* pFlags, void* p);
static rx_t_hipHostGetFlags rx_fw_hipHostGetFlags;
__declspec(dllexport) hipError_t HIPAPI hipHostGetFlags(unsigned int* pFlags, void* p)
{
  if (!rx_fw_hipHostGetFlags) {
    rx_fw_hipHostGetFlags = (rx_t_hipHostGetFlags)rx_fw_lookup("hipHostGetFlags");
  }
  if (!rx_fw_hipHostGetFlags) {
    rx_missing("hipHostGetFlags");
    return hipErrorNotSupported;
  }
  return rx_fw_hipHostGetFlags(pFlags, p);
}

typedef hipError_t (HIPAPI *rx_t_hipHostUnregister)(void* p);
static rx_t_hipHostUnregister rx_fw_hipHostUnregister;
__declspec(dllexport) hipError_t HIPAPI hipHostUnregister(void* p)
{
  if (!rx_fw_hipHostUnregister) {
    rx_fw_hipHostUnregister = (rx_t_hipHostUnregister)rx_fw_lookup("hipHostUnregister");
  }
  if (!rx_fw_hipHostUnregister) {
    rx_missing("hipHostUnregister");
    return hipErrorNotSupported;
  }
  return rx_fw_hipHostUnregister(p);
}

typedef hipError_t (HIPAPI *rx_t_hipMallocManaged)(hipDeviceptr_t* dptr, size_t bytesize, unsigned int flags);
static rx_t_hipMallocManaged rx_fw_hipMallocManaged;
__declspec(dllexport) hipError_t HIPAPI hipMallocManaged(hipDeviceptr_t* dptr, size_t bytesize, unsigned int flags)
{
  if (!rx_fw_hipMallocManaged) {
    rx_fw_hipMallocManaged = (rx_t_hipMallocManaged)rx_fw_lookup("hipMallocManaged");
  }
  if (!rx_fw_hipMallocManaged) {
    rx_missing("hipMallocManaged");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMallocManaged(dptr, bytesize, flags);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceGetByPCIBusId)(hipDevice_t* dev, const char* pciBusId);
static rx_t_hipDeviceGetByPCIBusId rx_fw_hipDeviceGetByPCIBusId;
__declspec(dllexport) hipError_t HIPAPI hipDeviceGetByPCIBusId(hipDevice_t* dev, const char* pciBusId)
{
  if (!rx_fw_hipDeviceGetByPCIBusId) {
    rx_fw_hipDeviceGetByPCIBusId = (rx_t_hipDeviceGetByPCIBusId)rx_fw_lookup("hipDeviceGetByPCIBusId");
  }
  if (!rx_fw_hipDeviceGetByPCIBusId) {
    rx_missing("hipDeviceGetByPCIBusId");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceGetByPCIBusId(dev, pciBusId);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceGetPCIBusId)(char* pciBusId, int len, hipDevice_t dev);
static rx_t_hipDeviceGetPCIBusId rx_fw_hipDeviceGetPCIBusId;
__declspec(dllexport) hipError_t HIPAPI hipDeviceGetPCIBusId(char* pciBusId, int len, hipDevice_t dev)
{
  if (!rx_fw_hipDeviceGetPCIBusId) {
    rx_fw_hipDeviceGetPCIBusId = (rx_t_hipDeviceGetPCIBusId)rx_fw_lookup("hipDeviceGetPCIBusId");
  }
  if (!rx_fw_hipDeviceGetPCIBusId) {
    rx_missing("hipDeviceGetPCIBusId");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceGetPCIBusId(pciBusId, len, dev);
}

typedef hipError_t (HIPAPI *rx_t_hipMemcpy)(void* dst, const void* src, size_t ByteCount, hipMemcpyKind kind);
static rx_t_hipMemcpy rx_fw_hipMemcpy;
__declspec(dllexport) hipError_t HIPAPI hipMemcpy(void* dst, const void* src, size_t ByteCount, hipMemcpyKind kind)
{
  if (!rx_fw_hipMemcpy) {
    rx_fw_hipMemcpy = (rx_t_hipMemcpy)rx_fw_lookup("hipMemcpy");
  }
  if (!rx_fw_hipMemcpy) {
    rx_missing("hipMemcpy");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemcpy(dst, src, ByteCount, kind);
}

typedef hipError_t (HIPAPI *rx_t_hipMemcpyPeer)(hipDeviceptr_t dstDevice, hipCtx_t dstContext, hipDeviceptr_t srcDevice, hipCtx_t srcContext, size_t ByteCount);
static rx_t_hipMemcpyPeer rx_fw_hipMemcpyPeer;
__declspec(dllexport) hipError_t HIPAPI hipMemcpyPeer(hipDeviceptr_t dstDevice, hipCtx_t dstContext, hipDeviceptr_t srcDevice, hipCtx_t srcContext, size_t ByteCount)
{
  if (!rx_fw_hipMemcpyPeer) {
    rx_fw_hipMemcpyPeer = (rx_t_hipMemcpyPeer)rx_fw_lookup("hipMemcpyPeer");
  }
  if (!rx_fw_hipMemcpyPeer) {
    rx_missing("hipMemcpyPeer");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemcpyPeer(dstDevice, dstContext, srcDevice, srcContext, ByteCount);
}

typedef hipError_t (HIPAPI *rx_t_hipMemcpyHtoD)(hipDeviceptr_t dstDevice, void* srcHost, size_t ByteCount);
static rx_t_hipMemcpyHtoD rx_fw_hipMemcpyHtoD;
__declspec(dllexport) hipError_t HIPAPI hipMemcpyHtoD(hipDeviceptr_t dstDevice, void* srcHost, size_t ByteCount)
{
  if (!rx_fw_hipMemcpyHtoD) {
    rx_fw_hipMemcpyHtoD = (rx_t_hipMemcpyHtoD)rx_fw_lookup("hipMemcpyHtoD");
  }
  if (!rx_fw_hipMemcpyHtoD) {
    rx_missing("hipMemcpyHtoD");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemcpyHtoD(dstDevice, srcHost, ByteCount);
}

typedef hipError_t (HIPAPI *rx_t_hipMemcpyDtoH)(void* dstHost, hipDeviceptr_t srcDevice, size_t ByteCount);
static rx_t_hipMemcpyDtoH rx_fw_hipMemcpyDtoH;
__declspec(dllexport) hipError_t HIPAPI hipMemcpyDtoH(void* dstHost, hipDeviceptr_t srcDevice, size_t ByteCount)
{
  if (!rx_fw_hipMemcpyDtoH) {
    rx_fw_hipMemcpyDtoH = (rx_t_hipMemcpyDtoH)rx_fw_lookup("hipMemcpyDtoH");
  }
  if (!rx_fw_hipMemcpyDtoH) {
    rx_missing("hipMemcpyDtoH");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemcpyDtoH(dstHost, srcDevice, ByteCount);
}

typedef hipError_t (HIPAPI *rx_t_hipMemcpyDtoD)(hipDeviceptr_t dstDevice, hipDeviceptr_t srcDevice, size_t ByteCount);
static rx_t_hipMemcpyDtoD rx_fw_hipMemcpyDtoD;
__declspec(dllexport) hipError_t HIPAPI hipMemcpyDtoD(hipDeviceptr_t dstDevice, hipDeviceptr_t srcDevice, size_t ByteCount)
{
  if (!rx_fw_hipMemcpyDtoD) {
    rx_fw_hipMemcpyDtoD = (rx_t_hipMemcpyDtoD)rx_fw_lookup("hipMemcpyDtoD");
  }
  if (!rx_fw_hipMemcpyDtoD) {
    rx_missing("hipMemcpyDtoD");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemcpyDtoD(dstDevice, srcDevice, ByteCount);
}

typedef hipError_t (HIPAPI *rx_t_hipMemset)(void* dstDevice, int value, size_t sizeBytes);
static rx_t_hipMemset rx_fw_hipMemset;
__declspec(dllexport) hipError_t HIPAPI hipMemset(void* dstDevice, int value, size_t sizeBytes)
{
  if (!rx_fw_hipMemset) {
    rx_fw_hipMemset = (rx_t_hipMemset)rx_fw_lookup("hipMemset");
  }
  if (!rx_fw_hipMemset) {
    rx_missing("hipMemset");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemset(dstDevice, value, sizeBytes);
}

typedef hipError_t (HIPAPI *rx_t_hipMemsetD8)(hipDeviceptr_t dstDevice, unsigned char uc, size_t N);
static rx_t_hipMemsetD8 rx_fw_hipMemsetD8;
__declspec(dllexport) hipError_t HIPAPI hipMemsetD8(hipDeviceptr_t dstDevice, unsigned char uc, size_t N)
{
  if (!rx_fw_hipMemsetD8) {
    rx_fw_hipMemsetD8 = (rx_t_hipMemsetD8)rx_fw_lookup("hipMemsetD8");
  }
  if (!rx_fw_hipMemsetD8) {
    rx_missing("hipMemsetD8");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemsetD8(dstDevice, uc, N);
}

typedef hipError_t (HIPAPI *rx_t_hipMemsetD16)(hipDeviceptr_t dstDevice, unsigned short us, size_t N);
static rx_t_hipMemsetD16 rx_fw_hipMemsetD16;
__declspec(dllexport) hipError_t HIPAPI hipMemsetD16(hipDeviceptr_t dstDevice, unsigned short us, size_t N)
{
  if (!rx_fw_hipMemsetD16) {
    rx_fw_hipMemsetD16 = (rx_t_hipMemsetD16)rx_fw_lookup("hipMemsetD16");
  }
  if (!rx_fw_hipMemsetD16) {
    rx_missing("hipMemsetD16");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemsetD16(dstDevice, us, N);
}

typedef hipError_t (HIPAPI *rx_t_hipMemsetD32)(hipDeviceptr_t dstDevice, unsigned int ui, size_t N);
static rx_t_hipMemsetD32 rx_fw_hipMemsetD32;
__declspec(dllexport) hipError_t HIPAPI hipMemsetD32(hipDeviceptr_t dstDevice, unsigned int ui, size_t N)
{
  if (!rx_fw_hipMemsetD32) {
    rx_fw_hipMemsetD32 = (rx_t_hipMemsetD32)rx_fw_lookup("hipMemsetD32");
  }
  if (!rx_fw_hipMemsetD32) {
    rx_missing("hipMemsetD32");
    return hipErrorNotSupported;
  }
  return rx_fw_hipMemsetD32(dstDevice, ui, N);
}

typedef hipError_t (HIPAPI *rx_t_hipArrayCreate)(hArray ** pHandle, const HIP_ARRAY_DESCRIPTOR* pAllocateArray);
static rx_t_hipArrayCreate rx_fw_hipArrayCreate;
__declspec(dllexport) hipError_t HIPAPI hipArrayCreate(hArray ** pHandle, const HIP_ARRAY_DESCRIPTOR* pAllocateArray)
{
  if (!rx_fw_hipArrayCreate) {
    rx_fw_hipArrayCreate = (rx_t_hipArrayCreate)rx_fw_lookup("hipArrayCreate");
  }
  if (!rx_fw_hipArrayCreate) {
    rx_missing("hipArrayCreate");
    return hipErrorNotSupported;
  }
  return rx_fw_hipArrayCreate(pHandle, pAllocateArray);
}

typedef hipError_t (HIPAPI *rx_t_hipArrayDestroy)(hArray hArray);
static rx_t_hipArrayDestroy rx_fw_hipArrayDestroy;
__declspec(dllexport) hipError_t HIPAPI hipArrayDestroy(hArray hArray)
{
  if (!rx_fw_hipArrayDestroy) {
    rx_fw_hipArrayDestroy = (rx_t_hipArrayDestroy)rx_fw_lookup("hipArrayDestroy");
  }
  if (!rx_fw_hipArrayDestroy) {
    rx_missing("hipArrayDestroy");
    return hipErrorNotSupported;
  }
  return rx_fw_hipArrayDestroy(hArray);
}

typedef hipError_t (HIPAPI *rx_t_hipArray3DCreate)(hArray * pHandle, const HIP_ARRAY3D_DESCRIPTOR* pAllocateArray);
static rx_t_hipArray3DCreate rx_fw_hipArray3DCreate;
__declspec(dllexport) hipError_t HIPAPI hipArray3DCreate(hArray * pHandle, const HIP_ARRAY3D_DESCRIPTOR* pAllocateArray)
{
  if (!rx_fw_hipArray3DCreate) {
    rx_fw_hipArray3DCreate = (rx_t_hipArray3DCreate)rx_fw_lookup("hipArray3DCreate");
  }
  if (!rx_fw_hipArray3DCreate) {
    rx_missing("hipArray3DCreate");
    return hipErrorNotSupported;
  }
  return rx_fw_hipArray3DCreate(pHandle, pAllocateArray);
}

typedef hipError_t (HIPAPI *rx_t_hipStreamCreateWithPriority)(hipStream_t* phStream, unsigned int flags, int priority);
static rx_t_hipStreamCreateWithPriority rx_fw_hipStreamCreateWithPriority;
__declspec(dllexport) hipError_t HIPAPI hipStreamCreateWithPriority(hipStream_t* phStream, unsigned int flags, int priority)
{
  if (!rx_fw_hipStreamCreateWithPriority) {
    rx_fw_hipStreamCreateWithPriority = (rx_t_hipStreamCreateWithPriority)rx_fw_lookup("hipStreamCreateWithPriority");
  }
  if (!rx_fw_hipStreamCreateWithPriority) {
    rx_missing("hipStreamCreateWithPriority");
    return hipErrorNotSupported;
  }
  return rx_fw_hipStreamCreateWithPriority(phStream, flags, priority);
}

typedef hipError_t (HIPAPI *rx_t_hipStreamGetPriority)(hipStream_t hStream, int* priority);
static rx_t_hipStreamGetPriority rx_fw_hipStreamGetPriority;
__declspec(dllexport) hipError_t HIPAPI hipStreamGetPriority(hipStream_t hStream, int* priority)
{
  if (!rx_fw_hipStreamGetPriority) {
    rx_fw_hipStreamGetPriority = (rx_t_hipStreamGetPriority)rx_fw_lookup("hipStreamGetPriority");
  }
  if (!rx_fw_hipStreamGetPriority) {
    rx_missing("hipStreamGetPriority");
    return hipErrorNotSupported;
  }
  return rx_fw_hipStreamGetPriority(hStream, priority);
}

typedef hipError_t (HIPAPI *rx_t_hipStreamGetFlags)(hipStream_t hStream, unsigned int* flags);
static rx_t_hipStreamGetFlags rx_fw_hipStreamGetFlags;
__declspec(dllexport) hipError_t HIPAPI hipStreamGetFlags(hipStream_t hStream, unsigned int* flags)
{
  if (!rx_fw_hipStreamGetFlags) {
    rx_fw_hipStreamGetFlags = (rx_t_hipStreamGetFlags)rx_fw_lookup("hipStreamGetFlags");
  }
  if (!rx_fw_hipStreamGetFlags) {
    rx_missing("hipStreamGetFlags");
    return hipErrorNotSupported;
  }
  return rx_fw_hipStreamGetFlags(hStream, flags);
}

typedef hipError_t (HIPAPI *rx_t_hipStreamWaitEvent)(hipStream_t hStream, hipEvent_t hEvent, unsigned int Flags);
static rx_t_hipStreamWaitEvent rx_fw_hipStreamWaitEvent;
__declspec(dllexport) hipError_t HIPAPI hipStreamWaitEvent(hipStream_t hStream, hipEvent_t hEvent, unsigned int Flags)
{
  if (!rx_fw_hipStreamWaitEvent) {
    rx_fw_hipStreamWaitEvent = (rx_t_hipStreamWaitEvent)rx_fw_lookup("hipStreamWaitEvent");
  }
  if (!rx_fw_hipStreamWaitEvent) {
    rx_missing("hipStreamWaitEvent");
    return hipErrorNotSupported;
  }
  return rx_fw_hipStreamWaitEvent(hStream, hEvent, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipStreamAddCallback)(hipStream_t hStream, hipStreamCallback_t callback, void* userData, unsigned int flags);
static rx_t_hipStreamAddCallback rx_fw_hipStreamAddCallback;
__declspec(dllexport) hipError_t HIPAPI hipStreamAddCallback(hipStream_t hStream, hipStreamCallback_t callback, void* userData, unsigned int flags)
{
  if (!rx_fw_hipStreamAddCallback) {
    rx_fw_hipStreamAddCallback = (rx_t_hipStreamAddCallback)rx_fw_lookup("hipStreamAddCallback");
  }
  if (!rx_fw_hipStreamAddCallback) {
    rx_missing("hipStreamAddCallback");
    return hipErrorNotSupported;
  }
  return rx_fw_hipStreamAddCallback(hStream, callback, userData, flags);
}

typedef hipError_t (HIPAPI *rx_t_hipStreamQuery)(hipStream_t hStream);
static rx_t_hipStreamQuery rx_fw_hipStreamQuery;
__declspec(dllexport) hipError_t HIPAPI hipStreamQuery(hipStream_t hStream)
{
  if (!rx_fw_hipStreamQuery) {
    rx_fw_hipStreamQuery = (rx_t_hipStreamQuery)rx_fw_lookup("hipStreamQuery");
  }
  if (!rx_fw_hipStreamQuery) {
    rx_missing("hipStreamQuery");
    return hipErrorNotSupported;
  }
  return rx_fw_hipStreamQuery(hStream);
}

typedef hipError_t (HIPAPI *rx_t_hipEventCreateWithFlags)(hipEvent_t* phEvent, unsigned int Flags);
static rx_t_hipEventCreateWithFlags rx_fw_hipEventCreateWithFlags;
__declspec(dllexport) hipError_t HIPAPI hipEventCreateWithFlags(hipEvent_t* phEvent, unsigned int Flags)
{
  if (!rx_fw_hipEventCreateWithFlags) {
    rx_fw_hipEventCreateWithFlags = (rx_t_hipEventCreateWithFlags)rx_fw_lookup("hipEventCreateWithFlags");
  }
  if (!rx_fw_hipEventCreateWithFlags) {
    rx_missing("hipEventCreateWithFlags");
    return hipErrorNotSupported;
  }
  return rx_fw_hipEventCreateWithFlags(phEvent, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipEventRecord)(hipEvent_t hEvent, hipStream_t hStream);
static rx_t_hipEventRecord rx_fw_hipEventRecord;
__declspec(dllexport) hipError_t HIPAPI hipEventRecord(hipEvent_t hEvent, hipStream_t hStream)
{
  if (!rx_fw_hipEventRecord) {
    rx_fw_hipEventRecord = (rx_t_hipEventRecord)rx_fw_lookup("hipEventRecord");
  }
  if (!rx_fw_hipEventRecord) {
    rx_missing("hipEventRecord");
    return hipErrorNotSupported;
  }
  return rx_fw_hipEventRecord(hEvent, hStream);
}

typedef hipError_t (HIPAPI *rx_t_hipEventQuery)(hipEvent_t hEvent);
static rx_t_hipEventQuery rx_fw_hipEventQuery;
__declspec(dllexport) hipError_t HIPAPI hipEventQuery(hipEvent_t hEvent)
{
  if (!rx_fw_hipEventQuery) {
    rx_fw_hipEventQuery = (rx_t_hipEventQuery)rx_fw_lookup("hipEventQuery");
  }
  if (!rx_fw_hipEventQuery) {
    rx_missing("hipEventQuery");
    return hipErrorNotSupported;
  }
  return rx_fw_hipEventQuery(hEvent);
}

typedef hipError_t (HIPAPI *rx_t_hipEventSynchronize)(hipEvent_t hEvent);
static rx_t_hipEventSynchronize rx_fw_hipEventSynchronize;
__declspec(dllexport) hipError_t HIPAPI hipEventSynchronize(hipEvent_t hEvent)
{
  if (!rx_fw_hipEventSynchronize) {
    rx_fw_hipEventSynchronize = (rx_t_hipEventSynchronize)rx_fw_lookup("hipEventSynchronize");
  }
  if (!rx_fw_hipEventSynchronize) {
    rx_missing("hipEventSynchronize");
    return hipErrorNotSupported;
  }
  return rx_fw_hipEventSynchronize(hEvent);
}

typedef hipError_t (HIPAPI *rx_t_hipEventDestroy)(hipEvent_t hEvent);
static rx_t_hipEventDestroy rx_fw_hipEventDestroy;
__declspec(dllexport) hipError_t HIPAPI hipEventDestroy(hipEvent_t hEvent)
{
  if (!rx_fw_hipEventDestroy) {
    rx_fw_hipEventDestroy = (rx_t_hipEventDestroy)rx_fw_lookup("hipEventDestroy");
  }
  if (!rx_fw_hipEventDestroy) {
    rx_missing("hipEventDestroy");
    return hipErrorNotSupported;
  }
  return rx_fw_hipEventDestroy(hEvent);
}

typedef hipError_t (HIPAPI *rx_t_hipEventElapsedTime)(float* pMilliseconds, hipEvent_t hStart, hipEvent_t hEnd);
static rx_t_hipEventElapsedTime rx_fw_hipEventElapsedTime;
__declspec(dllexport) hipError_t HIPAPI hipEventElapsedTime(float* pMilliseconds, hipEvent_t hStart, hipEvent_t hEnd)
{
  if (!rx_fw_hipEventElapsedTime) {
    rx_fw_hipEventElapsedTime = (rx_t_hipEventElapsedTime)rx_fw_lookup("hipEventElapsedTime");
  }
  if (!rx_fw_hipEventElapsedTime) {
    rx_missing("hipEventElapsedTime");
    return hipErrorNotSupported;
  }
  return rx_fw_hipEventElapsedTime(pMilliseconds, hStart, hEnd);
}

typedef hipError_t (HIPAPI *rx_t_hipFuncGetAttribute)(int* pi, hipFunction_attribute attrib, hipFunction_t hfunc);
static rx_t_hipFuncGetAttribute rx_fw_hipFuncGetAttribute;
__declspec(dllexport) hipError_t HIPAPI hipFuncGetAttribute(int* pi, hipFunction_attribute attrib, hipFunction_t hfunc)
{
  if (!rx_fw_hipFuncGetAttribute) {
    rx_fw_hipFuncGetAttribute = (rx_t_hipFuncGetAttribute)rx_fw_lookup("hipFuncGetAttribute");
  }
  if (!rx_fw_hipFuncGetAttribute) {
    rx_missing("hipFuncGetAttribute");
    return hipErrorNotSupported;
  }
  return rx_fw_hipFuncGetAttribute(pi, attrib, hfunc);
}

typedef hipError_t (HIPAPI *rx_t_hipFuncSetCacheConfig)(hipFunction_t hfunc, hipFuncCache_t config);
static rx_t_hipFuncSetCacheConfig rx_fw_hipFuncSetCacheConfig;
__declspec(dllexport) hipError_t HIPAPI hipFuncSetCacheConfig(hipFunction_t hfunc, hipFuncCache_t config)
{
  if (!rx_fw_hipFuncSetCacheConfig) {
    rx_fw_hipFuncSetCacheConfig = (rx_t_hipFuncSetCacheConfig)rx_fw_lookup("hipFuncSetCacheConfig");
  }
  if (!rx_fw_hipFuncSetCacheConfig) {
    rx_missing("hipFuncSetCacheConfig");
    return hipErrorNotSupported;
  }
  return rx_fw_hipFuncSetCacheConfig(hfunc, config);
}

typedef hipError_t (HIPAPI *rx_t_hipModuleOccupancyMaxPotentialBlockSize)(int* minGridSize, int* blockSize, hipFunction_t func, size_t dynamicSMemSize, int blockSizeLimit);
static rx_t_hipModuleOccupancyMaxPotentialBlockSize rx_fw_hipModuleOccupancyMaxPotentialBlockSize;
__declspec(dllexport) hipError_t HIPAPI hipModuleOccupancyMaxPotentialBlockSize(int* minGridSize, int* blockSize, hipFunction_t func, size_t dynamicSMemSize, int blockSizeLimit)
{
  if (!rx_fw_hipModuleOccupancyMaxPotentialBlockSize) {
    rx_fw_hipModuleOccupancyMaxPotentialBlockSize = (rx_t_hipModuleOccupancyMaxPotentialBlockSize)rx_fw_lookup("hipModuleOccupancyMaxPotentialBlockSize");
  }
  if (!rx_fw_hipModuleOccupancyMaxPotentialBlockSize) {
    rx_missing("hipModuleOccupancyMaxPotentialBlockSize");
    return hipErrorNotSupported;
  }
  return rx_fw_hipModuleOccupancyMaxPotentialBlockSize(minGridSize, blockSize, func, dynamicSMemSize, blockSizeLimit);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetArray)(hipTexRef hTexRef, hArray * hArray, unsigned int Flags);
static rx_t_hipTexRefSetArray rx_fw_hipTexRefSetArray;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetArray(hipTexRef hTexRef, hArray * hArray, unsigned int Flags)
{
  if (!rx_fw_hipTexRefSetArray) {
    rx_fw_hipTexRefSetArray = (rx_t_hipTexRefSetArray)rx_fw_lookup("hipTexRefSetArray");
  }
  if (!rx_fw_hipTexRefSetArray) {
    rx_missing("hipTexRefSetArray");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetArray(hTexRef, hArray, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetAddress)(size_t* ByteOffset, hipTexRef hTexRef, hipDeviceptr_t dptr, size_t bytes);
static rx_t_hipTexRefSetAddress rx_fw_hipTexRefSetAddress;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetAddress(size_t* ByteOffset, hipTexRef hTexRef, hipDeviceptr_t dptr, size_t bytes)
{
  if (!rx_fw_hipTexRefSetAddress) {
    rx_fw_hipTexRefSetAddress = (rx_t_hipTexRefSetAddress)rx_fw_lookup("hipTexRefSetAddress");
  }
  if (!rx_fw_hipTexRefSetAddress) {
    rx_missing("hipTexRefSetAddress");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetAddress(ByteOffset, hTexRef, dptr, bytes);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetAddress2D)(hipTexRef hTexRef, const HIP_ARRAY_DESCRIPTOR* desc, hipDeviceptr_t dptr, size_t Pitch);
static rx_t_hipTexRefSetAddress2D rx_fw_hipTexRefSetAddress2D;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetAddress2D(hipTexRef hTexRef, const HIP_ARRAY_DESCRIPTOR* desc, hipDeviceptr_t dptr, size_t Pitch)
{
  if (!rx_fw_hipTexRefSetAddress2D) {
    rx_fw_hipTexRefSetAddress2D = (rx_t_hipTexRefSetAddress2D)rx_fw_lookup("hipTexRefSetAddress2D");
  }
  if (!rx_fw_hipTexRefSetAddress2D) {
    rx_missing("hipTexRefSetAddress2D");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetAddress2D(hTexRef, desc, dptr, Pitch);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetFormat)(hipTexRef hTexRef, hipArray_Format fmt, int NumPackedComponents);
static rx_t_hipTexRefSetFormat rx_fw_hipTexRefSetFormat;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetFormat(hipTexRef hTexRef, hipArray_Format fmt, int NumPackedComponents)
{
  if (!rx_fw_hipTexRefSetFormat) {
    rx_fw_hipTexRefSetFormat = (rx_t_hipTexRefSetFormat)rx_fw_lookup("hipTexRefSetFormat");
  }
  if (!rx_fw_hipTexRefSetFormat) {
    rx_missing("hipTexRefSetFormat");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetFormat(hTexRef, fmt, NumPackedComponents);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetAddressMode)(hipTexRef hTexRef, int dim, hipTextureAddressMode am);
static rx_t_hipTexRefSetAddressMode rx_fw_hipTexRefSetAddressMode;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetAddressMode(hipTexRef hTexRef, int dim, hipTextureAddressMode am)
{
  if (!rx_fw_hipTexRefSetAddressMode) {
    rx_fw_hipTexRefSetAddressMode = (rx_t_hipTexRefSetAddressMode)rx_fw_lookup("hipTexRefSetAddressMode");
  }
  if (!rx_fw_hipTexRefSetAddressMode) {
    rx_missing("hipTexRefSetAddressMode");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetAddressMode(hTexRef, dim, am);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetFilterMode)(hipTexRef hTexRef, hipTextureFilterMode fm);
static rx_t_hipTexRefSetFilterMode rx_fw_hipTexRefSetFilterMode;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetFilterMode(hipTexRef hTexRef, hipTextureFilterMode fm)
{
  if (!rx_fw_hipTexRefSetFilterMode) {
    rx_fw_hipTexRefSetFilterMode = (rx_t_hipTexRefSetFilterMode)rx_fw_lookup("hipTexRefSetFilterMode");
  }
  if (!rx_fw_hipTexRefSetFilterMode) {
    rx_missing("hipTexRefSetFilterMode");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetFilterMode(hTexRef, fm);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefSetFlags)(hipTexRef hTexRef, unsigned int Flags);
static rx_t_hipTexRefSetFlags rx_fw_hipTexRefSetFlags;
__declspec(dllexport) hipError_t HIPAPI hipTexRefSetFlags(hipTexRef hTexRef, unsigned int Flags)
{
  if (!rx_fw_hipTexRefSetFlags) {
    rx_fw_hipTexRefSetFlags = (rx_t_hipTexRefSetFlags)rx_fw_lookup("hipTexRefSetFlags");
  }
  if (!rx_fw_hipTexRefSetFlags) {
    rx_missing("hipTexRefSetFlags");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefSetFlags(hTexRef, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefGetAddress)(hipDeviceptr_t* pdptr, hipTexRef hTexRef);
static rx_t_hipTexRefGetAddress rx_fw_hipTexRefGetAddress;
__declspec(dllexport) hipError_t HIPAPI hipTexRefGetAddress(hipDeviceptr_t* pdptr, hipTexRef hTexRef)
{
  if (!rx_fw_hipTexRefGetAddress) {
    rx_fw_hipTexRefGetAddress = (rx_t_hipTexRefGetAddress)rx_fw_lookup("hipTexRefGetAddress");
  }
  if (!rx_fw_hipTexRefGetAddress) {
    rx_missing("hipTexRefGetAddress");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefGetAddress(pdptr, hTexRef);
}

typedef hipError_t (HIPAPI *rx_t_hipTexRefGetAddressMode)(hipTextureAddressMode* pam, hipTexRef hTexRef, int dim);
static rx_t_hipTexRefGetAddressMode rx_fw_hipTexRefGetAddressMode;
__declspec(dllexport) hipError_t HIPAPI hipTexRefGetAddressMode(hipTextureAddressMode* pam, hipTexRef hTexRef, int dim)
{
  if (!rx_fw_hipTexRefGetAddressMode) {
    rx_fw_hipTexRefGetAddressMode = (rx_t_hipTexRefGetAddressMode)rx_fw_lookup("hipTexRefGetAddressMode");
  }
  if (!rx_fw_hipTexRefGetAddressMode) {
    rx_missing("hipTexRefGetAddressMode");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexRefGetAddressMode(pam, hTexRef, dim);
}

typedef hipError_t (HIPAPI *rx_t_hipTexObjectCreate)(hipTextureObject_t* pTexObject, const hipResourceDesc* pResDesc, const hipTextureDesc* pTexDesc, const HIP_RESOURCE_VIEW_DESC* pResViewDesc);
static rx_t_hipTexObjectCreate rx_fw_hipTexObjectCreate;
__declspec(dllexport) hipError_t HIPAPI hipTexObjectCreate(hipTextureObject_t* pTexObject, const hipResourceDesc* pResDesc, const hipTextureDesc* pTexDesc, const HIP_RESOURCE_VIEW_DESC* pResViewDesc)
{
  if (!rx_fw_hipTexObjectCreate) {
    rx_fw_hipTexObjectCreate = (rx_t_hipTexObjectCreate)rx_fw_lookup("hipTexObjectCreate");
  }
  if (!rx_fw_hipTexObjectCreate) {
    rx_missing("hipTexObjectCreate");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexObjectCreate(pTexObject, pResDesc, pTexDesc, pResViewDesc);
}

typedef hipError_t (HIPAPI *rx_t_hipTexObjectDestroy)(hipTextureObject_t texObject);
static rx_t_hipTexObjectDestroy rx_fw_hipTexObjectDestroy;
__declspec(dllexport) hipError_t HIPAPI hipTexObjectDestroy(hipTextureObject_t texObject)
{
  if (!rx_fw_hipTexObjectDestroy) {
    rx_fw_hipTexObjectDestroy = (rx_t_hipTexObjectDestroy)rx_fw_lookup("hipTexObjectDestroy");
  }
  if (!rx_fw_hipTexObjectDestroy) {
    rx_missing("hipTexObjectDestroy");
    return hipErrorNotSupported;
  }
  return rx_fw_hipTexObjectDestroy(texObject);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceCanAccessPeer)(int* canAccessPeer, hipDevice_t dev, hipDevice_t peerDev);
static rx_t_hipDeviceCanAccessPeer rx_fw_hipDeviceCanAccessPeer;
__declspec(dllexport) hipError_t HIPAPI hipDeviceCanAccessPeer(int* canAccessPeer, hipDevice_t dev, hipDevice_t peerDev)
{
  if (!rx_fw_hipDeviceCanAccessPeer) {
    rx_fw_hipDeviceCanAccessPeer = (rx_t_hipDeviceCanAccessPeer)rx_fw_lookup("hipDeviceCanAccessPeer");
  }
  if (!rx_fw_hipDeviceCanAccessPeer) {
    rx_missing("hipDeviceCanAccessPeer");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceCanAccessPeer(canAccessPeer, dev, peerDev);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxEnablePeerAccess)(hipCtx_t peerContext, unsigned int Flags);
static rx_t_hipCtxEnablePeerAccess rx_fw_hipCtxEnablePeerAccess;
__declspec(dllexport) hipError_t HIPAPI hipCtxEnablePeerAccess(hipCtx_t peerContext, unsigned int Flags)
{
  if (!rx_fw_hipCtxEnablePeerAccess) {
    rx_fw_hipCtxEnablePeerAccess = (rx_t_hipCtxEnablePeerAccess)rx_fw_lookup("hipCtxEnablePeerAccess");
  }
  if (!rx_fw_hipCtxEnablePeerAccess) {
    rx_missing("hipCtxEnablePeerAccess");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxEnablePeerAccess(peerContext, Flags);
}

typedef hipError_t (HIPAPI *rx_t_hipCtxDisablePeerAccess)(hipCtx_t peerContext);
static rx_t_hipCtxDisablePeerAccess rx_fw_hipCtxDisablePeerAccess;
__declspec(dllexport) hipError_t HIPAPI hipCtxDisablePeerAccess(hipCtx_t peerContext)
{
  if (!rx_fw_hipCtxDisablePeerAccess) {
    rx_fw_hipCtxDisablePeerAccess = (rx_t_hipCtxDisablePeerAccess)rx_fw_lookup("hipCtxDisablePeerAccess");
  }
  if (!rx_fw_hipCtxDisablePeerAccess) {
    rx_missing("hipCtxDisablePeerAccess");
    return hipErrorNotSupported;
  }
  return rx_fw_hipCtxDisablePeerAccess(peerContext);
}

typedef hipError_t (HIPAPI *rx_t_hipDeviceGetP2PAttribute)(int* value, hipDeviceP2PAttr attrib, hipDevice_t srcDevice, hipDevice_t dstDevice);
static rx_t_hipDeviceGetP2PAttribute rx_fw_hipDeviceGetP2PAttribute;
__declspec(dllexport) hipError_t HIPAPI hipDeviceGetP2PAttribute(int* value, hipDeviceP2PAttr attrib, hipDevice_t srcDevice, hipDevice_t dstDevice)
{
  if (!rx_fw_hipDeviceGetP2PAttribute) {
    rx_fw_hipDeviceGetP2PAttribute = (rx_t_hipDeviceGetP2PAttribute)rx_fw_lookup("hipDeviceGetP2PAttribute");
  }
  if (!rx_fw_hipDeviceGetP2PAttribute) {
    rx_missing("hipDeviceGetP2PAttribute");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDeviceGetP2PAttribute(value, attrib, srcDevice, dstDevice);
}

typedef hipError_t (HIPAPI *rx_t_hipGraphicsUnregisterResource)(hipGraphicsResource resource);
static rx_t_hipGraphicsUnregisterResource rx_fw_hipGraphicsUnregisterResource;
__declspec(dllexport) hipError_t HIPAPI hipGraphicsUnregisterResource(hipGraphicsResource resource)
{
  if (!rx_fw_hipGraphicsUnregisterResource) {
    rx_fw_hipGraphicsUnregisterResource = (rx_t_hipGraphicsUnregisterResource)rx_fw_lookup("hipGraphicsUnregisterResource");
  }
  if (!rx_fw_hipGraphicsUnregisterResource) {
    rx_missing("hipGraphicsUnregisterResource");
    return hipErrorNotSupported;
  }
  {
    static int seen;
    hipError_t rc = rx_fw_hipGraphicsUnregisterResource(resource);
    if (seen++ < 8) {
      rx_log(1, "interop: hipGraphicsUnregisterResource -> rc=%d", (int)rc);
    }
    return rc;
  }
}

typedef hipError_t (HIPAPI *rx_t_hipGraphicsMapResources)(unsigned int count, hipGraphicsResource* resources, hipStream_t hStream);
static rx_t_hipGraphicsMapResources rx_fw_hipGraphicsMapResources;
__declspec(dllexport) hipError_t HIPAPI hipGraphicsMapResources(unsigned int count, hipGraphicsResource* resources, hipStream_t hStream)
{
  if (!rx_fw_hipGraphicsMapResources) {
    rx_fw_hipGraphicsMapResources = (rx_t_hipGraphicsMapResources)rx_fw_lookup("hipGraphicsMapResources");
  }
  if (!rx_fw_hipGraphicsMapResources) {
    rx_missing("hipGraphicsMapResources");
    return hipErrorNotSupported;
  }
  {
    static int seen;
    hipError_t rc = rx_fw_hipGraphicsMapResources(count, resources, hStream);
    if (seen++ < 8) {
      rx_log(1, "interop: hipGraphicsMapResources -> rc=%d", (int)rc);
    }
    return rc;
  }
}

typedef hipError_t (HIPAPI *rx_t_hipGraphicsUnmapResources)(unsigned int count, hipGraphicsResource* resources, hipStream_t hStream);
static rx_t_hipGraphicsUnmapResources rx_fw_hipGraphicsUnmapResources;
__declspec(dllexport) hipError_t HIPAPI hipGraphicsUnmapResources(unsigned int count, hipGraphicsResource* resources, hipStream_t hStream)
{
  if (!rx_fw_hipGraphicsUnmapResources) {
    rx_fw_hipGraphicsUnmapResources = (rx_t_hipGraphicsUnmapResources)rx_fw_lookup("hipGraphicsUnmapResources");
  }
  if (!rx_fw_hipGraphicsUnmapResources) {
    rx_missing("hipGraphicsUnmapResources");
    return hipErrorNotSupported;
  }
  {
    static int seen;
    hipError_t rc = rx_fw_hipGraphicsUnmapResources(count, resources, hStream);
    if (seen++ < 8) {
      rx_log(1, "interop: hipGraphicsUnmapResources -> rc=%d", (int)rc);
    }
    return rc;
  }
}

typedef hipError_t (HIPAPI *rx_t_hipGraphicsResourceGetMappedPointer)(hipDeviceptr_t* pDevPtr, size_t* pSize, hipGraphicsResource resource);
static rx_t_hipGraphicsResourceGetMappedPointer rx_fw_hipGraphicsResourceGetMappedPointer;
__declspec(dllexport) hipError_t HIPAPI hipGraphicsResourceGetMappedPointer(hipDeviceptr_t* pDevPtr, size_t* pSize, hipGraphicsResource resource)
{
  if (!rx_fw_hipGraphicsResourceGetMappedPointer) {
    rx_fw_hipGraphicsResourceGetMappedPointer = (rx_t_hipGraphicsResourceGetMappedPointer)rx_fw_lookup("hipGraphicsResourceGetMappedPointer");
  }
  if (!rx_fw_hipGraphicsResourceGetMappedPointer) {
    rx_missing("hipGraphicsResourceGetMappedPointer");
    return hipErrorNotSupported;
  }
  {
    static int seen;
    hipError_t rc = rx_fw_hipGraphicsResourceGetMappedPointer(pDevPtr, pSize, resource);
    if (seen++ < 8) {
      rx_log(1, "interop: hipGraphicsResourceGetMappedPointer -> rc=%d", (int)rc);
    }
    return rc;
  }
}

typedef hipError_t (HIPAPI *rx_t_hipGraphicsGLRegisterBuffer)(hipGraphicsResource* pCudaResource, GLuint buffer, unsigned int Flags);
static rx_t_hipGraphicsGLRegisterBuffer rx_fw_hipGraphicsGLRegisterBuffer;
__declspec(dllexport) hipError_t HIPAPI hipGraphicsGLRegisterBuffer(hipGraphicsResource* pCudaResource, GLuint buffer, unsigned int Flags)
{
  if (!rx_fw_hipGraphicsGLRegisterBuffer) {
    rx_fw_hipGraphicsGLRegisterBuffer = (rx_t_hipGraphicsGLRegisterBuffer)rx_fw_lookup("hipGraphicsGLRegisterBuffer");
  }
  if (!rx_fw_hipGraphicsGLRegisterBuffer) {
    rx_missing("hipGraphicsGLRegisterBuffer");
    return hipErrorNotSupported;
  }
  {
    static int seen;
    hipError_t rc = rx_fw_hipGraphicsGLRegisterBuffer(pCudaResource, buffer, Flags);
    if (seen++ < 8) {
      rx_log(1, "interop: hipGraphicsGLRegisterBuffer(buf=%u flags=%u) -> rc=%d", (unsigned)buffer, (unsigned)Flags, (int)rc);
    }
    return rc;
  }
}

typedef hipError_t (HIPAPI *rx_t_hipGLGetDevices)(unsigned int* pHipDeviceCount, int* pHipDevices, unsigned int hipDeviceCount, hipGLDeviceList deviceList);
static rx_t_hipGLGetDevices rx_fw_hipGLGetDevices;
__declspec(dllexport) hipError_t HIPAPI hipGLGetDevices(unsigned int* pHipDeviceCount, int* pHipDevices, unsigned int hipDeviceCount, hipGLDeviceList deviceList)
{
  if (!rx_fw_hipGLGetDevices) {
    rx_fw_hipGLGetDevices = (rx_t_hipGLGetDevices)rx_fw_lookup("hipGLGetDevices");
  }
  if (!rx_fw_hipGLGetDevices) {
    rx_missing("hipGLGetDevices");
    return hipErrorNotSupported;
  }
  {
    static int seen;
    hipError_t rc = rx_fw_hipGLGetDevices(pHipDeviceCount, pHipDevices, hipDeviceCount, deviceList);
    if (seen++ < 8) {
      rx_log(1, "interop: hipGLGetDevices -> rc=%d", (int)rc);
    }
    return rc;
  }
}

typedef hipError_t (HIPAPI *rx_t_hipImportExternalMemory)(hipExternalMemory_t* extMem_out, const hipExternalMemoryHandleDesc* memHandleDesc);
static rx_t_hipImportExternalMemory rx_fw_hipImportExternalMemory;
__declspec(dllexport) hipError_t HIPAPI hipImportExternalMemory(hipExternalMemory_t* extMem_out, const hipExternalMemoryHandleDesc* memHandleDesc)
{
  if (!rx_fw_hipImportExternalMemory) {
    rx_fw_hipImportExternalMemory = (rx_t_hipImportExternalMemory)rx_fw_lookup("hipImportExternalMemory");
  }
  if (!rx_fw_hipImportExternalMemory) {
    rx_missing("hipImportExternalMemory");
    return hipErrorNotSupported;
  }
  return rx_fw_hipImportExternalMemory(extMem_out, memHandleDesc);
}

typedef hipError_t (HIPAPI *rx_t_hipExternalMemoryGetMappedBuffer)(void **devPtr, hipExternalMemory_t extMem, const hipExternalMemoryBufferDesc *bufferDesc);
static rx_t_hipExternalMemoryGetMappedBuffer rx_fw_hipExternalMemoryGetMappedBuffer;
__declspec(dllexport) hipError_t HIPAPI hipExternalMemoryGetMappedBuffer(void **devPtr, hipExternalMemory_t extMem, const hipExternalMemoryBufferDesc *bufferDesc)
{
  if (!rx_fw_hipExternalMemoryGetMappedBuffer) {
    rx_fw_hipExternalMemoryGetMappedBuffer = (rx_t_hipExternalMemoryGetMappedBuffer)rx_fw_lookup("hipExternalMemoryGetMappedBuffer");
  }
  if (!rx_fw_hipExternalMemoryGetMappedBuffer) {
    rx_missing("hipExternalMemoryGetMappedBuffer");
    return hipErrorNotSupported;
  }
  return rx_fw_hipExternalMemoryGetMappedBuffer(devPtr, extMem, bufferDesc);
}

typedef hipError_t (HIPAPI *rx_t_hipDestroyExternalMemory)(hipExternalMemory_t extMem);
static rx_t_hipDestroyExternalMemory rx_fw_hipDestroyExternalMemory;
__declspec(dllexport) hipError_t HIPAPI hipDestroyExternalMemory(hipExternalMemory_t extMem)
{
  if (!rx_fw_hipDestroyExternalMemory) {
    rx_fw_hipDestroyExternalMemory = (rx_t_hipDestroyExternalMemory)rx_fw_lookup("hipDestroyExternalMemory");
  }
  if (!rx_fw_hipDestroyExternalMemory) {
    rx_missing("hipDestroyExternalMemory");
    return hipErrorNotSupported;
  }
  return rx_fw_hipDestroyExternalMemory(extMem);
}

typedef hipError_t (HIPAPI *rx_t_hipGetDeviceProperties)(void *props, int deviceId);
static rx_t_hipGetDeviceProperties rx_fw_hipGetDeviceProperties;
__declspec(dllexport) hipError_t HIPAPI hipGetDeviceProperties(void *props, int deviceId)
{
  if (!rx_fw_hipGetDeviceProperties) {
    rx_fw_hipGetDeviceProperties = (rx_t_hipGetDeviceProperties)rx_fw_lookup("hipGetDeviceProperties");
  }
  if (!rx_fw_hipGetDeviceProperties) {
    rx_missing("hipGetDeviceProperties");
    return hipErrorNotSupported;
  }
  return rx_fw_hipGetDeviceProperties(props, deviceId);
}
