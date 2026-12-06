// Мини-ядро для бисекции: та же форма аргументов, что у kernel_gpu_prefix_sum
// (два device-указателя + int), но без зависимостей Cycles. Нужно, чтобы
// проверить на 1.5-секундном репродьюсере: зависит ли падение драйвера от
// версии код-объекта (COV4 против COV5) и от формы аргументов.
extern "C" __device__ __attribute__((const)) unsigned long
__ockl_get_local_size(unsigned int);

extern "C" __global__ void kernel_gpu_prefix_sum(int *counter, int *prefix_sum,
                                                 int num_values)
{
  /* Обращение к __ockl_get_local_size заставляет компилятор добавить в kernarg
   * hidden_group_size_x — ровно те hidden-аргументы, которые есть у настоящего
   * ядра Cycles. Нужно, чтобы проверить, в них ли причина падения. */
  const int gid = (int)__ockl_get_local_size(0); /* builtins не используем: для теста запуска это не важно */
  (void)gid;
  int offset = 0;
  for (int i = 0; i < num_values; i++) {
    const int c = counter[i];
    prefix_sum[i] = offset;
    counter[i] = 0;
    offset += c;
  }
}
