import os
import shutil
import urllib.request
from pathlib import Path


def home() -> Path:
    """Where data, queries and results live. Set MUREBENCH_HOME to move it."""
    return Path(os.environ.get("MUREBENCH_HOME", "~/.murebench")).expanduser().resolve()


def download(url: str, target: Path) -> Path:
    """Download url to target once. A partial download never counts as done."""
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".partial")
        # The ClickBench server refuses the default user agent of Python.
        request = urllib.request.Request(url, headers={"User-Agent": "murebench"})
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as file:
            shutil.copyfileobj(response, file)
        partial.replace(target)
    return target
