/* <math.h> stub for device compilation of amdgcn.
 *
  * Why: the stock UCRT math.h declares host __cosf/__expf/... that
  * clash with the device overloads from HIP. We need the device versions, declared
  * in hip/amd_detail/amd_math_functions.h, which hip_runtime.h includes.
 */
#pragma once
