"""Experimental local relay control. Disabled until explicitly validated on site."""
import esphome.codegen as cg
import esphome.config_validation as cv
import esphome.final_validate as fv
from esphome.const import CONF_ID, PLATFORM_HOST

DEPENDENCIES = ["host"]
AUTO_LOAD = ["switch"]
CODEOWNERS = ["@Philiphall6"]
ns = cg.esphome_ns.namespace("tpp06_local_relays")
LocalRelays = ns.class_("LocalRelays", cg.Component)


def key_map(value):
    value = cv.ensure_list(cv.int_range(min=1, max=3))(value)
    if sorted(value) != [1, 2, 3]:
        raise cv.Invalid("key_map must contain channels 1, 2, 3 exactly once (F1, F2, F3 order)")
    return value


def validate_backend(config):
    if config["backend"] == "linux_service":
        if (config["key_map"] != [1, 2, 3] or config["indicator_mode"] != "follow_relay"
                or config["input_device"] != "/dev/input/event0"):
            raise cv.Invalid("Linux service candidate requires F1/F2/F3 -> 1/2/3, event0 and follow_relay; "
                             "these settings belong to the service and cannot be silently ignored")
    return config


CONFIG_SCHEMA = cv.All(cv.Schema({
    cv.GenerateID(): cv.declare_id(LocalRelays),
    cv.Optional("backend", default="direct"): cv.one_of("direct", "linux_service", lower=True),
    cv.Optional("control_enabled", default=False): cv.boolean,
    cv.Optional("input_device", default="/dev/input/event0"): cv.string_strict,
    cv.Optional("key_map", default=[1, 2, 3]): key_map,
    cv.Optional("indicator_mode", default="follow_relay"): cv.one_of("follow_relay", "off", lower=True),
}).extend(cv.COMPONENT_SCHEMA), cv.only_on(PLATFORM_HOST), validate_backend)


def validate_no_network_reboot(config):
    peers = [item for item in fv.full_config.get().get("switch", [])
             if item.get("platform") == "tpp06_local_relays"]
    if sorted(item["channel"] for item in peers) != [1, 2, 3]:
        raise cv.Invalid("Declare exactly one switch for each local channel: 1, 2, 3")
    for component in ("api", "mqtt"):
        settings = fv.full_config.get().get(component)
        if settings is not None and settings["reboot_timeout"].total_milliseconds != 0:
            raise cv.Invalid(f"Local relay operation requires {component}.reboot_timeout: 0s")


FINAL_VALIDATE_SCHEMA = validate_no_network_reboot


async def to_code(config):
    # A dedicated, retained ELF section describes this build, not the mere
    # presence of service-client code in a direct-mode executable. No secrets.
    contract = "TPP06_RELAY_CLIENT_V2:" + config["backend"] + ":switch3:" + str(int(config["control_enabled"]))
    cg.add_global(cg.RawStatement(
        'static const char tpp06_relay_build_contract[] __attribute__((used, section(".tpp06.relay"))) = '
        + '"' + contract + '";'))
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    cg.add(var.set_build_contract(cg.RawExpression("tpp06_relay_build_contract")))
    cg.add(var.set_service_backend(config["backend"] == "linux_service"))
    cg.add(var.set_control_enabled(config["control_enabled"]))
    cg.add(var.set_input_device(config["input_device"]))
    cg.add(var.set_indicators_follow_relay(config["indicator_mode"] == "follow_relay"))
    for index, channel in enumerate(config["key_map"]):
        cg.add(var.set_key_channel(index, channel - 1))
