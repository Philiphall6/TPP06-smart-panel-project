import esphome.codegen as cg
import esphome.config_validation as cv
import esphome.final_validate as fv
from esphome.components import display, vnc
from esphome.components.const import BYTE_ORDER_LITTLE
from esphome.components.lvgl.defines import add_lv_use
from esphome.components.lvgl.lvcode import LvglComponent
from esphome.const import CONF_ID, PLATFORM_HOST

DEPENDENCIES = ["host", "lvgl", "vnc"]
CODEOWNERS = ["@Philiphall6"]
ns = cg.esphome_ns.namespace("tpp06_vnc_view")
VncView = ns.class_("VncView", display.Display)


def metadata(config):
    # A separate memory display: upstream VNC's single-writer check stays intact.
    display.add_metadata(config[CONF_ID], 320, 424,
                         byte_order=BYTE_ORDER_LITTLE, has_writer=False, rotation=0)
    add_lv_use("image", "button", "label")
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema({
        cv.GenerateID(): cv.declare_id(VncView),
        cv.Required("vnc_id"): cv.use_id(vnc.VncClient),
        cv.Required("lvgl_id"): cv.use_id(LvglComponent),
        cv.Optional("return_bar_height", default=32): cv.int_range(min=32, max=56),
    }).extend(cv.polling_component_schema("never")),
    metadata,
    cv.only_on(PLATFORM_HOST),
)


def final_validate(config):
    client = fv.get_declaring_config(config["vnc_id"])
    if client["display_id"].id != config[CONF_ID].id:
        raise cv.Invalid("The VNC client must draw into this memory viewport, not the Linux display")
    if "touchscreen_id" in client:
        raise cv.Invalid("Do not attach the physical touchscreen to VNC: the viewport routes input safely")
    full = fv.full_config.get()
    displays = full.get("display", [])
    if sum(d.get("platform") == "tpp06_vnc_view" for d in displays) != 1:
        raise cv.Invalid("Only one browser viewport is supported per panel")


FINAL_VALIDATE_SCHEMA = final_validate


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await display.register_display(var, config)
    client = await cg.get_variable(config["vnc_id"])
    ui = await cg.get_variable(config["lvgl_id"])
    cg.add(var.set_client(client))
    cg.add(var.set_ui(ui))
    cg.add(var.set_return_bar_height(config["return_bar_height"]))
    # We forward only LVGL events in the remote rectangle, NOT the physical
    # touchscreen. Thus the local Return button can never click the HA page.
    cg.add_define("USE_VNC_INPUT")
