"""Cloud storage for the Spark that murebench starts, which comes without Hadoop's connectors."""

from urllib.parse import urlsplit

from ..credentials import aws_credentials, aws_region, azure_key, azure_sas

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
        # The connector can't take a token, only a signature made with it.
        self.session.conf.set(f"fs.azure.sas.fixed.token.{host}", azure_sas(location))
        self.session.conf.set(f"fs.azure.account.auth.type.{host}", "SAS")
        # Finding this out needs access to the root. These signatures only work when it is true.
        self.session.conf.set(f"fs.azure.account.hns.enabled.{host}", "true")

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
