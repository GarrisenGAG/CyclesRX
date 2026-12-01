/* Заглушка hip/hip_version.h — в ROCm он генерируется CMake при сборке.
 * Нам нужны только макросы версии, которые проверяют заголовки HIP.
 * Версия выбрана 5.7.1 — под неё взят HIP-рантайм драйвера и device-libs.
 */
#pragma once

#define HIP_VERSION_MAJOR 5
#define HIP_VERSION_MINOR 7
#define HIP_VERSION_PATCH 31541
#define HIP_VERSION (HIP_VERSION_MAJOR * 10000000 + HIP_VERSION_MINOR * 100000 + HIP_VERSION_PATCH)
#define HIP_VERSION_STRING "5.7.31541"
