"""Registry migration for the removal of the built-in study programme (server 5.0.0).

Before server 5.0.0 the shared, fixed programme (course ids 1-62) was listed with id
null and every entity/device of it was registered under the key "builtin":

    unique_id   <entry_id>_program_builtin_<key>
    identifier  (studylife, <entry_id>_program_builtin)

Server 5.0.0 turned it into a normal per-user programme with a real id. Without a
migration its entities would be created again under `_program_<new id>_` while the old
ones stay behind as orphans: duplicate `_2` entity ids and the long-term statistics of
the old entities cut off. This module moves the old registry entries onto the new id
(`async_update_entity` / `async_update_device`), which keeps entity ids, names, areas,
customisations and statistics.

Which programme is the former built-in one? The server does not say, so the rule is
deliberately conservative:

1. The server must no longer list a built-in programme (a 4.x server still does; nothing
   is migrated against it).
2. Candidates are the programmes that have no registry entities or device in this config
   entry yet. The upgrade copy is brand new, so it has none; every programme the user
   had before keeps the entities it already has and is never a candidate.
3. Exactly one candidate: that is the former built-in programme.
4. Several candidates: only the one named like the former built-in degree
   (`FORMER_BUILTIN_PROGRAMME_NAME`, the name of the server's template) qualifies, if
   there is exactly one such programme.
5. No candidate at all: the running integration may already have created entities for
   the new programme (it adds programme entities dynamically on every poll, possibly
   hours before this migration ran). Then a programme that has entities, all of them
   created after the newest `builtin` entry (`RegistryEntry.created_at`), and is the
   only programme named like the former built-in degree is taken. Its freshly created
   duplicates are removed (they only have a short history) and the legacy entries are
   moved onto the target unique ids, so the original entity ids and statistics win.
6. Anything else is ambiguous: nothing is moved and a warning is logged. Guessing
   wrong would attach one programme's statistics to another.

The step is state based, not version based: it runs on every setup, does nothing when
there are no `builtin` registry entries (already migrated, or never existed), and a
second run after a successful one finds nothing to move.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .coordinator import LEGACY_BUILTIN_KEY, StudyProgram

_LOGGER = logging.getLogger(__name__)

# Name the server gives the copy of the former built-in programme (template
# "applied-ai" in StudyProgramTemplates.cs). Only used to break a tie between several
# candidates.
FORMER_BUILTIN_PROGRAMME_NAME = "Applied Artificial Intelligence"

_PROGRAM_ID_IN_UNIQUE_ID = re.compile(r"_program_(\d+)_")
_PROGRAM_ID_IN_IDENTIFIER = re.compile(r"_program_(\d+)$")


def select_successor(
    programs: Iterable[StudyProgram],
    claimed_ids: Collection[int],
    newer_claimed_ids: Collection[int] = (),
) -> int | None:
    """Pure decision: the id of the programme that replaces the former built-in one, or
    None when there is none or it cannot be told apart (see the module docstring)."""
    listed = list(programs)
    if any(p.id is None or p.id == 0 or p.is_built_in for p in listed):
        return None
    candidates = [p for p in listed if p.id not in claimed_ids]
    if not candidates:
        # Every programme already has entities: only a unique, same-named programme whose
        # entities all post-date the legacy ones can be the freshly created copy.
        reused = [p for p in listed if p.name == FORMER_BUILTIN_PROGRAMME_NAME]
        if len(reused) == 1 and reused[0].id in newer_claimed_ids:
            return reused[0].id
        return None
    if len(candidates) == 1:
        return candidates[0].id
    named = [p for p in candidates if p.name == FORMER_BUILTIN_PROGRAMME_NAME]
    if len(named) == 1:
        return named[0].id
    return None


def _claimed_program_ids(
    entry: ConfigEntry,
    entities: Iterable[er.RegistryEntry],
    devices: Iterable[dr.DeviceEntry],
) -> set[int]:
    """Programme ids that already have registry entries (entities or devices) in this
    config entry."""
    prefix = f"{entry.entry_id}_program_"
    claimed: set[int] = set()
    for reg_entity in entities:
        if reg_entity.unique_id.startswith(prefix):
            match = _PROGRAM_ID_IN_UNIQUE_ID.match(
                reg_entity.unique_id.removeprefix(entry.entry_id)
            )
            if match:
                claimed.add(int(match.group(1)))
    for device in devices:
        for domain, identifier in device.identifiers:
            if domain == DOMAIN and identifier.startswith(prefix):
                match = _PROGRAM_ID_IN_IDENTIFIER.search(identifier)
                if match:
                    claimed.add(int(match.group(1)))
    return claimed


def _newer_claimed_ids(
    entry: ConfigEntry,
    entities: Iterable[er.RegistryEntry],
    legacy_entities: Iterable[er.RegistryEntry],
) -> set[int]:
    """Claimed programme ids whose entities were ALL created after the newest legacy one."""
    legacy_times = [e.created_at for e in legacy_entities]
    if not legacy_times:
        return set()
    newest_legacy = max(legacy_times)
    prefix = f"{entry.entry_id}_program_"
    created: dict[int, list] = {}
    for reg_entity in entities:
        if reg_entity.unique_id.startswith(prefix):
            match = _PROGRAM_ID_IN_UNIQUE_ID.match(
                reg_entity.unique_id.removeprefix(entry.entry_id)
            )
            if match:
                created.setdefault(int(match.group(1)), []).append(
                    reg_entity.created_at
                )
    return {
        pid for pid, times in created.items() if all(t > newest_legacy for t in times)
    }


def async_migrate_builtin_programme(
    hass: HomeAssistant, entry: ConfigEntry, programs: list[StudyProgram]
) -> int | None:
    """Move the registry entries of the former built-in programme onto its new id.

    Returns the new programme id when entries were moved, otherwise None. Idempotent."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    legacy_uid_prefix = f"{entry.entry_id}_program_{LEGACY_BUILTIN_KEY}_"
    legacy_identifier = (DOMAIN, f"{entry.entry_id}_program_{LEGACY_BUILTIN_KEY}")

    entities = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    devices = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    legacy_entities = [e for e in entities if e.unique_id.startswith(legacy_uid_prefix)]
    legacy_device = next(
        (d for d in devices if legacy_identifier in d.identifiers), None
    )
    if not legacy_entities and legacy_device is None:
        return None

    successor = select_successor(
        programs,
        _claimed_program_ids(entry, entities, devices),
        _newer_claimed_ids(entry, entities, legacy_entities),
    )
    if successor is None:
        if not any(p.id is None or p.id == 0 or p.is_built_in for p in programs):
            _LOGGER.warning(
                "Found entities of the former built-in study programme but cannot tell "
                "which programme replaced it (server 5.0.0 or later); they are left "
                "unchanged and unavailable. Delete them, or open an issue if you want "
                "to keep their history"
            )
        return None

    new_prefix = f"{entry.entry_id}_program_{successor}_"
    moved = 0
    for reg_entity in legacy_entities:
        new_unique_id = new_prefix + reg_entity.unique_id.removeprefix(
            legacy_uid_prefix
        )
        duplicate_id = ent_reg.async_get_entity_id(
            reg_entity.domain, reg_entity.platform, new_unique_id
        )
        if duplicate_id:
            # The running integration already created this entity for the new programme;
            # the legacy entity (original entity id, long history) replaces it.
            ent_reg.async_remove(duplicate_id)
            _LOGGER.info(
                "Replaced %s (created for programme %s) by %s with its history",
                duplicate_id,
                successor,
                reg_entity.entity_id,
            )
        ent_reg.async_update_entity(reg_entity.entity_id, new_unique_id=new_unique_id)
        moved += 1

    new_identifier = (DOMAIN, f"{entry.entry_id}_program_{successor}")
    if legacy_device is not None:
        for duplicate in [d for d in devices if new_identifier in d.identifiers]:
            # Entities of the duplicate device without a legacy counterpart follow the
            # legacy device, then the empty duplicate goes.
            for leftover in er.async_entries_for_device(
                ent_reg, duplicate.id, include_disabled_entities=True
            ):
                ent_reg.async_update_entity(
                    leftover.entity_id, device_id=legacy_device.id
                )
            dev_reg.async_remove_device(duplicate.id)
            _LOGGER.info(
                "Replaced device %s (created for programme %s) by the former built-in one",
                duplicate.name,
                successor,
            )
        dev_reg.async_update_device(
            legacy_device.id,
            new_identifiers=(legacy_device.identifiers - {legacy_identifier})
            | {new_identifier},
        )

    _LOGGER.info(
        "Moved %d entities of the former built-in study programme to programme %s",
        moved,
        successor,
    )
    return successor
