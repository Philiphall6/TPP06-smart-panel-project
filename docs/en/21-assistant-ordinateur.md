# Desktop assistant — 0.2.0-dev

Experimental setup and maintenance for the known TPP06 / AK3761E variant,
Linux `4.4.192V2.4`. Simulated tests and Mint GUI checks are not validation of
the complete workflow on a new panel or real Windows hardware.

## Update an already installed Linux relay service

**ESPHome OTA does not update the Linux daemon.** In **5. Local relays**, use
**Update the installed Linux service**, then **Check the Linux service update**,
and finally **Reboot after the Linux service update**, with a fresh on-site
confirmation. Do not use the first-migration workflow for an existing service.
This operation only replaces the V2 daemon and its commissioning digest. UI,
personal YAML, Wi-Fi/SSH services and preferences remain unchanged.

Requirements: an available commissioned `switch3` V2 service, active ESPHome
client (`backend: linux_service`, `control_enabled: true`), recognized boot
scripts, stable power, on-site UART recovery, no concurrent OTA. Unknown scripts,
pending updates, unavailable services and insufficient space fail closed.
This does not qualify different physical button mappings or direct backends.

Get `tpp06-relay-service`, `SHA256SUMS.txt` and `build.json` from a successful
[ESPHome compatibility workflow](https://github.com/Philiphall6/TPP06-smart-panel-project/actions/workflows/compatibility.yml),
artifact `TPP06-relay-service-<commit>`. Use the assistant from the same qualified
commit. These temporary Actions artifacts may require GitHub sign-in.
**This is NOT the ESPHome `program` file; never upload the daemon by OTA.**
Hashes check integrity, not authorship; ELF contracts are not signatures.

The update saves originals on the PC and panel, checks contracts and runs the
candidate's read-only Linux preflight before changing active files. A boot
interlock guards replacement; commit happens last, with an 8 MiB reserve.
The old daemon continues in memory until a separate Linux reboot. Keep the new
`operation.json`. No OTA or soft restart between installation and verification.
Connected loads may change state on reboot. After reboot, `service_actif_verifie`
checks running hashes and V2 availability, not electrical operation. Test the
buttons physically; qualify offline behavior separately with recovery available.

After interruption, inspect only: never delete a lock, replay installation or
reboot an incomplete set. A power loss may leave boot in maintenance. This new
update transaction has simulated interruption tests, not completed hardware
qualification or a certified automatic rollback.

### Manual command-line equivalent

Use the assistant environment's Python, from the package root. The private
backup parent must already exist, and authenticated ADB must already be enabled.
Replace the documentation IP and paths. The root password is prompted securely,
not passed as an argument or saved. `--adb` can select an explicit adb.exe path.

```sh
python tools/tpp06_relay_update.py install --host 192.0.2.10 --backup-dir /private/backups --service /path/tpp06-relay-service --confirm-on-site
python tools/tpp06_relay_update.py status --host 192.0.2.10 --journal /private/backups/tpp06-operation-XXX/operation.json
```

Only after a successful check and renewed on-site confirmation:

```sh
python tools/tpp06_relay_update.py reboot --host 192.0.2.10 --journal /private/backups/tpp06-operation-XXX/operation.json --confirm-on-site
```

After reconnection repeat `status`, never `reboot`. GUI and CLI share the same
transaction code. For maintainers with a full source checkout and the `zig-cxx`
wrapper prepared by this project's host component:

```sh
python tools/build_relay_service.py --cxx /path/.esphome/tpp06-armv5-zig/zig-cxx --output-dir /existing/empty-directory
```

The static ARMv5 daemon and preflight contract are checked without execution.
`build.json` records the source commit and whether the working tree was modified.

## Start on your computer

1. Extract the **whole** assistant ZIP. Do not run it as administrator/root.
2. Install [Python 3.11+ with Tcl/Tk](https://www.python.org/downloads/),
   not the Windows embeddable package.
3. Download [Android Platform Tools / ADB](https://developer.android.com/tools/releases/platform-tools)
   for your OS and extract the entire ZIP. Android Studio is not required.
4. Run `Installer-dependances.cmd` on Windows, or `sh Installer-dependances.sh`
   on Linux. It installs pinned Python dependencies on the PC only. The missing
   `elftools` module is provided by `pyelftools`; do not install it on the panel.
5. Run `Assistant-TPP06.cmd` or `sh Assistant-TPP06.sh`, then click **English**.
   If needed, choose `platform-tools/adb.exe` (Windows) or `adb` (Linux).
   On Mint, Tkinter may require the PC's `python3-tk` package.

Nothing connects, downloads or writes at startup. Language switching preserves
fields and password masking without reconnecting. Labels and confirmations are
translated; some technical reports retain their original language.
Use the panel's IP, not Home Assistant's IP. Never expose 22, 5555 or 8090 to the Internet.

## The two folders

Both are **on this PC**, not in Home Assistant or the panel:

- **Backups on this computer** defaults to `TPP06-Backups` in your user folder.
  Each operation creates a private subfolder for copies and its recovery record.
  Keep it outside Git, shared folders and cloud sync. Backups contain secrets;
  retain them and never upload them to GitHub.
- **TPP06 tools on this computer** defaults to `TPP06-Tools`. In the operation
  form, click **Prepare tools**, confirm the PC-only download, then **Check tools**.
  NAND and ADB artifacts are fetched from fixed HTTPS sources and checked against
  pinned SHA-256 hashes. Unknown existing files are refused, not overwritten.
  Dropbear still requires manual compatible preparation using the linked SSH guide
  (French). Arbitrary ARM binaries are not accepted.

No folder is created at startup or by cancelling a form. Confirmed downloads
create the tool folder; confirming an operation creates the backup parent if needed.
Paths stay in memory; passwords are not prefilled or saved in operation records.

## Backup is not a validated full restore

The workflow is ADB unlock → access check → private backup → review → installation.
You may explicitly accept the state **after ADB**, not factory state, as your
reference. The ADB overlay replaces `/data/app` and `/data/customize`; a later
backup cannot recover those earlier files. The rollback package is not a NAND backup.

NAND acquisition copies **all exposed MTD partitions**, data and OOB, in two
matching passes, with sizes and SHA-256 in `nand-manifest.json`. It uses temporary
RAM files, does not stop services, write NAND or reboot. Unsupported bad blocks,
uncorrectable ECC, changing or truncated reads are refused. A matching live copy
does **not** certify filesystem consistency, hidden physical areas, or restoration.
The manifest keeps `consistency_validated: false` and `restore_validated: false`.
Whole-NAND restore is not automated or validated. Keep older backups.

The separate Cutter archive is partial. Restore actions use complete, matching
operation records, not arbitrary NAND images. Never delete locks or repeat an
ambiguous write after losing a connection: inspect its record and use resume/check.

## Boot logo and installation

The [public Home Assistant logo](../../assets/boot-logo/README.md) is included:
PNG preview and 320 × 480 RGB565 image padded to 512 KiB. The Logo form selects
it by default. **It is not ESPHome OTA firmware.** This separate NAND operation
requires a recognized partition geometry, local UART recovery, stable power,
two original copies and read-back verification. Power loss remains dangerous.
No reboot is automatically sent by the Logo action. License and attribution are included.

SSH uses the recognized Dropbear binary, a device-specific host key and access
checks before configuring startup. It does not replace an existing SSH installation.
The known firmware's DES password format only uses eight characters: choose
exactly eight random printable ASCII characters. A rescue console is held during
password changes and the new login is tested; total network/power loss can still
require local recovery.

First ESPHome installation requires your own static ARMv5 program compiled in
Home Assistant, not ESP32 firmware. The assistant does not build firmware on Mint
or ask for your HA YAML. It preserves the active Wi-Fi profile and original launcher,
then prepares ESPHome-only startup without reboot. There is no automatic Tuya fallback.
For an already-working ESPHome panel, use OTA instead of repeating first installation.

Startup and verification are separate actions. A recorded intent prevents sending
the first reboot twice. Verification requires the program's own encrypted API key,
matching identity and 120 continuous seconds of API/process stability within five
minutes. This does not validate touch, relays, sound, offline use or a power cycle.
Each device-changing action requires its own explicit confirmation; do not run OTA
or other maintenance concurrently. No destructive Tuya cleanup is performed.

## Experimental independent-relay workflow

**Hardware blocker observed on 25 November 2026:** the candidates built with the
uClibc toolchain used for the first trial return `ENOSYS` for file metadata checks
on the real kernel. The previous direct ESPHome program has been restored. Do not
reuse those candidates for handover or OTA; an on-device, no-GPIO execution check
is needed before another trial. Development sources now require this check for
both candidates and default to musl builds. Both diagnostics passed on the panel.
Following fresh on-site confirmation, a new transaction using the private SSH
maintenance transport and one reboot started the independent service: `Ready`,
with the client and API verified. Physical-button and offline/UI-stop tests remain;
this does not qualify the public assistant's ADB workflow. See the
[trial report](../fr/25-migration-relais-linux.md).

Development sources include **5. Local relays**, with **Prepare independent
relays**, separate from first installation and only for a panel already running
ESPHome alone. It backs up the
current program, launcher, policies and preferences, then stages candidates as
non-executable files in a separate operation directory. ARMv5 ELF and copy hashes
are checked. No driver is replaced, service started, relay operated or reboot sent.

On minimal Linux without `stat`/`sha256sum`, the separate **Prepare relay file-check
tools** action first prepares a private copy of the pinned BusyBox (`nandtool`
in the tools folder, installed with the required basename `busybox`). A full
read-back must match the pinned SHA-256 on the PC before execution. System tools
are not replaced; only read-only applets are called. This prerequisite does not
activate independent relays. It has been verified on the panel using the private
SSH maintenance transport; this does not qualify the public assistant's ADB
transfer. Do not replay it after an interruption.

The selected personal YAML stays in the private PC folder. Separately back up
`secrets.yaml` and included files. Do not run OTA or change settings during this
live copy; matching hashes do not certify a coherent snapshot. **Check relay
preparation** is read-only, including after interruption: it never repeats a
transfer, removes the maintenance lock or changes the journal.

The following separate actions are now connected to the desktop interface,
**experimental and not yet validated on the panel**:

1. **Install relay handover** takes the preparation's `operation.json` and a fresh
   on-site/UART confirmation. It rechecks the same boot, client/service contracts,
   backups and 8 MiB reserve. Before replacing any active file, it checks the
   diagnostic ELF capability and runs both trusted candidates in **no-GPIO
   preflight mode**, before ESPHome initialization. Any failure stops the handover;
   older candidates without this mode must be rebuilt. It reuses staged files, retains backups and replaces
   active/startup files without starting the service or rebooting here. Keep the
   **new handover record**.
2. **Check relay handover** reads that new record, file hashes, markers and identity,
   including after interruption. It does not resume transfers, remove locks or
   reboot. It distinguishes incomplete files, a separate reboot still needed,
   an uncertain reboot request and a changed Linux boot.
3. **Reboot for independent relays** requires a new explicit confirmation. Incomplete
   files, an outstanding maintenance lock or a previously recorded request block
   reboot. The intent is recorded on the PC and then claimed exclusively on the
   panel, so another assistant with an old record cannot repeat it. Lost replies
   are never automatically replayed.

Do not run OTA or an ESPHome soft reboot between these steps. An interruption may
leave the next boot in maintenance mode: do not remove markers or repeat the
installation. A Linux reboot interrupts networking and may change load states.
After boot, matching file hashes do not qualify the physical system: check the
service, UI, all three buttons and HA entities on site, then arrange offline/UI-down
tests explicitly. A compiled backend contract does not validate entity IDs or
hardware behaviour. No new workflow action has been run on the panel during
development. Private candidate binaries and personal YAML are not in public packages.
See the [migration preparation notes](../fr/25-migration-relais-linux.md) (French).

See the [detailed French guide](../fr/21-assistant-ordinateur.md) for pinned tool
hashes, acquisition limitations and operation-specific recovery details.
