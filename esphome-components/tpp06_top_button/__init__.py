"""Read-only evdev observer for the TPP06 upper switch; never owns relays."""
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import automation
from esphome.const import CONF_ID, CONF_TRIGGER_ID, PLATFORM_HOST

DEPENDENCIES = ["host"]
CODEOWNERS = ["@Philiphall6"]
ns = cg.esphome_ns.namespace("tpp06_top_button")
TopButton = ns.class_("TopButton", cg.Component)
PressTrigger = ns.class_("PressTrigger", automation.Trigger.template())

CONFIG_SCHEMA = cv.All(cv.Schema({
    cv.GenerateID(): cv.declare_id(TopButton),
    cv.Optional("input_device", default="/dev/input/event0"): cv.string_strict,
    # Momentary: active edge only. Maintained/latching: either state change.
    cv.Optional("trigger_on", default="press"): cv.one_of("press", "change", lower=True),
    cv.Optional("on_press"): automation.validate_automation({
        cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(PressTrigger),
    }),
}).extend(cv.COMPONENT_SCHEMA), cv.only_on(PLATFORM_HOST))


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    cg.add(var.set_input_device(config["input_device"]))
    cg.add(var.set_both_edges(config["trigger_on"] == "change"))
    for conf in config.get("on_press", []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(trigger, [], conf)
