"""Shared fixtures for the StudyAtrium integration test suite."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_API_KEY, CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.studylife.const import (
    CONF_ENTRY_TYPE,
    DOMAIN,
    ENTRY_TYPE_DISPLAY,
)

# pytest-homeassistant registers itself through its pytest11 entry point and loads
# custom_components/ for every test by default, so there is no plugin line and no
# enable_custom_integrations fixture here any more.

TEST_URL = "http://studylife.local:5000"
TEST_API_KEY = "test-api-key"

TEST_DISPLAY_URL = "http://studylife-display.local:8795"
TEST_DISPLAY_TOKEN = "test-display-token"


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """A single-programme StudyAtrium config entry, not yet added to hass."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="StudyAtrium",
        data={CONF_URL: TEST_URL, CONF_API_KEY: TEST_API_KEY},
        unique_id=TEST_URL,
    )


@pytest.fixture
def mock_api_client() -> AsyncMock:
    """An AsyncMock standing in for StudyLifeApiClient, pre-wired with empty-but-
    valid responses for every fetch the coordinator makes during a refresh, so
    tests only need to override the handful of return_values they actually care
    about instead of re-specifying the whole surface every time."""
    client = AsyncMock()
    client.base_url = TEST_URL
    client.api_key = TEST_API_KEY
    # Default: an older server without GET /api/instance (no stable id to persist).
    client.async_get_instance.return_value = None
    client.async_get_sessions.return_value = []
    client.async_get_session_history.return_value = []
    client.async_get_settings.return_value = {}
    client.async_get_notes.return_value = []
    client.async_get_course_goals.return_value = []
    client.async_get_timer_state.return_value = {}
    # The real server's GET /api/studyprograms always returns at least the synthetic
    # built-in entry ("GetAll's synthetic first entry has no DB row" - see
    # coordinator.py's StudyProgram docstring), so this default mirrors that instead of
    # an unrealistic empty list - tests that specifically want to exercise "no study
    # programmes at all" (coordinator.py's defensive UpdateFailed for that case) set
    # this to [] explicitly.
    client.async_get_study_programs.return_value = [make_raw_study_program()]
    client.async_get_courses.return_value = []
    client.async_get_metrics_summary.return_value = make_raw_metrics_summary()
    client.async_get_metrics_achievements.return_value = make_raw_metrics_achievements()
    return client


def make_raw_quota(
    *,
    hours: float = 0.0,
    target_min: float = 25.0,
    target_max: float = 30.0,
    percent: float = 0.0,
    warning: bool = True,
    missing_hours: float = 25.0,
    planned_hours: float | None = None,
) -> dict[str, Any]:
    """Build a raw (server-shaped) weekQuota/monthQuota object, as api.py's
    _parse_quota expects to consume it - the `minPercent` field the contract
    defines is deliberately omitted here (coordinator.py never reads it, see
    QuotaInfo's fields), same as every other unused response field.

    `warning` defaults True (matching the other defaults: 0 hours studied against a
    positive 25h target is realistically "under target" - StudyMetrics.CalcQuota would
    compute the same) rather than an arbitrary False, since several integration tests
    rely on the default mock representing a genuinely empty, under-target state.

    `planned_hours` is only included when given: servers from before the 2026-11-29 target
    definition (studied-only progress, planned hours reported separately) don't send it."""
    raw = {
        "hours": hours,
        "targetMin": target_min,
        "targetMax": target_max,
        "percent": percent,
        "minPercent": percent,
        "warning": warning,
        "missingHours": missing_hours,
    }
    if planned_hours is not None:
        raw["plannedHours"] = planned_hours
    return raw


def make_raw_metrics_summary(
    *,
    week_hours: float = 0.0,
    month_hours: float = 0.0,
    total_hours: float = 0.0,
    total_sessions: int = 0,
    streak_current: int = 0,
    streak_longest: int = 0,
    week_quota: dict[str, Any] | None = None,
    month_quota: dict[str, Any] | None = None,
    ects_earned: int = 0,
    ects_total: int = 0,
    average_grade: float | None = None,
    forecast_available: bool = False,
    forecast_date: str | None = None,
    forecast_recent_weekly_hours: float | None = None,
    neglected_course: dict[str, Any] | None = None,
    weekly_report: dict[str, Any] | None = None,
    course_hours: list[dict[str, Any]] | None = None,
    topics_completed: int = 0,
    topics_total: int = 0,
    current_month_hours: float | None = None,
    previous_month_hours: float = 0.0,
    delta_vs_previous_month: float | None = None,
    has_year_data: bool = False,
    same_month_last_year_hours: float | None = None,
    delta_vs_last_year: float | None = None,
    upcoming_course_goals: list[dict[str, Any]] | None = None,
    program_id: int | None = None,
    program_name: str = "StudyLife",
    program_is_built_in: bool = True,
    grade_scale: dict[str, Any] | None = None,
    average_grade_native: float | None = None,
    course_grades: list[dict[str, Any]] | None = None,
    average_grade_is_provisional: bool | None = None,
) -> dict[str, Any]:
    """Build a raw GET /api/metrics/summary response, as coordinator.py's
    _program_data_from_summary (and the top-level active-programme mapping in
    _async_update_data) expects to consume it - matches the shared metrics
    contract's wire format exactly (see docs/api's metrics contract)."""
    resolved_current_month_hours = (
        current_month_hours if current_month_hours is not None else month_hours
    )
    resolved_delta_vs_previous_month = (
        delta_vs_previous_month
        if delta_vs_previous_month is not None
        else resolved_current_month_hours - previous_month_hours
    )
    # Server 5.8.0+ grading fields; omitted entirely (an older server) unless a scale is given.
    grading: dict[str, Any] = (
        {
            "averageGradeNative": average_grade_native,
            "gradeScale": grade_scale,
            "courseGrades": course_grades if course_grades is not None else [],
        }
        if grade_scale is not None
        else {}
    )
    # Omitted entirely (an older server) unless given.
    provisional: dict[str, Any] = (
        {"averageGradeIsProvisional": average_grade_is_provisional}
        if average_grade_is_provisional is not None
        else {}
    )
    return {
        **grading,
        **provisional,
        "asOf": "2026-01-06T10:00:00",
        "program": {
            "id": program_id,
            "name": program_name,
            "isBuiltIn": program_is_built_in,
        },
        "streak": {"current": streak_current, "longest": streak_longest},
        "hours": {
            "week": week_hours,
            "month": month_hours,
            "total": total_hours,
            "totalSessions": total_sessions,
        },
        "weekQuota": week_quota
        if week_quota is not None
        else make_raw_quota(hours=week_hours),
        "monthQuota": month_quota
        if month_quota is not None
        else make_raw_quota(
            hours=month_hours, target_min=100.0, target_max=130.0, missing_hours=100.0
        ),
        "ects": {"earned": ects_earned, "total": ects_total},
        "averageGrade": average_grade,
        "forecast": {
            "available": forecast_available,
            "alreadyDone": False,
            "date": forecast_date,
            "recentWeeklyHours": forecast_recent_weekly_hours,
        },
        "monthComparison": {
            "currentMonthHours": resolved_current_month_hours,
            "previousMonthHours": previous_month_hours,
            "deltaVsPreviousMonth": resolved_delta_vs_previous_month,
            "hasYearData": has_year_data,
            "sameMonthLastYearHours": same_month_last_year_hours,
            "deltaVsLastYear": delta_vs_last_year,
        },
        "neglectedCourse": neglected_course,
        "weeklyReport": weekly_report
        if weekly_report is not None
        else {
            "weekId": "2026-W01",
            "hours": 0.0,
            "deltaVsPreviousWeek": 0.0,
            "topCourseName": None,
            "sessionCount": 0,
        },
        "courseHours": course_hours if course_hours is not None else [],
        "topics": {"completed": topics_completed, "total": topics_total},
        "upcomingCourseGoals": upcoming_course_goals
        if upcoming_course_goals is not None
        else [],
    }


def make_raw_grade_scale(
    kind: str = "german_grade",
    *,
    min: float = 1.0,
    max: float = 5.0,
    higher_is_better: bool = False,
) -> dict[str, Any]:
    return {"kind": kind, "min": min, "max": max, "higherIsBetter": higher_is_better}


def make_raw_course_grade(
    course_id: int,
    *,
    effective_grade: float | None = 1.7,
    grade_source: str = "manual",
    is_provisional: bool = False,
    graded_share: float = 1.0,
) -> dict[str, Any]:
    return {
        "courseId": course_id,
        "effectiveGrade": effective_grade,
        "gradeSource": grade_source,
        "isProvisional": is_provisional,
        "gradedShare": graded_share,
    }


def make_raw_achievement_tier(
    *,
    category: str = "hours",
    threshold: float = 25,
    unlocked: bool = False,
    current: float = 0.0,
) -> dict[str, Any]:
    return {
        "category": category,
        "threshold": threshold,
        "unlocked": unlocked,
        "current": current,
    }


def make_raw_metrics_achievements(
    *, unlocked: int = 0, total: int = 44, tiers: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Build a raw GET /api/metrics/achievements response, as coordinator.py's
    _parse_achievements expects to consume it."""
    return {
        "unlocked": unlocked,
        "total": total,
        "tiers": tiers if tiers is not None else [],
    }


def make_raw_session(
    *,
    id: int = 1,
    course_id: int = 100,
    course_name: str = "Algorithms",
    course_color: str = "#ff0000",
    start: str = "2026-01-06T10:00:00",
    end: str = "2026-01-06T11:00:00",
    topic: str | None = None,
    notes: str | None = None,
    is_completed: bool = True,
    timer_mode_id: int = 1,
    recurrence_group_id: str | None = None,
) -> dict[str, Any]:
    """Build a raw (server-shaped, camelCase) session dict, as api.py's
    _to_session expects to consume it."""
    return {
        "id": id,
        "courseId": course_id,
        "courseName": course_name,
        "courseColor": course_color,
        "startTime": start,
        "endTime": end,
        "topic": topic,
        "notes": notes,
        "isCompleted": is_completed,
        "timerModeId": timer_mode_id,
        "recurrenceGroupId": recurrence_group_id,
    }


def make_session(**kwargs: Any):
    """Build a StudySession dataclass instance directly, for tests exercising
    the _calc_* helpers (which take StudySession, not raw dicts)."""
    from custom_components.studylife.coordinator import StudySession

    defaults: dict[str, Any] = {
        "id": 1,
        "course_id": 100,
        "course_name": "Algorithms",
        "course_color": "#ff0000",
        "start": datetime(2026, 1, 6, 10, 0),
        "end": datetime(2026, 1, 6, 11, 0),
        "topic": None,
        "notes": None,
        "is_completed": True,
        "timer_mode_id": 1,
        "recurrence_group_id": None,
    }
    defaults.update(kwargs)
    return StudySession(**defaults)


def make_course(
    *,
    id: int = 100,
    name: str = "Algorithms",
    color: str = "#ff0000",
    ects: int = 5,
    semester: int = 1,
    group: str | None = None,
    topics: list[str] | None = None,
    archived_at: str | None = None,
) -> dict[str, Any]:
    return {
        "archivedAt": archived_at,
        "id": id,
        "name": name,
        "color": color,
        "ects": ects,
        "semester": semester,
        "group": group,
        "topics": topics or [],
    }


def make_raw_study_program(
    *,
    id: int | None = None,
    name: str = "Default",
    is_built_in: bool = True,
    is_completed: bool = False,
) -> dict[str, Any]:
    """Build a raw (server-shaped) study-programme dict, as api.py's
    _to_study_program expects to consume it. id=None mirrors the server's
    built-in-programme convention."""
    return {
        "id": id,
        "name": name,
        "isBuiltIn": is_built_in,
        "isCompleted": is_completed,
    }


@pytest.fixture
def mock_display_config_entry() -> MockConfigEntry:
    """A single studylife-display config entry, not yet added to hass."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="StudyAtrium Display (studylife-display.local:8795)",
        data={
            CONF_URL: TEST_DISPLAY_URL,
            CONF_API_TOKEN: TEST_DISPLAY_TOKEN,
            CONF_VERIFY_SSL: True,
            CONF_ENTRY_TYPE: ENTRY_TYPE_DISPLAY,
        },
        unique_id=TEST_DISPLAY_URL,
    )


_UNSET: Any = object()


def make_raw_display_state(
    *,
    status: str = "ok",
    setup: bool = False,
    version: str = "1.10.0",
    stale_minutes: int | None = 2,
    quiet_hours_active: bool = False,
    sessions_ok: bool = True,
    last_error: dict[str, Any] | None = None,
    layout_choice: str = "auto",
    layout: str | None = "focus",
    current_frame: dict[str, Any] | None = _UNSET,
    display_id: Any = _UNSET,
) -> dict[str, Any]:
    """Build a raw GET /api/state response, as display_coordinator.py's
    _parse_display_data expects to consume it - matches studylife-display's api.py
    (`_state`, layered on `health_report`) exactly. `current_frame` defaults to a
    matching dashboard frame; pass `current_frame=None` explicitly for "nothing shown
    on the panel yet" (current_frame is JSON null) - distinct from just not passing it."""
    raw = {
        "status": status,
        "setup": setup,
        "version": version,
        "last_fetch_at": "2026-09-25T20:30:34.711983+02:00",
        "last_fetch_ok": True,
        "stale_minutes": stale_minutes,
        "last_error": last_error,
        "last_panel_update_at": "2026-09-25T20:30:34.711983+02:00",
        "layout": layout,
        "quiet_hours_active": quiet_hours_active,
        "sessions_ok": sessions_ok,
        "layout_choice": layout_choice,
        "current_frame": (
            current_frame
            if current_frame is not _UNSET
            else {
                "shown_at": "2026-09-25T20:30:34.711983+02:00",
                "layout": layout,
                "kind": "dashboard",
            }
        ),
    }
    if display_id is not _UNSET:  # older displays publish no "id" at all
        raw["id"] = display_id
    return raw


def make_raw_display_layout_option(
    *, key: str = "focus", name_de: str = "Fokus", name_en: str = "Focus"
) -> dict[str, Any]:
    return {
        "key": key,
        "name": {"de": name_de, "en": name_en},
        "description": {
            "de": f"{name_de}-Beschreibung",
            "en": f"{name_en} description",
        },
    }


def make_raw_display_pseudo_options() -> list[dict[str, Any]]:
    """The pseudo choice the extended GET /api/layouts lists ahead of the real
    layouts - just "auto"."""
    return [
        make_raw_display_layout_option(
            key="auto", name_de="Automatisch", name_en="Automatic"
        ),
    ]


def make_raw_display_layouts(
    *,
    choice: str = "auto",
    resolved: str = "focus",
    options: list[dict[str, Any]] | None = None,
    pseudo: list[dict[str, Any]] | None = _UNSET,
    duo: list[str] | None = _UNSET,
    panes: list[str] | None = _UNSET,
) -> dict[str, Any]:
    """Build a raw GET /api/layouts response, as display_coordinator.py's
    _parse_display_data expects to consume it. Defaults reflect a display with the
    extended payload (pseudo choices, duo, panes); pass `None`
    for any of those to leave the key out entirely, the way an older display does -
    `make_raw_display_layouts_legacy` does that for all of them at once."""
    if options is None:
        options = [
            make_raw_display_layout_option(
                key="classic", name_de="Klassisch", name_en="Classic"
            ),
            make_raw_display_layout_option(
                key="focus", name_de="Fokus", name_en="Focus"
            ),
            make_raw_display_layout_option(
                key="exam", name_de="Prüfung", name_en="Exam"
            ),
        ]
    payload: dict[str, Any] = {
        "choice": choice,
        "resolved": resolved,
        "options": options,
    }
    extended: dict[str, Any] = {
        "pseudo": make_raw_display_pseudo_options() if pseudo is _UNSET else pseudo,
        "duo": ["focus", "agenda"] if duo is _UNSET else duo,
        "panes": [option["key"] for option in options] if panes is _UNSET else panes,
    }
    payload.update({key: value for key, value in extended.items() if value is not None})
    return payload


def make_raw_display_layouts_legacy(
    *,
    choice: str = "auto",
    resolved: str = "focus",
    options: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """GET /api/layouts as a display before the duo release returns it - just
    choice, resolved and options, none of the extended keys."""
    return make_raw_display_layouts(
        choice=choice,
        resolved=resolved,
        options=options,
        pseudo=None,
        duo=None,
        panes=None,
    )


def make_raw_display_settings(
    *, sources: dict[str, bool] | None = None, **overrides: Any
) -> dict[str, Any]:
    """Build a raw GET /api/settings response (studylife-display >= 1.11). Keyword
    arguments override single values; pass `sources=` to say which keys come from
    settings.json (everything else reports False). To model an older display that lacks
    a key, pass `key=None` (the key is then omitted entirely, like on a real older
    display) or build the dict and `del doc["values"][key]`."""
    values: dict[str, Any] = {
        "language": "de",
        "rotation": 0,
        "quiet_hours": "23-7",
        "clear_at": "04:00",
        "update_check": True,
        "auto_review": "sun 18-24",
        "auto_agenda": "06-12",
        "auto_tomorrow": "18-23",
        "auto_quiet": "",
        "duo": "degree,agenda",
        "auto_recap_minutes": 10,
        "redraw_after_minutes": 60,
        "skip_unchanged": True,
    }
    values.update(overrides)
    # An explicit None models "the display does not report this key".
    values = {key: value for key, value in values.items() if value is not None}
    return {
        "values": values,
        "sources": {key: (sources or {}).get(key, False) for key in values},
        "readonly": {},
    }


@pytest.fixture
def mock_display_api_client() -> AsyncMock:
    """An AsyncMock standing in for DisplayApiClient, pre-wired with valid default
    responses for the coordinator's poll (state + layouts + settings)."""
    client = AsyncMock()
    client.base_url = TEST_DISPLAY_URL
    client.token = TEST_DISPLAY_TOKEN
    client.verify_ssl = True
    client.async_get_state.return_value = make_raw_display_state()
    client.async_get_layouts.return_value = make_raw_display_layouts()
    client.async_get_settings.return_value = make_raw_display_settings()
    client.async_update_settings.return_value = make_raw_display_settings()
    client.async_reset_settings.return_value = make_raw_display_settings()
    client.async_refresh.return_value = {"outcome": "refreshed"}
    client.async_get_current_png.return_value = b"\x89PNG-fake-bytes"
    return client


async def setup_display_integration(
    hass: HomeAssistant,
    mock_display_config_entry: MockConfigEntry,
    mock_display_api_client: AsyncMock,
):
    """Like setup_integration, but for a studylife-display config entry."""
    mock_display_config_entry.add_to_hass(hass)
    with patch(
        "custom_components.studylife.DisplayApiClient",
        return_value=mock_display_api_client,
    ):
        assert await hass.config_entries.async_setup(mock_display_config_entry.entry_id)
        await hass.async_block_till_done()
    return hass.data[DOMAIN][mock_display_config_entry.entry_id]


async def setup_integration(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client: AsyncMock
):
    """Runs the real integration setup path (custom_components/studylife/__init__.py):
    patches StudyLifeApiClient so the coordinator's first refresh is driven by
    `mock_api_client`, then forwards to every platform exactly like a real HA
    startup would. Returns the live StudyLifeCoordinator instance from
    hass.data, so callers can drive further refreshes (e.g. to exercise dynamic
    per-programme entity discovery) without a second full setup."""
    mock_config_entry.add_to_hass(hass)
    with patch(
        "custom_components.studylife.StudyLifeApiClient", return_value=mock_api_client
    ):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    return hass.data[DOMAIN][mock_config_entry.entry_id]


def get_entity_id(
    hass: HomeAssistant,
    entry_id: str,
    key: str,
    *,
    program_id: str | None = None,
    platform: str = "sensor",
) -> str | None:
    """Looks up the entity_id HA assigned for a given description key via the
    entity registry, reconstructing the exact unique_id scheme entity.py uses
    (see StudyLifeEntity.__init__) - avoids guessing at slugified names, which
    depend on translation loading and device-name collisions."""
    unique_id = (
        f"{entry_id}_{key}"
        if program_id is None
        else f"{entry_id}_program_{program_id}_{key}"
    )
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)


def make_course_goal(
    *,
    course_id: int = 100,
    course_name: str = "Algorithms",
    grade: float | None = None,
    target_date: str | None = None,
    completed_at: str | None = None,
    completed_topics: str = "",
) -> dict[str, Any]:
    return {
        "courseId": course_id,
        "courseName": course_name,
        "grade": grade,
        "targetDate": target_date,
        "completedAt": completed_at,
        "completedTopics": completed_topics,
    }


# aiohttp 3.14 (pinned by Home Assistant 2026.9) added a required `stream_writer` argument to
# ClientResponse.__init__, which aioresponses 0.7.9 (the latest release) does not pass yet -
# every mocked request would fail with a TypeError. Until aioresponses catches up, give the
# class it instantiates a default for that argument. Test-only; nothing in the integration
# touches this.
import aiohttp as _aiohttp
import aioresponses.core as _aioresponses_core


class _NoUploadWriter:
    """Stands in for the request body writer of an already-sent (mocked) request."""

    output_size = 0


class _CompatClientResponse(_aiohttp.ClientResponse):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("stream_writer", _NoUploadWriter())
        super().__init__(*args, **kwargs)


_aioresponses_core.ClientResponse = _CompatClientResponse
