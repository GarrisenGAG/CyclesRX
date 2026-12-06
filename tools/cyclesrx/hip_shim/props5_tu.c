/* Чтение раскладки hipDeviceProp_t версии HIP 5.x (драйверный amdhip64.dll 5.7).
 * Этот TU компилируется ТОЛЬКО с hipew5.h, чтобы имена/смещения полей были
 * именно те, что ожидает реальный рантайм. */
#include <stddef.h>
#include <string.h>

/* hipew.h сам подтягивает hipew5.h при WITH_HIP_SDK_5 — это и есть раскладка
 * HIP 5.x, которую ожидает драйверный amdhip64.dll 5.7. */
#define WITH_HIP_SDK_5 1
#include "hipew.h"
#include "rx_props.h"

size_t rx5_props_size(void)
{
  return sizeof(hipDeviceProp_t);
}

void rx5_props_read(const void *props, rx_props *out)
{
  const hipDeviceProp_t *p = (const hipDeviceProp_t *)props;
  memset(out, 0, sizeof(*out));

  memcpy(out->name, p->name, sizeof(p->name));
  memcpy(out->gcn_arch_name, p->gcnArchName, sizeof(p->gcnArchName));

  out->major = p->major;
  out->minor = p->minor;

  out->total_global_mem = (long long)p->totalGlobalMem;
  out->shared_mem_per_block = (long long)p->sharedMemPerBlock;
  out->regs_per_block = p->regsPerBlock;
  out->warp_size = p->warpSize;
  out->max_threads_per_block = p->maxThreadsPerBlock;
  for (int i = 0; i < RX_MAX_DIMS; i++) {
    out->max_threads_dim[i] = p->maxThreadsDim[i];
    out->max_grid_size[i] = p->maxGridSize[i];
  }
  out->clock_rate = p->clockRate;
  out->memory_clock_rate = p->memoryClockRate;
  out->memory_bus_width = p->memoryBusWidth;
  out->total_const_mem = (long long)p->totalConstMem;
  out->multi_processor_count = p->multiProcessorCount;
  out->l2_cache_size = p->l2CacheSize;
  out->max_threads_per_multiprocessor = p->maxThreadsPerMultiProcessor;
  out->compute_mode = p->computeMode;
  out->clock_instruction_rate = p->clockInstructionRate;

  out->concurrent_kernels = p->concurrentKernels;
  out->device_overlap = 0;
  out->async_engine_count = 0;
  out->unified_addressing = 0;

  out->pci_domain = p->pciDomainID;
  out->pci_bus = p->pciBusID;
  out->pci_device = p->pciDeviceID;

  out->max_shared_mem_per_mp = (long long)p->maxSharedMemoryPerMultiProcessor;
  out->shared_mem_per_multiprocessor = (long long)p->maxSharedMemoryPerMultiProcessor;
  out->regs_per_multiprocessor = 0;
  out->max_blocks_per_multi_processor = 0;

  out->is_multi_gpu_board = p->isMultiGpuBoard;
  out->multi_gpu_board_group_id = 0;
  out->integrated = p->integrated;

  out->can_map_host_memory = p->canMapHostMemory;
  out->can_use_host_pointer_for_registered_mem = 0;
  out->host_native_atomic_supported = 0;

  out->mem_pitch = (long long)p->memPitch;
  out->texture_alignment = (long long)p->textureAlignment;
  out->texture_pitch_alignment = (long long)p->texturePitchAlignment;
  out->surface_alignment = 0;

  out->kernel_exec_timeout = p->kernelExecTimeoutEnabled;
  out->ecc_enabled = p->ECCEnabled;
  out->tcc_driver = p->tccDriver;

  out->managed_memory = p->managedMemory;
  out->pageable_memory_access = p->pageableMemoryAccess;
  out->concurrent_managed_access = p->concurrentManagedAccess;
  out->direct_managed_mem_access_from_host = p->directManagedMemAccessFromHost;
  out->pageable_memory_access_uses_host_page_tables = p->pageableMemoryAccessUsesHostPageTables;

  out->cooperative_launch = p->cooperativeLaunch;
  out->cooperative_multi_device_launch = p->cooperativeMultiDeviceLaunch;
  out->compute_preemption_supported = 0;
  out->stream_priorities_supported = 0;
  out->global_l1_cache_supported = 0;
  out->local_l1_cache_supported = 0;
  out->single_to_double_precision_perf_ratio = 0;

  out->is_large_bar = p->isLargeBar;
  out->asic_revision = p->asicRevision;
  out->persisting_l2_cache_max_size = 0;
}
