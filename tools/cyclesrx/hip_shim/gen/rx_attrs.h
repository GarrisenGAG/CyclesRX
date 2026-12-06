/* Сгенерировано gen_shim.py — не править вручную. */
#pragma once

#define RX6_ATTR_EccEnabled 0
#define RX6_ATTR_AccessPolicyMaxWindowSize 1
#define RX6_ATTR_AsyncEngineCount 2
#define RX6_ATTR_CanMapHostMemory 3
#define RX6_ATTR_CanUseHostPointerForRegisteredMem 4
#define RX6_ATTR_ClockRate 5
#define RX6_ATTR_ComputeMode 6
#define RX6_ATTR_ComputePreemptionSupported 7
#define RX6_ATTR_ConcurrentKernels 8
#define RX6_ATTR_ConcurrentManagedAccess 9
#define RX6_ATTR_CooperativeLaunch 10
#define RX6_ATTR_CooperativeMultiDeviceLaunch 11
#define RX6_ATTR_DeviceOverlap 12
#define RX6_ATTR_DirectManagedMemAccessFromHost 13
#define RX6_ATTR_GlobalL1CacheSupported 14
#define RX6_ATTR_HostNativeAtomicSupported 15
#define RX6_ATTR_Integrated 16
#define RX6_ATTR_IsMultiGpuBoard 17
#define RX6_ATTR_KernelExecTimeout 18
#define RX6_ATTR_L2CacheSize 19
#define RX6_ATTR_LocalL1CacheSupported 20
#define RX6_ATTR_Luid 21
#define RX6_ATTR_LuidDeviceNodeMask 22
#define RX6_ATTR_ComputeCapabilityMajor 23
#define RX6_ATTR_ManagedMemory 24
#define RX6_ATTR_MaxBlocksPerMultiProcessor 25
#define RX6_ATTR_MaxBlockDimX 26
#define RX6_ATTR_MaxBlockDimY 27
#define RX6_ATTR_MaxBlockDimZ 28
#define RX6_ATTR_MaxGridDimX 29
#define RX6_ATTR_MaxGridDimY 30
#define RX6_ATTR_MaxGridDimZ 31
#define RX6_ATTR_MaxSurface1D 32
#define RX6_ATTR_MaxSurface1DLayered 33
#define RX6_ATTR_MaxSurface2D 34
#define RX6_ATTR_MaxSurface2DLayered 35
#define RX6_ATTR_MaxSurface3D 36
#define RX6_ATTR_MaxSurfaceCubemap 37
#define RX6_ATTR_MaxSurfaceCubemapLayered 38
#define RX6_ATTR_MaxTexture1DWidth 39
#define RX6_ATTR_MaxTexture1DLayered 40
#define RX6_ATTR_MaxTexture1DLinear 41
#define RX6_ATTR_MaxTexture1DMipmap 42
#define RX6_ATTR_MaxTexture2DWidth 43
#define RX6_ATTR_MaxTexture2DHeight 44
#define RX6_ATTR_MaxTexture2DGather 45
#define RX6_ATTR_MaxTexture2DLayered 46
#define RX6_ATTR_MaxTexture2DLinear 47
#define RX6_ATTR_MaxTexture2DMipmap 48
#define RX6_ATTR_MaxTexture3DWidth 49
#define RX6_ATTR_MaxTexture3DHeight 50
#define RX6_ATTR_MaxTexture3DDepth 51
#define RX6_ATTR_MaxTexture3DAlt 52
#define RX6_ATTR_MaxTextureCubemap 53
#define RX6_ATTR_MaxTextureCubemapLayered 54
#define RX6_ATTR_MaxThreadsDim 55
#define RX6_ATTR_MaxThreadsPerBlock 56
#define RX6_ATTR_MaxThreadsPerMultiProcessor 57
#define RX6_ATTR_MaxPitch 58
#define RX6_ATTR_MemoryBusWidth 59
#define RX6_ATTR_MemoryClockRate 60
#define RX6_ATTR_ComputeCapabilityMinor 61
#define RX6_ATTR_MultiGpuBoardGroupID 62
#define RX6_ATTR_MultiprocessorCount 63
#define RX6_ATTR_Unused1 64
#define RX6_ATTR_PageableMemoryAccess 65
#define RX6_ATTR_PageableMemoryAccessUsesHostPageTables 66
#define RX6_ATTR_PciBusId 67
#define RX6_ATTR_PciDeviceId 68
#define RX6_ATTR_PciDomainID 69
#define RX6_ATTR_PersistingL2CacheMaxSize 70
#define RX6_ATTR_MaxRegistersPerBlock 71
#define RX6_ATTR_MaxRegistersPerMultiprocessor 72
#define RX6_ATTR_ReservedSharedMemPerBlock 73
#define RX6_ATTR_MaxSharedMemoryPerBlock 74
#define RX6_ATTR_SharedMemPerBlockOptin 75
#define RX6_ATTR_SharedMemPerMultiprocessor 76
#define RX6_ATTR_SingleToDoublePrecisionPerfRatio 77
#define RX6_ATTR_StreamPrioritiesSupported 78
#define RX6_ATTR_SurfaceAlignment 79
#define RX6_ATTR_TccDriver 80
#define RX6_ATTR_TextureAlignment 81
#define RX6_ATTR_TexturePitchAlignment 82
#define RX6_ATTR_TotalConstantMemory 83
#define RX6_ATTR_TotalGlobalMem 84
#define RX6_ATTR_UnifiedAddressing 85
#define RX6_ATTR_Unused2 86
#define RX6_ATTR_WarpSize 87
#define RX6_ATTR_MemoryPoolsSupported 88
#define RX6_ATTR_VirtualMemoryManagementSupported 89
#define RX6_ATTR_HostRegisterSupported 90
#define RX6_ATTR_MemoryPoolSupportedHandleTypes 91
#define RX6_ATTR_ClockInstructionRate 10000
#define RX6_ATTR_Unused3 10001
#define RX6_ATTR_MaxSharedMemoryPerMultiprocessor 10002
#define RX6_ATTR_Unused4 10003
#define RX6_ATTR_Unused5 10004
#define RX6_ATTR_HdpMemFlushCntl 10005
#define RX6_ATTR_HdpRegFlushCntl 10006
#define RX6_ATTR_CooperativeMultiDeviceUnmatchedFunc 10007
#define RX6_ATTR_CooperativeMultiDeviceUnmatchedGridDim 10008
#define RX6_ATTR_CooperativeMultiDeviceUnmatchedBlockDim 10009
#define RX6_ATTR_CooperativeMultiDeviceUnmatchedSharedMem 10010
#define RX6_ATTR_IsLargeBar 10011
#define RX6_ATTR_AsicRevision 10012
#define RX6_ATTR_CanUseStreamWaitValue 10013
#define RX6_ATTR_ 20001

static int rx5_attr_value(int attr6)
{
  switch (attr6) {
  case 0: return 0;
  case 1: return 1;
  case 2: return 2;
  case 3: return 3;
  case 4: return 4;
  case 5: return 5;
  case 6: return 6;
  case 7: return 7;
  case 8: return 8;
  case 9: return 9;
  case 10: return 10;
  case 11: return 11;
  case 12: return 12;
  case 13: return 13;
  case 14: return 14;
  case 15: return 15;
  case 16: return 16;
  case 17: return 17;
  case 18: return 18;
  case 19: return 19;
  case 20: return 20;
  case 21: return 21;
  case 22: return 22;
  case 23: return 23;
  case 24: return 24;
  case 25: return 25;
  case 26: return 26;
  case 27: return 27;
  case 28: return 28;
  case 29: return 29;
  case 30: return 30;
  case 31: return 31;
  case 32: return 32;
  case 33: return 33;
  case 34: return 34;
  case 35: return 35;
  case 36: return 36;
  case 37: return 37;
  case 38: return 38;
  case 39: return 39;
  case 40: return 40;
  case 41: return 41;
  case 42: return 42;
  case 43: return 43;
  case 44: return 44;
  case 45: return 45;
  case 46: return 46;
  case 47: return 47;
  case 48: return 48;
  case 49: return 49;
  case 50: return 50;
  case 51: return 51;
  case 52: return 52;
  case 53: return 53;
  case 54: return 54;
  case 55: return 55;
  case 56: return 56;
  case 57: return 57;
  case 58: return 58;
  case 59: return 59;
  case 60: return 60;
  case 61: return 61;
  case 62: return 62;
  case 63: return 63;
  case 64: return -1;
  case 65: return 65;
  case 66: return 66;
  case 67: return 67;
  case 68: return 68;
  case 69: return 69;
  case 70: return 70;
  case 71: return 71;
  case 72: return 72;
  case 73: return 73;
  case 74: return 74;
  case 75: return 75;
  case 76: return 76;
  case 77: return 77;
  case 78: return 78;
  case 79: return 79;
  case 80: return 80;
  case 81: return 81;
  case 82: return 82;
  case 83: return 83;
  case 84: return 84;
  case 85: return 85;
  case 86: return -1;
  case 87: return 87;
  case 88: return -1;
  case 89: return -1;
  case 90: return -1;
  case 91: return -1;
  case 10000: return 10000;
  case 10001: return -1;
  case 10002: return 10002;
  case 10003: return -1;
  case 10004: return -1;
  case 10005: return 10005;
  case 10006: return 10006;
  case 10007: return 10007;
  case 10008: return 10008;
  case 10009: return 10009;
  case 10010: return 10010;
  case 10011: return 10011;
  case 10012: return 10012;
  case 10013: return 10013;
  case 20001: return 20001;
  default: return -1;
  }
}

static const char *rx6_attr_name(int attr6)
{
  switch (attr6) {
  case 0: return "hipDeviceAttributeEccEnabled";
  case 1: return "hipDeviceAttributeAccessPolicyMaxWindowSize";
  case 2: return "hipDeviceAttributeAsyncEngineCount";
  case 3: return "hipDeviceAttributeCanMapHostMemory";
  case 4: return "hipDeviceAttributeCanUseHostPointerForRegisteredMem";
  case 5: return "hipDeviceAttributeClockRate";
  case 6: return "hipDeviceAttributeComputeMode";
  case 7: return "hipDeviceAttributeComputePreemptionSupported";
  case 8: return "hipDeviceAttributeConcurrentKernels";
  case 9: return "hipDeviceAttributeConcurrentManagedAccess";
  case 10: return "hipDeviceAttributeCooperativeLaunch";
  case 11: return "hipDeviceAttributeCooperativeMultiDeviceLaunch";
  case 12: return "hipDeviceAttributeDeviceOverlap";
  case 13: return "hipDeviceAttributeDirectManagedMemAccessFromHost";
  case 14: return "hipDeviceAttributeGlobalL1CacheSupported";
  case 15: return "hipDeviceAttributeHostNativeAtomicSupported";
  case 16: return "hipDeviceAttributeIntegrated";
  case 17: return "hipDeviceAttributeIsMultiGpuBoard";
  case 18: return "hipDeviceAttributeKernelExecTimeout";
  case 19: return "hipDeviceAttributeL2CacheSize";
  case 20: return "hipDeviceAttributeLocalL1CacheSupported";
  case 21: return "hipDeviceAttributeLuid";
  case 22: return "hipDeviceAttributeLuidDeviceNodeMask";
  case 23: return "hipDeviceAttributeComputeCapabilityMajor";
  case 24: return "hipDeviceAttributeManagedMemory";
  case 25: return "hipDeviceAttributeMaxBlocksPerMultiProcessor";
  case 26: return "hipDeviceAttributeMaxBlockDimX";
  case 27: return "hipDeviceAttributeMaxBlockDimY";
  case 28: return "hipDeviceAttributeMaxBlockDimZ";
  case 29: return "hipDeviceAttributeMaxGridDimX";
  case 30: return "hipDeviceAttributeMaxGridDimY";
  case 31: return "hipDeviceAttributeMaxGridDimZ";
  case 32: return "hipDeviceAttributeMaxSurface1D";
  case 33: return "hipDeviceAttributeMaxSurface1DLayered";
  case 34: return "hipDeviceAttributeMaxSurface2D";
  case 35: return "hipDeviceAttributeMaxSurface2DLayered";
  case 36: return "hipDeviceAttributeMaxSurface3D";
  case 37: return "hipDeviceAttributeMaxSurfaceCubemap";
  case 38: return "hipDeviceAttributeMaxSurfaceCubemapLayered";
  case 39: return "hipDeviceAttributeMaxTexture1DWidth";
  case 40: return "hipDeviceAttributeMaxTexture1DLayered";
  case 41: return "hipDeviceAttributeMaxTexture1DLinear";
  case 42: return "hipDeviceAttributeMaxTexture1DMipmap";
  case 43: return "hipDeviceAttributeMaxTexture2DWidth";
  case 44: return "hipDeviceAttributeMaxTexture2DHeight";
  case 45: return "hipDeviceAttributeMaxTexture2DGather";
  case 46: return "hipDeviceAttributeMaxTexture2DLayered";
  case 47: return "hipDeviceAttributeMaxTexture2DLinear";
  case 48: return "hipDeviceAttributeMaxTexture2DMipmap";
  case 49: return "hipDeviceAttributeMaxTexture3DWidth";
  case 50: return "hipDeviceAttributeMaxTexture3DHeight";
  case 51: return "hipDeviceAttributeMaxTexture3DDepth";
  case 52: return "hipDeviceAttributeMaxTexture3DAlt";
  case 53: return "hipDeviceAttributeMaxTextureCubemap";
  case 54: return "hipDeviceAttributeMaxTextureCubemapLayered";
  case 55: return "hipDeviceAttributeMaxThreadsDim";
  case 56: return "hipDeviceAttributeMaxThreadsPerBlock";
  case 57: return "hipDeviceAttributeMaxThreadsPerMultiProcessor";
  case 58: return "hipDeviceAttributeMaxPitch";
  case 59: return "hipDeviceAttributeMemoryBusWidth";
  case 60: return "hipDeviceAttributeMemoryClockRate";
  case 61: return "hipDeviceAttributeComputeCapabilityMinor";
  case 62: return "hipDeviceAttributeMultiGpuBoardGroupID";
  case 63: return "hipDeviceAttributeMultiprocessorCount";
  case 64: return "hipDeviceAttributeUnused1";
  case 65: return "hipDeviceAttributePageableMemoryAccess";
  case 66: return "hipDeviceAttributePageableMemoryAccessUsesHostPageTables";
  case 67: return "hipDeviceAttributePciBusId";
  case 68: return "hipDeviceAttributePciDeviceId";
  case 69: return "hipDeviceAttributePciDomainID";
  case 70: return "hipDeviceAttributePersistingL2CacheMaxSize";
  case 71: return "hipDeviceAttributeMaxRegistersPerBlock";
  case 72: return "hipDeviceAttributeMaxRegistersPerMultiprocessor";
  case 73: return "hipDeviceAttributeReservedSharedMemPerBlock";
  case 74: return "hipDeviceAttributeMaxSharedMemoryPerBlock";
  case 75: return "hipDeviceAttributeSharedMemPerBlockOptin";
  case 76: return "hipDeviceAttributeSharedMemPerMultiprocessor";
  case 77: return "hipDeviceAttributeSingleToDoublePrecisionPerfRatio";
  case 78: return "hipDeviceAttributeStreamPrioritiesSupported";
  case 79: return "hipDeviceAttributeSurfaceAlignment";
  case 80: return "hipDeviceAttributeTccDriver";
  case 81: return "hipDeviceAttributeTextureAlignment";
  case 82: return "hipDeviceAttributeTexturePitchAlignment";
  case 83: return "hipDeviceAttributeTotalConstantMemory";
  case 84: return "hipDeviceAttributeTotalGlobalMem";
  case 85: return "hipDeviceAttributeUnifiedAddressing";
  case 86: return "hipDeviceAttributeUnused2";
  case 87: return "hipDeviceAttributeWarpSize";
  case 88: return "hipDeviceAttributeMemoryPoolsSupported";
  case 89: return "hipDeviceAttributeVirtualMemoryManagementSupported";
  case 90: return "hipDeviceAttributeHostRegisterSupported";
  case 91: return "hipDeviceAttributeMemoryPoolSupportedHandleTypes";
  case 10000: return "hipDeviceAttributeClockInstructionRate";
  case 10001: return "hipDeviceAttributeUnused3";
  case 10002: return "hipDeviceAttributeMaxSharedMemoryPerMultiprocessor";
  case 10003: return "hipDeviceAttributeUnused4";
  case 10004: return "hipDeviceAttributeUnused5";
  case 10005: return "hipDeviceAttributeHdpMemFlushCntl";
  case 10006: return "hipDeviceAttributeHdpRegFlushCntl";
  case 10007: return "hipDeviceAttributeCooperativeMultiDeviceUnmatchedFunc";
  case 10008: return "hipDeviceAttributeCooperativeMultiDeviceUnmatchedGridDim";
  case 10009: return "hipDeviceAttributeCooperativeMultiDeviceUnmatchedBlockDim";
  case 10010: return "hipDeviceAttributeCooperativeMultiDeviceUnmatchedSharedMem";
  case 10011: return "hipDeviceAttributeIsLargeBar";
  case 10012: return "hipDeviceAttributeAsicRevision";
  case 10013: return "hipDeviceAttributeCanUseStreamWaitValue";
  case 20001: return "hipDeviceAttribute";
  default: return "unknown";
  }
}

