"""Cloud storage for the Spark that murebench starts, which comes without Hadoop's connectors."""

import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit

from ..credentials import aws_credentials, aws_region, azure_key, azure_token

CONNECTORS = {
    "s3": ("hadoop-aws", "org.apache.hadoop.fs.s3a.S3AFileSystem"),
    "abfss": ("hadoop-azure", "org.apache.hadoop.fs.azurebfs.SecureAzureBlobFileSystem"),
}


class CloudStorage:
    """Gives a Spark session the connector and the credentials for the bucket or account of a URL.

    The connector is downloaded on first use. Spark has to be running to tell its Hadoop version.
    """

    def __init__(self, session, location: str):
        self.session = session
        self.credentials = None  # the ones for S3, which can expire during a run
        self.tokens: TokenServer | None = None  # the ones for Azure
        url = urlsplit(location)
        self._add_connector(url.scheme)
        if url.scheme == "s3":
            self._sign_in_to_s3()
        else:
            self._sign_in_to_azure(location, url.hostname)

    def _add_connector(self, scheme: str) -> None:
        name, filesystem = CONNECTORS[scheme]
        version = self.session._jvm.org.apache.hadoop.util.VersionInfo.getVersion()
        self.session.sql(f"ADD JAR ivy://org.apache.hadoop:{name}:{version}")
        # By default Hadoop only looks for classes in the jars that Spark started with.
        loader = self.session._jsparkSession.sharedState().jarClassLoader()
        self.session._jsc.hadoopConfiguration().setClassLoader(loader)
        self.session.conf.set(f"fs.{scheme}.impl", filesystem)

    def _sign_in_to_s3(self) -> None:
        self.credentials = aws_credentials()
        self.renew()
        # Unlike the settings of S3A, system properties can change after the first read.
        provider = "software.amazon.awssdk.auth.credentials.SystemPropertyCredentialsProvider"
        self.session.conf.set("fs.s3a.aws.credentials.provider", provider)
        self.session.conf.set("fs.s3a.endpoint.region", aws_region())

    def _sign_in_to_azure(self, location: str, host: str) -> None:
        if key := azure_key(location):
            self.session.conf.set(f"fs.azure.account.key.{host}", key)
            return
        # The connector can't take a token, but it can ask for one as if it were on an Azure VM.
        self.tokens = TokenServer()
        for name, value in (
            ("auth.type", "OAuth"),
            ("oauth.provider.type", "org.apache.hadoop.fs.azurebfs.oauth2.MsiTokenProvider"),
            ("oauth2.msi.endpoint", self.tokens.url),
        ):
            self.session.conf.set(f"fs.azure.account.{name}.{host}", value)

    def renew(self) -> None:
        """Pass on the current AWS keys. Those of aws login last 15 minutes."""
        if self.credentials:
            keys = self.credentials.get_frozen_credentials()
            system = self.session._jvm.java.lang.System
            system.setProperty("aws.accessKeyId", keys.access_key)
            system.setProperty("aws.secretAccessKey", keys.secret_key)
            system.setProperty("aws.sessionToken", keys.token or "")

    def close(self) -> None:
        # Hadoop would reuse the connection with its credentials in the next session.
        self.session._jvm.org.apache.hadoop.fs.FileSystem.closeAll()
        if self.tokens:
            self.tokens.close()


class TokenServer:
    """Gives the Azure tokens of any sign-in to the connector, which asks again as they expire.

    It only listens on this machine, at an address that other users can't guess.
    """

    def __init__(self):
        azure_token()  # Fail here if there is no sign-in, because the connector would keep trying.
        path = f"/{secrets.token_urlsafe()}"

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if urlsplit(self.path).path != path:
                    return self.send_error(404)
                # azure_token also keeps each token for ten minutes.
                answer = {"access_token": azure_token(), "expires_on": int(time.time()) + 600}
                body = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass  # The default prints every request.

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}{path}"
        Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
