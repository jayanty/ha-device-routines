"""What a routine's running steps name exists (live findings F8 and F10, decisions L83 and L88).

An input that names a helper holds a sentinel that never exists while its feature is off
(`compiler.UNUSED_TIMER`, `compiler.UNUSED_SCHEDULE`). The core lists every entity an
automation names among its `referenced_entities`, disabled steps included, and tools that
check those references (Spook's unknown entity references repair on the instance) leave
out what only a disabled step names: a step carrying `enabled: false` never runs. So every
step that names a sentinel must carry a flag input that is `false` whenever the sentinel
is written: `schedule_enabled` for the weekly schedule, `timer_enabled` for the countdown.

The same holds one level down (F10): every state, and every value of an attribute, that a
running native step waits for or checks on the routine's device is one that device can
be in. Spook's unknown states repair reports a value an entity is never in, so a guard
that lists the states of other kinds of device (the refused action guard of PRD 5.4)
reads them through a template variable, which names no entity.

`without_disabled_steps` reads a configuration the way those repairs do: a trigger,
condition or action whose `enabled` is literally `false` is left out, and nothing under a
key that holds values (service data, variables, event data) counts as a step.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest

from tests.blueprint.conftest import (
    AUTOMATION,
    OVERRIDE,
    PAUSED,
    SWITCH,
    TIMER,
    Blocks,
    Clock,
    SandboxDateTime,
    SandboxSwitch,
    inputs,
    sun_offset,
)

Routine = Callable[[Mapping[str, Any]], Awaitable[str]]
Schedule = Callable[[Blocks], Awaitable[str]]

# Keys whose value holds values, never a step.
VALUE_KEYS = frozenset({"data", "data_template", "service_data", "variables", "event_data"})
HELPERS = {"override_entity": OVERRIDE, "paused_until_entity": PAUSED}

# What the routine's device, a switch, can be, and its attributes with a fixed set of
# values (the core's `SwitchDeviceClass`).
SWITCH_STATES = frozenset({"on", "off", "unknown", "unavailable"})
SWITCH_ATTRIBUTE_VALUES: Mapping[str, frozenset[str]] = {
    "device_class": frozenset({"outlet", "switch"}),
}
STATE_TRIGGER_KEYS = ("to", "from", "not_to", "not_from")

# Routines of every shape, as the mirror writes them with the routine's own helpers.
SHAPES: Mapping[str, Mapping[str, Any]] = {
    "a_window": {"on_time": "17:00:00", "off_time": "09:00:00"},
    "turn_on_only": {"on_time": "07:00:00"},
    "turn_off_after": {"timer_entity": TIMER, "turn_off_after_min": 30},
    "turn_back_on_after": {"timer_entity": TIMER, "turn_back_on_after_min": 10},
    "a_window_and_turn_off_after": {
        "on_time": "17:00:00",
        "off_time": "23:00:00",
        "timer_entity": TIMER,
        "turn_off_after_min": 30,
    },
    "a_pulse": {"pulse_at": "08:00:00"},
    "a_sun_window": {
        "on_kind": "sunset",
        "on_sun_offset": sun_offset(30),
        "off_kind": "sunrise",
    },
    "a_weekly_schedule": {},
}


def without_disabled_steps(config: Any, *, in_values: bool = False) -> Any:
    """Return a copy of a configuration without the steps whose `enabled` is `false`."""
    if isinstance(config, list):
        return [
            without_disabled_steps(item, in_values=in_values)
            for item in config
            if in_values or not (isinstance(item, Mapping) and item.get("enabled") is False)
        ]
    if isinstance(config, Mapping):
        return {
            key: without_disabled_steps(value, in_values=in_values or key in VALUE_KEYS)
            for key, value in config.items()
            if in_values
            or key in VALUE_KEYS
            or not (isinstance(value, Mapping) and value.get("enabled") is False)
        }
    return config


def strings_in(config: Any) -> set[str]:
    """Return every string a configuration holds, and its lowercased comma pieces."""
    found: set[str] = set()

    def collect(value: Any) -> None:
        if isinstance(value, str):
            found.add(value)
            found.update(piece.strip().lower() for piece in value.split(","))
        elif isinstance(value, Mapping):
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(config)
    return found


def named_by_running_steps(hass: HomeAssistant) -> set[str]:
    """Return the entities the core lists for the routine that a running step names."""
    entity = hass.data["automation"].get_entity(AUTOMATION)
    assert entity is not None
    running = strings_in(without_disabled_steps(entity.raw_config))
    return {entity_id for entity_id in entity.referenced_entities if entity_id in running}


def _names(value: Any) -> list[str]:
    """Return a value that is one name or a list of names as a list."""
    if value is None:
        return []
    return [str(item) for item in value] if isinstance(value, list) else [str(value)]


def _values_of_step(node: Mapping[str, Any]) -> set[tuple[str | None, str]]:
    """Return what one state condition or state trigger waits for or checks."""
    attribute = node.get("attribute")
    keys: tuple[str, ...] = ("state",) if node.get("condition") == "state" else ()
    if node.get("trigger") == "state":
        keys = STATE_TRIGGER_KEYS
    return {(attribute, value) for key in keys for value in _names(node.get(key))}


def values_named_for(config: Any, entity_id: str) -> set[tuple[str | None, str]]:
    """Return the (attribute or None, value) pairs native steps name for an entity.

    The `state` of every state condition and the `to`, `from`, `not_to` and `not_from` of
    every state trigger whose `entity_id` names the entity, wherever they nest.
    """
    found: set[tuple[str | None, str]] = set()

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, Mapping):
            if entity_id in _names(node.get("entity_id")):
                found.update(_values_of_step(node))
            for key, value in node.items():
                if key not in VALUE_KEYS:
                    walk(value)

    walk(config)
    return found


def possible(attribute: str | None, value: str) -> bool:
    """Tell whether the routine's switch can be in a state or have an attribute value."""
    if attribute is None:
        return value in SWITCH_STATES
    return value in SWITCH_ATTRIBUTE_VALUES.get(attribute, frozenset({value}))


def test_values_named_for_reads_conditions_and_triggers() -> None:
    config = {
        "triggers": [{"trigger": "state", "entity_id": ["switch.a"], "to": "on", "from": None}],
        "actions": [
            {
                "if": [
                    {
                        "condition": "not",
                        "conditions": [
                            {"condition": "state", "entity_id": "switch.a", "state": ["x", "y"]},
                            {
                                "condition": "state",
                                "entity_id": "switch.a",
                                "attribute": "device_class",
                                "state": "gas",
                            },
                            {"condition": "state", "entity_id": "switch.b", "state": "z"},
                        ],
                    }
                ]
            },
            {"event": "e", "event_data": {"entity_id": "switch.a", "state": "w"}},
        ],
    }

    assert values_named_for(config, "switch.a") == {
        (None, "on"),
        (None, "x"),
        (None, "y"),
        ("device_class", "gas"),
    }


def test_a_disabled_step_names_nothing_that_runs() -> None:
    config = {
        "triggers": [
            {"trigger": "state", "entity_id": "timer.a", "enabled": False},
            {"trigger": "state", "entity_id": "switch.b"},
        ],
        "actions": [
            {"action": "timer.cancel", "target": {"entity_id": "timer.a"}, "enabled": False},
            {"event": "x", "event_data": {"items": [{"enabled": False, "entity_id": "c.d"}]}},
            {"if": {"condition": "state", "entity_id": "e.f", "enabled": False}},
        ],
    }

    running = strings_in(without_disabled_steps(config))

    assert "timer.a" not in running
    assert {"switch.b", "c.d"} <= running
    assert "e.f" not in running


@pytest.mark.parametrize("shape", list(SHAPES))
async def test_every_entity_a_running_step_names_exists(
    hass: HomeAssistant,
    clock: Clock,
    routine_automation: Routine,
    routine_schedule: Schedule,
    sandbox_switch: SandboxSwitch,
    override_switch: SandboxSwitch,
    paused_until: SandboxDateTime,
    routine_timer: str,
    shape: str,
) -> None:
    clock.set(clock.at(0, "12:00"))
    assert await async_setup_component(hass, "sun", {})
    given = dict(SHAPES[shape])
    if shape == "a_weekly_schedule":
        given["schedule_entity"] = await routine_schedule({"monday": [("17:00:00", "22:00:00")]})
    await routine_automation(inputs(**given, **HELPERS))

    named = named_by_running_steps(hass)
    missing = sorted(entity_id for entity_id in named if hass.states.get(entity_id) is None)

    assert missing == []
    assert not {name for name in named if name.endswith(".device_routines_unused")}


@pytest.mark.parametrize("shape", list(SHAPES))
async def test_every_value_a_running_step_names_for_the_device_is_possible(
    hass: HomeAssistant,
    clock: Clock,
    routine_automation: Routine,
    routine_schedule: Schedule,
    sandbox_switch: SandboxSwitch,
    override_switch: SandboxSwitch,
    paused_until: SandboxDateTime,
    routine_timer: str,
    shape: str,
) -> None:
    clock.set(clock.at(0, "12:00"))
    assert await async_setup_component(hass, "sun", {})
    given = dict(SHAPES[shape])
    if shape == "a_weekly_schedule":
        given["schedule_entity"] = await routine_schedule({"monday": [("17:00:00", "22:00:00")]})
    await routine_automation(inputs(**given, **HELPERS))
    entity = hass.data["automation"].get_entity(AUTOMATION)
    assert entity is not None

    named = values_named_for(without_disabled_steps(entity.raw_config), SWITCH)
    impossible = sorted(
        (attribute or "", value) for attribute, value in named if not possible(attribute, value)
    )

    assert named, "the routine names no state of its device; the walk found nothing"
    assert impossible == []
