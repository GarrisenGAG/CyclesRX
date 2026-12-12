/* Writes hipDeviceProp_t in the HIP 6.x layout (what Blender 5.x compiles against).
 * Compiles ONLY with hipew6.h. */
#include <stddef.h>
#include <string.h>

/* Without WITH_HIP_SDK_5, hipew.h pulls in hipew6.h, the HIP 6.x layout that
 * Cycles in Blender 5.x was built against. */
#include "hipew.h"
#include "rx_props.h"

size_t rx6_props_size(void)
{
  return sizeof(hipDeviceProp_t);
}

void rx6_props_write(void *props, const rx_props *in)
{
  hipDeviceProp_t *p = (hipDeviceProp_t *)props;
  memset(p, 0, sizeof(*p));

  memcpy(p->name, in->name, sizeof(p->name));
  memcpy(p->gcnArchName, in->gcn_arch_name, sizeof(p->gcnArchName));

  p->major = in->major;
  p->minor = in->minor;

  p->totalGlobalMem = (size_t)in->total_global_mem;
  p->sharedMemPerBlock = (size_t)in->shared_mem_per_block;
  p->regsPerBlock = in->regs_per_block;
  p->warpSize = in->warp_size;
  p->maxThreadsPerBlock = in->max_threads_per_block;
  for (int i = 0; i < RX_MAX_DIMS; i++) {
    p->maxThreadsDim[i] = in->max_threads_dim[i];
    p->maxGridSize[i] = in->max_grid_size[i];
  }
  p->clockRate = in->clock_rate;
  p->memoryClockRate = in->memory_clock_rate;
  p->memoryBusWidth = in->memory_bus_width;
  p->totalConstMem = (size_t)in->total_const_mem;
  p->multiProcessorCount = in->multi_processor_count;
  p->l2CacheSize = in->l2_cache_size;
  p->maxThreadsPerMultiProcessor = in->max_threads_per_multiprocessor;
  p->computeMode = in->compute_mode;
  p->clockInstructionRate = in->clock_instruction_rate;

  p->concurrentKernels = in->concurrent_kernels;
  p->deviceOverlap = in->device_overlap;
  p->asyncEngineCount = in->async_engine_count;
  p->unifiedAddressing = in->unified_addressing;

  p->pciDomainID = in->pci_domain;
  p->pciBusID = in->pci_bus;
  p->pciDeviceID = in->pci_device;

  p->maxSharedMemoryPerMultiProcessor = (size_t)in->max_shared_mem_per_mp;
  p->sharedMemPerMultiprocessor = (size_t)in->shared_mem_per_multiprocessor;
  p->regsPerMultiprocessor = in->regs_per_multiprocessor;
  p->maxBlocksPerMultiProcessor = in->max_blocks_per_multi_processor;

  p->isMultiGpuBoard = in->is_multi_gpu_board;
  p->multiGpuBoardGroupID = in->multi_gpu_board_group_id;
  p->integrated = in->integrated;

  p->canMapHostMemory = in->can_map_host_memory;
  p->canUseHostPointerForRegisteredMem = in->can_use_host_pointer_for_registered_mem;
  p->hostNativeAtomicSupported = in->host_native_atomic_supported;

  p->memPitch = (size_t)in->mem_pitch;
  p->textureAlignment = (size_t)in->texture_alignment;
  p->texturePitchAlignment = (size_t)in->texture_pitch_alignment;
  p->surfaceAlignment = (size_t)in->surface_alignment;

  p->kernelExecTimeoutEnabled = in->kernel_exec_timeout;
  p->ECCEnabled = in->ecc_enabled;
  p->tccDriver = in->tcc_driver;

  p->managedMemory = in->managed_memory;
  p->pageableMemoryAccess = in->pageable_memory_access;
  p->concurrentManagedAccess = in->concurrent_managed_access;
  p->directManagedMemAccessFromHost = in->direct_managed_mem_access_from_host;
  p->pageableMemoryAccessUsesHostPageTables = in->pageable_memory_access_uses_host_page_tables;

  p->cooperativeLaunch = in->cooperative_launch;
  p->cooperativeMultiDeviceLaunch = in->cooperative_multi_device_launch;
  p->computePreemptionSupported = in->compute_preemption_supported;
  p->streamPrioritiesSupported = in->stream_priorities_supported;
  p->globalL1CacheSupported = in->global_l1_cache_supported;
  p->localL1CacheSupported = in->local_l1_cache_supported;
  p->singleToDoublePrecisionPerfRatio = in->single_to_double_precision_perf_ratio;

  p->isLargeBar = in->is_large_bar;
  p->asicRevision = in->asic_revision;
  p->persistingL2CacheMaxSize = in->persisting_l2_cache_max_size;
}
