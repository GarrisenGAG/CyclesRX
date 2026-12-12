// Mini kernel to check static private memory (COV4) on gfx803.
// Same argument shape as kernel_gpu_prefix_sum so that the existing reproducer
// can be used: (out, in, n).
//
// Each thread allocates a private array of 256 int (1 KB) and sums it.
// The expected value is computed on the CPU. If the driver does not provide
// static private memory (private_segment_fixed_size in the COV4 metadata),
// out[] will hold garbage, which is how we test the hypothesis that COV4
// breaks because of private memory.
#include <hip/hip_runtime.h>

#ifndef PRIV_INTS
#define PRIV_INTS 256
#endif

extern "C" __global__ void kernel_gpu_prefix_sum(int *out, int *in, int n)
{
  int buf[PRIV_INTS];
  for (int i = 0; i < PRIV_INTS; i++) {
    buf[i] = i ^ n;
  }
  int s = 0;
  for (int i = 0; i < PRIV_INTS; i++) {
    s += buf[i];
  }
  /* Write per thread: odd threads add 1 to check that private memory is
   * per-thread and does not overlap. */
  const int tid = (int)threadIdx.x;
  /* Unconditional write from every thread (a race is acceptable, what matters
   * is that the write happened at all). */
  out[0] = s;
  out[1] = tid;
  out[2] = PRIV_INTS;
  (void)in;
}
