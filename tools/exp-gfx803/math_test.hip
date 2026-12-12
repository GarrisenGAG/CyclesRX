// OCML test (device libs) on gfx803: calls the math Cycles uses.
// If such a module loads but takes the process down on launch, the device libs are to blame.

#define __global__ __attribute__((global))
#define __device__ __attribute__((device))

extern "C" __global__ void k(float *out)
{
  float x = 0.5f;
  out[0] = expf(x) + powf(x, 2.0f) + sinf(x);  /* ≈ 2.378 */
}
