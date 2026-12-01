// Тест OCML (device-libs) на gfx803: вызываем математику, которую использует Cycles.
// Если такой модуль грузится, но при запуске роняет процесс — виноват код из device-libs.

#define __global__ __attribute__((global))
#define __device__ __attribute__((device))

extern "C" __global__ void k(float *out)
{
  float x = 0.5f;
  out[0] = expf(x) + powf(x, 2.0f) + sinf(x);  /* ≈ 2.378 */
}
