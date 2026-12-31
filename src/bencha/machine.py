"""What the machine is, for the result. On a Spark cluster, it is the one of the driver."""

import json
import os
import platform
import subprocess
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

AZURE = "7783-7084-3265-9085-8269-3286-77"  # the asset tag of every VM in Azure
AZURE_METADATA = "http://169.254.169.254/metadata/instance/compute?api-version=2023-11-15"
DROP_CACHES = "/proc/sys/vm/drop_caches"


def describe() -> dict:
    """Tell the system, processor and memory and, on an Azure VM, its size, region and image."""
    found = {
        "system": platform.platform(),
        "cpus": os.cpu_count(),
        "processor": _processor(),
        "memory_gb": round(memory / 2**30, 1) if (memory := memory_bytes()) else None,
    }
    return {name: value for name, value in (found | _azure()).items() if value is not None}


def memory_bytes() -> int | None:
    if not hasattr(os, "sysconf"):  # Windows
        return None
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")


def drop_cache() -> None:
    """Empty the file cache of the system, so that the next reads come from the disk."""
    if platform.system() != "Linux":
        raise ValueError("Only Linux can drop the file cache")
    os.sync()  # Only what is already on disk leaves the cache.
    command = ["tee", DROP_CACHES]
    if os.geteuid() != 0:
        command = ["sudo", "-n", *command]
    try:
        subprocess.run(command, input=b"3", capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        reason = getattr(error, "stderr", b"").decode().strip() or error
        raise ValueError(
            f"Dropping the file cache needs root, or sudo without a password: {reason}"
        ) from error


def _processor() -> str | None:
    try:
        if platform.system() == "Darwin":
            command = ["sysctl", "-n", "machdep.cpu.brand_string"]
            return subprocess.check_output(command, text=True).strip()
        lines = Path("/proc/cpuinfo").read_text().splitlines()
    except (OSError, subprocess.CalledProcessError):
        return None
    # ARM has no name there.
    names = (line.partition(":")[2].strip() for line in lines if line.startswith("model name"))
    return next(names, None)


def _azure() -> dict[str, str | None]:
    try:
        if Path("/sys/class/dmi/id/chassis_asset_tag").read_text().strip() != AZURE:
            return {}
        # It never goes through a proxy. A managed platform can block it.
        request = Request(AZURE_METADATA, headers={"Metadata": "true"})
        with build_opener(ProxyHandler({})).open(request, timeout=2) as answer:
            compute = json.load(answer)
    except (OSError, ValueError):
        return {}
    image = compute.get("storageProfile", {}).get("imageReference", {})
    parts = [image.get(name) for name in ("publisher", "offer", "sku", "version")]
    if parts[-1] == "latest":
        parts[-1] = image.get("exactVersion") or "latest"
    return {
        "size": compute.get("vmSize") or None,
        "region": compute.get("location") or None,
        # An image of the user only has an id, with the subscription in it.
        "image": ":".join(parts) if all(parts) else None,
    }
