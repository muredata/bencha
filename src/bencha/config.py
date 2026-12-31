"""Settings for the engine, from a dictionary, a JSON file or the options of the command."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import storage

SECRET = re.compile(
    r"key|token|secret|pass(word|wd|phrase)|credential|\bsas\b|\bsig=|://[^/@]+:[^/@]+@",
    re.IGNORECASE,
)


def load_config(config: dict | str | Path | None) -> dict[str, str]:
    """Return the settings as text, from a dictionary or the path or URL of a JSON file."""
    if isinstance(config, str | Path):
        location = storage.resolve(config)
        try:
            config = json.loads(storage.filesystem(location).cat_file(location))
        except ValueError as error:
            raise ValueError(f"{location} is not a JSON file") from error
    if not isinstance(config or {}, dict):
        raise ValueError("The config has to be a dictionary, or a JSON file with one")
    return {name: _text(name, value) for name, value in (config or {}).items()}


def parse_config(options: list[str]) -> dict[str, str]:
    """Join options that are name=value or a JSON file. The last value of a setting wins."""
    config = {}
    for option in options:
        name, equals, value = option.partition("=")
        # A path or URL can also have an equals sign.
        config |= {name: value} if equals and "/" not in name else load_config(option)
    return config


def hide_secrets(config: dict[str, str]) -> dict[str, str]:
    """Hide the values that look like secrets, because results can be shared."""
    return {n: "(hidden)" if SECRET.search(f"{n}={v}") else v for n, v in config.items()}


def hide_location(location: str) -> str:
    """Hide who owns the folder: the bucket, the storage account or the user of the machine."""
    if not storage.is_url(location):
        path, home = Path(location), Path.home()
        return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else location
    url = urlsplit(location)
    if url.scheme == "s3":
        return f"s3://(hidden){url.path}"
    account, _, host = url.netloc.rpartition("@")[2].partition(".")
    if not account.endswith("onelake"):  # the same for everyone, unlike a storage account
        account = "(hidden)"
    return f"abfss://(hidden)@{account}.{host}{url.path}"


def _text(name: str, value) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str | int | float):
        return str(value)
    raise ValueError(f"The value of {name} has to be text, a number or a boolean")
