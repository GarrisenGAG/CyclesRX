/*
 * probe_opencl.c: survey the OpenCL stack on this machine (RX 580 2048SP / Polaris gfx803).
 *
 * Why: Cycles up to 2.93 rendered through OpenCL. To see whether the OpenCL backend is
 * usable on this machine, we check that the driver runtime (amdocl64.dll) even sees the
 * GPU, which OpenCL C it offers, which extensions it has, and whether it can COMPILE and
 * RUN compute kernels. The probe loads the DLL directly (no ICD entry in the registry).
 *
 * Build: see build_probes.bat
 */
#define CL_TARGET_OPENCL_VERSION 300
#define CL_USE_DEPRECATED_OPENCL_1_2_APIS
#include <CL/cl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include <time.h>

static double now_ms(void)
{
    LARGE_INTEGER f, c;
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * 1000.0 / (double)f.QuadPart;
}

#define CHK(err) do { cl_int _e = (err); if (_e != CL_SUCCESS) { printf("  !! CL error %d at line %d\n", _e, __LINE__); } } while (0)

static void print_dev_info(cl_device_id dev)
{
    char buf[16 * 1024];
    cl_uint u = 0; size_t sz = 0; cl_ulong ul = 0; cl_bool b = 0;
    size_t szs[3] = {0, 0, 0};

    clGetDeviceInfo(dev, CL_DEVICE_NAME, sizeof(buf), buf, NULL);
    printf("  name                 : %s\n", buf);
    clGetDeviceInfo(dev, CL_DEVICE_VENDOR, sizeof(buf), buf, NULL);
    printf("  vendor               : %s\n", buf);
    clGetDeviceInfo(dev, CL_DEVICE_VERSION, sizeof(buf), buf, NULL);
    printf("  device version       : %s\n", buf);
    clGetDeviceInfo(dev, CL_DRIVER_VERSION, sizeof(buf), buf, NULL);
    printf("  driver version       : %s\n", buf);
    clGetDeviceInfo(dev, CL_DEVICE_OPENCL_C_VERSION, sizeof(buf), buf, NULL);
    printf("  opencl c             : %s\n", buf);

    clGetDeviceInfo(dev, CL_DEVICE_MAX_COMPUTE_UNITS, sizeof(u), &u, NULL);
    printf("  compute units        : %u\n", u);
    clGetDeviceInfo(dev, CL_DEVICE_MAX_CLOCK_FREQUENCY, sizeof(u), &u, NULL);
    printf("  clock (MHz)          : %u\n", u);
    clGetDeviceInfo(dev, CL_DEVICE_GLOBAL_MEM_SIZE, sizeof(ul), &ul, NULL);
    printf("  global mem (MiB)     : %llu\n", (unsigned long long)(ul >> 20));
    clGetDeviceInfo(dev, CL_DEVICE_LOCAL_MEM_SIZE, sizeof(ul), &ul, NULL);
    printf("  local mem (KiB)      : %llu\n", (unsigned long long)(ul >> 10));
    clGetDeviceInfo(dev, CL_DEVICE_LOCAL_MEM_TYPE, sizeof(u), &u, NULL);
    printf("  local mem type       : %s\n", u == CL_LOCAL ? "LOCAL (on-chip)" : "GLOBAL");
    clGetDeviceInfo(dev, CL_DEVICE_MAX_WORK_GROUP_SIZE, sizeof(sz), &sz, NULL);
    printf("  max work-group       : %zu\n", sz);
    if (clGetDeviceInfo(dev, CL_DEVICE_MAX_WORK_ITEM_SIZES, sizeof(szs), szs, NULL) == CL_SUCCESS)
        printf("  max work-item sizes  : %zu x %zu x %zu\n", szs[0], szs[1], szs[2]);

    clGetDeviceInfo(dev, CL_DEVICE_ADDRESS_BITS, sizeof(u), &u, NULL);
    printf("  address bits         : %u\n", u);
    clGetDeviceInfo(dev, CL_DEVICE_PREFERRED_VECTOR_WIDTH_FLOAT, sizeof(u), &u, NULL);
    printf("  pref vec width float : %u\n", u);

    clGetDeviceInfo(dev, CL_DEVICE_MAX_MEM_ALLOC_SIZE, sizeof(ul), &ul, NULL);
    printf("  max single alloc     : %llu MiB\n", (unsigned long long)(ul >> 20));

    clGetDeviceInfo(dev, CL_DEVICE_IMAGE_SUPPORT, sizeof(b), &b, NULL);
    printf("  image support        : %s\n", b ? "yes" : "no");
    clGetDeviceInfo(dev, CL_DEVICE_DOUBLE_FP_CONFIG, sizeof(ul), &ul, NULL);
    printf("  fp64 caps            : 0x%llx %s\n", (unsigned long long)ul,
           (ul & CL_FP_FMA) ? "(FMA ok)" : "");
    clGetDeviceInfo(dev, CL_DEVICE_SVM_CAPABILITIES, sizeof(ul), &ul, NULL);
    printf("  SVM caps             : 0x%llx %s%s%s\n", (unsigned long long)ul,
           (ul & CL_DEVICE_SVM_COARSE_GRAIN_BUFFER) ? "coarse " : "",
           (ul & CL_DEVICE_SVM_FINE_GRAIN_BUFFER) ? "fine-buffer " : "",
           (ul & CL_DEVICE_SVM_FINE_GRAIN_SYSTEM) ? "fine-system " : "");
    clGetDeviceInfo(dev, CL_DEVICE_QUEUE_ON_DEVICE_PROPERTIES, sizeof(ul), &ul, NULL);
    printf("  on-device queues     : 0x%llx\n", (unsigned long long)ul);
    clGetDeviceInfo(dev, CL_DEVICE_PREFERRED_INTEROP_USER_SYNC, sizeof(b), &b, NULL);
    printf("  interop user sync    : %s\n", b ? "preferred" : "not preferred");

    if (clGetDeviceInfo(dev, CL_DEVICE_IL_VERSION, sizeof(buf), buf, NULL) == CL_SUCCESS)
        printf("  IL (SPIR-V) version  : %s\n", buf);
    else
        printf("  IL (SPIR-V) version  : <none>\n");

    cl_uint n = 0;
    if (clGetDeviceInfo(dev, CL_DEVICE_EXTENSIONS, sizeof(buf), NULL, &sz) == CL_SUCCESS && sz < sizeof(buf)) {
        clGetDeviceInfo(dev, CL_DEVICE_EXTENSIONS, sz, buf, NULL);
        printf("  extensions           : %s\n", buf);
    }
    (void)n;
}

static const char *src =
"__kernel void burn(__global const float4 *a, __global float4 *out, const int iters)\n"
"{\n"
"    const int gid = (int)get_global_id(0);\n"
"    float4 v = a[gid];\n"
"    float4 acc = v;\n"
"    for (int i = 0; i < iters; ++i) {\n"
"        acc = fma(acc, v, (float4)(1.0001f));\n"
"    }\n"
"    out[gid] = acc;\n"
"}\n";

static void bench(cl_context ctx, cl_device_id dev, cl_command_queue q)
{
    printf("\n-- compile+run microbenchmark (checks that the kernel compiler is alive) --\n");
    cl_int err = 0;
    const char *opts = "";
    double t0 = now_ms();
    cl_program prog = clCreateProgramWithSource(ctx, 1, &src, NULL, &err);
    if (!prog || err) { printf("  clCreateProgramWithSource failed: %d\n", err); return; }
    err = clBuildProgram(prog, 1, &dev, opts, NULL, NULL);
    double t1 = now_ms();
    if (err != CL_SUCCESS) {
        char log[8192] = {0};
        clGetProgramBuildInfo(prog, dev, CL_PROGRAM_BUILD_LOG, sizeof(log) - 1, log, NULL);
        printf("  BUILD FAILED (%d) after %.0f ms\n  --- build log ---\n%s\n", err, t1 - t0, log);
        clReleaseProgram(prog);
        return;
    }
    printf("  build ok in %.0f ms (options: '%s')\n", t1 - t0, opts);

    cl_kernel k = clCreateKernel(prog, "burn", &err);
    if (err) { printf("  clCreateKernel failed %d\n", err); clReleaseProgram(prog); return; }

    size_t n = 1u << 20; /* 1M float4 = 16 MiB */
    size_t bytes = n * sizeof(cl_float4);
    void *ha = _aligned_malloc(bytes, 64), *ho = _aligned_malloc(bytes, 64);
    for (size_t i = 0; i < n; ++i) ((float *)ha)[i * 4 + 0] = 1.0f;
    cl_mem ba = clCreateBuffer(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, bytes, ha, &err);
    cl_mem bo = clCreateBuffer(ctx, CL_MEM_WRITE_ONLY, bytes, NULL, &err);
    int iters = 64;
    clSetKernelArg(k, 0, sizeof(ba), &ba);
    clSetKernelArg(k, 1, sizeof(bo), &bo);
    clSetKernelArg(k, 2, sizeof(iters), &iters);

    size_t global = n, local = 256;
    clEnqueueNDRangeKernel(q, k, 1, NULL, &global, &local, 0, NULL, NULL);
    clFinish(q);
    printf("  warmup done\n");

    int reps = 10;
    t0 = now_ms();
    for (int r = 0; r < reps; ++r)
        clEnqueueNDRangeKernel(q, k, 1, NULL, &global, &local, 0, NULL, NULL);
    clFinish(q);
    double t1b = now_ms();
    double ms = (t1b - t0) / reps;
    /* 64 fma per lane * 4 lanes per float4 * n */
    double flops = (double)n * 4.0 * (double)iters * 2.0;
    printf("  %.3f ms/kernel  ->  %.1f GFLOP/s (fp32, fma)\n", ms, flops / (ms * 1e6));

    clReleaseMemObject(ba); clReleaseMemObject(bo);
    clReleaseKernel(k); clReleaseProgram(prog);
}

int main(int argc, char **argv)
{
    const char *paths[] = {
        "C:\\Windows\\System32\\amdocl64.dll",
        "C:\\Windows\\System32\\DriverStore\\FileRepository\\amdocl.inf_amd64_5fda89f051c7bb83\\amdocl64.dll",
        argc > 1 ? argv[1] : "",
    };
    HMODULE h = NULL;
    for (int i = 0; i < 3; ++i) {
        if (!paths[i] || !paths[i][0]) continue;
        h = LoadLibraryA(paths[i]);
        printf("LoadLibrary(\"%s\") -> %s\n", paths[i], h ? "OK" : "fail");
        if (h) break;
    }
    if (!h) { printf("OpenCL runtime not loadable\n"); return 1; }

    cl_int (*pPlatforms)(cl_uint, cl_platform_id *, cl_uint *) = (void *)GetProcAddress(h, "clGetPlatformIDs");
    cl_int (*pDevices)(cl_platform_id, cl_device_type, cl_uint, cl_device_id *, cl_uint *) = (void *)GetProcAddress(h, "clGetDeviceIDs");
    cl_int (*pPlatInfo)(cl_platform_id, cl_platform_info, size_t, void *, size_t *) = (void *)GetProcAddress(h, "clGetPlatformInfo");
    cl_context (*pCtx)(const cl_context_properties *, cl_uint, const cl_device_id *, void *, void *, cl_int *) = (void *)GetProcAddress(h, "clCreateContext");
    cl_command_queue (*pQueue)(cl_context, cl_device_id, cl_command_queue_properties, cl_int *) = (void *)GetProcAddress(h, "clCreateCommandQueue");
    if (!pPlatforms || !pDevices) { printf("missing core symbols\n"); return 1; }

    cl_platform_id plats[8]; cl_uint np = 0;
    if (pPlatforms(8, plats, &np) != CL_SUCCESS || np == 0) { printf("no platforms\n"); return 1; }
    printf("\nplatforms: %u\n", np);
    for (cl_uint i = 0; i < np; ++i) {
        char buf[1024];
        pPlatInfo(plats[i], CL_PLATFORM_NAME, sizeof(buf), buf, NULL);
        printf("\n[%u] platform name     : %s\n", i, buf);
        pPlatInfo(plats[i], CL_PLATFORM_VERSION, sizeof(buf), buf, NULL);
        printf("    platform version    : %s\n", buf);
        pPlatInfo(plats[i], CL_PLATFORM_VENDOR, sizeof(buf), buf, NULL);
        printf("    platform vendor     : %s\n", buf);
        pPlatInfo(plats[i], CL_PLATFORM_EXTENSIONS, sizeof(buf), buf, NULL);
        printf("    platform extensions : %s\n", buf);

        cl_device_id devs[8]; cl_uint nd = 0;
        if (pDevices(plats[i], CL_DEVICE_TYPE_ALL, 8, devs, &nd) != CL_SUCCESS) continue;
        printf("    devices: %u\n", nd);
        for (cl_uint j = 0; j < nd; ++j) {
            printf("\n  --- device %u ---\n", j);
            print_dev_info(devs[j]);
            if (pCtx && pQueue && argc > 1 && !strcmp(argv[1], "--bench")) {
                cl_int err = 0;
                cl_context ctx = pCtx(NULL, 1, &devs[j], NULL, NULL, &err);
                if (ctx) {
                    cl_command_queue q = pQueue(ctx, devs[j], 0, &err);
                    if (q) { bench(ctx, devs[j], q); clReleaseCommandQueue(q); }
                    clReleaseContext(ctx);
                }
            }
        }
    }
    return 0;
}
