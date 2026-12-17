#!/usr/bin/env python3
"""Update an already commissioned V2 relay daemon, separately from ESPHome OTA.

No live stop/start or GPIO command. Keep the existing boot scripts, UI, Wi-Fi
and preferences. Hold the existing boot interlock while replacing the daemon
and its commissioning digest. Commit last; reboot is a separate explicit step.
Interrupted operations are inspected, never replayed or rolled back silently.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
from pathlib import Path
import re
import shutil

import tpp06_assistant_jobs as jobs
import tpp06_assistant_relays as stage
from tpp06_assistant_core import safe_failure, connect_adb
from tpp06_relay_contract import check, check_preflight, parse_key_map, service_key_map
from tpp06_relay_handoff import _run, _matches
from tpp06_relay_tools import compatible_session

BASE = jobs.BASE
RELAY = BASE + "/relay-service/tpp06-relay-service"
COMMISSION = BASE + "/relay-service/commissioned"
GUARD = BASE + "/relay-migration"
COMMIT = GUARD + "/commit"
ACTION = "relay-update"
FIXED = {**stage.FIXED,
         "starter": BASE + "/tpp06-relay-start.sh", "service": RELAY,
         "commissioned": COMMISSION, "commit": COMMIT}
SCRIPTS = {"launcher": "device/tpp06-multiboot.sh", "starter": "device/tpp06-relay-start.sh"}
MODIFIED = {"service": 0o700, "commissioned": 0o600, "commit": 0o600}
PHASES = {"created", "locked", "update-backup-intent", "update-upload-intent",
          "update-runtime-intent", "update-hold-intent", "update-payload-intent",
          "update-commit-intent", "update-awaiting-reboot", "update-reboot-intent"}
WARNING = ("Service relais V2 déjà installé uniquement. Sauvegardes privées et contrôle Linux avant remplacement. "
           "Aucun arrêt du service ni reboot ici. Après interruption : contrôler le journal, ne pas rejouer. "
           "Présence avec récupération UART requise ; aucune OTA en parallèle.")


def item(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def snapshot(session):
    """Bounded metadata only; no secrets or preferences printed."""
    script = "set -e\n# TPP06_RELAY_UPDATE_INVENTORY_V1\n"
    for path in (BASE, BASE + "/esphome", BASE + "/relay-service", GUARD):
        script += f"test -d {path}\ntest ! -L {path}\n"
    for path in (BASE + "/relay-service", GUARD):
        script += f'test "$(stat -c %u:%a {path})" = 0:700\n'
    script += """file() {
    test -f "$2" && test ! -L "$2" || return 1
    info=$(stat -c '%u:%a:%h:%s' "$2")
    digest=$(sha256sum "$2")
    printf 'UPDATE_FILE %s %s %s\n' "$1" "$info" "${digest%% *}"
}
printf 'UPDATE_FREE %s\n' "$(df -Pk /data | awk 'END {print $4}')"
"""
    for name, path in FIXED.items():
        script += f"file {name} {path}\n"
    output = session.run_root(script).stdout
    jobs.require(len(output) < 16384, "Inventaire trop volumineux.")
    files, free = {}, None
    for line in output.splitlines():
        if not line.startswith("UPDATE_"):
            continue  # ADB console echoes are not framed data.
        fields = line.split()
        if len(fields) == 2 and fields[0] == "UPDATE_FREE" and free is None and fields[1].isdigit():
            free = int(fields[1]) * 1024
        elif len(fields) == 4 and fields[0] == "UPDATE_FILE":
            _, name, attributes, digest = fields
            jobs.require(name in FIXED and name not in files and
                         re.fullmatch(r"0:[0-7]{3,4}:1:[0-9]{1,9}", attributes) and
                         re.fullmatch(r"[0-9a-f]{64}", digest), "Inventaire non conforme.")
            _, mode, _, size = attributes.split(":")
            files[name] = {"bytes": int(size), "sha256": digest, "mode": int(mode, 8)}
            jobs.require(int(size) <= stage.MAX_BINARY, "Fichier trop volumineux.")
        else:
            raise jobs.AssistantError("Inventaire ambigu.")
    jobs.require(set(files) == set(FIXED) and free is not None, "Inventaire incomplet.")
    for name, mode in MODIFIED.items():
        jobs.require(files[name]["mode"] == mode, "Permissions du service non conformes.")
    for name, source in SCRIPTS.items():
        jobs.require(files[name]["sha256"] == jobs.sha256_file(jobs.PROJECT_ROOT / source),
                     "Scripts Linux différents : mise à jour automatique refusée. Faire qualifier cette variante.")
    return files, free


def running(session, digest):
    """Read only: both forked processes must use the installed daemon inode."""
    jobs.require(re.fullmatch(r"[0-9a-f]{64}", digest), "Empreinte invalide.")
    script = f"""set -e
# TPP06_RELAY_UPDATE_RUNNING_V1
pids=$(pidof tpp06-relay-service)
count=0
for pid in $pids; do
    case "$pid" in ''|*[!0-9]*) exit 1;; esac
    count=$((count + 1))
    test "$count" -le 2
    digest=$(sha256sum /proc/$pid/exe)
    test "${{digest%% *}}" = {digest}
done
test "$count" = 2
{BASE}/tpp06-relay-start.sh status
"""
    result = session.run_root(script, check=False)
    lines = [line.strip() for line in result.stdout.splitlines() if line.startswith("V2 ")]
    return result.returncode == 0 and len(lines) == 1 and bool(re.fullmatch(
        r"V2 1 1 0 [01] [01] [01] (?:-1|[01]) 0 Ready", lines[0]))


def _unchanged(session, files):
    return all(_matches(session, FIXED[name], value, value["mode"]) for name, value in files.items())


def _space(job, extra=0):
    _run(job, f'test "$(df -Pk /data | awk \'END {{print $4}}\')" -ge '
         f"{(stage.RESERVE + stage.HANDOFF_OVERHEAD + extra + 1023) // 1024}")


def install(session, parent, service, *, confirmed_on_site=False, key_map="123"):
    jobs.require(confirmed_on_site is True, "Présence sur place avec récupération UART à confirmer.")
    service = Path(service)
    key_map = parse_key_map(key_map)
    jobs.require(service_key_map(service) == key_map,
                 "Le service sélectionné ne correspond pas à l’ordre F1/F2/F3 demandé. Aucun fichier installé.")
    expected = stage._local(service)
    jobs.require(check(service, "service")["sha256"] == expected["sha256"] and
                 check_preflight(service)["sha256"] == expected["sha256"], "Contrat du candidat non conforme.")
    session = compatible_session(session)
    before = jobs.identity(session)
    jobs.require(before["esphome_actif"] and not before["application_tuya_active"], "ESPHome seul doit être actif.")
    original, free = snapshot(session)
    jobs.require(original["service"]["sha256"] != expected["sha256"], "Ce service est déjà installé : aucune mise à jour nécessaire.")
    jobs.require(running(session, original["service"]["sha256"]),
                 "Service indisponible ou mise à jour en attente de reboot ; aucune nouvelle opération.")
    required = sum(max(4096, ((v["bytes"] + 4095) // 4096) * 4096) for v in original.values())
    required += expected["bytes"] + stage.RESERVE + stage.HANDOFF_OVERHEAD
    jobs.require(free >= required and shutil.disk_usage(Path(parent).expanduser()).free >= required,
                 "Espace insuffisant pour les sauvegardes, le candidat et 8 Mio de réserve.")
    job = jobs.Job(session, parent, ACTION)
    jobs.require(all(job.record["before"][k] == before[k] for k in ("MAC", "BOOT")), "Panneau ou démarrage changé.")
    payloads = {"service": {k: expected[k] for k in ("bytes", "sha256")}}
    contents = {"commissioned": ("TPP06_RELAY_SERVICE_V2\n" + expected["sha256"] + "\n").encode(),
                "commit": ("TPP06_RELAY_MIGRATION_V1\n" + job.record["job"] + "\nCOMMITTED\n").encode()}
    payloads.update({name: item(data) for name, data in contents.items()})
    job.record["update"] = {"version": 1, "original": original, "payloads": payloads}
    job.phase("update-backup-intent")
    jobs.require(_unchanged(session, original) and running(session, original["service"]["sha256"]), "État modifié sous verrou.")
    _space(job, required - stage.RESERVE - stage.HANDOFF_OVERHEAD)
    for name, value in original.items():
        backup = job.backup(name, FIXED[name], value["mode"])
        jobs.require(stage._local_matches(backup, value) and stage._remote_matches(session, job.remote + "/" + name + ".before", value),
                     "Sauvegarde différente de la source.")
    # Validate the installed client and daemon without running the saved files.
    check(job.directory / "program.before", require_control=True)
    check(job.directory / "service.before", "service")
    commission = job.directory / "commissioned.before"
    jobs.require(commission.read_bytes() == ("TPP06_RELAY_SERVICE_V2\n" + original["service"]["sha256"] + "\n").encode(),
                 "Commission du service actuel invalide.")
    jobs.require(re.fullmatch(rb"TPP06_RELAY_MIGRATION_V1\n[0-9a-f]{24}\nCOMMITTED\n",
                             (job.directory / "commit.before").read_bytes()), "Migration précédente incomplète.")
    for name, value in {"mode": "esphome", "boot_policy": "persistent", "network_mode": "isolated",
                        "local_control_confirmed": "yes", "persistent_confirmed": "yes"}.items():
        jobs.require((job.directory / (name + ".before")).read_bytes().strip() == value.encode(), "Politique incompatible.")
    job.phase("update-upload-intent")
    job.upload(service, "service")
    for name, data in contents.items():
        job.text(data.decode("ascii"), name)
    for name, value in payloads.items():
        _run(job, f"chmod 600 {job.remote}/{name}")
        jobs.require(stage._local_matches(job.directory / ("payload-" + name), value) and
                     stage._remote_matches(session, job.remote + "/" + name, value), "Candidat transféré différent.")
    job.phase("update-runtime-intent")
    path = job.remote + "/service"
    probe = _run(job, f"chmod 700 {path}\nprobe_rc=0\n"
                 f"{path} --tpp06-runtime-preflight {job.remote} {job.remote}/program.before || probe_rc=$?\n"
                 f"chmod 600 {path}\ntest \"$probe_rc\" = 0")
    jobs.require([line for line in probe.stdout.splitlines() if line.startswith("TPP06_RUNTIME_PREFLIGHT_V1 ")] ==
                 ["TPP06_RUNTIME_PREFLIGHT_V1 OK"], "Contrôle Linux non confirmé ; fichiers actifs inchangés.")
    jobs.require(_unchanged(session, original) and running(session, original["service"]["sha256"]), "État actif modifié avant remplacement.")
    _space(job)
    job.phase("update-hold-intent")
    # The existing launcher refuses the next boot while commit is absent.
    # Preserve it by rename; never delete a lock or commissioning record.
    _run(job, f"test ! -e {job.remote}/commit.hold\ntest ! -L {job.remote}/commit.hold\n"
         f"mv {COMMIT} {job.remote}/commit.hold\nsync")
    job.phase("update-payload-intent")
    for name in ("service", "commissioned"):
        _replace(job, name)
    preserved = {k: v for k, v in original.items() if k not in MODIFIED}
    jobs.require(_unchanged(session, preserved), "Programme ou politique modifiés pendant la mise à jour.")
    for name, value in original.items():
        jobs.require(stage._remote_matches(session, job.remote + "/" + name + ".before", value), "Sauvegarde modifiée ; aucun commit.")
    for name in ("service", "commissioned"):
        jobs.require(_matches(session, FIXED[name], payloads[name], MODIFIED[name]), "Ensemble installé différent ; aucun commit.")
    _space(job)
    job.phase("update-commit-intent")
    _replace(job, "commit")
    return dict(job.finish("update-awaiting-reboot"),
                suite="Fichiers préparés. Le service déjà en mémoire reste actif jusqu’au reboot Linux séparé. Aucune OTA entre ces étapes.")


def _replace(job, name):
    source, target = job.remote + "/" + name, FIXED[name]
    plan = job.record["update"]
    value, mode = plan["payloads"][name], MODIFIED[name]
    jobs.require(stage._remote_matches(job.session, source, value), "Candidat modifié.")
    if name != "commit":
        old = plan["original"][name]
        jobs.require(_matches(job.session, target, old, old["mode"]), "Cible modifiée.")
    else:
        _run(job, f"test ! -e {target}\ntest ! -L {target}")
    _run(job, f'test "$(stat -c %d {source})" = "$(stat -c %d {target.rsplit("/", 1)[0]})"\n'
         f"chmod {mode:o} {source}\nsync\nmv {source} {target}\nsync")
    jobs.require(_matches(job.session, target, value, mode), "Fichier installé différent ; ne pas redémarrer.")


def record(journal):
    path = Path(journal)
    jobs.require(path.name == "operation.json" and path.is_file() and not path.is_symlink() and path.stat().st_size < 65536,
                 "Journal invalide.")
    data = json.loads(path.read_text(encoding="utf-8"))
    jobs.require(isinstance(data, dict) and data.get("format") == 2 and data.get("action") == ACTION and
                 data.get("phase") in PHASES and re.fullmatch(r"[0-9a-f]{24}", data.get("job", "")), "Journal invalide.")
    before = data.get("before", {})
    jobs.require(re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", before.get("MAC", "")) and
                 re.fullmatch(r"[0-9a-f-]{36}", before.get("BOOT", "")), "Identité invalide.")
    plan = data.get("update")
    if plan is None:
        jobs.require(data["phase"] in ("created", "locked"), "Plan absent.")
        return data
    jobs.require(isinstance(plan, dict) and plan.get("version") == 1 and
                 set(plan.get("original", {})) == set(FIXED) and set(plan.get("payloads", {})) == set(MODIFIED), "Plan invalide.")
    for group in ("original", "payloads"):
        for value in plan[group].values():
            keys = {"bytes", "sha256", "mode"} if group == "original" else {"bytes", "sha256"}
            jobs.require(isinstance(value, dict) and set(value) == keys and type(value["bytes"]) is int and
                         0 <= value["bytes"] <= stage.MAX_BINARY and re.fullmatch(r"[0-9a-f]{64}", value["sha256"]), "Empreinte invalide.")
            if group == "original":
                jobs.require(type(value["mode"]) is int and 0 <= value["mode"] <= 0o7777, "Mode invalide.")
    return data


def inspect(session, journal):
    data = record(journal)  # Validate before sending any journal-derived value.
    session = compatible_session(session)
    state = jobs.identity(session)
    jobs.require(state["MAC"] == data["before"]["MAC"], "Journal d’un autre panneau.")
    result = {"phase": data["phase"], "meme_demarrage": state["BOOT"] == data["before"]["BOOT"],
              "redemarrage_envoye": False, "fichiers_installes_conformes": False, "service_actif_verifie": False}
    plan = data.get("update")
    if plan is None:
        return dict(result, etat="Interruption avant le plan ; aucune opération rejouée.")
    remote = "/data/tpp06-assistant/" + data["job"]
    checks = {}
    for name, value in plan["original"].items():
        checks["copie_pc_" + name] = stage._local_matches(Path(journal).parent / (name + ".before"), value)
        checks["copie_panneau_" + name] = stage._remote_matches(session, remote + "/" + name + ".before", value)
        new = plan["payloads"].get(name, value)
        checks["installe_" + name] = _matches(session, FIXED[name], new, MODIFIED.get(name, value["mode"]))
    checks["commission_liee"] = plan["payloads"]["commissioned"] == item(
        ("TPP06_RELAY_SERVICE_V2\n" + plan["payloads"]["service"]["sha256"] + "\n").encode())
    checks["commit_lie"] = plan["payloads"]["commit"] == item(
        ("TPP06_RELAY_MIGRATION_V1\n" + data["job"] + "\nCOMMITTED\n").encode())
    for path in (BASE, BASE + "/esphome", BASE + "/relay-service", GUARD):
        checks["dossier_" + path] = session.run_root(f"test -d {path} && test ! -L {path}", check=False).returncode == 0
    intact = all(checks.values())
    # Do not execute a helper if its bytes are not this assistant's trusted copy.
    trusted = all(plan["original"][name]["sha256"] == jobs.sha256_file(jobs.PROJECT_ROOT / source)
                  for name, source in SCRIPTS.items())
    active = intact and trusted and running(session, plan["payloads"]["service"]["sha256"])
    claimed = session.run_root(f"test -e {remote}/reboot-requested || test -L {remote}/reboot-requested", check=False).returncode == 0
    return dict(result, controles=checks, fichiers_installes_conformes=intact and trusted,
                service_actif_verifie=active, demande_reboot_presente_sur_panneau=claimed,
                etat="Service mis à jour actif." if active else
                     "Fichiers conformes ; activation au reboot séparé." if intact and trusted else
                     "Mise à jour incomplète ou modifiée : ne pas redémarrer ni recommencer.",
                limite="Lecture seule. Ne prouve pas les appuis physiques, l’affichage ou le fonctionnement sans réseau.")


def reboot(session, journal, *, confirmed_on_site=False):
    jobs.require(confirmed_on_site is True, "Présence sur place avec récupération UART à confirmer.")
    session = compatible_session(session)
    report = inspect(session, journal)
    jobs.require(report["phase"] in ("update-commit-intent", "update-awaiting-reboot") and report["meme_demarrage"] and
                 report["fichiers_installes_conformes"] and not report["demande_reboot_presente_sur_panneau"],
                 "Reboot refusé : état incomplet, démarrage changé ou demande déjà enregistrée.")
    job = jobs.Job.resume(session, journal)
    job.phase("update-reboot-intent")
    _run(job, "test ! -e /data/tpp06-assistant.lock\ntest ! -L /data/tpp06-assistant.lock\n"
         f"mkdir {job.remote}/reboot-requested\nsync\n"
         "nohup sh -c 'sleep 3; /sbin/reboot' >/tmp/tpp06-assistant-reboot.log 2>&1 </dev/null &")
    return {"etat": "Un reboot Linux demandé. Contrôler ensuite le journal et les boutons sur place.", "redemarrage_envoye": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "status", "reboot"))
    parser.add_argument("--host", required=True, help="Panel IPv4; authenticated ADB must already be enabled")
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--service", type=Path)
    parser.add_argument("--key-map", type=parse_key_map, default="123",
                        help="Expected compiled F1/F2/F3 mapping; 123 by default, 321 only for verified inverted wiring")
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--confirm-on-site", action="store_true", help="Stable power, UART recovery, no concurrent OTA")
    args = parser.parse_args(argv)
    if args.action == "install" and (args.backup_dir is None or args.service is None):
        parser.error("install requires --backup-dir and --service")
    if args.action != "install" and args.journal is None:
        parser.error("status/reboot require --journal")
    if args.action != "status" and not args.confirm_on_site:
        parser.error("explicit --confirm-on-site required; no connection made")
    try:
        session = connect_adb(args.host, getpass.getpass("Mot de passe root (non enregistré) : "), args.adb)
        if args.action == "install":
            report = install(session, args.backup_dir, args.service, confirmed_on_site=True, key_map=args.key_map)
        elif args.action == "status":
            report = inspect(session, args.journal)
        else:
            report = reboot(session, args.journal, confirmed_on_site=True)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except Exception as error:
        print(safe_failure(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
