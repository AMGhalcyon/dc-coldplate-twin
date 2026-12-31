"""Start the app and run one Optimize, and report peak memory (decisions.md D43).

    python scripts/check_app.py      # from the repository root; CI runs it

Needs only what app/requirements.txt installs. Two processes are measured: the real server, which
runs no page until a browser connects, and this process, which runs the page and one Optimize
through Streamlit's AppTest. Their sum counts Streamlit twice, so it errs high. Exits 1 if the
server does not answer, the optimum is not verified or the sum is above the host's limit.
"""

import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
PORT = 8599
HEALTH = f"http://localhost:{PORT}/_stcore/health"
START_TIMEOUT_S = 90
PAGE_TIMEOUT_S = 180
# Streamlit's published maximum per app, "as of February 2024" (not rechecked since).
LIMIT_BYTES = 2.7e9


def peak_bytes(pid: int | None = None) -> int:
    """Peak resident memory [bytes] of a process, this one if ``pid`` is None."""
    if sys.platform == "win32":
        return _peak_bytes_windows(pid)
    status = Path(f"/proc/{pid or 'self'}/status").read_text()
    line = next(row for row in status.splitlines() if row.startswith("VmHWM:"))
    return int(line.split()[1]) * 1024


def _peak_bytes_windows(pid: int | None) -> int:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD),
                    *((name, ctypes.c_size_t) for name in
                      ("peak", "now", "a", "b", "c", "d", "page", "peak_page"))]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = kernel.GetCurrentProcess.restype = wintypes.HANDLE
    read = kernel.K32GetProcessMemoryInfo
    read.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    query = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
    handle = kernel.GetCurrentProcess() if pid is None else kernel.OpenProcess(query, False, pid)
    counters = Counters(cb=ctypes.sizeof(Counters))
    if not handle or not read(handle, ctypes.byref(counters), counters.cb):
        raise OSError(ctypes.get_last_error(), f"cannot read the memory of process {pid}")
    return counters.peak


def server_peak_bytes() -> int:
    """Start ``streamlit run``, wait for its health check and return its peak memory [bytes]."""
    with socket.socket() as probe:  # another server there would answer the health check
        if probe.connect_ex(("localhost", PORT)) == 0:
            raise SystemExit(f"port {PORT} is already in use")
    server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(APP),
                               "--server.headless", "true", "--server.port", str(PORT),
                               "--server.address", "localhost",
                               "--browser.gatherUsageStats", "false"], cwd=APP.parents[1])
    try:
        stop_at = time.monotonic() + START_TIMEOUT_S
        while time.monotonic() < stop_at:
            if server.poll() is not None:
                raise SystemExit(f"the server stopped with code {server.returncode}")
            try:
                with urllib.request.urlopen(HEALTH, timeout=5) as answer:
                    if answer.status == 200:
                        return peak_bytes(server.pid)
            except OSError:
                time.sleep(1)
        raise SystemExit(f"no health check answer in {START_TIMEOUT_S} s")
    finally:
        server.terminate()
        try:
            server.wait(timeout=30)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def run_one_optimize() -> None:
    """The page once, then Optimize; SystemExit unless a verified setting is shown."""
    from streamlit.testing.v1 import AppTest

    page = AppTest.from_file(str(APP), default_timeout=PAGE_TIMEOUT_S).run()
    if not page.exception:
        page.button(key="optimize").click().run()
    if page.exception or not page.success:
        shown = [e.message for e in page.exception] + [str(e.value) for e in page.warning]
        raise SystemExit(f"Optimize did not show a verified setting: {shown}")
    print(f"Optimize: {page.success[0].value}")


def main() -> None:
    server = server_peak_bytes()
    start = time.perf_counter()
    run_one_optimize()
    print(f"page and one Optimize: {time.perf_counter() - start:.1f} s")
    page = peak_bytes()
    total = server + page
    print(f"peak memory: server {server / 1e6:.0f} MB + page and Optimize {page / 1e6:.0f} MB "
          f"= {total / 1e6:.0f} MB of {LIMIT_BYTES / 1e6:.0f} MB")
    if total > LIMIT_BYTES:
        raise SystemExit("above the host's memory limit")


if __name__ == "__main__":
    main()
