"""Explicit relay control availability, distinct from last known switch state."""
import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import binary_sensor
from esphome.const import ENTITY_CATEGORY_DIAGNOSTIC
from . import LocalRelays

DEPENDENCIES = ["tpp06_local_relays"]
CONFIG_SCHEMA = binary_sensor.binary_sensor_schema(
    icon="mdi:connection", entity_category=ENTITY_CATEGORY_DIAGNOSTIC,
).extend({cv.GenerateID("relays_id"): cv.use_id(LocalRelays)})


async def to_code(config):
    sensor = await binary_sensor.new_binary_sensor(config)
    parent = await cg.get_variable(config["relays_id"])
    cg.add(parent.set_available_sensor(sensor))
    cg.add_define("USE_TPP06_RELAY_AVAILABILITY")
