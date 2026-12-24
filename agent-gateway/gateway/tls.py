"""TLS for the device port."""

import logging
import os
import ssl
from pathlib import Path

import grpc

logger = logging.getLogger("gateway.tls")


class CertificateSource:
    """Loads the certificate and key, and again when either file changes, so
    a renewed certificate is used without dropping connected devices."""

    def __init__(self, cert_file: str, key_file: str) -> None:
        self._files = (cert_file, key_file)
        self._seen = self._stamp()
        self.current = self._load()

    def _stamp(self) -> tuple:
        return tuple((st.st_mtime_ns, st.st_ino) for st in map(os.stat, self._files))

    def _load(self) -> grpc.ServerCertificateConfiguration:
        # Raises if either file is not PEM or the key is not the certificate's;
        # gRPC itself would only fail later, on every handshake.
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(*self._files, password="")
        cert, key = (Path(path).read_bytes() for path in self._files)
        return grpc.ssl_server_certificate_configuration([(key, cert)])

    def refresh(self) -> grpc.ServerCertificateConfiguration | None:
        """Called by gRPC for each handshake; None keeps the current one."""
        try:
            stamp = self._stamp()
            if stamp == self._seen:
                return None
            self.current = self._load()
            self._seen = stamp
        except (OSError, ssl.SSLError):
            # Also the moment between replacing the two files.
            logger.exception("cannot load the new TLS certificate; still using the old one")
            return None
        logger.info("TLS certificate reloaded")
        return self.current


def server_credentials(cert_file: str, key_file: str) -> grpc.ServerCredentials:
    source = CertificateSource(cert_file, key_file)
    return grpc.dynamic_ssl_server_credentials(source.current, source.refresh)
