// Mini kernel for bisection: same argument shape as kernel_gpu_prefix_sum
// (two device pointers + int), but with no Cycles dependencies. It is here so we
// can test on a 1.5-second reproducer whether the driver crash depends on the
// code object version (COV4 vs COV5) or on the argument shape.
extern "C" __device__ unsigned long __ockl_get_local_size(unsigned int);

extern "C" __global__ void kernel_gpu_prefix_sum(int *counter, int *prefix_sum,
                                                 int num_values)
{
  /* A branch the compiler cannot drop but which never runs: it forces the kernel to
   * actually use __ockl_get_local_size, and so to get hidden_group_size_x in the
   * kernarg (like the real Cycles kernels do). This is how we check whether the
   * driver crashes on the hidden arguments specifically. */
  if (num_values < 0) {
    counter[0] = (int)__ockl_get_local_size(0);
  }
  int offset = 0;
  for (int i = 0; i < num_values; i++) {
    const int c = counter[i];
    prefix_sum[i] = offset;
    counter[i] = 0;
    offset += c;
  }
}
