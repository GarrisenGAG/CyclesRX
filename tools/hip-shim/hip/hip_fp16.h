/* Stub hip_fp16.h for compiling Cycles device code with clang 17.
 *
 * Why: the real hip_fp16.h from ROCm 5.7 pulls <algorithm> from the host STL, and MSVC
 * (14.52) refuses to compile that with an older clang (error STL1000: expected Clang 22
 * or newer). Cycles kernels do not touch half precision (__half) at all, so we do not
 * need the full hip_fp16.
 *
 * Included FIRST (-I tools/hip-shim comes before -I .../hip-src/include), so it
 * shadows the real header.
 */
#pragma once
