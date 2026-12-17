"""Journalled, reboot-based handoff; no live process stop or relay command.

The compatible launcher is installed first; all other active payload writes
happen AFTER a durable boot interlock. The commit is one atomic rename, only
after read-back. Interrupted intents are inspected, never automatically replayed.
No automatic rollback, Tuya fallback or reboot.
"""
import copy
import hashlib
import json
from pathlib import Path
import re

import tpp06_assistant_jobs as jobs
import tpp06_assistant_relays as stage
from tpp06_relay_contract import check as check_contract, check_preflight
from tpp06_relay_tools import compatible_session

BASE = jobs.BASE
GUARD = BASE + "/relay-migration"
RELAY = BASE + "/relay-service"
REBOOT_CLAIM = GUARD + "/reboot-requested"
TARGETS = {
    "candidate-supervisor.sh": (jobs.LAUNCHER, 0o755),
    "candidate-relay-start.sh": (BASE + "/tpp06-relay-start.sh", 0o700),
    "candidate-relay-service": (RELAY + "/tpp06-relay-service", 0o700),
    "candidate-esphome": (BASE + "/esphome/esphome", 0o700),
    "commissioned": (RELAY + "/commissioned", 0o600),
    "commit": (GUARD + "/commit", 0o600),
}
ACTION = "relay-handoff"
PHASES = {"created", "locked", "handoff-reuse-intent", "handoff-runtime-intent", "handoff-stage-intent",
          "handoff-launcher-intent", "handoff-hold-intent", "handoff-payload-intent",
          "handoff-commit-intent", "handoff-awaiting-reboot", "handoff-reboot-intent"}


def _run(job, script):
    # Do not continue installing if Linux rebooted while the PC was disconnected.
    boot = job.record["before"]["BOOT"]
    jobs.require(re.fullmatch(r"[0-9a-f-]{36}", boot), "Identité de démarrage invalide.")
    return job.session.run_root("set -e\numask 077\n"
        f'test "$(cat /proc/sys/kernel/random/boot_id)" = {boot}\n' + script)


def _matches(session, path, item, mode):
    result = session.run_root(f"test -f {path} && test ! -L {path} && "
        f"test \"$(stat -c '%u:%a:%h:%s' {path})\" = 0:{mode:o}:1:{item['bytes']}", check=False)
    return result.returncode == 0 and session.remote_checksum(path) == ("sha256", item["sha256"])


def _space(job, extra=0):
    kib = (stage.RESERVE + extra + 1023) // 1024
    _run(job, f'test "$(df -Pk /data | awk \'END {{print $4}}\')" -ge {kib}')


def _source(job, name):
    # Only validated fixed names and operation IDs, never paths from a journal.
    if name in stage.PAYLOADS:
        return "/data/tpp06-assistant/" + job.record["handoff"]["source_job"] + "/" + name
    return job.remote + "/" + name


def _runtime_preflight(job):
    """Run both trusted inactive binaries before changing ANY active file.

    Capability sections and hashes were checked on the PC. Repeat the remote
    file checks under the lock; restore staging permissions even on a failed
    probe. Lost responses are inspected, never retried automatically.
    """
    directory = "/data/tpp06-assistant/" + job.record["handoff"]["source_job"]
    regular = _source(job, "candidate-esphome")
    for name in ("candidate-relay-service", "candidate-esphome"):
        path = _source(job, name)
        item = job.record["handoff"]["files"][name]
        jobs.require(stage._remote_matches(job.session, path, item), "Candidat de contrôle Linux modifié.")
        result = _run(job, f"chmod 700 {path}\n"
                      "probe_rc=0\n"
                      f"{path} --tpp06-runtime-preflight {directory} {regular} || probe_rc=$?\n"
                      f"chmod 600 {path}\n"
                      'test "$probe_rc" = 0')
        # ADB can echo scripts/prompts; accept exactly one framed result line.
        lines = [line for line in result.stdout.splitlines() if line.startswith("TPP06_RUNTIME_PREFLIGHT_V1 ")]
        jobs.require(lines == ["TPP06_RUNTIME_PREFLIGHT_V1 OK"],
                     "Compatibilité Linux non confirmée ; aucun fichier actif remplacé.")
        jobs.require(stage._remote_matches(job.session, path, item), "Candidat modifié après son contrôle Linux.")
        _run(job, "true")  # Recheck boot identity after execution, even on the last probe.


def _install(job, name, *, previous=None):
    target, mode = TARGETS[name]
    item = job.record["handoff"]["files"][name]
    source = _source(job, name)
    jobs.require(stage._remote_matches(job.session, source, item), "Candidat source modifié ; bascule arrêtée.")
    if previous is None:
        _run(job, f"test ! -e {target}\ntest ! -L {target}")
    else:
        jobs.require(_matches(job.session, target, previous, previous["mode"]), "Fichier actif modifié ; bascule arrêtée.")
    temporary = target + ".relay-" + job.record["job"]
    # Keep the sole remote backups. Reuse the staged data payload by rename:
    # copying the large program again would exceed this device's NAND budget.
    # The overlay launcher is small and is the ONLY payload copied twice.
    copy_launcher = name == "candidate-supervisor.sh"
    _space(job, item["bytes"] + stage.HANDOFF_OVERHEAD if copy_launcher else 0)
    source_parent, target_parent = source.rsplit("/", 1)[0], target.rsplit("/", 1)[0]
    _run(job, f"test -d {source_parent}\ntest ! -L {source_parent}\n"
         f"test -d {target_parent}\ntest ! -L {target_parent}\n" +
         ("" if copy_launcher else
          f'test "$(stat -c %d {source})" = "$(stat -c %d {target_parent})"\n'))
    # Temporary file and final destination are on the SAME filesystem. A lost
    # reply at either rename is inspected, never followed by an automatic retry.
    _run(job, f"test ! -e {temporary}\ntest ! -L {temporary}\n"
         f"{'cp' if copy_launcher else 'mv'} {source} {temporary}\nchmod {mode:o} {temporary}\n" +
         (f"sh -n {temporary}\n" if name.endswith(".sh") else "") + "sync")
    jobs.require(_matches(job.session, temporary, item, mode), "Copie temporaire différente ; aucun commit.")
    _run(job, f"mv {temporary} {target}\nsync")
    jobs.require(_matches(job.session, target, item, mode), "Fichier installé différent ; ne pas redémarrer.")


def install(session, parent, journal, *, confirmed_on_site=False):
    session = compatible_session(session)
    jobs.require(confirmed_on_site is True, "Présence sur place et récupération UART à confirmer pour cette opération.")
    report = stage.reconcile(session, journal)
    jobs.require(report.get("meme_demarrage") and report.get("controles") and all(report["controles"].values()) and
                 report["phase_enregistree"] == "relay-staged-inactive", "Préparation précédente non conforme ; aucune bascule.")
    old = jobs.Job.resume(session, journal)
    plan = stage._validate_record(old.record)
    for name, kind in (("candidate-esphome", "client"), ("candidate-relay-service", "service")):
        jobs.require(check_contract(old.directory / ("payload-" + name), kind)["sha256"] == plan["payloads"][name]["sha256"],
                     "Contrat candidat modifié.")
        jobs.require(check_preflight(old.directory / ("payload-" + name))["sha256"] == plan["payloads"][name]["sha256"],
                     "Candidat de contrôle Linux modifié.")
    # Installer scripts must be this assistant's own validated sources. This
    # binding applies to the handoff, not to future compatible ESPHome updates.
    for name, path in (("candidate-supervisor.sh", "device/tpp06-multiboot.sh"),
                       ("candidate-relay-start.sh", "device/tpp06-relay-start.sh")):
        jobs.require(jobs.sha256_file(jobs.PROJECT_ROOT / path) == plan["payloads"][name]["sha256"],
                     "Scripts de préparation différents de cet assistant ; refaire une préparation après diagnostic.")
    original = stage.snapshot(session)
    jobs.require(stage._same_snapshot(original, plan["original"]), "Fichiers actifs modifiés après la préparation.")
    required = stage.space_plan(original, plan["payloads"])["after_stage"]
    jobs.require(original["free"] >= required and
                 stage.shutil.disk_usage(Path(parent).expanduser()).free >= stage.RESERVE,
                 "Place insuffisante pour la bascule et sa réserve ; sauvegardes conservées.")
    session.run_root(f"test ! -e {BASE}/tpp06-relay-start.sh && test ! -L {BASE}/tpp06-relay-start.sh")
    job = jobs.Job(session, parent, ACTION)
    jobs.require(job.record["before"]["MAC"] == old.record["before"]["MAC"] and
                 job.record["before"]["BOOT"] == old.record["before"]["BOOT"], "Panneau ou démarrage changé.")
    job.record["handoff"] = {"version": 2, "source_job": old.record["job"],
                            "stage": copy.deepcopy(plan), "files": copy.deepcopy(plan["payloads"])}
    job.phase("handoff-reuse-intent")
    # Recheck under the maintenance lock. No second backup or candidate upload.
    report = stage.reconcile(session, journal)
    jobs.require(report["meme_demarrage"] and all(report["controles"].values()), "Préparation modifiée sous verrou.")
    _run(job, f"test -d {old.remote}\ntest ! -L {old.remote}\n"
         f'test "$(stat -c \'%u:%a\' {old.remote})" = 0:700')
    _space(job, required - stage.RESERVE)
    jobs.require(stage._same_snapshot(original, stage.snapshot(session)), "Fichiers actifs modifiés.")
    job.phase("handoff-runtime-intent")
    _runtime_preflight(job)
    jobs.require(stage._same_snapshot(original, stage.snapshot(session)), "Fichiers actifs modifiés pendant le contrôle Linux.")
    job.phase("handoff-stage-intent")
    for name, text in (("commissioned", "TPP06_RELAY_SERVICE_V2\n" + plan["payloads"]["candidate-relay-service"]["sha256"] + "\n"),
                       ("commit", "TPP06_RELAY_MIGRATION_V1\n" + job.record["job"] + "\nCOMMITTED\n")):
        remote = job.text(text, name)
        _run(job, f"chmod 600 {remote}")
        item = {"sha256": jobs.sha256_file(job.directory / ("payload-" + name)), "bytes": len(text.encode())}
        job.record["handoff"]["files"][name] = item
        job.save()
        jobs.require(stage._remote_matches(session, remote, item), "Marqueur préparé différent.")
    jobs.require(stage._same_snapshot(original, stage.snapshot(session)), "État actif modifié avant installation.")
    job.phase("handoff-launcher-intent")
    _install(job, "candidate-supervisor.sh", previous=original["files"]["launcher"])
    job.phase("handoff-hold-intent")
    # mkdir is itself the atomic interlock. Even an empty/corrupted directory
    # blocks boot of both controllers until a verified commit exists.
    _run(job, f"mkdir {GUARD}\nsync")
    job.phase("handoff-payload-intent")
    _run(job, f"mkdir {RELAY}\nsync")
    for name in ("candidate-relay-start.sh", "candidate-relay-service", "candidate-esphome", "commissioned"):
        previous = original["files"]["program"] if name == "candidate-esphome" else None
        _install(job, name, previous=previous)
    # Never commit a set of files that changed during the transfer.
    for name, (target, mode) in TARGETS.items():
        if name != "commit":
            jobs.require(_matches(session, target, job.record["handoff"]["files"][name], mode), "Ensemble installé non conforme.")
    for name, item in original["files"].items():
        if name not in ("program", "launcher"):
            jobs.require(_matches(session, item["target"], item, item["mode"]),
                         "Préférences ou politique modifiées pendant la bascule ; contrôle manuel requis.")
    for name, item in original["files"].items():
        jobs.require(stage._remote_matches(session, old.remote + "/" + name + ".before", item),
                     "Sauvegarde précédente modifiée ; aucun commit.")
    _space(job)
    job.phase("handoff-commit-intent")
    _install(job, "commit")  # SINGLE boot-selection commit, after all read-backs.
    return dict(job.finish("handoff-awaiting-reboot"),
                suite="Bascule préparée pour le prochain démarrage Linux. L’ancien processus reste actif jusqu’au reboot séparé.",
                attention="Ne pas lancer d’OTA ou de soft reboot entre ces étapes. Aucun reboot automatique ; aucun relais commandé.")


def _record(journal):
    path = Path(journal)
    jobs.require(path.name == "operation.json" and path.is_file() and not path.is_symlink() and path.stat().st_size < 65536,
                 "Journal de bascule invalide.")
    record = json.loads(path.read_text())
    jobs.require(isinstance(record, dict) and record.get("format") == 2 and record.get("action") == ACTION and record.get("phase") in PHASES and
                 re.fullmatch(r"[0-9a-f]{24}", record.get("job", "")), "Journal de bascule invalide.")
    # Reuse the bounded stage schema before contacting Linux. In particular,
    # original backup targets and the source job cannot be supplied as commands.
    plan = record.get("handoff")
    validation = dict(record, action=stage.ACTION, phase="locked", relay_stage=None)
    if plan is not None:
        jobs.require(isinstance(plan, dict) and plan.get("version") == 2 and
                     re.fullmatch(r"[0-9a-f]{24}", plan.get("source_job", "")) and
                     plan["source_job"] != record["job"], "Plan de bascule invalide.")
        validation.update(phase="relay-staged-inactive", relay_stage=plan.get("stage"))
        files = plan.get("files")
        jobs.require(isinstance(files, dict) and set(stage.PAYLOADS) <= files.keys() <= TARGETS.keys(),
                     "Candidats hors périmètre.")
        staged = stage._validate_record(validation)
        jobs.require(all(files[name] == staged["payloads"][name] for name in stage.PAYLOADS),
                     "Candidats différents de la préparation.")
        for item in files.values():
            jobs.require(isinstance(item, dict) and set(item) == {"bytes", "sha256"} and
                         type(item.get("bytes")) is int and 0 < item["bytes"] <= stage.MAX_BINARY and
                         isinstance(item.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
                         "Empreinte de bascule invalide.")
    else:
        jobs.require(record["phase"] in ("created", "locked"), "Plan de bascule absent.")
        stage._validate_record(validation)
    return record


def inspect(session, journal):
    record = _record(journal)
    session = compatible_session(session)
    state = jobs.identity(session)
    jobs.require(state["MAC"] == record["before"]["MAC"], "Ce journal concerne un autre panneau.")
    plan = record.get("handoff") or {}
    files = plan.get("files", {})
    checks = {}
    for name, (target, mode) in TARGETS.items():
        item = files.get(name)
        if item is None:
            checks[name] = False
            continue
        checks[name] = _matches(session, target, item, mode)
    # Bind commit to this operation, not just a journal-supplied hash.
    expected = ("TPP06_RELAY_MIGRATION_V1\n" + record["job"] + "\nCOMMITTED\n").encode()
    checks["commit_lie_au_journal"] = files.get("commit") == {"sha256": hashlib.sha256(expected).hexdigest(), "bytes": len(expected)}
    expected = ("TPP06_RELAY_SERVICE_V2\n" + files.get("candidate-relay-service", {}).get("sha256", "") + "\n").encode()
    checks["commission_liee_au_service"] = files.get("commissioned") == {"sha256": hashlib.sha256(expected).hexdigest(), "bytes": len(expected)}
    for directory in (GUARD, RELAY):
        result = session.run_root(f"test -d {directory} && test ! -L {directory} && "
                                  f"test \"$(stat -c '%u:%a' {directory})\" = 0:700", check=False)
        checks["dossier_" + directory.rsplit("/", 1)[1]] = result.returncode == 0
    if plan:
        source = "/data/tpp06-assistant/" + plan["source_job"]
        for name, item in plan["stage"]["original"]["files"].items():
            checks["sauvegarde_" + name] = stage._remote_matches(session, source + "/" + name + ".before", item)
            if name not in ("program", "launcher"):
                checks["conserve_" + name] = _matches(session, item["target"], item, item["mode"])
    claimed = session.run_root(f"test -e {REBOOT_CLAIM} || test -L {REBOOT_CLAIM}", check=False).returncode == 0
    same_boot = state["BOOT"] == record["before"]["BOOT"]
    if not same_boot:
        summary = "Le démarrage Linux a changé. Vérifier les diagnostics et les appuis sur place ; aucune validation matérielle automatique."
    elif record["phase"] == "handoff-reboot-intent" or claimed:
        summary = "Reboot demandé ou résultat incertain. Ne pas répéter la demande ; contrôler le panneau sur place."
    elif all(checks.values()):
        summary = "Fichiers de bascule conformes. Le reboot reste une étape séparée avec confirmation sur place."
    else:
        summary = "Bascule incomplète ou modifiée. Ne pas redémarrer ni rejouer l’installation ; contrôle manuel requis."
    return {"etat": summary, "phase": record["phase"], "meme_demarrage": same_boot,
            "demande_reboot_presente_sur_panneau": claimed,
            "controles": checks, "fichiers_installes_conformes": all(checks.values()), "redemarrage_envoye": False,
            "limite": "Lecture seule. Ne prouve pas le fonctionnement des appuis, de l’API ou de l’affichage. Aucune écriture rejouée."}


def reboot(session, journal, *, confirmed_on_site=False):
    session = compatible_session(session)
    jobs.require(confirmed_on_site is True, "Présence sur place et récupération UART à confirmer pour le reboot.")
    report = inspect(session, journal)
    jobs.require(report["phase"] in ("handoff-commit-intent", "handoff-awaiting-reboot") and
                 report["meme_demarrage"] and report["fichiers_installes_conformes"] and
                 not report["demande_reboot_presente_sur_panneau"],
                 "Reboot refusé : fichiers incomplets, démarrage déjà effectué ou reboot déjà demandé.")
    job = jobs.Job.resume(session, journal)
    job.phase("handoff-reboot-intent")  # Durable BEFORE sending; never replayed.
    # A PC-only journal cannot prevent a second request from a stale copy or a
    # second assistant. The persistent, exclusive mkdir also claims the request
    # on the panel. Lost replies NEVER remove this claim or replay the reboot.
    # An outstanding maintenance lock is ambiguous, even after a complete commit.
    _run(job, "test ! -e /data/tpp06-assistant.lock\ntest ! -L /data/tpp06-assistant.lock\n"
         f"mkdir {REBOOT_CLAIM}\nsync\n"
         "nohup sh -c 'sleep 3; /sbin/reboot' >/tmp/tpp06-assistant-reboot.log 2>&1 </dev/null &")
    return {"etat": "Un reboot Linux demandé pour la bascule ; utiliser le contrôle en lecture seule.",
            "journal_prive": str(job.directory / "operation.json"), "redemarrage_envoye": True}
