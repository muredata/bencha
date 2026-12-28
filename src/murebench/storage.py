"""Folders for data, local or in cloud storage as s3:// or abfss:// URLs.

Keys come from the environment and never from options or URLs. For S3 that is the usual AWS chain.
For Azure it is AZURE_STORAGE_ACCOUNT_KEY for the account in AZURE_STORAGE_ACCOUNT_NAME, or else
the identity of the Fabric notebook or of DefaultAzureCredential, such as az login.
"""

import os
import time
from functools import lru_cache
from urllib.parse import urlsplit

from fsspec import AbstractFileSystem
from pyiceberg.io.fsspec import FsspecFileIO


def is_url(location: str) -> bool:
    return location.startswith(("s3://", "abfss://"))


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


def spark_options(location: str) -> dict[str, str]:
    """Settings for a running Spark session, which doesn't see variables set after its start."""
    if location.startswith("abfss://") and (key := azure_key(location)):
        return {f"fs.azure.account.key.{urlsplit(location).hostname}": key}
    if location.startswith("s3://"):
        names = {
            "fs.s3a.access.key": "AWS_ACCESS_KEY_ID",
            "fs.s3a.secret.key": "AWS_SECRET_ACCESS_KEY",
            "fs.s3a.session.token": "AWS_SESSION_TOKEN",
        }
        return {name: os.environ[v] for name, v in names.items() if v in os.environ}
    return {}


def azure_account(location: str) -> str:
    return urlsplit(location).hostname.split(".")[0]


def azure_key(location: str) -> str | None:
    if os.environ.get("AZURE_STORAGE_ACCOUNT_NAME") == azure_account(location):
        return os.environ.get("AZURE_STORAGE_ACCOUNT_KEY")
    return None


def azure_token() -> str:
    # A token lasts about an hour, and az takes a second to give one.
    return _azure_token(time.time() // 600)


@lru_cache(maxsize=1)
def _azure_token(period: float) -> str:
    try:
        from notebookutils import credentials  # only in Fabric
    except ImportError:
        from azure.identity import DefaultAzureCredential

        return DefaultAzureCredential().get_token("https://storage.azure.com/.default").token
    return credentials.getToken("storage")
