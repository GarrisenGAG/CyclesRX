/* Заглушка hip_fp16.h для device-компиляции Cycles через clang 17.
 *
 * Зачем: настоящий hip_fp16.h из ROCm 5.7 тянет <algorithm> из хостового STL,
 * который MSVC (14.52) отказывается компилировать старым clang'ом
 * (error STL1000: expected Clang 22 or newer). Ядра Cycles полуточностью
 * (__half) не пользуются вообще — поэтому полноценный hip_fp16 не нужен.
 *
 * Подключается ПЕРВЫМ (-I tools/hip-shim раньше -I .../hip-src/include),
 * поэтому перекрывает настоящий заголовок.
 */
#pragma once
