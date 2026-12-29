"""Folders for data and results, local or in cloud storage as s3:// or abfss:// URLs.

Keys come from the environment and never from options or URLs. For S3 that is the usual AWS chain.
For Azure it is AZURE_STORAGE_ACCOUNT_KEY for the account in AZURE_STORAGE_ACCOUNT_NAME, or else
the identity of the Fabric notebook or of DefaultAzureCredential, such as az login or the managed
identity of an Azure VM.
"""

import os
import time
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from fsspec import AbstractFileSystem

NO_PYICEBERG = (
    "s3://, abfss:// and Iceberg need PyIceberg, which Bencha doesn't install on Python 3.15. "
    "Use Python 3.14 or earlier"
)


def home() -> Path:
    """Where data and results live. Set BENCHA_HOME to move it."""
    return Path(os.environ.get("BENCHA_HOME", "~/.bencha")).expanduser().resolve()


def is_url(location: str) -> bool:
    return location.startswith(("s3://", "abfss://"))


def resolve(location: str | Path) -> str:
    """Return the place that the user chose as a URL or an absolute path."""
    location = str(location)
    if is_url(location):
        return location.rstrip("/")
    if "://" in location:
        raise ValueError(f"{location} must be a folder, s3:// or abfss://")
    # Keep symbolic links, because the real path of a mount can change between sessions.
    path = os.path.abspath(os.path.expanduser(location))
    mount = Path("/lakehouse/default")
    if Path(path).is_relative_to(mount) and not mount.exists():
        # The files would go to a local disk and be lost.
        raise ValueError(
            f"There is no {mount} here, because Fabric only mounts it in notebooks. "
            "Use the abfss:// URL of the lakehouse"
        )
    return path


def filesystem(location: str) -> "AbstractFileSystem":
    if not is_url(location):
        from fsspec.implementations.local import LocalFileSystem

        return LocalFileSystem(auto_mkdir=True)
    # Only for URLs, because PyIceberg takes long to load.
    try:
        from pyiceberg.io.fsspec import FsspecFileIO
    except ImportError as error:
        raise ValueError(NO_PYICEBERG) from error

    try:
        files = FsspecFileIO(iceberg_options(location)).get_fs(urlsplit(location).scheme)
    except ImportError as error:
        raise ValueError(f'{error}. Try: pip install "bencha[cloud]"') from error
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


def aws_login(location: str) -> dict[str, str]:
    """The keys of aws login, which some libraries can't find. Empty for other sign-ins.

    They last 15 minutes. botocore renews them, so ask again instead of keeping them.
    """
    session = _aws_session() if location.startswith("s3://") else None
    credentials = session and session.get_credentials()
    if not credentials or credentials.method != "login":
        return {}
    keys = credentials.get_frozen_credentials()
    return {
        "AWS_ACCESS_KEY_ID": keys.access_key,
        "AWS_SECRET_ACCESS_KEY": keys.secret_key,
        "AWS_SESSION_TOKEN": keys.token,
    }


def aws_credentials():
    """The botocore credentials of any sign-in. They renew the keys, so ask them before each use."""
    from botocore.session import get_session

    # A new session, because the environment may have other keys since the last run.
    if credentials := get_session().get_credentials():
        return credentials
    raise ValueError("No AWS credentials. Sign in with the AWS CLI or set AWS_ACCESS_KEY_ID")


def aws_region() -> str:
    session = _aws_session()
    return session and session.get_config_variable("region") or "us-east-1"


@lru_cache(maxsize=1)
def _aws_session():
    try:
        from botocore.session import get_session
    except ImportError:
        return None  # Without bencha[cloud] there are only the other sign-ins.
    return get_session()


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
