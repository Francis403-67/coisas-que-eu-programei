"""Best-effort hardware inventory. All probes are called off the GUI thread."""

import csv
import ctypes
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from uuid import UUID

from chat_local.adaptive import GraphicsAdapter, Hardware


_VENDORS = {"0x1002": "AMD", "0x10de": "NVIDIA", "0x8086": "Intel"}


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def optional_command(tool, *args):
    executable = shutil.which(tool)
    if not executable:
        return ""
    try:
        return subprocess.run([executable, *args], check=True, text=True, errors="replace",
                              capture_output=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def linux_memory():
    values = {}
    for line in read_text("/proc/meminfo").splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            amount = value.split()
            if amount and amount[0].isdigit():
                values[key] = int(amount[0]) * 1024
    return values.get("MemTotal"), values.get("MemAvailable")


def linux_cpu():
    text = read_text("/proc/cpuinfo")
    cores = set()
    name = ""
    for block in text.split("\n\n"):
        fields = {key.strip(): value.strip() for key, _, value in
                  (line.partition(":") for line in block.splitlines())}
        name = name or fields.get("model name") or fields.get("Hardware") or ""
        if {"physical id", "core id"} <= fields.keys():
            cores.add((fields["physical id"], fields["core id"]))
    return name, len(cores) or None


def linux_gpus():
    from chat_local.gpu_monitor import read_metric

    names = {}
    for line in optional_command("lspci", "-D").splitlines():
        match = re.match(r"(\S+)\s+(?:VGA compatible controller|3D controller|Display controller):\s+(.*)", line, re.I)
        if match:
            names[match[1].lower()] = match[2]
    nvidia = {}
    gpu_devices = {}
    for device in Path("/sys/bus/pci/devices").glob("*"):
        if read_text(device / "class").startswith("0x03"):
            gpu_devices[device.name] = device
    for card in Path("/sys/class/drm").glob("card*"):
        device = card / "device"
        if card.name[4:].isdigit() and device.exists():
            gpu_devices[device.resolve().name] = device
    if any(read_text(device / "vendor") == "0x10de" for device in gpu_devices.values()):
        output = optional_command("nvidia-smi", "--query-gpu=pci.bus_id,name,memory.total,memory.free",
                                  "--format=csv,noheader,nounits")
        for row in csv.reader(output.splitlines(), skipinitialspace=True):
            if len(row) != 4:
                continue
            slot, name, total, free = (part.strip() for part in row)
            total = int(total) * 1024**2 if total.isdecimal() else None
            free = int(free) * 1024**2 if free.isdecimal() else None
            used = total - free if total is not None and free is not None and free <= total else None
            nvidia[slot.lower()[-12:]] = GraphicsAdapter(name, total, used)
    adapters = []
    for slot, device in sorted(gpu_devices.items()):
        if slot in nvidia:
            adapters.append(nvidia[slot])
            continue
        vendor_id = read_text(device / "vendor")
        device_id = read_text(device / "device")
        vendor = _VENDORS.get(vendor_id)
        name = names.get(slot) or " ".join(filter(None, (vendor, device_id)))
        total = read_metric(device, "mem_info_vram_total")
        used = read_metric(device, "mem_info_vram_used")
        adapters.append(GraphicsAdapter(name, total, used))
    return tuple(adapters)


def windows_memory():
    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (name, ctypes.c_uint64) for name in
            ("total", "available", "page_total", "page_free", "virtual_total", "virtual_free", "extended")
        ]

    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    return (status.total, status.available) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else (None, None)


def windows_cpu():
    import winreg

    name = ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    except OSError:
        pass
    get_cores = ctypes.windll.kernel32.GetLogicalProcessorInformationEx
    size = ctypes.c_uint32()
    get_cores(0, None, ctypes.byref(size))  # RelationProcessorCore
    if not 0 < size.value <= 1024**2:
        return name, None
    data = ctypes.create_string_buffer(size.value)
    if not get_cores(0, data, ctypes.byref(size)):
        return name, None
    offset, cores = 0, 0
    while offset + 8 <= size.value:
        relation, length = (ctypes.c_uint32 * 2).from_buffer(data, offset)
        if length < 8 or offset + length > size.value:
            return name, None
        cores += relation == 0
        offset += length
    return name, cores or None


class AdapterDescription(ctypes.Structure):
    # DXGI_ADAPTER_DESC1, including the adapter LUID used by the GPU counters.
    _fields_ = [
        ("description", ctypes.c_wchar * 128), ("vendor", ctypes.c_uint32),
        ("device", ctypes.c_uint32), ("subsystem", ctypes.c_uint32), ("revision", ctypes.c_uint32),
        ("dedicated", ctypes.c_size_t), ("dedicated_system", ctypes.c_size_t), ("shared", ctypes.c_size_t),
        ("luid_low", ctypes.c_uint32), ("luid_high", ctypes.c_uint32), ("flags", ctypes.c_uint32),
    ]


def dxgi_adapters():
    def method(pointer, index, result, *args):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *args)(table[index])

    factory_id = (ctypes.c_ubyte * 16).from_buffer_copy(UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
    factory = ctypes.c_void_p()
    create = ctypes.WinDLL("dxgi.dll", winmode=0x800).CreateDXGIFactory1
    create.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    create.restype = ctypes.c_int32
    if create(ctypes.byref(factory_id), ctypes.byref(factory)) < 0 or not factory:
        return []
    descriptions = []
    try:
        enumerate_adapters = method(factory, 12, ctypes.c_int32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))
        for index in range(64):
            adapter = ctypes.c_void_p()
            if enumerate_adapters(factory, index, ctypes.byref(adapter)) < 0 or not adapter:
                break
            try:
                desc = AdapterDescription()
                get_description = method(adapter, 10, ctypes.c_int32, ctypes.POINTER(AdapterDescription))
                if get_description(adapter, ctypes.byref(desc)) >= 0 and not desc.flags & 2:  # DXGI_ADAPTER_FLAG_SOFTWARE
                    descriptions.append(desc)
            finally:
                method(adapter, 2, ctypes.c_uint32)(adapter)  # IUnknown::Release
    finally:
        method(factory, 2, ctypes.c_uint32)(factory)
    return descriptions


def windows_gpus():
    from chat_local.windows_vram import WindowsVramQuery

    descriptions = dxgi_adapters()
    if not descriptions:
        return ()
    readings = {}
    try:
        query = WindowsVramQuery()
        try:
            for key, value in (query.read_instances() or {}).items():
                match = re.search(r"luid_(0x[0-9a-f]+)_(0x[0-9a-f]+)", key, re.I)
                if match:
                    luid = (int(match[1], 16), int(match[2], 16))
                    readings[luid] = readings.get(luid, 0) + value
        finally:
            query.close()
    except (OSError, AttributeError):
        pass
    return tuple(
        GraphicsAdapter(desc.description.strip(), desc.dedicated,
                        readings.get((desc.luid_high, desc.luid_low)))
        for desc in descriptions
    )


def safe_probe(probe, default):
    try:
        return probe()
    except (OSError, ValueError, AttributeError, ImportError):
        return default


def detect_hardware():
    if sys.platform.startswith("linux"):
        cpu_probe, memory_probe, gpu_probe = linux_cpu, linux_memory, linux_gpus
    elif sys.platform == "win32":
        cpu_probe, memory_probe, gpu_probe = windows_cpu, windows_memory, windows_gpus
    else:
        return Hardware(os_name=platform.system(), threads=os.cpu_count())
    cpu, cores = safe_probe(cpu_probe, ("", None))
    ram_total, ram_available = safe_probe(memory_probe, (None, None))
    return Hardware(
        os_name=" ".join(filter(None, (platform.system(), platform.release()))),
        cpu=cpu or platform.processor(), cores=cores, threads=os.cpu_count(),
        ram_total=ram_total, ram_available=ram_available, gpus=safe_probe(gpu_probe, ()),
    )
