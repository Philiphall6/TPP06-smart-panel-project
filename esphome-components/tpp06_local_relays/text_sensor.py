"""Optional mute observation or relay-driver diagnostic; no hardware action."""
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import text_sensor
from esphome.const import ENTITY_CATEGORY_DIAGNOSTIC
from . import LocalRelays

DEPENDENCIES = ["tpp06_local_relays"]
CONFIG_SCHEMA = text_sensor.text_sensor_schema(
    icon="mdi:toggle-switch-outline", entity_category=ENTITY_CATEGORY_DIAGNOSTIC
).extend({
    cv.GenerateID("relays_id"): cv.use_id(LocalRelays),
    cv.Optional("type", default="mute"): cv.one_of("mute", "diagnostic", lower=True),
})


async def to_code(config):
    sensor = await text_sensor.new_text_sensor(config)
    parent = await cg.get_variable(config["relays_id"])
    if config["type"] == "diagnostic":
        cg.add(parent.set_diagnostic_sensor(sensor))
        cg.add_define("USE_TPP06_RELAY_DIAGNOSTIC")
    else:
        cg.add(parent.set_mute_sensor(sensor))
        cg.add_define("USE_TPP06_MUTE_INPUT")
