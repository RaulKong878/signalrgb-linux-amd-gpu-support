# SignalRGB Linux Beta — Native AMD Radeon RX 9060 XT (RDNA4) GPU Fan Control & RGB Support

Technical issue report, root-cause diagnostics, and working Linux USB-HID bridge workaround for **AMD Radeon RX 9060 XT (Navi 44 / RDNA4, PCI `1002:7590`, ASUS subsystem `1043:061e`)** on **SignalRGB Linux Beta (`2.5.85-7583`)**.

## Hardware & Environment
- **GPU:** AMD Radeon RX 9060 XT 16GB (Navi 44 / RDNA4) — PCI ID `1002:7590` (rev `c0`), Subsystem `1043:061e` (ASUSTeK)
- **OS:** CachyOS (Arch Linux)
- **Kernel:** `7.3.5-2-cachyos-eac` (`amdgpu` driver, `amdgpu.ppfeaturemask=0xffffffff` enabled)
- **SignalRGB Package:** `signalrgb 2.5.85-7583` (official `pkgs.signalrgb.com` Arch `beta` channel)

## Root Cause Findings (Verified in `/opt/signalrgb/SignalRgb`)
1. **No AMD GPU fan write backend on Linux:**
   - `AmdGpuLinux.cpp` + `LinuxHwmonReader.cpp` read AMD GPU sensors (`temp`, `fan1_input`, `power`, `voltage`) cleanly.
   - However, GPU fan write control on Linux is currently implemented only for NVIDIA (`NVidiaGpu::HandleFanControl` via `libnvidia-ml.so`).
   - There are no sysfs write paths to `amdgpu` hwmon controls (`fan1_enable`, `fan1_target`, `pwm1_enable`, `pwm1`) or RDNA3/RDNA4 OverDrive `gpu_od/fan_ctrl/*` (`fan_curve`, `fan_minimum_pwm`, `fan_zero_rpm_enable`).
2. **GPU DRM I2C buses ignored by Linux `I2CBusManager`:**
   - `I2CBusManager` currently enumerates motherboard chipset SMBus adapters (e.g., AMD PIIX4 `1022:790b` on `i2c-8..10`), but does not enumerate AMDGPU DRM I2C buses (`i2c-0..5`: `AMDGPU SMU 0/1`, `AMDGPU DM i2c hw bus 0..2`, `AMDGPU DM i2c OEM bus`).
   - As a result, native AMD AIB GPU RGB plugins cannot probe/detect the card on Linux.

## Available Kernel Sysfs Interfaces on RX 9060 XT (RDNA4)
With `amdgpu.ppfeaturemask=0xffffffff`:
- **hwmon (`/sys/class/drm/card*/device/hwmon/hwmon*/`):**
  - `fan1_input` (RO), `fan1_min` (RO), `fan1_max` (RO)
  - `fan1_enable` (RW), `fan1_target` (RW)
  - `pwm1` (RW), `pwm1_min` (RO), `pwm1_max` (RO)
- **OverDrive fan curve (`/sys/class/drm/card*/device/gpu_od/fan_ctrl/`):**
  - `fan_curve`, `fan_minimum_pwm`, `fan_target_temperature`, `fan_zero_rpm_enable`, `fan_zero_rpm_stop_temperature`, `acoustic_limit_rpm_threshold`, `acoustic_target_rpm_threshold`

## Temporary Workaround Included in This Repo
Until SignalRGB adds native Linux `amdgpu` fan control and DRM I2C RGB enumeration, this repository includes a clean local workaround:
- `bridge/amdgpu-signalrgb-bridge.py`: Linux ConfigFS USB-HID gadget (`dummy_hcd` + `libcomposite` + `usb_f_hid`) exposing `1002:7590` with `fan1_enable`/`fan1_target`/`pwm1` write control and safe failsafe revert to VBIOS Auto on close/timeout.
- `plugin/AMD_RX_9060_XT_SignalRGB_Fans.js`: SignalRGB HID plugin using `device.createFanControl()` / `device.setRPM()` / `device.getNormalizedFanlevel()` so GPU fan curves and manual sliders work directly inside SignalRGB.
