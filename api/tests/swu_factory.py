"""Builds small but well-formed .swu packages (cpio "newc")."""


def _entry(name: str, data: bytes) -> bytes:
    raw = name.encode() + b"\0"
    fields = [1, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(raw), 0]
    out = b"070701" + b"".join(b"%08X" % f for f in fields) + raw
    out += b"\0" * (-len(out) % 4)
    return out + data + b"\0" * (-len(data) % 4)


def make_swu(version: str, *, signed: bool = True, image: bytes = b"rootfs" * 100) -> bytes:
    description = f'software =\n{{\n /* version = "9" */\n version = "{version}";\n}};\n'.encode()
    out = _entry("sw-description", description)
    if signed:
        out += _entry("sw-description.sig", b"\1" * 512)
    return out + _entry("rootfs.ext4.gz", image) + _entry("TRAILER!!!", b"")
