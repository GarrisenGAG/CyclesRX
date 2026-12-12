// Test kernel for loading a gfx803 code object through the driver HIP runtime.
// Built with standalone clang in HIP mode without headers (-nogpuinc), so no ROCm SDK is pulled in.
//
//   clang++ -x hip --offload-arch=gfx803 --cuda-device-only -nogpuinc -nogpulib -O3 -c hello.hip -o hello.hsaco
//
// No builtin variables (threadIdx and the like), they need device libs and headers.
// The kernel writes 42.0f through the pointer. That is enough to check
// "load module, launch, copy the result back".

#define __global__ __attribute__((global))
#define __device__ __attribute__((device))

extern "C" __global__ void k(float *out)
{
  out[0] = 42.0f;
}
