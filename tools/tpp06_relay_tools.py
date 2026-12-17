"""Verified file-check applets for minimal Linux; no relay/boot activation.

The auxiliary BusyBox is already pinned for NAND acquisition. Here ONLY stat
and sha256sum are invoked, under its required basename `busybox`. It is never
installed as the system BusyBox. MD5 bootstraps transport/corruption checks only;
a complete PC read-back must match the pinned SHA-256 before first execution.
"""
from pathlib import Path
import re
import shlex
import shutil

import tpp06_assistant_jobs as jobs

DIRECTORY = "/data/tpp06-relay-tools"
BINARY = DIRECTORY + "/busybox"
SIZE = 1109128
LIBRARY = jobs.PROJECT_ROOT / "device/relay-service/file_checks.sh"


def prelude():
    return LIBRARY.read_text(encoding="ascii") + "\nrelay_file_checks_init || exit 1\n"


class FileCheckSession:
    """Adds validated applets only to relay maintenance scripts, not globally."""
    def __init__(self, session):
        self.session = session

    def __getattr__(self, name):
        return getattr(self.session, name)

    def run_root(self, script, **kwargs):
        return self.session.run_root(prelude() +
            '\nstat() { relay_stat "$@"; }\nsha256sum() { relay_sha256sum "$@"; }\n' + script, **kwargs)

    def remote_checksum(self, path):
        result = self.run_root("relay_sha256sum " + shlex.quote(path), check=False)
        # Framing handles login echoes; require one unambiguous digest line.
        matches = re.findall(r"^([0-9a-f]{64})  [^\r\n]+\r?$", result.stdout, re.M)
        return ("sha256", matches[0]) if result.returncode == 0 and len(matches) == 1 else None


def compatible_session(session):
    return session if isinstance(session, FileCheckSession) else FileCheckSession(session)


def prepare(session, parent, artifacts):
    """Explicit prerequisite installation only; no supervisor/client changes.

    An interrupted operation is NOT replayed. Keep its private journal and
    copies for inspection; an existing destination (even empty) is refused.
    This function is not called at assistant startup or by ESPHome OTA.
    """
    source = jobs.pinned_artifact(artifacts, "nandtool")
    jobs.require(source.stat().st_size == SIZE, "Taille de l’outil auxiliaire inattendue.")
    jobs.require(shutil.disk_usage(Path(parent).expanduser()).free >= 4 * SIZE,
                 "Place PC insuffisante pour l’outil et ses relectures privées.")
    before = jobs.identity(session)
    jobs.require(before["esphome_actif"] and not before["application_tuya_active"],
                 "Préparation réservée à un panneau sous ESPHome seul.")
    session.run_root(f"set -e\ntest ! -e {DIRECTORY}\ntest ! -L {DIRECTORY}\n"
                     f"test \"$(df -Pk /data | awk 'END {{print $4}}')\" -ge 12000")
    job = jobs.Job(session, parent, "relay-tools")
    jobs.require(job.record["before"]["MAC"] == before["MAC"] and job.record["before"]["BOOT"] == before["BOOT"],
                 "Panneau ou démarrage changé.")
    job.phase("relay-tools-upload-intent")
    remote = job.upload(source, "busybox")
    # Download BEFORE chmod or execution. Transport's legacy MD5 is insufficient
    # here: compare the entire returned file with the locally pinned SHA-256.
    readback = job.directory / "busybox.readback"
    session.download(remote, readback)
    jobs.require(readback.is_file() and not readback.is_symlink() and readback.stat().st_size == SIZE and
                 jobs.sha256_file(readback) == jobs.PINS["nandtool"],
                 "Relecture de l’outil différente ; aucune exécution autorisée.")
    session.run_root(f"chmod 700 {remote}")
    check_staged = f"set -e\nTPP06_RELAY_TOOLS_DIR={job.remote}\n" + prelude()
    # Force the private applets even on a PC/native shell with stat present.
    check_staged += (f'test "$("{remote}" stat -c \'%u:%a:%h:%s\' "{remote}")" = 0:700:1:{SIZE}\n'
                     f'test "$("{remote}" sha256sum "{remote}" | cut -d " " -f 1)" = {jobs.PINS["nandtool"]}')
    session.run_root(check_staged)
    job.phase("relay-tools-install-intent")
    # Root-private destination, no replacement and no modification of PATH.
    session.run_root(f"set -e\numask 077\n"
                     f'test "$(cat /proc/sys/kernel/random/boot_id)" = {before["BOOT"]}\n'
                     f"mkdir {DIRECTORY}\ncp {remote} {BINARY}\nchmod 700 {BINARY}\nsync")
    installed = job.directory / "busybox.installed-readback"
    session.download(BINARY, installed)
    jobs.require(installed.is_file() and not installed.is_symlink() and installed.stat().st_size == SIZE and
                 jobs.sha256_file(installed) == jobs.PINS["nandtool"],
                 "Copie installée différente ; aucune mise en service autorisée.")
    # Only read-only applets. Explicit path also validates on native-stat hosts.
    session.run_root(f'set -e\ntest "$("{BINARY}" stat -c \'%u:%a\' {DIRECTORY})" = 0:700\n' +
                     f'test "$("{BINARY}" stat -c \'%u:%a:%h:%s\' {BINARY})" = 0:700:1:{SIZE}')
    return dict(job.finish("relay-tools-ready"),
                limite="Outils de contrôle uniquement. Aucun relais, réseau, programme ESPHome ou démarrage modifié.")
