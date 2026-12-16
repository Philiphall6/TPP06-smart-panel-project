"""Read relay build contracts from ELF, never execute the selected program.

Self-description of a trusted build, NOT a signature or hardware qualification.
Matching a string elsewhere in the binary is deliberately insufficient.
"""
from pathlib import Path

from tpp06_assistant_core import AssistantError
from tpp06_assistant_elf import inspect

CLIENT_ACTIVE = b"TPP06_RELAY_CLIENT_V2:linux_service:switch3:1\0"
CLIENT_OBSERVER = b"TPP06_RELAY_CLIENT_V2:linux_service:switch3:0\0"
SERVICE = b"TPP06_RELAY_SERVICE_V2:switch3\0"
PREFLIGHT = b"TPP06_RUNTIME_PREFLIGHT_V1:readonly\0"


def check_preflight(path):
    """Reject legacy binaries before invoking an option they may ignore.

    This is only a capability claim of trusted source code, not authentication
    or proof of runtime compatibility. The actual candidate must be probed too.
    """
    result = inspect(path)
    from elftools.elf.elffile import ELFFile
    with Path(path).open("rb") as stream:
        sections = [s for s in ELFFile(stream).iter_sections() if s.name == ".tpp06.preflight"]
        if len(sections) != 1:
            raise AssistantError("Contrôle Linux sans GPIO absent : recompiler les deux candidats avant la bascule.")
        section = sections[0]
        # SHF_GNU_RETAIN keeps this unreferenced capability marker when the
        # release linker garbage-collects unused data. Still never writable.
        if (section.header.sh_type != "SHT_PROGBITS" or section.header.sh_flags not in (2, 0x200002) or
                section.header.sh_size != len(PREFLIGHT) or
                section.header.sh_offset + section.header.sh_size > result["bytes"] or
                section.data() != PREFLIGHT):
            raise AssistantError("Contrat de contrôle Linux sans GPIO invalide.")
    return result


def check(path, kind="client", *, require_control=True):
    if kind not in ("client", "service"):
        raise AssistantError("Type de contrat relais inconnu.")
    result = inspect(path)
    from elftools.elf.elffile import ELFFile
    section_name = ".tpp06.relay" if kind == "client" else ".tpp06.service"
    with Path(path).open("rb") as stream:
        elf = ELFFile(stream)
        sections = [s for s in elf.iter_sections() if s.name == section_name]
        if len(sections) != 1:
            raise AssistantError("Contrat relais absent ou ambigu : recompiler le bon backend avant la migration.")
        section = sections[0]
        if (section.header.sh_type != "SHT_PROGBITS" or section.header.sh_size > 128 or
                section.header.sh_offset + section.header.sh_size > result["bytes"] or
                section.header.sh_flags != 2):  # allocated, read-only, not compressed/executable
            raise AssistantError("Section du contrat relais invalide.")
        value = section.data()
        accepted = (SERVICE,) if kind == "service" else ((CLIENT_ACTIVE,) if require_control else (CLIENT_ACTIVE, CLIENT_OBSERVER))
        if value not in accepted:
            raise AssistantError("Backend, protocole ou contrôle relais incompatible avec cette migration.")
    return dict(result, relais_backend="linux_service" if kind == "client" else "service",
                relais_protocole=2, relais_commande=value == CLIENT_ACTIVE)
