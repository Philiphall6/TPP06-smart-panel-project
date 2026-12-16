"""Inactive relay-migration staging. No activation, stop, reboot or GPIO command.

Use the assistant's private operation journal and device-wide maintenance lock.
Reconciliation only reads: a lost reply must never replay a transfer or release
a lock whose outcome is uncertain. Activation is deliberately a separate journalled
transaction, not a sequence of copies appended to this staging operation.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil

import tpp06_assistant_jobs as jobs
from tpp06_assistant_core import AssistantError, PROJECT_ROOT, inspect_firmware
from tpp06_tuya_cutter import sha256_file
from tpp06_relay_contract import check as check_relay_contract
from tpp06_relay_tools import compatible_session

BASE = jobs.BASE
ACTION = "relay-stage"
MAX_BINARY = 128 * 1024 * 1024
MAX_PREF_FILES = 64  # Also bounds the duplicated metadata below the journal's 64 KiB limit.
RESERVE = 8 * 1024 * 1024
# Conservative allowance for journals, directories, markers and filesystem
# allocation. Do not count space reclaimed by stopping/rebooting the old UI.
HANDOFF_OVERHEAD = 512 * 1024
FIXED = {
    "program": BASE + "/esphome/esphome",
    "launcher": jobs.LAUNCHER,
    **{name: BASE + "/" + name for name in (
        "mode", "boot_policy", "network_mode", "local_control_confirmed",
        "persistent_confirmed", "no_stock_fallback")},
}
PAYLOADS = ("candidate-esphome", "candidate-relay-service",
            "candidate-supervisor.sh", "candidate-relay-start.sh")
PHASES = {"created", "locked", "relay-backup-intent", "relay-upload-intent",
          "relay-verify-intent", "relay-staged-inactive"}
LIMIT = ("Préparation inactive uniquement. Le contrat compilé contrôle le backend et le protocole, "
         "pas les identifiants HA ni le bon fonctionnement matériel. Bascule et reboot sont des étapes distinctes "
         "avec confirmation ; aucun retour arrière automatique. "
         "Le YAML sélectionné est conservé, pas ses secrets ni ses fichiers inclus séparément.")


def _manifest_item(path, digest, size):
    return {"target": path, "sha256": digest, "bytes": size}


def _local(path, maximum=MAX_BINARY):
    path = Path(path)
    jobs.require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= maximum,
                 "Fichier candidat absent, lié ou trop volumineux.")
    return _manifest_item(str(path), sha256_file(path), path.stat().st_size)


def _snapshot_script():
    # No file content (including preferences) is printed into the console.
    script = f"""set -e
# TPP06_RELAY_STAGE_INVENTORY_V1
test -d {BASE}
test ! -L {BASE}
test -d {BASE}/esphome
test ! -L {BASE}/esphome
test ! -e {BASE}/relay-service
test ! -L {BASE}/relay-service
test ! -e {BASE}/relay-migration
test ! -L {BASE}/relay-migration
test ! -e /var/run/tpp06-relays/control.sock
test ! -L /var/run/tpp06-relays/control.sock
test -e {BASE}/no_stock_fallback
test "$(sed -n '1p' {BASE}/mode)" = esphome
test "$(sed -n '1p' {BASE}/boot_policy)" = persistent
test "$(sed -n '1p' {BASE}/network_mode)" = isolated
test "$(sed -n '1p' {BASE}/local_control_confirmed)" = yes
test "$(sed -n '1p' {BASE}/persistent_confirmed)" = yes
relay_file() {{
    test -f "$2" && test ! -L "$2" || return 1
    info=$(stat -c '%u:%a:%h:%s' "$2")
    digest=$(sha256sum "$2")
    printf 'ASSIST_RELAY_FILE %s %s %s\n' "$1" "$info" "${{digest%% *}}"
}}
printf 'ASSIST_RELAY_FREE %s\n' "$(df -Pk /data | awk 'END {{print $4}}')"
"""
    for name, path in FIXED.items():
        script += f"relay_file {name} {path}\n"
    script += f"""test ! -L {BASE}/esphome/prefs
if [ -e {BASE}/esphome/prefs ]; then
    test -d {BASE}/esphome/prefs
    echo ASSIST_RELAY_PREFS present
    count=0
    for entry in {BASE}/esphome/prefs/* {BASE}/esphome/prefs/.[!.]* {BASE}/esphome/prefs/..?*; do
        [ -e "$entry" ] || [ -L "$entry" ] || continue
        count=$((count + 1))
        [ "$count" -le {MAX_PREF_FILES} ] || exit 1
        name=${{entry##*/}}
        case "$name" in ''|*[!A-Za-z0-9_.-]*) exit 1;; esac
        relay_file "pref:$name" "$entry"
    done
else
    echo ASSIST_RELAY_PREFS absent
fi
"""
    return script


def snapshot(session):
    output = session.run_root(_snapshot_script()).stdout
    jobs.require(len(output) < 65536, "Inventaire trop volumineux.")
    files, free, prefs = {}, None, None
    for line in output.splitlines():
        # ADB's login console may echo the heredoc and prompt, as well as blank
        # lines. Only framed result lines are data; duplicates still fail closed.
        if not line.startswith("ASSIST_RELAY_"):
            continue
        parts = line.removeprefix("ASSIST_RELAY_").split()
        if len(parts) == 2 and parts[0] == "FREE" and free is None and parts[1].isdigit():
            free = int(parts[1]) * 1024
        elif len(parts) == 2 and parts[0] == "PREFS" and prefs is None and parts[1] in ("present", "absent"):
            prefs = parts[1]
        elif len(parts) == 4 and parts[0] == "FILE":
            name, attributes, digest = parts[1:]
            if name in FIXED:
                key, path = name, FIXED[name]
            else:
                jobs.require(re.fullmatch(r"pref:[A-Za-z0-9_.-]{1,128}", name) and name[5:] not in (".", ".."),
                             "Nom de préférence non pris en charge.")
                key, path = "pref_" + str(len([k for k in files if k.startswith("pref_")])), BASE + "/esphome/prefs/" + name[5:]
            jobs.require(key not in files and path not in [v["target"] for v in files.values()], "Inventaire ambigu.")
            jobs.require(re.fullmatch(r"0:[0-7]{3,4}:1:[0-9]{1,12}", attributes) and
                         re.fullmatch(r"[0-9a-f]{64}", digest), "Fichier non privé ou empreinte invalide.")
            _, mode, _, size = attributes.split(":")
            size = int(size)
            jobs.require(size <= (MAX_BINARY if key == "program" else 4 * 1024 * 1024), "Sauvegarde trop volumineuse.")
            files[key] = dict(_manifest_item(path, digest, size), mode=int(mode, 8))
        else:
            raise AssistantError("Inventaire incomplet ou ambigu.")
    jobs.require(free is not None and prefs is not None and set(FIXED) <= files.keys() and len(files) <= len(FIXED) + MAX_PREF_FILES,
                 "Inventaire incomplet.")
    jobs.require(prefs == "present" or set(files) == set(FIXED), "Préférences incohérentes.")
    jobs.require(sum(v["bytes"] for k, v in files.items() if k.startswith("pref_")) <= 4 * 1024 * 1024,
                 "Préférences trop volumineuses.")
    return {"files": files, "prefs": prefs, "free": free}


def _same_snapshot(a, b):
    return a["files"] == b["files"] and a["prefs"] == b["prefs"]


def space_plan(original, payloads):
    """Peak additional NAND bytes; data payloads are renamed, never recopied.

    The launcher crosses into the overlay, so its temporary copy is counted.
    Staged backups remain on NAND and on the PC throughout the migration.
    This is a preflight estimate, followed by actual free-space checks.
    """
    def allocated(item):
        return max(4096, ((item["bytes"] + 4095) // 4096) * 4096)
    backups = sum(allocated(item) for item in original["files"].values())
    candidates = sum(allocated(item) for item in payloads.values())
    handoff = allocated(payloads["candidate-supervisor.sh"]) + HANDOFF_OVERHEAD
    return {"backups": backups, "candidates": candidates, "handoff_extra": handoff,
            "reserve": RESERVE, "before_stage": backups + candidates + handoff + RESERVE,
            "after_stage": handoff + RESERVE}


def _remote_matches(session, path, item):
    # Paths are program constants or derived from validated, bounded identifiers.
    # Check the type before hashing: never follow a staged symlink or read a FIFO.
    result = session.run_root(
        f"test -f {path} && test ! -L {path} && "
        f"test \"$(stat -c '%u:%a:%h:%s' {path})\" = 0:600:1:{item['bytes']}", check=False)
    if result.returncode != 0:
        return False
    return session.remote_checksum(path) == ("sha256", item["sha256"])


def prepare(session, parent, firmware, service, personal_yaml):
    """Explicit staging only; active files/processes/commission marker unchanged."""
    session = compatible_session(session)
    sources = dict(zip(PAYLOADS, (Path(firmware), Path(service),
                    PROJECT_ROOT / "device/tpp06-multiboot.sh", PROJECT_ROOT / "device/tpp06-relay-start.sh")))
    expected = {name: _local(path) for name, path in sources.items()}
    yaml_item = _local(personal_yaml, 4 * 1024 * 1024)
    for name, kind in zip(PAYLOADS[:2], ("client", "service")):
        jobs.require(check_relay_contract(sources[name], kind)["sha256"] == expected[name]["sha256"],
                     "Programme modifié pendant le contrôle ELF.")
    before = jobs.identity(session)
    jobs.require(before["esphome_actif"] and not before["application_tuya_active"],
                 "Préparation réservée à un panneau déjà sous ESPHome seul.")
    original = snapshot(session)
    required = space_plan(original, expected)["before_stage"]
    jobs.require(original["free"] >= required and shutil.disk_usage(Path(parent).expanduser()).free >= required + yaml_item["bytes"],
                 "Place insuffisante pour copies, candidats et réserve. Aucun nettoyage automatique.")
    job = jobs.Job(session, parent, ACTION)
    jobs.require((job.record["before"]["MAC"], job.record["before"]["BOOT"]) == (before["MAC"], before["BOOT"]),
                 "Le panneau a changé ou redémarré pendant la préparation.")
    job.record["relay_stage"] = {
        "version": 1, "original": original,
        "payloads": {k: {"sha256": v["sha256"], "bytes": v["bytes"]} for k, v in expected.items()},
        "yaml": {"sha256": yaml_item["sha256"], "bytes": yaml_item["bytes"]},
    }
    job.phase("relay-backup-intent")
    # Keep the selected YAML on the PC only; it can contain credentials.
    jobs.private_file(job.directory / "personal.yaml.before", Path(personal_yaml).read_bytes())
    jobs.require(_local_matches(job.directory / "personal.yaml.before", yaml_item), "Le YAML a changé pendant la copie.")
    jobs.require(_same_snapshot(original, snapshot(session)), "Les fichiers actifs ont changé ; aucune suite automatique.")
    for name, item in original["files"].items():
        local = job.backup(name, item["target"], item["mode"])
        jobs.require(_local_matches(local, item) and _remote_matches(session, job.remote + "/" + name + ".before", item),
                     "Sauvegarde différente de la source relevée ; candidats non activés.")
    job.phase("relay-upload-intent")
    for name, source in sources.items():
        remote = job.upload(source, name)
        # Staging is deliberately non-executable, even if ADB preserves modes.
        session.run_root(f"chmod 600 {remote}")
        jobs.require(_local_matches(job.directory / ("payload-" + name), expected[name]) and
                     _remote_matches(session, remote, expected[name]), "Candidat transféré différent ; aucune activation.")
    job.phase("relay-verify-intent")
    session.run_root("sync")
    jobs.require(_same_snapshot(original, snapshot(session)), "Les fichiers actifs ont changé pendant la sauvegarde.")
    after = jobs.identity(session)
    jobs.require(after["MAC"] == before["MAC"] and after["BOOT"] == before["BOOT"] and
                 after["esphome_actif"] and not after["application_tuya_active"], "État du panneau changé pendant la préparation.")
    result = job.finish("relay-staged-inactive")
    return dict(result, fichiers_sauvegardes=len(original["files"]), candidats_verifies=len(PAYLOADS),
                activation_disponible=False, limite=LIMIT)


def _local_matches(path, item):
    path = Path(path)
    return (path.is_file() and not path.is_symlink() and path.stat().st_size == item["bytes"] and
            sha256_file(path) == item["sha256"])


def _validate_record(record):
    jobs.require(isinstance(record, dict) and record.get("format") == 2 and record.get("action") == ACTION and
                 record.get("phase") in PHASES and re.fullmatch(r"[0-9a-f]{24}", record.get("job", "")), "Journal relais invalide.")
    before = record.get("before", {})
    jobs.require(isinstance(before, dict) and re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", before.get("MAC", "")) and
                 re.fullmatch(r"[0-9a-f-]{36}", before.get("BOOT", "")), "Identité du journal invalide.")
    stage = record.get("relay_stage")
    if stage is None:
        jobs.require(record["phase"] in ("created", "locked"), "Plan de sauvegarde absent.")
        return None
    jobs.require(isinstance(stage, dict) and stage.get("version") == 1, "Plan relais invalide.")
    original = stage.get("original", {})
    files = original.get("files", {})
    jobs.require(isinstance(files, dict) and set(FIXED) <= files.keys() and len(files) <= len(FIXED) + MAX_PREF_FILES and
                 original.get("prefs") in ("present", "absent"), "Plan de sauvegarde invalide.")
    paths = set()
    for name, item in files.items():
        jobs.require(isinstance(item, dict), "Fichier de sauvegarde invalide.")
        path = item.get("target", "")
        if name in FIXED:
            jobs.require(path == FIXED[name], "Cible du journal modifiée.")
        else:
            jobs.require(re.fullmatch(r"pref_(?:0|[1-9][0-9]{0,2})", name) and
                         int(name[5:]) < MAX_PREF_FILES and
                         re.fullmatch(re.escape(BASE + "/esphome/prefs/") + r"[A-Za-z0-9_.-]{1,128}", path) and
                         path.rsplit("/", 1)[1] not in (".", ".."), "Préférence hors périmètre.")
        jobs.require(path not in paths and type(item.get("mode")) is int and 0 <= item["mode"] <= 0o7777,
                     "Sauvegarde ambiguë.")
        paths.add(path)
    payloads = stage.get("payloads", {})
    jobs.require(isinstance(payloads, dict) and set(payloads) == set(PAYLOADS), "Liste de candidats invalide.")
    for item in [*files.values(), *payloads.values(), stage.get("yaml")]:
        jobs.require(isinstance(item, dict) and type(item.get("bytes")) is int and 0 <= item["bytes"] <= MAX_BINARY and
                     re.fullmatch(r"[0-9a-f]{64}", item.get("sha256", "")), "Empreinte ou taille du journal invalide.")
    return stage


def reconcile(session, journal):
    """Only inventory/hash queries. Never changes the journal, lock or target."""
    session = compatible_session(session)
    path = Path(journal)
    jobs.require(path.name == "operation.json" and path.is_file() and not path.is_symlink() and path.stat().st_size < 65536,
                 "Journal invalide.")
    record = json.loads(path.read_text(encoding="utf-8"))
    stage = _validate_record(record)  # No journal-controlled path is sent before validation.
    state = jobs.identity(session)
    jobs.require(state["MAC"] == record["before"]["MAC"], "Ce journal concerne un autre panneau.")
    report = {"phase_enregistree": record["phase"], "activation_disponible": False, "redemarrage_envoye": False,
              "meme_demarrage": state["BOOT"] == record["before"]["BOOT"], "limite": LIMIT}
    if stage is None:
        return dict(report, etat="Préparation interrompue avant le plan ; aucune opération rejouée.")
    remote = "/data/tpp06-assistant/" + record["job"]
    checks = {"yaml_pc": _local_matches(path.parent / "personal.yaml.before", stage["yaml"])}
    for name, item in stage["original"]["files"].items():
        checks[name + "_pc"] = _local_matches(path.parent / (name + ".before"), item)
        checks[name + "_panneau"] = _remote_matches(session, remote + "/" + name + ".before", item)
    for name, item in stage["payloads"].items():
        checks[name + "_pc"] = _local_matches(path.parent / ("payload-" + name), item)
        checks[name + "_panneau"] = _remote_matches(session, remote + "/" + name, item)
    checks["fichiers_actifs_inchanges"] = _same_snapshot(stage["original"], snapshot(session))
    checks["esphome_seul"] = state["esphome_actif"] and not state["application_tuya_active"]
    intact = all(checks.values()) and report["meme_demarrage"]
    return dict(report, controles=checks, etat="Copies vérifiées, toujours inactives." if intact else
                "Préparation incomplète ou modifiée : contrôle manuel requis, aucune reprise automatique.",
                verrou="Le verrou de maintenance n’a pas été modifié ; ne pas l’effacer pour rejouer une opération.")
