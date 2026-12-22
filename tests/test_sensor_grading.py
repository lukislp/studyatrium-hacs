"""Tests for the grading-scheme sensors (server 5.8.0+): the native-scale average, the
provisional courses and the per-course grade attributes, plus the unchanged behaviour
against a server that does not send these fields."""

from __future__ import annotations

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.studylife.coordinator import (
    CourseGrade,
    _parse_grading,
)

from .conftest import (
    get_entity_id,
    make_course,
    make_raw_course_grade,
    make_raw_grade_scale,
    make_raw_metrics_summary,
    make_raw_study_program,
    setup_integration,
)

PROGRAM_ID = 100001


def _setup_mocks(mock_api_client, summary) -> None:
    mock_api_client.async_get_study_programs.return_value = [
        make_raw_study_program(id=PROGRAM_ID, name="Degree", is_built_in=False),
    ]
    mock_api_client.async_get_settings.return_value = {
        "activeStudyProgramId": PROGRAM_ID
    }
    mock_api_client.async_get_courses.side_effect = lambda pid: [
        make_course(id=100002, name="Algorithms"),
        make_course(id=100003, name="Databases"),
        make_course(id=100004, name="Networks"),
    ]
    mock_api_client.async_get_metrics_summary.side_effect = lambda pid: summary


def _id(hass: HomeAssistant, entry: MockConfigEntry, key: str) -> str | None:
    return get_entity_id(hass, entry.entry_id, key, program_id=str(PROGRAM_ID))


async def test_native_average_percentage_scale(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            average_grade=2.3,
            average_grade_native=78.5,
            grade_scale=make_raw_grade_scale(
                "percentage", min=0, max=100, higher_is_better=True
            ),
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    state = hass.states.get(_id(hass, mock_config_entry, "average_grade_native"))
    assert state.state == "78.5"
    assert state.attributes["unit_of_measurement"] == "%"
    assert state.attributes["state_class"] == "measurement"
    assert state.attributes["scale_kind"] == "percentage"
    assert state.attributes["scale_min"] == 0
    assert state.attributes["scale_max"] == 100
    assert state.attributes["higher_is_better"] is True
    assert "pass_mark" not in state.attributes
    # The German average sensor is untouched.
    german = hass.states.get(_id(hass, mock_config_entry, "average_grade"))
    assert german.state == "2.3"


async def test_native_average_german_scale_has_no_unit(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            average_grade=2.0,
            average_grade_native=2.0,
            grade_scale=make_raw_grade_scale(),
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    state = hass.states.get(_id(hass, mock_config_entry, "average_grade_native"))
    assert state.state == "2.0"
    assert "unit_of_measurement" not in state.attributes
    assert state.attributes["scale_kind"] == "german_grade"
    assert state.attributes["higher_is_better"] is False


async def test_native_average_null_is_unknown(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            average_grade_native=None, grade_scale=make_raw_grade_scale()
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    state = hass.states.get(_id(hass, mock_config_entry, "average_grade_native"))
    assert state.state == STATE_UNKNOWN


async def test_provisional_courses_count_and_attributes(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            grade_scale=make_raw_grade_scale(),
            course_grades=[
                make_raw_course_grade(100002, effective_grade=1.3),
                make_raw_course_grade(
                    100003,
                    effective_grade=2.7,
                    grade_source="assessments",
                    is_provisional=True,
                    graded_share=0.4,
                ),
                make_raw_course_grade(
                    100004,
                    effective_grade="3.0",
                    grade_source="assessments",
                    is_provisional=True,
                    graded_share=0.25,
                ),
            ],
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    state = hass.states.get(_id(hass, mock_config_entry, "provisional_courses"))
    assert state.state == "2"
    assert state.attributes["courses"] == [
        {
            "course_id": 100003,
            "course_name": "Databases",
            "effective_grade": 2.7,
            "graded_share": 0.4,
        },
        {
            "course_id": 100004,
            "course_name": "Networks",
            "effective_grade": 3.0,
            "graded_share": 0.25,
        },
    ]


async def test_provisional_courses_zero_without_provisional_courses(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(grade_scale=make_raw_grade_scale()),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    state = hass.states.get(_id(hass, mock_config_entry, "provisional_courses"))
    assert state.state == "0"
    assert state.attributes["courses"] == []


async def test_course_catalog_carries_grade_attributes(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            grade_scale=make_raw_grade_scale(),
            course_grades=[
                make_raw_course_grade(
                    100003,
                    effective_grade=2.7,
                    grade_source="assessments",
                    is_provisional=True,
                    graded_share=0.4,
                ),
            ],
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    courses = {
        c["id"]: c
        for c in hass.states.get(_id(hass, mock_config_entry, "courses")).attributes[
            "courses"
        ]
    }
    assert courses[100003]["effective_grade"] == 2.7
    assert courses[100003]["grade_source"] == "assessments"
    assert courses[100003]["is_provisional"] is True
    assert courses[100003]["graded_share"] == 0.4
    # A course without a grade entry gets no grade attributes.
    assert "effective_grade" not in courses[100002]


async def test_old_server_payload_creates_no_grading_entities(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(mock_api_client, make_raw_metrics_summary(average_grade=2.3))
    await setup_integration(hass, mock_config_entry, mock_api_client)

    assert _id(hass, mock_config_entry, "average_grade_native") is None
    assert _id(hass, mock_config_entry, "provisional_courses") is None
    # Existing entities and the unique id scheme are unchanged.
    assert hass.states.get(_id(hass, mock_config_entry, "average_grade")).state == "2.3"
    courses = hass.states.get(_id(hass, mock_config_entry, "courses"))
    assert all("effective_grade" not in c for c in courses.attributes["courses"])


async def test_grading_sensors_appear_after_server_upgrade_and_go_unavailable_after_downgrade(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    old = make_raw_metrics_summary()
    new = make_raw_metrics_summary(
        average_grade_native=2.0, grade_scale=make_raw_grade_scale()
    )
    current = {"summary": old}
    _setup_mocks(mock_api_client, old)
    mock_api_client.async_get_metrics_summary.side_effect = lambda pid: current[
        "summary"
    ]
    coordinator = await setup_integration(hass, mock_config_entry, mock_api_client)
    assert _id(hass, mock_config_entry, "average_grade_native") is None

    current["summary"] = new
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    entity_id = _id(hass, mock_config_entry, "average_grade_native")
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "2.0"

    current["summary"] = old
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE


def test_unique_ids_are_stable_and_distinct(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    from custom_components.studylife.sensor import PROGRAM_SENSOR_DESCRIPTIONS

    keys = [d.key for d in PROGRAM_SENSOR_DESCRIPTIONS]
    assert len(keys) == len(set(keys))
    assert {"average_grade", "average_grade_native", "provisional_courses"} <= set(keys)


def test_parse_grading_absent_or_malformed_is_none() -> None:
    assert _parse_grading({}) is None
    assert _parse_grading({"gradeScale": None}) is None
    assert _parse_grading({"gradeScale": {"kind": "points"}}) is None


def test_parse_grading_accepts_numeric_strings() -> None:
    grading = _parse_grading(
        {
            "averageGradeNative": "12.5",
            "gradeScale": {
                "kind": "points",
                "min": "0",
                "max": "15",
                "higherIsBetter": True,
            },
            "courseGrades": [make_raw_course_grade(7, effective_grade=None)],
        }
    )
    assert grading is not None
    assert grading.average_grade_native == 12.5
    assert grading.scale.max == 15.0
    assert grading.course_grade(7) == CourseGrade(7, None, "manual", False, 1.0)
    assert grading.course_grade(8) is None


async def test_average_grade_provisional_true(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            average_grade=2.0,
            average_grade_native=2.0,
            grade_scale=make_raw_grade_scale(),
            average_grade_is_provisional=True,
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    german = hass.states.get(_id(hass, mock_config_entry, "average_grade"))
    native = hass.states.get(_id(hass, mock_config_entry, "average_grade_native"))
    assert german.attributes["average_grade_provisional"] is True
    assert native.attributes["average_grade_provisional"] is True


async def test_average_grade_provisional_false(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(
        mock_api_client,
        make_raw_metrics_summary(
            average_grade=2.0,
            average_grade_native=2.0,
            grade_scale=make_raw_grade_scale(),
            average_grade_is_provisional=False,
        ),
    )
    await setup_integration(hass, mock_config_entry, mock_api_client)

    german = hass.states.get(_id(hass, mock_config_entry, "average_grade"))
    native = hass.states.get(_id(hass, mock_config_entry, "average_grade_native"))
    assert german.attributes["average_grade_provisional"] is False
    assert native.attributes["average_grade_provisional"] is False


async def test_average_grade_provisional_missing_on_old_server(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api_client
) -> None:
    _setup_mocks(mock_api_client, make_raw_metrics_summary(average_grade=2.0))
    await setup_integration(hass, mock_config_entry, mock_api_client)

    german = hass.states.get(_id(hass, mock_config_entry, "average_grade"))
    assert german.state == "2.0"
    assert german.attributes["average_grade_provisional"] is False
