"""Choose a child JVM heap from physical RAM without changing the host environment.

ImageJ recommends leaving memory for the operating system and other applications.
The GUI defaults to 50% of installed physical RAM and allows 10--75%.
"""
import ctypes
import math
import os
import re
import subprocess
import sys


DEFAULT_PERCENT = 50
MIN_PERCENT = 10
MAX_PERCENT = 75
MIB = 1024 ** 2
GIB = 1024 ** 3


def validate_percent(value):
    if isinstance(value, bool):
        raise ValueError('Java memory must be a percentage from 10 to 75.')
    try:
        percent = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError('Java memory must be a percentage from 10 to 75.') from error
    if not math.isfinite(percent) or not MIN_PERCENT <= percent <= MAX_PERCENT:
        raise ValueError('Java memory must be a percentage from 10 to 75.')
    return percent


def physical_memory_bytes():
    """Read installed physical memory using operating-system APIs, not free RAM."""
    try:
        if os.name == 'nt':
            class MemoryStatus(ctypes.Structure):
                _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32),
                            ('total_physical', ctypes.c_uint64), ('available_physical', ctypes.c_uint64),
                            ('total_page_file', ctypes.c_uint64), ('available_page_file', ctypes.c_uint64),
                            ('total_virtual', ctypes.c_uint64), ('available_virtual', ctypes.c_uint64),
                            ('available_extended_virtual', ctypes.c_uint64)]
            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            function = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
            function.argtypes = (ctypes.POINTER(MemoryStatus),)
            function.restype = ctypes.c_int
            if not function(ctypes.byref(status)):
                raise OSError('GlobalMemoryStatusEx failed')
            total = int(status.total_physical)
        else:
            try:
                total = int(os.sysconf('SC_PHYS_PAGES')) * int(os.sysconf('SC_PAGE_SIZE'))
            except (AttributeError, OSError, ValueError):
                if sys.platform != 'darwin':
                    raise
                total = int(subprocess.check_output(
                    ['/usr/sbin/sysctl', '-n', 'hw.memsize'], text=True, timeout=5).strip())
        if total <= 0:
            raise ValueError('Invalid physical memory size')
        return total
    except (AttributeError, OSError, ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError('Cannot detect physical RAM for Java memory. Check the operating-system memory information and restart MorSTORM.') from error


def resolve(percent=DEFAULT_PERCENT, total_bytes=None):
    """Return the reproducible MiB heap limit and the machine memory used to derive it."""
    percent = validate_percent(percent)
    total = physical_memory_bytes() if total_bytes is None else total_bytes
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        raise ValueError('Physical memory must be a positive byte count.')
    heap_mib = max(1, int(total * percent / 100 / MIB))
    return {'percent': percent, 'physical_memory_bytes': total,
            'max_heap_mib': heap_mib, 'jvm_option': f'-Xmx{heap_mib}m'}


# Keep complete raw tokens so quoted -D properties and Windows paths survive.
_TOKEN = re.compile(r'''(?:[^\s"'\\]|\\.|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')+''')
_HEAP_OPTION = re.compile(
    r'^(?:-Xm[xs].*|-XX:(?:MaxHeapSize|InitialHeapSize|SoftMaxHeapSize|'
    r'MaxRAM|MaxRAMPercentage|InitialRAMPercentage|MinRAMPercentage|'
    r'MaxRAMFraction|InitialRAMFraction|MinRAMFraction)=.*)$')


def _without_heap_options(value):
    kept = []
    for match in _TOKEN.finditer(value):
        token = match.group(0)
        unquoted = token[1:-1] if len(token) >= 2 and token[0] == token[-1] and token[0] in '\"\'' else token
        if not _HEAP_OPTION.fullmatch(unquoted):
            kept.append(token)
    return ' '.join(kept)


def apply(env, percent=DEFAULT_PERCENT, *, plan=None):
    """Return a child environment with one configured maximum-heap option.

Inherited initial-heap sizing is removed too: a prior -Xms larger than the new
maximum would prevent Java from starting. Other JVM options are preserved.
The parent environment is never changed, including its heap settings.
"""
    if isinstance(percent, dict) and plan is None:
        plan = percent
    memory = (resolve(plan['percent'], total_bytes=plan['physical_memory_bytes'])
              if plan is not None else resolve(percent))
    child = dict(env)
    for key in ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS'):
        remaining = _without_heap_options(child.get(key, ''))
        if remaining:
            child[key] = remaining
        else:
            child.pop(key, None)
    child['JAVA_TOOL_OPTIONS'] = ' '.join(filter(None, (child.get('JAVA_TOOL_OPTIONS'), memory['jvm_option'])))
    return child


def summary(plan):
    return (f"{plan['percent']:g}% of {plan['physical_memory_bytes'] / GIB:.1f} GiB RAM "
            f"= {plan['max_heap_mib'] / 1024:.1f} GiB maximum Java heap")
