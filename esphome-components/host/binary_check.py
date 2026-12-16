"""Inspect, never execute, a panel image. No version allowlist or network IO.

These checks reject structural/ABI mismatches, not every ARM instruction,
kernel syscall incompatibility or runtime bug. Keep target toolchain settings.
"""
from pathlib import Path
import hashlib
import os
import stat
import struct

from esphome.core import EsphomeError


def check_panel_binary(binary):
    def require(ok, reason):
        if not ok:
            raise EsphomeError(f"TPP06: incompatible OTA image: {reason}")

    try:
        require(stat.S_ISREG(Path(binary).stat().st_mode), "regular executable file required")
        with Path(binary).open("rb") as stream:
            size = stream.seek(0, 2)
            require(52 <= size <= 256 * 1024 * 1024, "invalid executable size")
            stream.seek(0)
            header = stream.read(52)
            require(len(header) == 52 and header[:7] == b"\x7fELF\x01\x01\x01",
                    "ELF32 little-endian required")
            (kind, machine, version, entry, phoff, _, flags, ehsize,
             phsize, phnum, _, _, _) = struct.unpack_from("<HHIIIIIHHHHHH", header, 16)
            require(kind == 2 and machine == 40 and version == 1, "ARM executable required")
            require(flags & 0xFF000000 == 0x05000000, "ARM EABI5 required")
            require(flags & 0x200 and not flags & 0x400, "soft-float ABI required")
            require(ehsize == 52 and phsize == 32 and 0 < phnum < 0xFFFF
                    and phoff >= ehsize and phoff + phsize * phnum <= size,
                    "invalid program header table")
            stream.seek(phoff)
            executable_entry = False
            for _ in range(phnum):
                record = stream.read(32)
                require(len(record) == 32, "truncated program header")
                ptype, offset, vaddr, _, filesz, memsz, perms, _ = struct.unpack("<IIIIIIII", record)
                require(ptype not in (2, 3), "dynamic loading is not supported on this target")
                require(offset + filesz <= size, "truncated segment")
                if ptype == 1:
                    require(filesz <= memsz, "invalid load segment")
                    if perms & 1 and vaddr <= entry < vaddr + filesz:
                        executable_entry = True
            require(executable_entry, "entry point outside executable file-backed segments")
    except OSError as error:
        raise EsphomeError("TPP06: cannot read OTA executable; compile it before uploading") from error
    return Path(binary)


def plan_panel_ota(binary, available_bytes, previous_copy_bytes=0, reserve_bytes=2 * 1024 * 1024):
    """Offline preflight plan, NOT an uploader or permission to reboot.

    The caller must measure free space on the actual staging filesystem just
    before transfer and verify this digest again on the staged target file.
    previous_copy_bytes is extra space for a COPY, not the already allocated
    running executable. No reclaim, deletion or automatic rollback is assumed.
    """
    for value in (available_bytes, previous_copy_bytes, reserve_bytes):
        if type(value) is not int or value < 0:
            raise EsphomeError("TPP06: OTA capacity inputs must be non-negative byte counts")
    path = check_panel_binary(binary)
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise EsphomeError("TPP06: OTA image must be a regular file")
            read_bytes = 0
            while chunk := stream.read(1024 * 1024):
                read_bytes += len(chunk)
                if read_bytes > before.st_size:
                    raise EsphomeError("TPP06: OTA image changed during preflight")
                digest.update(chunk)
            after = os.fstat(stream.fileno())
        current = path.stat()
    except OSError as error:
        raise EsphomeError("TPP06: cannot fingerprint selected OTA image") from error
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns, item.st_ctime_ns)
    if read_bytes != before.st_size or identity(before) != identity(after) or identity(after) != identity(current):
        raise EsphomeError("TPP06: OTA image changed during preflight")
    check_panel_binary(path)
    try:
        if identity(path.stat()) != identity(after):
            raise EsphomeError("TPP06: OTA image changed during preflight")
    except OSError as error:
        raise EsphomeError("TPP06: OTA image disappeared during preflight") from error
    needed = read_bytes + previous_copy_bytes + reserve_bytes
    return {
        "format": 1, "scope": "preflight_only", "image_bytes": read_bytes,
        "sha256": digest.hexdigest(), "available_bytes": available_bytes,
        "previous_copy_bytes": previous_copy_bytes, "reserve_bytes": reserve_bytes,
        "required_free_bytes": needed, "space_sufficient": available_bytes >= needed,
        "missing_bytes": max(0, needed - available_bytes),
        "runtime_compatible": "not_proven", "rollback_installed": False,
        "must_recheck_before_commit": True,
    }
