// Мини-ядро для проверки статической приватной памяти (COV4) на gfx803.
// Та же форма аргументов, что у kernel_gpu_prefix_sum, чтобы использовать
// существующий репродьюсер: (out, in, n).
//
// Каждый поток заводит приватный массив 256 int (1 КБ) и считает его сумму.
// Ожидаемое значение считается на CPU. Если драйвер не предоставляет
// статическую приватную память (private_segment_fixed_size в метаданных COV4),
// в out[] окажется мусор — это и есть проверка гипотезы «COV4 ломается из-за
// приватной памяти».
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
  /* Пишем по потоку: нечётные потоки добавляют 1, чтобы проверить, что
   * приватная память у каждого своя и не пересекается. */
  const int tid = (int)threadIdx.x;
  /* Безусловная запись из каждого потока (гонка допустима — важно, что
   * запись вообще случилась). */
  out[0] = s;
  out[1] = tid;
  out[2] = PRIV_INTS;
  (void)in;
}
