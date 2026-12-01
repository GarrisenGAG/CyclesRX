/* Заглушка <math.h> для device-компиляции amdgcn.
 *
 * Зачем: стандартный UCRT math.h объявляет хостовые __cosf/__expf/... которые
 * конфликтуют с device-оверлоадами из HIP. Нам нужны device-версии (они объявлены
 * в hip/amd_detail/amd_math_functions.h, который подключает hip_runtime.h).
 */
#pragma once
