"""Read only checks against the development instance (TECH_SPEC 11.6). Never runs in CI."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.live.conftest import Live, deployed_versions, manifest_version, tags_at

pytestmark = pytest.mark.live


def ours(states: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in states if s["entity_id"].startswith(("sensor.", "binary_sensor."))]


def schedule_sensors(states: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        s
        for s in ours(states)
        if s["entity_id"].endswith("_schedule") and "items" in s["attributes"]
    ]


def test_health_runs_the_deployed_commit(live: Live) -> None:
    """The instance moves only by hand deploys of tags (L58): Health's commit is a tag's.

    A release tag's commit, or `dev-stable`'s, as this clone's tags say (fetch the tags
    first), and the version that tag names.
    """
    health = live.get("/api/states/sensor.device_routines_health")
    attributes = health["attributes"]
    commit = attributes["commit"]
    assert commit, "Health names no commit: the instance has no deploy record"
    tags = tags_at(commit)
    versions = deployed_versions(tags, manifest_version(commit))

    assert health["state"] == "ok"
    assert versions, f"no release tag and no dev-stable points at {commit} here: {tags}"
    assert attributes["version"] in versions, (attributes["version"], tags)


def test_schedule_sensors_exist_with_valid_states(live: Live) -> None:
    sensors = schedule_sensors(live.states())

    assert sensors, "no Schedule sensor at all"
    for sensor in sensors:
        assert sensor["state"] not in {"unknown", "unavailable"}, sensor["entity_id"]
        assert len(sensor["state"]) <= 40
        assert sensor["attributes"]["items"]


def test_no_open_issue_from_this_integration(live: Live) -> None:
    problems = [
        s
        for s in live.states()
        if s["entity_id"].startswith("binary_sensor.")
        and s["entity_id"].endswith("device_routines_problem")
    ]

    assert len(problems) == 1
    assert problems[0]["state"] == "off", problems[0]["attributes"]["issues"]


ROUTINE_ID_PREFIX = "device_routines_"


def routine_automations(states: list[dict[str, Any]]) -> set[str]:
    """Return the entity ids and ids of the automations that carry M1 (a routine id)."""
    found: set[str] = set()
    for state in states:
        identifier = str(state["attributes"].get("id", ""))
        if state["entity_id"].startswith("automation.") and identifier.startswith(
            ROUTINE_ID_PREFIX
        ):
            found.update({state["entity_id"], identifier})
    return found


def naming(issue: dict[str, Any], names: set[str]) -> bool:
    """Tell whether an issue names one of these automations, wherever it says so."""
    text = json.dumps(
        [issue.get("issue_id"), issue.get("translation_placeholders"), issue.get("data")]
    )
    return any(name in text for name in names)


def test_naming_finds_a_routine_in_placeholders_or_data() -> None:
    names = {"automation.routine_a", "device_routines_0123"}

    assert naming({"translation_placeholders": {"entity_id": "automation.routine_a"}}, names)
    assert naming({"data": {"edit": "/config/automation/edit/device_routines_0123"}}, names)
    assert not naming({"issue_id": "x", "translation_placeholders": {"a": "b"}}, names)


def test_no_repairs_issue_names_a_routine(live: Live) -> None:
    """No integration reports a problem with a routine's automation (live finding F10).

    A routine is a plain automation, and other integrations inspect it too: Spook reads the
    entities, states and attribute values it names. Anything they report about a routine is
    a defect of the blueprint or the compiler, whatever integration says so. Run this a few
    minutes after a restart: Spook inspects again before its issues are active.
    """
    routines = routine_automations(live.states())
    issues = live.command("repairs/list_issues")["issues"]
    found = sorted(
        f"{issue['domain']}: {issue['translation_key']}"
        for issue in issues
        if not issue.get("ignored") and naming(issue, routines)
    )

    assert routines, "no routine automation on the instance"
    assert found == []


def test_share_of_unparsed_lines_is_reported(live: Live) -> None:
    items = [item for s in schedule_sensors(live.states()) for item in s["attributes"]["items"]]
    unparsed = sum(item["source"] == "none" for item in items)

    print(f"items={len(items)} source_none={unparsed}")  # noqa: T201  # recorded evidence
    assert items
