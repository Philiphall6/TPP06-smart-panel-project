import fcntl
import hashlib
import logging
import os
from pathlib import Path
import platform
import re
import sys
import tarfile
import urllib.request

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.const import (
    CONF_MAC_ADDRESS,
    CONF_USE_ADDRESS,
    KEY_CORE,
    KEY_FRAMEWORK_VERSION,
    KEY_TARGET_FRAMEWORK,
    KEY_TARGET_PLATFORM,
    PLATFORM_HOST,
    ThreadModel,
    Toolchain,
)
from esphome.core import CORE, EsphomeError
from esphome.storage_json import StorageJSON
from esphome.types import ConfigType

from .const import KEY_HOST
from .address import install_address_bridge
from .binary_check import check_panel_binary

# force import gpio to register pin schema
from .gpio import host_pin_to_code  # noqa: F401

CODEOWNERS = ["@esphome/core", "@clydebarrow"]
AUTO_LOAD = ["network", "preferences"]
DOMAIN = "host"
IS_TARGET_PLATFORM = True

_LOGGER = logging.getLogger(__name__)
CONF_CROSS_COMPILE = "cross_compile"
CONF_URL = "url"
CONF_SHA256 = "sha256"
CONF_DIRECTORY = "directory"
CONF_PREFIX = "prefix"
CONF_NETWORK_INTERFACE = "network_interface"

def ota_image(binary):
    """Check the actual selected image, including CLI --file, before transport."""
    if CORE.config and CONF_CROSS_COMPILE in CORE.config.get(DOMAIN, {}):
        check_panel_binary(binary)
    return binary


def upload_program(config, args, host):
    """Preflight only; False leaves sending and encryption to ESPHome."""
    if CONF_CROSS_COMPILE in config.get(DOMAIN, {}):
        check_panel_binary(getattr(args, "file", None) or CORE.firmware_bin)
    return False


def install_ota_image_check(config):
    if CONF_CROSS_COMPILE not in config:
        return
    # The upstream registry does not auto-probe external overrides of in-tree
    # platforms. Register our image-only hook; leave transport/encryption alone.
    from esphome import platform_hooks
    registry = getattr(platform_hooks, "PLATFORM_HOOKS", None)
    resolver = getattr(platform_hooks, "get_platform_hook", None)
    if not isinstance(registry, dict) or "upload_program" not in registry or not callable(resolver):
        raise cv.Invalid("TPP06: OTA image-check API is unavailable; cannot check uploads")
    registry["upload_program"] = registry["upload_program"] | {PLATFORM_HOST}
    if resolver(PLATFORM_HOST, "upload_program") is not upload_program:
        raise cv.Invalid("TPP06: OTA image-check hook could not be registered")
    # Newer ESPHome also offers a hook after selecting/transforming an image.
    # Feature detection, never a version comparison; older releases retain
    # the upload preflight above and do not need this additional hook.
    if "ota_image" in registry:
        registry["ota_image"] = registry["ota_image"] | {PLATFORM_HOST}
        if resolver(PLATFORM_HOST, "ota_image") is not ota_image:
            raise cv.Invalid("TPP06: selected-image check could not be registered")


def validate_network_interface(value):
    value = cv.string_strict(value)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", value):
        raise cv.Invalid("Expected a Linux interface name of 1 to 15 characters")
    return value


def validate_identity(config):
    if CONF_NETWORK_INTERFACE in config and CONF_MAC_ADDRESS in config:
        raise cv.Invalid("Use network_interface for the real MAC, or mac_address, not both")
    if CONF_NETWORK_INTERFACE not in config and CONF_MAC_ADDRESS not in config:
        # Preserve upstream behavior for existing non-TPP06 host configurations.
        config[CONF_MAC_ADDRESS] = cv.mac_address("98:35:69:ab:f6:79")
    return config

DEFAULT_TOOLCHAIN_URL = (
    "https://toolchains.bootlin.com/downloads/releases/toolchains/"
    "armv5-eabi/tarballs/armv5-eabi--uclibc--stable-2026.08-1.tar.xz"
)
DEFAULT_TOOLCHAIN_SHA256 = "2e78440c4b37a9c84d6165f12fd2525e72bf88c32445e1c3400d1e01384c92ce"
DEFAULT_TOOLCHAIN_DIRECTORY = "armv5-eabi--uclibc--stable-2026.08-1"
DEFAULT_TOOLCHAIN_PREFIX = "arm-buildroot-linux-uclibcgnueabi"

ZIG_VERSION = "0.17.1"
ZIG_AARCH64_URL = (
    f"https://ziglang.org/download/{ZIG_VERSION}/zig-aarch64-linux-{ZIG_VERSION}.tar.xz"
)
ZIG_AARCH64_SHA256 = "a1546d5646eb184437918d6635ca6b762a0e889eac09cef720ee7a1ed3fe7795"
ZIG_AARCH64_DIRECTORY = f"zig-aarch64-linux-{ZIG_VERSION}"
ZIG_X86_64_URL = f"https://ziglang.org/download/{ZIG_VERSION}/zig-x86_64-linux-{ZIG_VERSION}.tar.xz"
ZIG_X86_64_SHA256 = "3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a"
ZIG_X86_64_DIRECTORY = f"zig-x86_64-linux-{ZIG_VERSION}"

CROSS_COMPILE_SCHEMA = cv.Schema(
    {
        cv.Optional(CONF_URL, default=DEFAULT_TOOLCHAIN_URL): cv.url,
        cv.Optional(CONF_SHA256, default=DEFAULT_TOOLCHAIN_SHA256): cv.All(
            cv.string_strict, cv.Length(min=64, max=64)
        ),
        cv.Optional(CONF_DIRECTORY, default=DEFAULT_TOOLCHAIN_DIRECTORY): cv.string_strict,
        cv.Optional(CONF_PREFIX, default=DEFAULT_TOOLCHAIN_PREFIX): cv.string_strict,
    }
)


def set_core_data(config: ConfigType) -> ConfigType:
    install_ota_image_check(config)
    install_address_bridge()
    CORE.data[KEY_HOST] = {}
    CORE.data[KEY_CORE][KEY_TARGET_PLATFORM] = PLATFORM_HOST
    CORE.data[KEY_CORE][KEY_TARGET_FRAMEWORK] = "host"
    CORE.data[KEY_CORE][KEY_FRAMEWORK_VERSION] = cv.Version(1, 0, 0)
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.Optional(CONF_MAC_ADDRESS): cv.mac_address,
            cv.Optional(CONF_NETWORK_INTERFACE): validate_network_interface,
            cv.Optional(CONF_CROSS_COMPILE): CROSS_COMPILE_SCHEMA,
            # Deployment address only: never changes Linux Wi-Fi or DHCP.
            cv.Optional(CONF_USE_ADDRESS): cv.All(cv.string_strict, cv.domain),
        }
    ),
    validate_identity,
    # The host builds with the machine's own compiler through ninja; there
    # is no PlatformIO backend, so a CLI --toolchain must name this one
    cv.resolve_toolchain("host", (Toolchain.HOST,), Toolchain.HOST),
    set_core_data,
)


async def to_code(config: ConfigType) -> None:
    cg.add_build_flag("-DUSE_HOST")
    cg.add_define("USE_NATIVE_64BIT_TIME")
    # The prefs file finds stored preferences by key, so key migration is possible
    cg.add_define("USE_PREFERENCE_KEY_LOOKUP")
    if CONF_NETWORK_INTERFACE in config:
        cg.add_define("USE_ESPHOME_HOST_NETWORK_INTERFACE", config[CONF_NETWORK_INTERFACE])
    else:
        cg.add_define("USE_ESPHOME_HOST_MAC_ADDRESS", config[CONF_MAC_ADDRESS].parts)
    cg.set_cpp_standard("gnu++20")
    cg.add_define("ESPHOME_BOARD", "host")
    cg.add_define("ESPHOME_VARIANT", "HOST")
    cg.add_define(ThreadModel.MULTI_ATOMICS)


def get_download_types(storage_json: StorageJSON) -> list[dict[str, str]]:
    """Download entries for a built host program; same contract as
    ``esp32.get_download_types`` (title / description / file / download)."""
    if storage_json.firmware_bin_path is None:
        return []
    return [
        {
            "title": "Executable",
            "description": "Native program for the machine this was built on; "
            "copy it to the host and run it.",
            "file": "program",
            "download": storage_json.name,
        }
    ]


# Called by __main__.compile_program; True means this platform built the
# program itself instead of falling through to the PlatformIO toolchain.
def run_compile(args: object, config: ConfigType) -> bool:
    from esphome.host import toolchain

    if sys.platform == "win32":
        # Here, not in validation: `esphome config` must keep working
        raise EsphomeError(
            "The host platform uses POSIX interfaces and does not build on "
            "Windows; use WSL or a Linux or macOS machine"
        )
    if cross_compile := config[DOMAIN].get(CONF_CROSS_COMPILE):
        _configure_cross_compiler(cross_compile)
    if toolchain.run_compile(config, CORE.verbose) != 0:
        raise EsphomeError("Host build failed")
    if CONF_CROSS_COMPILE in config[DOMAIN]:
        check_panel_binary(CORE.firmware_bin)
        _LOGGER.info("TPP06 executable checks passed (not a runtime stability guarantee)")
    return True


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _download_toolchain(url: str, destination: Path, expected_sha256: str) -> None:
    partial = destination.with_suffix(destination.suffix + ".part")
    _LOGGER.info("Downloading a verified TPP06 compiler archive (first build only)")
    try:
        with urllib.request.urlopen(url, timeout=120) as response, partial.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        actual = _sha256(partial)
        if actual.lower() != expected_sha256.lower():
            partial.unlink(missing_ok=True)
            raise EsphomeError(
                f"TPP06 toolchain checksum mismatch: expected {expected_sha256}, got {actual}"
            )
        partial.replace(destination)
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def _configure_cross_compiler(config: ConfigType) -> None:
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64"):
        _configure_zig_cross_compiler()
        return

    if machine not in ("x86_64", "amd64"):
        raise EsphomeError(
            f"Unsupported Device Builder architecture {machine!r}; "
            "TPP06 compilation supports x86-64 and ARM64 hosts"
        )

    # The previous default uClibc uses statx without an ENOSYS fallback;
    # lstat/fstat therefore fail on the real 4.4 panel. Use the same musl
    # target as ARM64 Builder, not a different libc depending on the PC CPU.
    defaults = {CONF_URL: DEFAULT_TOOLCHAIN_URL, CONF_SHA256: DEFAULT_TOOLCHAIN_SHA256,
                CONF_DIRECTORY: DEFAULT_TOOLCHAIN_DIRECTORY, CONF_PREFIX: DEFAULT_TOOLCHAIN_PREFIX}
    if all(config.get(key, value) == value for key, value in defaults.items()):
        _configure_zig_cross_compiler()
    else:
        _configure_bootlin_cross_compiler(config)


def _configure_bootlin_cross_compiler(config: ConfigType) -> None:
    if config[CONF_SHA256].lower() == DEFAULT_TOOLCHAIN_SHA256:
        raise EsphomeError("TPP06: this uClibc archive requires statx unavailable on the panel; "
                           "use cross_compile: {} for the musl compiler")
    cache = CORE.relative_internal_path("tpp06-armv5-toolchain")
    cache.mkdir(parents=True, exist_ok=True)
    archive_path = cache / "toolchain.tar.xz"
    prefix_path = cache / config[CONF_DIRECTORY] / "bin" / config[CONF_PREFIX]
    lock_path = cache / ".install.lock"

    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        compiler = Path(f"{prefix_path}-gcc")
        if not compiler.is_file():
            if not archive_path.is_file() or _sha256(archive_path).lower() != config[CONF_SHA256].lower():
                archive_path.unlink(missing_ok=True)
                _download_toolchain(config[CONF_URL], archive_path, config[CONF_SHA256])
            _LOGGER.info("Extracting the TPP06 ARMv5 toolchain into the ESPHome cache")
            with tarfile.open(archive_path, "r:xz") as archive:
                archive.extractall(cache, filter="data")
        if not compiler.is_file():
            raise EsphomeError(f"TPP06 cross compiler missing after extraction: {compiler}")

    tools = {
        "CC": "gcc",
        "CXX": "g++",
        "AR": "ar",
        "OBJDUMP": "objdump",
        "READELF": "readelf",
    }
    for variable, suffix in tools.items():
        executable = Path(f"{prefix_path}-{suffix}")
        if not executable.is_file():
            raise EsphomeError(f"TPP06 toolchain program is missing: {executable}")
        os.environ[variable] = str(executable)
    architecture_flags = " -march=armv5te -marm -mfloat-abi=soft"
    os.environ["CC"] += architecture_flags
    os.environ["CXX"] += architecture_flags
    os.environ["ESPHOME_PCH_ENABLE"] = "0"


def _configure_zig_cross_compiler() -> None:
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64"):
        directory, url, checksum = ZIG_AARCH64_DIRECTORY, ZIG_AARCH64_URL, ZIG_AARCH64_SHA256
    elif machine in ("x86_64", "amd64"):
        directory, url, checksum = ZIG_X86_64_DIRECTORY, ZIG_X86_64_URL, ZIG_X86_64_SHA256
    else:
        raise EsphomeError(f"Unsupported Zig compiler host {machine!r}")
    cache = CORE.relative_internal_path("tpp06-armv5-zig")
    cache.mkdir(parents=True, exist_ok=True)
    archive_path = cache / f"{directory}.tar.xz"
    install_path = cache / directory
    zig = install_path / "zig"
    lock_path = cache / ".install.lock"

    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if not zig.is_file():
            if (
                not archive_path.is_file()
                or _sha256(archive_path).lower() != checksum
            ):
                archive_path.unlink(missing_ok=True)
                _download_toolchain(
                    url, archive_path, checksum
                )
            _LOGGER.info("Extracting the %s Zig compiler into the ESPHome cache", machine)
            with tarfile.open(archive_path, "r:xz") as archive:
                archive.extractall(cache, filter="data")
        if not zig.is_file():
            raise EsphomeError(f"TPP06 Zig compiler missing after extraction: {zig}")

        target = "-target arm-linux-musleabi -mcpu=arm926ej_s -DTPP06_ZIG_TOOLCHAIN"
        wrappers = {
            "zig-cc": f'#!/bin/sh\nexec "{zig}" cc {target} "$@"\n',
            "zig-cxx": f'#!/bin/sh\nexec "{zig}" c++ {target} "$@"\n',
            "zig-ar": f'#!/bin/sh\nexec "{zig}" ar "$@"\n',
        }
        for name, contents in wrappers.items():
            wrapper = cache / name
            if not wrapper.is_file() or wrapper.read_text() != contents:
                wrapper.write_text(contents)
                wrapper.chmod(0o755)

    os.environ["CC"] = str(cache / "zig-cc")
    os.environ["CXX"] = str(cache / "zig-cxx")
    os.environ["AR"] = str(cache / "zig-ar")
    # Zig has no objdump/readelf subcommands; they are not needed to compile.
    os.environ.pop("OBJDUMP", None)
    os.environ.pop("READELF", None)
    os.environ["ESPHOME_PCH_ENABLE"] = "0"
