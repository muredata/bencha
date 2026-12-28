"""Credentials for cloud storage.

Keys come from the environment and never from options or URLs. For S3 that is the usual AWS chain.
For Azure it is AZURE_STORAGE_ACCOUNT_KEY for the account in AZURE_STORAGE_ACCOUNT_NAME, or else
the identity of the Fabric notebook or of DefaultAzureCredential, such as az login or the managed
identity of an Azure VM.
"""

import os
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import urlsplit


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
        return None  # Without murebench[cloud] there are only the other sign-ins.
    return get_session()


def azure_account(location: str) -> str:
    return urlsplit(location).hostname.split(".")[0]


def azure_key(location: str) -> str | None:
    if os.environ.get("AZURE_STORAGE_ACCOUNT_NAME") == azure_account(location):
        return os.environ.get("AZURE_STORAGE_ACCOUNT_KEY")
    return None


def azure_sas(location: str) -> str:
    """A signature to read the container for a day, for libraries that can't take a token."""
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import (
        BlobServiceClient,
        ContainerSasPermissions,
        generate_container_sas,
    )

    url = urlsplit(location)
    if url.hostname.startswith("onelake."):
        raise ValueError("OneLake has no signatures for a whole workspace, which spark needs")
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=1)
    host = url.hostname.replace(".dfs.", ".blob.")
    with BlobServiceClient(f"https://{host}", DefaultAzureCredential()) as service:
        # Starting in the past allows for clocks that differ.
        key = service.get_user_delegation_key(now - timedelta(minutes=15), end)
    return generate_container_sas(
        azure_account(location),
        url.username,
        user_delegation_key=key,
        permission=ContainerSasPermissions(read=True, list=True, execute=True),
        expiry=end,
    )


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
