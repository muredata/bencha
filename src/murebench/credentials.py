"""Credentials for cloud storage.

Keys come from the environment and never from options or URLs. For S3 that is the usual AWS chain.
For Azure it is AZURE_STORAGE_ACCOUNT_KEY for the account in AZURE_STORAGE_ACCOUNT_NAME, or else
the identity of the Fabric notebook or of DefaultAzureCredential, such as az login or the managed
identity of an Azure VM.
"""

import os
import time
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
