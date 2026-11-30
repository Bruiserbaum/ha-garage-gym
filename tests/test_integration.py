"""End-to-end on a simulated garage."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from custom_components.garage_gym.const import DOMAIN

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


class Garage:
    """Switches answer service calls; the heater warms the garage 10°F/h."""

    def __init__(self, hass: HomeAssistant, temp: float = 40) -> None:
        self.hass, self.temp, self.water = hass, temp, 45.0
        hass.config.units = US_CUSTOMARY_SYSTEM
        self.calls: list[tuple[str, str]] = []

        async def handle(call: ServiceCall) -> None:
            ids = call.data["entity_id"]
            for e in [ids] if isinstance(ids, str) else ids:
                self.calls.append((e, call.service))
                hass.states.async_set(e, "on" if call.service == "turn_on" else "off", context=call.context)

        hass.services.async_register("input_boolean", "turn_on", handle)
        hass.services.async_register("input_boolean", "turn_off", handle)
        hass.states.async_set("input_boolean.heater", "off")
        hass.states.async_set("input_boolean.ice_pump", "off")
        self.write()

    def write(self) -> None:
        self.hass.states.async_set("sensor.garage_temp", str(round(self.temp, 1)),
                                   {"device_class": "temperature", "unit_of_measurement": "°F"}, force_update=True)
        self.hass.states.async_set("sensor.ice_water", str(self.water), {"unit_of_measurement": "°F"},
                                   force_update=True)

    def on(self, e: str = "input_boolean.heater") -> bool:
        return self.hass.states.get(e).state == "on"

    async def run(self, freezer, minutes: int, heat_rate: float = 10, leak: float = 0) -> None:
        for _ in range(minutes):
            freezer.tick(timedelta(minutes=1))
            if self.on():
                self.temp += heat_rate / 60
            self.temp -= leak
            self.write()
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.hass.async_block_till_done()

    def user(self, e: str, state: str) -> None:
        self.hass.states.async_set(e, state, context=Context())


async def _setup(hass: HomeAssistant, **settings) -> object:
    assert await async_setup_component(hass, "homeassistant", {})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {
        "name": "Garage gym", "temperature_sensor": "sensor.garage_temp", "heater": "input_boolean.heater"})
    base = {"freeze_protection": True, "freeze_on_below": 35, "freeze_off_at": 40, "cutoff": 65,
            "workout_warmup": True, "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
            "workout_time": "06:00:00", "workout_temperature": 58, "workout_minutes": 90,
            "max_warmup_minutes": 180, "max_run_hours": 4, "stale_minutes": 30}
    bad = await hass.config_entries.flow.async_configure(r["flow_id"], {**base, "workout_temperature": 70})
    assert bad["errors"] == {"workout_temperature": "target_above_cutoff"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {**base, **settings})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return hass.config_entries.async_entries(DOMAIN)[0]


async def test_workout_morning(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("America/Los_Angeles")
    freezer.move_to("2026-11-30 03:00:00-08:00")
    g = Garage(hass, temp=40)
    entry = await _setup(hass)
    c = entry.runtime_data
    assert hass.states.get("sensor.garage_gym_warm_up_starts").state.startswith("2026-11-30T11:57")  # 03:57 local
    await g.run(freezer, 50)  # 03:50
    assert not g.on()
    await g.run(freezer, 10)  # 04:00: warming up for 06:00
    assert g.on() and c.decision.mode == "warmup"
    await g.run(freezer, 120, leak=0.02)  # holds ~58 by 06:00
    assert 56 <= g.temp <= 59.5 and c.decision.mode == "workout"
    flips = sum(1 for e, s in g.calls if e == "input_boolean.heater")
    assert flips < 20
    await g.run(freezer, 95, leak=0.05)  # 07:35: workout over
    assert not g.on() and c.decision.mode == "idle"
    assert c.learner.samples >= 1
    assert hass.states.get("sensor.garage_gym_heater_status").state == "idle"


async def test_freeze_cutoff_sensor_and_manual(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-30 12:00:00-08:00")
    g = Garage(hass, temp=34)
    entry = await _setup(hass, workout_warmup=False)
    c = entry.runtime_data
    await g.run(freezer, 1)
    assert g.on() and c.decision.mode == "freeze"
    await g.run(freezer, 40)  # 34 -> 40.6: off
    assert not g.on()

    # Turned on by hand in the day: left alone…
    g.user("input_boolean.heater", "on")
    await g.run(freezer, 30)
    assert g.on() and c.manual_mode == "idle"
    # …but the cutoff still applies
    g.temp = 65.2
    await g.run(freezer, 1)
    assert not g.on() and c.decision.mode == "cutoff"

    # Sensor drops out: heater kept off even with freeze protection
    g.temp = 30
    await g.run(freezer, 1)
    assert g.on()
    hass.states.async_set("sensor.garage_temp", "unavailable")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=1))
    await hass.async_block_till_done()
    assert not g.on() and c.decision.mode == "no_reading"

    # Live settings: the workout temperature number can't go above the cutoff
    with pytest.raises(Exception, match="below the overheat cutoff"):
        await hass.services.async_call("number", "set_value", {"entity_id": "number.garage_gym_workout_temperature",
                                                               "value": 70}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": "number.garage_gym_overheat_cutoff",
                                                           "value": 70}, blocking=True)
    assert entry.options["cutoff"] == 70 and entry.runtime_data is c  # no reload
    await hass.services.async_call("time", "set_value", {"entity_id": "time.garage_gym_workout_time",
                                                         "time": "05:30:00"}, blocking=True)
    assert entry.options["workout_time"] == "05:30:00"
    report = "\n".join(c.setup_report()[1])
    assert "Freeze protection: on below 35°F, off at 40°F" in report


async def test_boost_and_cancel(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-30 12:00:00-08:00")
    g = Garage(hass, temp=45)
    entry = await _setup(hass)
    c = entry.runtime_data
    await hass.services.async_call("button", "press", {"entity_id": "button.garage_gym_warm_up_now"}, blocking=True)
    await hass.async_block_till_done()
    assert g.on() and c.decision.mode == "boost"
    await hass.services.async_call("button", "press", {"entity_id": "button.garage_gym_cancel_warm_up"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert not g.on()


async def test_ice_bath_timer(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-30 05:50:00-08:00")
    g = Garage(hass, temp=50)
    entry = await _setup(hass, workout_warmup=False)
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "timer"), context={"source": SOURCE_USER})
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {
        "name": "Ice bath pump", "entity": "input_boolean.ice_pump", "on_time": "06:00:00", "off_time": "08:00:00",
        "days": ["mon", "tue", "wed", "thu", "fri"], "condition_sensor": "sensor.ice_water", "condition": "above",
        "condition_value": 40, "max_minutes": 0})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    c = entry.runtime_data
    await g.run(freezer, 5)
    assert not g.on("input_boolean.ice_pump")
    await g.run(freezer, 6)  # 06:01
    assert g.on("input_boolean.ice_pump")
    g.water = 39
    await g.run(freezer, 2)
    assert not g.on("input_boolean.ice_pump")
    g.water = 44
    await g.run(freezer, 2)
    assert g.on("input_boolean.ice_pump")
    # Turned off by hand: left off until the window ends
    g.user("input_boolean.ice_pump", "off")
    await g.run(freezer, 10)
    assert not g.on("input_boolean.ice_pump")
    assert "by hand" in hass.states.get("sensor.ice_bath_pump_status").state
    # Turned on by hand after the window: left alone
    await g.run(freezer, 120)  # 08:15
    g.user("input_boolean.ice_pump", "on")
    await g.run(freezer, 10)
    assert g.on("input_boolean.ice_pump")
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.ice_bath_pump_enabled"}, blocking=True)
    assert not c.timer_enabled[next(iter(entry.subentries))]
