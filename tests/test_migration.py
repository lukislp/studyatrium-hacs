"""Tests for the registry migration of the former built-in programme
(custom_components/studylife/migration.py, server 5.0.0)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.studylife.const import DOMAIN
from custom_components.studylife.coordinator import StudyProgram
from custom_components.studylife.migration import (
    FORMER_BUILTIN_PROGRAMME_NAME,
    async_migrate_builtin_programme,
    select_successor,
)

from .conftest import (
    make_course,
    make_raw_study_program,
    setup_integration,
)


def _program(id: int | None, name: str = "Programme", built_in: bool = False):
    return StudyProgram(id=id, name=name, is_built_in=built_in, is_completed=False)


# ---------------------------------------------------------------------------
# select_successor (pure rule)
# ---------------------------------------------------------------------------


def test_single_unclaimed_programme_is_the_successor() -> None:
    assert select_successor([_program(7), _program(8)], claimed_ids={8}) == 7


def test_programmes_that_already_have_entities_are_never_candidates() -> None:
    assert select_successor([_program(7)], claimed_ids={7}) is None


def test_several_candidates_are_resolved_by_the_template_name() -> None:
    programs = [_program(7, "My own"), _program(8, FORMER_BUILTIN_PROGRAMME_NAME)]
    assert select_successor(programs, claimed_ids=set()) == 8


def test_several_candidates_without_a_unique_name_match_are_ambiguous() -> None:
    assert select_successor([_program(7), _program(8)], claimed_ids=set()) is None
    twins = [
        _program(7, FORMER_BUILTIN_PROGRAMME_NAME),
        _program(8, FORMER_BUILTIN_PROGRAMME_NAME),
    ]
    assert select_successor(twins, claimed_ids=set()) is None


def test_old_server_that_still_lists_the_builtin_programme_migrates_nothing() -> None:
    assert select_successor([_program(None, built_in=True), _program(7)], set()) is None
    assert select_successor([_program(7, built_in=True)], set()) is None


# ---------------------------------------------------------------------------
# Registry migration
# ---------------------------------------------------------------------------


def _legacy_registry(
    hass: HomeAssistant, entry: MockConfigEntry
) -> tuple[er.RegistryEntry, dr.DeviceEntry]:
    """What a pre-5.0.0 install left behind for the built-in programme."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"{entry.entry_id}_program_builtin")},
        name="StudyAtrium — Old name",
    )
    reg_entity = er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_program_builtin_ects_progress",
        config_entry=entry,
        device_id=device.id,
        suggested_object_id="studyatrium_old_name_ects",
    )
    return reg_entity, device


async def test_migration_moves_entities_and_device_to_the_new_programme(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    reg_entity, device = _legacy_registry(hass, mock_config_entry)

    moved_to = async_migrate_builtin_programme(
        hass, mock_config_entry, [_program(100001)]
    )

    assert moved_to == 100001
    ent_reg = er.async_get(hass)
    migrated = ent_reg.async_get(reg_entity.entity_id)
    # Same registry entry (so the entity_id, history and statistics stay), new unique id.
    assert migrated is not None
    assert migrated.id == reg_entity.id
    assert (
        migrated.unique_id
        == f"{mock_config_entry.entry_id}_program_100001_ects_progress"
    )
    updated_device = dr.async_get(hass).async_get(device.id)
    assert updated_device is not None
    assert updated_device.identifiers == {
        (DOMAIN, f"{mock_config_entry.entry_id}_program_100001")
    }


async def test_migration_is_idempotent(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    reg_entity, _ = _legacy_registry(hass, mock_config_entry)
    programs = [_program(100001)]

    assert async_migrate_builtin_programme(hass, mock_config_entry, programs) == 100001
    unique_id_after_first = er.async_get(hass).async_get(reg_entity.entity_id).unique_id

    assert async_migrate_builtin_programme(hass, mock_config_entry, programs) is None
    assert (
        er.async_get(hass).async_get(reg_entity.entity_id).unique_id
        == unique_id_after_first
    )


async def test_migration_without_legacy_entries_does_nothing(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    assert (
        async_migrate_builtin_programme(hass, mock_config_entry, [_program(100001)])
        is None
    )


async def test_ambiguous_successor_leaves_the_registry_untouched(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_config_entry.add_to_hass(hass)
    reg_entity, device = _legacy_registry(hass, mock_config_entry)

    result = async_migrate_builtin_programme(
        hass, mock_config_entry, [_program(100001), _program(100002)]
    )

    assert result is None
    assert (
        er.async_get(hass).async_get(reg_entity.entity_id).unique_id
        == reg_entity.unique_id
    )
    assert dr.async_get(hass).async_get(device.id).identifiers == device.identifiers
    assert "cannot tell which programme replaced it" in caplog.text


async def test_programme_with_existing_entities_is_not_taken_over(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """The user's own programme 5 already has entities; only the new 100001 is a
    candidate, so the legacy entities go there and programme 5 stays as it is."""
    mock_config_entry.add_to_hass(hass)
    reg_entity, _ = _legacy_registry(hass, mock_config_entry)
    own = er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        f"{mock_config_entry.entry_id}_program_5_ects_progress",
        config_entry=mock_config_entry,
    )

    moved_to = async_migrate_builtin_programme(
        hass, mock_config_entry, [_program(5), _program(100001)]
    )

    assert moved_to == 100001
    assert (
        er.async_get(hass).async_get(own.entity_id).unique_id
        == f"{mock_config_entry.entry_id}_program_5_ects_progress"
    )
    assert (
        er.async_get(hass).async_get(reg_entity.entity_id).unique_id
        == f"{mock_config_entry.entry_id}_program_100001_ects_progress"
    )


async def test_old_server_with_builtin_programme_is_left_alone(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    reg_entity, _ = _legacy_registry(hass, mock_config_entry)

    result = async_migrate_builtin_programme(
        hass, mock_config_entry, [_program(None, built_in=True), _program(100001)]
    )

    assert result is None
    assert (
        er.async_get(hass).async_get(reg_entity.entity_id).unique_id
        == reg_entity.unique_id
    )


def _create_new_programme_entries(hass: HomeAssistant, entry: MockConfigEntry):
    """What the running pre-fix integration created for the new programme 100001."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"{entry.entry_id}_program_100001")},
        name="StudyAtrium — Applied Artificial Intelligence",
    )
    duplicate = er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_program_100001_ects_progress",
        config_entry=entry,
        device_id=device.id,
    )
    extra = er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_program_100001_only_new",
        config_entry=entry,
        device_id=device.id,
    )
    return device, duplicate, extra


async def test_already_created_new_entities_are_replaced_by_the_legacy_ones(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    reg_entity, legacy_device = _legacy_registry(hass, mock_config_entry)
    new_device, duplicate, extra = _create_new_programme_entries(
        hass, mock_config_entry
    )
    programs = [_program(100001, FORMER_BUILTIN_PROGRAMME_NAME)]

    assert async_migrate_builtin_programme(hass, mock_config_entry, programs) == 100001

    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    target_uid = f"{mock_config_entry.entry_id}_program_100001_ects_progress"
    # The legacy entity keeps its entity id and takes over the unique id.
    assert ent_reg.async_get(reg_entity.entity_id).unique_id == target_uid
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, target_uid) == (
        reg_entity.entity_id
    )
    assert ent_reg.async_get(duplicate.entity_id) is None
    # An entity that only exists for the new programme stays, on the legacy device.
    assert ent_reg.async_get(extra.entity_id).device_id == legacy_device.id
    assert dev_reg.async_get(new_device.id) is None
    assert dev_reg.async_get(legacy_device.id).identifiers == {
        (DOMAIN, f"{mock_config_entry.entry_id}_program_100001")
    }
    # Idempotent.
    assert async_migrate_builtin_programme(hass, mock_config_entry, programs) is None


async def test_already_created_entities_of_a_renamed_programme_are_not_touched(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_config_entry.add_to_hass(hass)
    reg_entity, _ = _legacy_registry(hass, mock_config_entry)
    _, duplicate, _ = _create_new_programme_entries(hass, mock_config_entry)

    assert (
        async_migrate_builtin_programme(
            hass, mock_config_entry, [_program(100001, "My degree")]
        )
        is None
    )
    assert er.async_get(hass).async_get(duplicate.entity_id) is not None
    assert (
        er.async_get(hass).async_get(reg_entity.entity_id).unique_id
        == reg_entity.unique_id
    )
    assert "cannot tell which programme replaced it" in caplog.text


async def test_programme_entities_older_than_the_legacy_ones_are_not_reused(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A same-named programme the user already had before (entities older than the
    legacy ones) must never be mistaken for the copy."""
    mock_config_entry.add_to_hass(hass)
    _, duplicate, _ = _create_new_programme_entries(hass, mock_config_entry)
    _legacy_registry(hass, mock_config_entry)  # created afterwards

    assert (
        async_migrate_builtin_programme(
            hass,
            mock_config_entry,
            [_program(100001, FORMER_BUILTIN_PROGRAMME_NAME)],
        )
        is None
    )
    assert er.async_get(hass).async_get(duplicate.entity_id) is not None


def test_claimed_programme_is_only_reused_when_named_and_newer() -> None:
    named = _program(7, FORMER_BUILTIN_PROGRAMME_NAME)
    assert select_successor([named], {7}, {7}) == 7
    assert select_successor([named], {7}, set()) is None
    assert select_successor([_program(7)], {7}, {7}) is None
    twins = [named, _program(8, FORMER_BUILTIN_PROGRAMME_NAME)]
    assert select_successor(twins, {7, 8}, {7, 8}) is None


# ---------------------------------------------------------------------------
# Through the real setup path
# ---------------------------------------------------------------------------


async def test_setup_against_server_5_keeps_the_entity_ids_of_the_builtin_programme(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client: AsyncMock
) -> None:
    mock_config_entry.add_to_hass(hass)
    legacy, _ = _legacy_registry(hass, mock_config_entry)
    ent_reg = er.async_get(hass)

    mock_api_client.async_get_study_programs.return_value = [
        make_raw_study_program(
            id=100001, name="Applied Artificial Intelligence", is_built_in=False
        )
    ]
    mock_api_client.async_get_settings.return_value = {"activeStudyProgramId": 100001}
    mock_api_client.async_get_courses.side_effect = lambda pid: (
        [make_course(id=100002, name="Artificial Intelligence")]
        if pid == 100001
        else []
    )

    await setup_integration(hass, mock_config_entry, mock_api_client)

    unique_id = f"{mock_config_entry.entry_id}_program_100001_ects_progress"
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, unique_id) == legacy.entity_id
    # No second, suffixed entity and nothing left under the old key.
    assert not [
        e
        for e in er.async_entries_for_config_entry(ent_reg, mock_config_entry.entry_id)
        if "_program_builtin_" in e.unique_id
    ]
    assert hass.states.get(legacy.entity_id) is not None
    assert hass.states.get(f"{legacy.entity_id}_2") is None
