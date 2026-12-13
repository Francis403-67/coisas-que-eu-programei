"""Read aggregate Windows GPU dedicated-memory use through PDH."""

import ctypes


_MORE_DATA = 0x800007D2
_LARGE_UNSCALED = 0x00000400 | 0x00001000
_USE_COUNTER = r"\GPU Adapter Memory(*)\Dedicated Usage"


class _Value(ctypes.Structure):
    _fields_ = [("status", ctypes.c_uint32), ("large", ctypes.c_int64)]


class _Item(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("value", _Value)]


class WindowsVramQuery:
    def __init__(self):
        win_dll = getattr(ctypes, "WinDLL", None)
        if win_dll is None:
            raise OSError("Windows performance counters are unavailable")
        self.api = win_dll("pdh.dll", winmode=0x800)
        handle = ctypes.c_void_p
        uint32 = ctypes.c_uint32
        for name, arguments in (
            ("PdhOpenQueryW", [ctypes.c_wchar_p, ctypes.c_size_t, ctypes.POINTER(handle)]),
            ("PdhAddEnglishCounterW", [handle, ctypes.c_wchar_p, ctypes.c_size_t, ctypes.POINTER(handle)]),
            ("PdhCollectQueryData", [handle]),
            ("PdhGetFormattedCounterArrayW", [handle, uint32, ctypes.POINTER(uint32), ctypes.POINTER(uint32), handle]),
            ("PdhCloseQuery", [handle]),
        ):
            method = getattr(self.api, name)
            method.argtypes = arguments
            method.restype = uint32
        self.query = handle()
        self.counter = handle()
        if self.api.PdhOpenQueryW(None, 0, ctypes.byref(self.query)):
            raise OSError("Could not open a Windows performance query")
        if self.api.PdhAddEnglishCounterW(self.query, _USE_COUNTER, 0, ctypes.byref(self.counter)):
            self.close()
            raise OSError("GPU dedicated-memory counter is unavailable")

    def read(self) -> int | None:
        readings = self.read_instances()
        return sum(readings.values()) if readings else None

    def read_instances(self) -> dict[str, int] | None:
        if not self.query or self.api.PdhCollectQueryData(self.query):
            return None
        size, count = ctypes.c_uint32(), ctypes.c_uint32()
        read_array = self.api.PdhGetFormattedCounterArrayW
        if read_array(self.counter, _LARGE_UNSCALED, ctypes.byref(size), ctypes.byref(count), None) != _MORE_DATA:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if read_array(self.counter, _LARGE_UNSCALED, ctypes.byref(size), ctypes.byref(count), buffer):
            return None
        if count.value * ctypes.sizeof(_Item) > len(buffer):
            return None
        entries = (_Item * count.value).from_buffer(buffer)
        return {
            entry.name: entry.value.large for entry in entries
            if entry.value.status in (0, 1) and entry.value.large >= 0
            and entry.name and entry.name.casefold() != "_total"
        }

    def close(self):
        if self.query:
            self.api.PdhCloseQuery(self.query)
            self.query = ctypes.c_void_p()
