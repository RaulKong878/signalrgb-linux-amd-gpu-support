#!/usr/bin/env python3
"""Kernel USB-HID gadget bridge exposing AMD RX 9060 XT GPU & nct6799 Mobo fans natively to SignalRGB."""
import glob
import os
import select
import signal
import sys
import time
from pathlib import Path

GADGET_DIR = Path("/sys/kernel/config/usb_gadget/signalrgb_gpu_fans")
HIDG_DEV = Path("/dev/hidg0")
REPORT_DESC = bytes([
    0x06, 0x00, 0xFF,  # Usage Page (Vendor Defined 0xFF00)
    0x09, 0x01,        # Usage (0x01)
    0xA1, 0x01,        # Collection (Application)
    0x15, 0x00,        #   Logical Minimum (0)
    0x26, 0xFF, 0x00,  #   Logical Maximum (255)
    0x75, 0x08,        #   Report Size (8)
    0x95, 0x20,        #   Report Count (32)
    0x09, 0x01,        #   Usage (0x01)
    0x81, 0x02,        #   Input (Data,Var,Abs)
    0x09, 0x02,        #   Usage (0x02)
    0x91, 0x02,        #   Output (Data,Var,Abs)
    0xC0               # End Collection
])

running = True

def stop_handler(signum, frame):
    global running
    running = False

signal.signal(signal.SIGTERM, stop_handler)
signal.signal(signal.SIGINT, stop_handler)

def find_hwmon(name: str):
    for p in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        try:
            if (p / "name").read_text().strip() == name:
                return p
        except OSError:
            pass
    return None

def read_int(path: Path, default: int = 0) -> int:
    try:
        return int(path.read_text().strip())
    except OSError:
        return default

def write_str(path: Path, val: str) -> bool:
    try:
        path.write_text(val)
        return True
    except OSError:
        return False

def setup_gadget():
    if not GADGET_DIR.exists():
        GADGET_DIR.mkdir(parents=True)
    udc_file = GADGET_DIR / "UDC"
    link = GADGET_DIR / "configs/c.1/hid.usb0"
    if udc_file.exists() and udc_file.read_text().strip():
        write_str(udc_file, "\n")
        time.sleep(0.2)
    if link.is_symlink() or link.exists():
        try:
            link.unlink()
        except OSError:
            pass

    (GADGET_DIR / "idVendor").write_text("0x1002\n")
    (GADGET_DIR / "idProduct").write_text("0x7590\n")
    (GADGET_DIR / "bcdDevice").write_text("0x0100\n")
    (GADGET_DIR / "bcdUSB").write_text("0x0200\n")

    s_dir = GADGET_DIR / "strings/0x409"
    s_dir.mkdir(parents=True, exist_ok=True)
    (s_dir / "serialnumber").write_text("RX9060XT-B650MK-01\n")
    (s_dir / "manufacturer").write_text("AMD / ASUSTeK\n")
    (s_dir / "product").write_text("Radeon RX 9060 XT & Mobo Fan Controller\n")

    cfg_dir = GADGET_DIR / "configs/c.1"
    (cfg_dir / "strings/0x409").mkdir(parents=True, exist_ok=True)
    (cfg_dir / "strings/0x409/configuration").write_text("HID Fan Control\n")
    (cfg_dir / "MaxPower").write_text("100\n")

    fn_dir = GADGET_DIR / "functions/hid.usb0"
    fn_dir.mkdir(parents=True, exist_ok=True)
    (fn_dir / "protocol").write_text("0\n")
    (fn_dir / "subclass").write_text("0\n")
    (fn_dir / "report_length").write_text("32\n")
    (fn_dir / "report_desc").write_bytes(REPORT_DESC)

    if not link.exists():
        link.symlink_to(fn_dir)

    udcs = sorted(Path("/sys/class/udc").glob("*"))
    if not udcs:
        raise RuntimeError("No UDC found (dummy_hcd not loaded)")
    udc_name = udcs[0].name
    (GADGET_DIR / "UDC").write_text(f"{udc_name}\n")

    for _ in range(30):
        if HIDG_DEV.exists():
            return
        time.sleep(0.1)
    raise RuntimeError("/dev/hidg0 did not appear")

def teardown_gadget():
    try:
        udc = GADGET_DIR / "UDC"
        if udc.exists():
            write_str(udc, "\n")
    except Exception:
        pass

def apply_gpu_fan(amdgpu_hw, pct: int, last_state: dict):
    if not amdgpu_hw:
        return
    if pct >= 250 or pct == 0xFF:
        if last_state.get("gpu") != "auto":
            if not write_str(amdgpu_hw / "fan1_enable", "2\n"):
                write_str(amdgpu_hw / "fan1_enable", "0\n")
            write_str(amdgpu_hw / "pwm1_enable", "2\n")
            last_state["gpu"] = "auto"
            last_state.pop("gpu_pct", None)
        return

    pct = max(0, min(100, pct))
    if last_state.get("gpu_pct") == pct:
        return
    fmin = read_int(amdgpu_hw / "fan1_min", 0)
    fmax = read_int(amdgpu_hw / "fan1_max", 3600)
    target_rpm = 0 if pct == 0 else max(fmin, min(fmax, round(fmin + (fmax - fmin) * (pct / 100.0))))
    ok = False
    if write_str(amdgpu_hw / "fan1_enable", "1\n") and write_str(amdgpu_hw / "fan1_target", f"{target_rpm}\n"):
        ok = True
    elif write_str(amdgpu_hw / "pwm1_enable", "1\n") and write_str(amdgpu_hw / "pwm1", f"{round(255 * pct / 100.0)}\n"):
        ok = True
    if ok:
        last_state["gpu"] = "manual"
        last_state["gpu_pct"] = pct

def apply_mobo_fan(nct_hw, idx: int, pct: int, last_state: dict):
    if not nct_hw:
        return
    key = f"m{idx}"
    en_path = nct_hw / f"pwm{idx}_enable"
    pwm_path = nct_hw / f"pwm{idx}"
    if pct >= 250 or pct == 0xFF:
        if last_state.get(key) != "auto":
            write_str(en_path, "5\n")
            last_state[key] = "auto"
            last_state.pop(f"{key}_pct", None)
        return

    pct = max(0, min(100, pct))
    if last_state.get(f"{key}_pct") == pct:
        return
    val = round(255 * (pct / 100.0))
    if write_str(en_path, "1\n") and write_str(pwm_path, f"{val}\n"):
        last_state[key] = "manual"
        last_state[f"{key}_pct"] = pct

def build_in_report(amdgpu_hw, nct_hw) -> bytes:
    pkt = bytearray(32)
    pkt[0] = 0x01
    gpu_temp = round(read_int(amdgpu_hw / "temp1_input", 0) / 1000) if amdgpu_hw else 0
    hot_temp = round(read_int(amdgpu_hw / "temp2_input", 0) / 1000) if amdgpu_hw else 0
    fmax_100 = round(read_int(amdgpu_hw / "fan1_max", 3600) / 100) if amdgpu_hw else 36
    gpu_rpm = read_int(amdgpu_hw / "fan1_input", 0) if amdgpu_hw else 0
    m1_rpm = read_int(nct_hw / "fan1_input", 0) if nct_hw else 0
    m2_rpm = read_int(nct_hw / "fan2_input", 0) if nct_hw else 0
    m3_rpm = read_int(nct_hw / "fan3_input", 0) if nct_hw else 0

    pkt[1] = max(0, min(255, gpu_temp))
    pkt[2] = max(0, min(255, hot_temp))
    pkt[3] = max(0, min(255, fmax_100))
    pkt[4:6] = int(max(0, min(65535, gpu_rpm))).to_bytes(2, "little")
    pkt[6:8] = int(max(0, min(65535, m1_rpm))).to_bytes(2, "little")
    pkt[8:10] = int(max(0, min(65535, m2_rpm))).to_bytes(2, "little")
    pkt[10:12] = int(max(0, min(65535, m3_rpm))).to_bytes(2, "little")
    return bytes(pkt)

def main():
    setup_gadget()
    amdgpu_hw = find_hwmon("amdgpu")
    nct_hw = find_hwmon("nct6799")
    last_state = {}
    last_cmd_ts = 0.0
    last_in_ts = 0.0

    fd = os.open(HIDG_DEV, os.O_RDWR | os.O_NONBLOCK)
    try:
        while running:
            r, _, _ = select.select([fd], [], [], 0.25)
            now = time.monotonic()
            if r:
                try:
                    data = os.read(fd, 64)
                    if len(data) >= 5 and data[0] == 0x02:
                        last_cmd_ts = now
                        apply_gpu_fan(amdgpu_hw, data[1], last_state)
                        apply_mobo_fan(nct_hw, 1, data[2], last_state)
                        apply_mobo_fan(nct_hw, 2, data[3], last_state)
                        apply_mobo_fan(nct_hw, 3, data[4], last_state)
                except BlockingIOError:
                    pass
                except OSError:
                    time.sleep(0.2)

            if last_cmd_ts > 0 and (now - last_cmd_ts) > 15.0:
                apply_gpu_fan(amdgpu_hw, 0xFF, last_state)
                apply_mobo_fan(nct_hw, 1, 0xFF, last_state)
                apply_mobo_fan(nct_hw, 2, 0xFF, last_state)
                apply_mobo_fan(nct_hw, 3, 0xFF, last_state)
                last_cmd_ts = 0.0

            if (now - last_in_ts) >= 0.8:
                try:
                    os.write(fd, build_in_report(amdgpu_hw, nct_hw))
                except BlockingIOError:
                    pass
                except OSError:
                    pass
                last_in_ts = now
    finally:
        apply_gpu_fan(amdgpu_hw, 0xFF, last_state)
        apply_mobo_fan(nct_hw, 1, 0xFF, last_state)
        apply_mobo_fan(nct_hw, 2, 0xFF, last_state)
        apply_mobo_fan(nct_hw, 3, 0xFF, last_state)
        try:
            os.close(fd)
        except OSError:
            pass
        teardown_gadget()

if __name__ == "__main__":
    main()
