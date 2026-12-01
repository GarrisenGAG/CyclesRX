// Тестовое ядро для проверки загрузки gfx803 код-объекта драйверным HIP-рантаймом.
// Компилируется standalone clang в режиме HIP без хидеров (-nogpuinc), чтобы не тянуть ROCm SDK.
//
//   clang++ -x hip --offload-arch=gfx803 --cuda-device-only -nogpuinc -nogpulib -O3 -c hello.hip -o hello.hsaco
//
// Никаких builtin-переменных (threadIdx и т.п.) не используем — они требуют device-libs/хидеров.
// Задача ядра: записать 42.0f по указателю. Этого достаточно, чтобы проверить
// «загрузка модуля + запуск + копирование результата».

#define __global__ __attribute__((global))
#define __device__ __attribute__((device))

extern "C" __global__ void k(float *out)
{
  out[0] = 42.0f;
}
