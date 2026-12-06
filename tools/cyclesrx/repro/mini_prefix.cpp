// Мини-ядро для бисекции: та же форма аргументов, что у kernel_gpu_prefix_sum
// (два device-указателя + int), но без зависимостей Cycles. Нужно, чтобы
// проверить на 1.5-секундном репродьюсере: зависит ли падение драйвера от
// версии код-объекта (COV4 против COV5) и от формы аргументов.
extern "C" __device__ unsigned long __ockl_get_local_size(unsigned int);

extern "C" __global__ void kernel_gpu_prefix_sum(int *counter, int *prefix_sum,
                                                 int num_values)
{
  /* Ветка, которую компилятор не может выбросить, но которая не исполняется:
   * заставляет ядро реально использовать __ockl_get_local_size, а значит
   * получить hidden_group_size_x в kernarg (как у настоящих ядер Cycles).
   * Нужно, чтобы проверить: падает ли драйвер именно на hidden-аргументах. */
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
