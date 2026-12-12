/* Shared "neutral" struct for device properties.
 *
 * HIP 5 and HIP 6 lay out hipDeviceProp_t very differently (in HIP 6 uuid/luid come
 * first and some fields are renamed), so the buffer cannot be handed over as is.
 * Two separate .c files (props5_tu.c / props6_tu.c) read and write their own layout,
 * and they exchange data through this struct.
 *
 * The field names here are the "canonical" ones (as in HIP 6). Each TU maps them onto
 * the actual field names of its own version.
 */
#pragma once

#define RX_ARCH_NAME_MAX 256
#define RX_DEV_NAME_MAX 256
#define RX_MAX_DIMS 3

typedef struct rx_props {
  char name[RX_DEV_NAME_MAX];
  char gcn_arch_name[RX_ARCH_NAME_MAX];

  int major;
  int minor;

  long long total_global_mem;
  long long shared_mem_per_block;
  int regs_per_block;
  int warp_size;
  int max_threads_per_block;
  int max_threads_dim[RX_MAX_DIMS];
  int max_grid_size[RX_MAX_DIMS];
  int clock_rate;
  int memory_clock_rate;
  int memory_bus_width;
  long long total_const_mem;
  int multi_processor_count;
  int l2_cache_size;
  int max_threads_per_multiprocessor;
  int compute_mode;
  int clock_instruction_rate;

  int concurrent_kernels;
  int device_overlap;
  int async_engine_count;
  int unified_addressing;

  int pci_domain;
  int pci_bus;
  int pci_device;

  long long max_shared_mem_per_mp;
  long long shared_mem_per_multiprocessor;
  int regs_per_multiprocessor;
  int max_blocks_per_multi_processor;

  int is_multi_gpu_board;
  int multi_gpu_board_group_id;
  int integrated;

  int can_map_host_memory;
  int can_use_host_pointer_for_registered_mem;
  int host_native_atomic_supported;

  long long mem_pitch;
  long long texture_alignment;
  long long texture_pitch_alignment;
  long long surface_alignment;

  int kernel_exec_timeout;
  int ecc_enabled;
  int tcc_driver;

  int managed_memory;
  int pageable_memory_access;
  int concurrent_managed_access;
  int direct_managed_mem_access_from_host;
  int pageable_memory_access_uses_host_page_tables;

  int cooperative_launch;
  int cooperative_multi_device_launch;
  int compute_preemption_supported;
  int stream_priorities_supported;
  int global_l1_cache_supported;
  int local_l1_cache_supported;
  int single_to_double_precision_perf_ratio;

  int is_large_bar;
  int asic_revision;
  int persisting_l2_cache_max_size;
} rx_props;
