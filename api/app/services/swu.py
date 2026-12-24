"""Reads the head of a SWUpdate package (.swu): a cpio "newc" archive whose
first two files are sw-description and its signature."""

import re

_HEADER = 110
_MAX_DESCRIPTION = 256 * 1024
# Enough for both files with their headers.
HEAD_BYTES = _MAX_DESCRIPTION + 64 * 1024


class InvalidPackage(Exception):
    pass


def _entry(head: bytes, offset: int) -> tuple[str, bytes, int]:
    """(name, content, offset of the next entry) of the entry at `offset`."""
    header = head[offset : offset + _HEADER]
    if len(header) < _HEADER or header[:6] not in (b"070701", b"070702"):
        raise InvalidPackage("not a .swu (cpio) package")
    try:
        file_size, name_size = int(header[54:62], 16), int(header[94:102], 16)
    except ValueError as exc:
        raise InvalidPackage("damaged cpio header") from exc
    name_at = offset + _HEADER
    data_at = -(-(name_at + name_size) // 4) * 4
    if file_size > _MAX_DESCRIPTION or data_at + file_size > len(head):
        raise InvalidPackage("sw-description or its signature is missing, cut off or too large")
    name = head[name_at : name_at + name_size].rstrip(b"\0").decode("utf-8", "replace")
    return name, head[data_at : data_at + file_size], -(-(data_at + file_size) // 4) * 4


def package_version(head: bytes) -> str:
    """The version in sw-description. Raises InvalidPackage for anything a
    device would refuse before even looking at the images."""
    name, description, after = _entry(head, 0)
    if name != "sw-description":
        raise InvalidPackage("the first file is not sw-description")
    if _entry(head, after)[0] != "sw-description.sig":
        raise InvalidPackage("the package is not signed; devices refuse unsigned packages")
    text = re.sub(r"/\*.*?\*/", "", description.decode("utf-8", "replace"), flags=re.S)
    match = re.search(r'\bversion\s*=\s*"([^"]*)"', text)
    if match is None:
        raise InvalidPackage("sw-description has no version")
    return match.group(1)
