"""Folders for data, local or in cloud storage as s3:// or abfss:// URLs."""

from pathlib import Path
from urllib.parse import urlsplit

from fsspec import AbstractFileSystem
from pyiceberg.io.fsspec import FsspecFileIO

from .credentials import azure_account, azure_key, azure_token


def is_url(location: str) -> bool:
    return location.startswith(("s3://", "abfss://"))


def check_lakehouse(location: str) -> None:
    """Refuse a lakehouse that isn't mounted. Its files would go to a local disk and be lost."""
    mount = Path("/lakehouse/default")
    if Path(location).is_relative_to(mount) and not mount.exists():
        raise ValueError(
            f"There is no {mount} here, because Fabric only mounts it in notebooks. "
            "Use the abfss:// URL of the lakehouse"
        )


def filesystem(location: str) -> AbstractFileSystem:
    scheme = urlsplit(location).scheme if is_url(location) else "file"
    try:
        files = FsspecFileIO(iceberg_options(location)).get_fs(scheme)
    except ImportError as error:
        raise ValueError(f'{error}. Try: pip install "murebench[cloud]"') from error
    # fsspec would reuse this one with its credentials, even if the environment changes.
    files.clear_instance_cache()
    return files


def options(location: str) -> dict[str, str]:
    """Options for delta-rs and Polars, which find the AWS credentials on their own."""
    if not location.startswith("abfss://"):
        return {}
    if key := azure_key(location):
        return {"account_key": key}
    return {"bearer_token": azure_token()}


def iceberg_options(location: str) -> dict[str, str]:
    """Options for PyIceberg."""
    if not is_url(location):
        return {}
    found = {"py-io-impl": "pyiceberg.io.fsspec.FsspecFileIO"}
    if location.startswith("abfss://"):
        found["adls.account-name"] = azure_account(location)
        # The default host is public Azure, where someone else has the account called onelake.
        found["adls.account-host"] = urlsplit(location).hostname.replace(".dfs.", ".blob.")
        if key := azure_key(location):
            found["adls.account-key"] = key
        else:
            found["adls.token"] = azure_token()
    return found
