# StudyAtrium — Home Assistant Integration

(formerly StudyLife)

[![CI/CD](https://github.com/lukislp/studyatrium-hacs/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/lukislp/studyatrium-hacs/actions/workflows/ci-cd.yml) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/lukislp/studyatrium-hacs/badge)](https://scorecard.dev/viewer/?uri=github.com/lukislp/studyatrium-hacs) [![CodeQL](https://github.com/lukislp/studyatrium-hacs/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/lukislp/studyatrium-hacs/security/code-scanning) [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/lukislp/studyatrium-hacs?quickstart=1)
[![Release](https://img.shields.io/github/v/release/lukislp/studyatrium-hacs)](https://github.com/lukislp/studyatrium-hacs/releases)
[![License: MIT](https://img.shields.io/github/license/lukislp/studyatrium-hacs)](LICENSE)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz/)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/lukislp/studyatrium-hacs/main/.github/badges/coverage.json)](https://github.com/lukislp/studyatrium-hacs/actions/workflows/ci-cd.yml)

Home Assistant custom integration for [StudyAtrium](https://github.com/lukislp/studylife), a
self-hosted study organizer (Blazor WASM + ASP.NET Core). Polls the existing REST API and
exposes the same metrics as the dashboard and analytics view as entities — otherwise the
integration doesn't change anything in the StudyAtrium app.

- **30+ sensors** covering active/next session, streaks, weekly/monthly quotas, achievements, ECTS progress, grades, and more — mirroring the web dashboard and analytics view
- **One device per study programme** — every programme (active or not) gets its own set of progress sensors, all visible at once
- **Six services** to create/edit/delete sessions and course goals, generate an exam plan, and switch the active study programme — directly from Home Assistant automations
- **Calendars and a course picker** for sessions and open course goals, plus a `select` entity for the active course
- **Long-lived API key auth** (one-time setup, no rotation/expiry) and conditional-GET polling (ETags) so unchanged data costs no bandwidth
- **Optional [studylife-display](#studylife-display-optional) support** — see and switch what's shown on any number of e-paper panels, each its own device

**Multiple study programmes — one device per programme:** Every study programme (completed or not) gets its **own device** in Home Assistant, `StudyAtrium — <name>`, with a full set of progress sensors — **all visible at the same time**, regardless of which programme is currently active in the app. On top of that there's a "hub" device `StudyAtrium` for everything app-global (sessions, timer, notes, calendar, course picker, cross-programme study habit). See [Entities](#entities) for details.

- **New study programme** (created in the web app): the corresponding device and its entities appear automatically on the next poll cycle — no restart, no re-setup needed.
- **Deleted study programme:** its entities are **not** automatically removed from the registry — they just go `unavailable`. The orphaned device can then be deleted manually from the HA UI (Settings → Devices & Services → device → Delete). This is deliberate: no automatic cleanup of registry entries that could accidentally break history/automations.
- **Server 5.0.0 and the former built-in programme:** since StudyAtrium server 5.0.0 there is no shared built-in programme any more; accounts that used it got an ordinary programme of their own, whose course IDs are now above 100000. On the first start against such a server this integration moves the entities and the device that belonged to the former built-in programme (`..._program_builtin_...`) onto that programme's new ID, so entity IDs, names and long-term statistics are kept. The programme is identified as the one that has no entities in Home Assistant yet; if several programmes qualify, the one named `Applied Artificial Intelligence` is taken, and if that is still ambiguous nothing is moved and a warning is logged (the old entities then stay unavailable and can be deleted). Course IDs you stored in automations changed with the server migration — read them again from `GET /api/courses` or `select.studyatrium_active_course`. A new account starts without any programme; the integration then shows zero values until you create one (or start from the template) in the web app. Archived courses are not offered by the course picker and are not counted in the `courses` sensor.
- The data for this comes from one catalog fetch per study programme (`GET /api/courses?program={id}`); sessions (`/api/sessions/history`) and course goals (`/api/coursegoals`) are still fetched **once**, globally, and partitioned per programme on the client side — possible because course IDs are globally unique across all study programmes.

## Requirements

- **StudyAtrium server v1.44.0 or later.** Every metric this integration exposes (streak, week/month quota, ECTS progress, average grade, forecast, course hours, neglected course, weekly report, topics, month comparison, achievements) is computed server-side and served pre-computed by `GET /api/metrics/summary` and `GET /api/metrics/achievements` — endpoints introduced in that release. An older server doesn't have them: the integration fails the refresh loudly with a clear "update your StudyAtrium server" message (a Home Assistant repair/`UpdateFailed` notification quoting the missing endpoint) rather than crashing or silently showing stale/wrong numbers. **Deploy order matters:** update the StudyAtrium server *before* updating this integration — the server release must be live first.
- **StudyAtrium server 5.0.0 or later is recommended.** Older servers keep working (including their shared built-in programme, which then still appears as a `builtin` device), but the entity migration above only applies once the server is on 5.0.0 or later, and a 5.0.0 account without any programme needs this integration version.
- **StudyAtrium server with CourseId validation (first release containing [studylife#86](https://github.com/lukislp/studylife/pull/86)) or later.** Since that release, the server validates every `CourseId` on session/goal writes against your course catalog and derives `courseName`/`courseColor` itself — an unknown `course_id` is rejected with `400 CourseId {id} does not exist.` regardless of what `course_name`/`course_color` are sent. This integration mirrors that: `create_session`/`update_session`/`set_course_goal` now require the course to resolve via the catalog *before* calling the API (see [Services](#services)).

## Installation

1. Install it through HACS (three dots, **Custom repositories**, add `https://github.com/lukislp/studyatrium-hacs` with type **Integration**, install **StudyAtrium**; HACS installs the `studylife.zip` of the chosen release), or by hand: unpack `studylife.zip` of a [release](https://github.com/lukislp/studyatrium-hacs/releases) into `config/custom_components/studylife/` of your Home Assistant instance (end result: `config/custom_components/studylife/manifest.json`).
2. Restart Home Assistant.
3. **Settings → Devices & Services → Add Integration → "StudyAtrium"** — a menu asks what to add: a **StudyAtrium account** (a server) or a **studylife-display panel** (see [studylife-display](#studylife-display-optional) below). For an account: enter the base URL of the StudyAtrium server (e.g. `http://studylife.local:8080`) and the API key. Generate the key once on the **StudyAtrium app's setup page** (the "Home Assistant" card) and copy the value shown — it's displayed only once. The key is long-lived — it never rotates and never expires, so this really is a one-time step (see [API key](#api-key) below).

Each release ships `studylife.zip` with `SHA256SUMS`, Sigstore signatures and build provenance (see [SECURITY.md](SECURITY.md)).

The poll interval (default 30s, same as the client's `AppStateService`) can be adjusted via **Configure** on the integration tile. On endpoints with server-side caching (`/api/sessions`, `/api/sessions/history`, `/api/settings`, `/api/courses`), the integration polls using conditional GET (`If-None-Match` against the server's ETags) — unchanged data is answered with an empty `304 Not Modified` instead of being retransmitted in full every time.

## studylife-display (optional)

An optional second kind of entry connects Home Assistant directly to one or more
[studyatrium-display](https://github.com/lukislp/studyatrium-display) e-paper panels on the
LAN — a completely separate service from the StudyAtrium server, talking to the display's
own bearer-token JSON API (`DISPLAY_API_TOKEN`, off by default there too) rather than
StudyAtrium's `X-Api-Key`. **Any number of displays can be added, each becomes its own
device** — run **Add Integration → "StudyAtrium" → "studylife-display panel"** again for a
second, third, ... panel.

Setup:

1. On the display's Pi, set `DISPLAY_API_TOKEN` in `/etc/studylife-display.env` (at least
   12 characters) and restart `studylife-display-web.service` — see that project's README,
   "JSON API" section. This is a separate, optional token from the one the display's own
   web login uses.
2. **Settings → Devices & Services → Add Integration → "StudyAtrium" → "studylife-display
   panel"**, enter the display's web interface URL (e.g.
   `http://studylife-display.local:8795`) and the token. Turn off "Verify SSL certificate"
   only if the display serves https with a self-signed certificate (`DISPLAY_TLS=true`
   without a trusted certificate).

**Discovery:** a display that ships the DNS-SD advertisement (`_studylife-display._tcp`)
announces itself on the LAN, and Home Assistant offers it under **Discovered** on the
Devices & Services page - you only enter the API token (certificate verification defaults
to off for an https display, since those are usually self-signed). A display whose JSON
API is off (`DISPLAY_API_TOKEN` not set) is reported as such instead. Needs a
studylife-display release that includes the advertisement; with older ones, add the
display by hand as above. A display is recognised by its stable id (from the display
release that publishes it), so changing its address or name does not offer it a second
time.

**Server discovery:** a StudyAtrium server announces itself (`_studylife._tcp`) when its
operator enables the opt-in mDNS announcement (`Discovery__Mdns__*`, see the StudyAtrium
server's `docs/MDNS.md`). Home Assistant then offers it under **Discovered** and only asks
for the API key (generate it on the app's Setup page, "Home Assistant" card). The address
it uses is the base URL configured on the server (usually the ingress/gateway address),
not necessarily the announcing host; a server you already added by hand is not offered
again. A server is recognised by its stable instance id (from the server release that
publishes it), so announcing a different URL than the one configured does not offer it
twice.

Each display device carries three primary entities plus a **Diagnostic** group:

| Entity | Type | Meaning |
|---|---|---|
| `select.<display>_layout` | Select | The layout choice - the display's pseudo choices (`auto`) followed by every layout key its `GET /api/layouts` lists (`classic`, `focus`, `exam`, `week`, `degree`, `agenda`, `courses`, `milestone`, `review`, `duo`, ...). Picking one calls `POST /api/layout`, which both saves the choice and triggers an immediate full panel refresh on the display, exactly like its own web interface's "Apply" button. |
| `sensor.<display>_current_layout` | Sensor | What is **actually** on the panel right now - the current frame's layout, or its kind (`error`/`setup`) when it isn't a dashboard at all. |
| `camera.<display>_current_frame` | Camera | The exact PNG currently on the panel (`GET /api/current.png`), fetched fresh on demand - the same image the display's own web interface shows under "Currently on the panel". |

The health fields `GET /api/state` reports alongside the frame are each their own
entity under the device's **Diagnostic** group (they used to be attributes of
`current_layout`), so they can be graphed and used as automation triggers individually:

| Entity | Type | Meaning |
|---|---|---|
| `sensor.<display>_status` | Enum | The display's own health verdict: `ok`, `degraded` (last fetch failed but a cached dashboard is shown, or the data is older than 15 min outside quiet hours), `error` (API key rejected or no data at all), `setup` (no API key configured yet). |
| `sensor.<display>_resolved_layout` | Sensor | What `auto` currently resolves to. |
| `sensor.<display>_frame_kind` | Enum | What kind of frame is on the panel: `dashboard`, `error` or `setup`. |
| `sensor.<display>_shown_at` | Timestamp | When the current frame was drawn. |
| `sensor.<display>_stale_minutes` | Duration (min) | Age of the StudyAtrium data the panel shows. |
| `sensor.<display>_last_error` | Enum | Kind of the most recent fetch failure - `none`, `rejected`, `stale`, `no_data` or `transient` - with `message`, `http_status` and `at` as attributes while one is recorded. |
| `sensor.<display>_version` | Sensor | The studylife-display version running on that Pi (also the device's software version, but this one follows upgrades live). |
| `binary_sensor.<display>_quiet_hours_active` | Binary sensor | On while the display is inside its configured quiet hours. |
| `binary_sensor.<display>_sessions_problem` | Problem | On while the display's last fetch of StudyAtrium's sessions failed (`sessions_ok` is false). |

Displays whose `GET /api/layouts` carries the duo extension (`pseudo`, `duo`, `panes`)
additionally get a **Configuration** group for the layout that is configured rather than
just picked. Older displays simply get no duo entities - nothing else changes for them:

| Entity | Type | Meaning |
|---|---|---|
| `select.<display>_duo_left` / `select.<display>_duo_right` | Select | The two halves of the `duo` layout, each pickable from the display's `panes` (every layout but `duo` itself). Changing one re-sends the current layout choice together with the new pair, so editing the pair never switches the display to `duo` by itself - pick `duo` in the layout select for that. Only created when the display reports `panes`. |

Displays running **studylife-display 1.11 or newer** (`GET /api/settings`) make every one
of their settings controllable from Home Assistant, plus a refresh button. Each entity is
created only when the display reports its key, so older displays simply get fewer entities
(very old ones just the refresh button and the entities above). The values are the same
ones as on the display's own settings page: a value written here lands in the display's
`settings.json`, which takes precedence over its environment file. Writing an invalid
value fails with the display's own reason and changes nothing.

| Entity | Type | Meaning |
|---|---|---|
| `button.<display>_refresh` | Button | Redraws the panel now (`POST /api/refresh`); fails when the display could not refresh. Always created. |
| `select.<display>_language` | Select (config) | Display language, `de` or `en`. |
| `select.<display>_rotation` | Select (config) | Panel rotation, `0°` or `180°`. |
| `text.<display>_quiet_hours` | Text (config) | Quiet-hours window, e.g. `23-7`; empty switches it off. |
| `text.<display>_clear_at` | Text (config) | Time of the daily full clear, e.g. `04:00`; empty switches it off. |
| `text.<display>_auto_review` / `_auto_agenda` / `_auto_tomorrow` / `_auto_quiet` | Text (config) | The automatic layout windows (weekly review, agenda, tomorrow, quiet) as `[weekdays] HH-HH` or `HH:MM-HH:MM`, e.g. `sun 18-24`; empty switches the rule off. |
| `switch.<display>_update_check` | Switch (config) | Whether the display checks for a new studylife-display version. |
| `number.<display>_auto_recap_minutes` | Number (config) | Minutes after a finished study session before the display shows the recap; `0` switches it off (0-240). |
| `number.<display>_redraw_after_minutes` | Number (config) | Redraw an unchanged frame once it is this many minutes old; `0` means no age-based redraw (0-1440). |
| `switch.<display>_skip_unchanged` | Switch (config) | Whether the display skips redrawing a frame identical to the one already shown. |
| `button.<display>_reset_settings` | Button (config) | Removes every override from `settings.json` except the layout choice (`POST /api/settings/reset`). |
| `sensor.<display>_settings_overrides` | Sensor (diagnostic) | How many settings currently come from the web interface's `settings.json` rather than the environment. |

The `redraw_after_minutes` and `skip_unchanged` entities need a studylife-display release that reports those settings; `auto_recap_minutes` needs 1.12 or newer. Older displays simply get fewer entities.

Poll interval defaults to 60s (studylife-display's own scheduled refresh is every 5
minutes; polling faster would only re-read the same cached state) and is adjustable the
same way as an account entry's, via **Configure**.

### Repairs

Instead of failing silently, a display entry raises an issue under **Settings → Repairs**
and removes it again as soon as the condition clears (or the entry is removed):

| Issue | Severity | Raised when |
|---|---|---|
| Key rejected | Error | The display reports that its StudyAtrium key was rejected - reconnect it at `<display url>/connect`. |
| No data | Error | The display has never fetched any StudyAtrium data. |
| Outdated data | Warning | The display is degraded with data older than an hour, or reports stale data. |
| Sessions scope missing | Warning | The agenda layouts are empty because the key lacks the `Sessions.GetAll` scope - add it in studylife-developers and reconnect. |
| Unreachable | Error | The display's own API failed 3 polls in a row. |

A rejected display API token is not reported here; it starts Home Assistant's usual
re-authentication flow.

## Entities

Two kinds of devices:

- **Hub device `StudyAtrium`** (one per configured server): all app-global entities from the table below. Metrics tied to sessions (hours/streak/quotas) count here across **all** study programmes — this is the personal study habit, regardless of what was studied.
- **One device `StudyAtrium — <programme name>` per study programme** (via-device on the hub): the per-programme table further below. Entity IDs are derived from the device name, e.g. `sensor.studyatrium_applied_artificial_intelligence_ects_fortschritt`. Installations created before the rename to StudyAtrium keep their existing `studylife_...` entity IDs.

### Hub device `StudyAtrium`

| Entity | Type | Meaning |
|---|---|---|
| `sensor.studyatrium_active_session` | Sensor | Course name of the currently running session (`none` if none), attributes: topic, start/end, color |
| `sensor.studyatrium_next_session` | Sensor | Course name of the next scheduled session, attributes: topic, start/end, color |
| `sensor.studyatrium_next_session_start` | Sensor (Timestamp) | Exact start time of the next session (empty if none scheduled) |
| `sensor.studyatrium_next_session_end` | Sensor (Timestamp) | Exact end time of the next session |
| `sensor.studyatrium_active_session_end` | Sensor (Timestamp) | Exact end time of the currently running session |
| `sensor.studyatrium_today_sessions` | Sensor | Number of today's sessions, attribute `sessions` with a detailed list |
| `sensor.studyatrium_week_sessions` | Sensor | Number of sessions in the current week (Mon–Sun) |
| `sensor.studyatrium_week_hours` | Sensor | Hours in the current week, attributes: `previous_week_hours`, `delta_hours` and `up` (previous week/difference/trend direction, same metric as the "This week" dashboard tile) |
| `sensor.studyatrium_streak` | Sensor | Day streak of completed sessions (identical logic to `Index.razor`, based on `/api/sessions/history` rather than the too-narrow `/api/sessions` window) |
| `sensor.studyatrium_week_quota` | Sensor | Weekly quota in % of the target range (e.g. 25–30h). Progress is **studied time only** — planned sessions never count; attributes: `hours` (studied), `planned_hours` (scheduled, not yet studied, shown separately), `target_min_hours`/`target_max_hours`, `warning` (minimum not reached) and `missing_hours` (distance to the **minimum**, not the maximum) |
| `sensor.studyatrium_month_quota` | Sensor | Monthly quota in %, same definitions as the weekly quota (studied only, `planned_hours` separate, `missing_hours` to the minimum of the monthly target) |
| `sensor.studyatrium_course_hours` | Sensor | Number of courses with logged study time (from completed sessions), attributes: `total_hours`, `total_sessions`, `courses` (hours/sessions per course — mirrors the "Analytics" page) |
| `sensor.studyatrium_motivational_style` | Sensor | Selected motivational style, attributes: theme, auto-switch settings, selected/completed course IDs **and** names (`selected_courses`/`completed_courses`, resolved via the **active** study programme's catalog, each including the optional `tag` per course — the priority short label set in Setup.razor, e.g. "Exam soon") |
| `sensor.studyatrium_timer_phase` | Sensor | Current focus timer phase: `focus`, `break`, or `idle`, attributes: `session_id`, `timer_mode_id`, `current_round` |
| `sensor.studyatrium_timer_phase_ends` | Sensor (Timestamp) | Time at which the current focus/break phase ends (empty when `idle`) |
| `sensor.studyatrium_notes` | Sensor | Number of notes, attributes of the most recently edited note (`latest_title`, `latest_updated_at`, `latest_course_id`, `latest_excerpt` — first 120 characters of the content —, `latest_session_id` — set if the note originated from the focus timer's post-session reflection prompt, otherwise empty) |
| `sensor.studyatrium_neglected_course` | Sensor | Name of the active course that hasn't been studied for the longest time (`none` if fewer than 2 active courses), attributes: `course_id`, `last_studied` (empty if never studied in the last 180 days), `days_since` |
| `sensor.studyatrium_achievements_unlocked` | Sensor | Number of unlocked achievement badges (mirrors the full dashboard Achievements page: 13 categories, 44 badges total — hours, streak, sessions, courses completed, all courses completed, early bird, night owl, weekend warrior, marathon session, perfect weeks, notes written, course diversity, study programmes completed). Attributes: `total` (44), `unlocked` (list of already-unlocked badges: icon/name/status/current value/threshold/category per badge), `locked` (badges not yet unlocked, sorted by `current/threshold` descending — the first element is the one closest to being achieved), `next_up` (this first `locked` element directly, or empty if everything is unlocked) |
| `sensor.studyatrium_longest_streak` | Sensor | Longest streak of consecutive study days ever reached (persists even if the current streak breaks — unlike `sensor.studyatrium_streak`) |
| `sensor.studyatrium_topics_progress` | Sensor | Number of checked-off course topics across all courses, attributes: `topics_total`, `percent`, `courses` (breakdown per course with at least one checked-off topic) |
| `sensor.studyatrium_month_comparison` | Sensor | Hours studied so far in the current calendar month, attributes: `delta_vs_last_month_hours` (difference vs. the **same days** of the previous month — like-for-like: days 1..today, capped at that month's length, so a month in progress is never compared with a full one) and `delta_vs_last_year_hours` (difference vs. the same days of the same month last year — only present if the session history actually reaches back before the entire same month of the previous year, otherwise a misleading "0h" would be shown). Uses the same ~400-day history as `sensor.studyatrium_streak`/`sensor.studyatrium_week_hours` (no extra request) — this window always mathematically reaches back to the same month of the previous year |
| `sensor.studyatrium_weekly_report` | Sensor | ISO week ID of the most recently **completed** Mon–Sun week (e.g. `2026-W28`) — flips to the just-ended week on Monday at the first poll. Attributes: `hours` (hours that week), `delta_vs_previous_week_hours` (difference vs. the week before), `top_course` (course with the most hours, empty if 0 sessions), `sessions_count`. HA counterpart to the server's Sunday 6pm weekly-recap push, which automations otherwise couldn't react to — automations trigger on the state change or on the bus event `studylife_weekly_report` (see below) |
| `sensor.studyatrium_active_program` | Sensor | Name of the study programme the **app itself** currently treats as active (`/api/studyprograms` + `/api/settings`) — visibility in HA no longer depends on this (every study programme has its own device), only the course picker, course goal calendar, and the hub's resolved course lists follow it. Attributes: `program_id` (empty when the account has no study programme), `is_built_in`, `programs_count`, `completed_programs_count`, and `programs` with the full list of all study programmes (`id`, `name`, `is_built_in`, `is_completed`) |
| `binary_sensor.studyatrium_studying_now` | Binary Sensor | On while an active session is running (time-window based, independent of the timer) |
| `binary_sensor.studyatrium_timer_running` | Binary Sensor | On while the focus timer is actually running (not paused/stopped) |
| `binary_sensor.studyatrium_week_quota_warning` | Binary Sensor | On while the weekly **minimum** is not yet reached (studied time only) |
| `binary_sensor.studyatrium_month_quota_warning` | Binary Sensor | On while the monthly **minimum** is not yet reached (studied time only) |
| `binary_sensor.studyatrium_inactivity_warning` | Binary Sensor | On if more days have passed since the last session than configured in setup (default 5), or if no session has ever taken place — mirrors `InactivityReminderService`. Attributes: `days_since_last_session`, `threshold_days` |
| `calendar.studyatrium_sessions` | Calendar | All sessions in the time window returned by the server (7 days back, 90 days ahead) as calendar entries |
| `calendar.studyatrium_course_goals` | Calendar | All **open** course goals of the **active** study programme (target date set, not yet completed) as **all-day** entries on the respective target date — title = course name, description = the course's priority tag (e.g. "Exam soon"), if set. Unlike the "Upcoming course goals" dashboard tile, there's no 5-item limit |
| `select.studyatrium_active_course` | Select | Dropdown of the active (selected in setup, not yet completed) courses of the **active** study programme — a pure picker, it doesn't trigger any API calls itself. State = course name, attributes: `course_id`, `course_code`, `course_color`, `active_courses` (full list). Selection persists across restarts. Meant to conveniently populate `course_id` via dropdown instead of manual entry for the services below (e.g. `{{ state_attr('select.studyatrium_active_course', 'course_id') }}`). Deliberately **not** duplicated per study programme: "which course am I currently planning for" depends on what's active in the app anyway |

### Per study programme: device `StudyAtrium — <name>`

Every study programme device carries the same set of entities (entity IDs are derived from the device name, here with `<programme>` as a placeholder). All metrics are scoped to the courses of **this** study programme — including sessions/streaks, which are matched via the globally unique course IDs. The weekly/monthly **target** remains the globally configured one (there are no per-programme targets) — only the studied hours in the counter are scoped to the study programme.

| Entity | Type | Meaning |
|---|---|---|
| `sensor.studyatrium_<programme>_ects_fortschritt` | Sensor | ECTS earned in this study programme (including elective-group quotas), attributes `ects_total`, `percent` |
| `sensor.studyatrium_<programme>_o_note` | Sensor | ECTS-weighted average grade across the courses of this study programme that have a grade set, attributes `graded_courses` and `average_grade_provisional` (`true` when the average is only a preview that does not count towards the final result yet, e.g. every graded course lies in a period weighted 0; **needs a server that sends `averageGradeIsProvisional`**, `false` otherwise) |
| `sensor.studyatrium_<programme>_o_note_skala_des_studiengangs` | Sensor | **Needs StudyAtrium server 5.8.0 or later.** The programme average in the programme's **own grading scale** (e.g. a percentage or points scale), while the German `Ø Note` sensor above stays a German grade. Unit `%` for a percentage scale, none otherwise; unknown while no course counts. Attributes `scale_kind` (`german_grade`, `percentage`, `points`, `pass_fail`), `scale_min`, `scale_max`, `higher_is_better`, and `average_grade_provisional` as on the `Ø Note` sensor |
| `sensor.studyatrium_<programme>_vorlaufige_kurse` | Sensor | **Needs server 5.8.0 or later.** Number of courses whose grade derives from incomplete assessments: shown in the app but not counted in the average. Attribute `courses` lists them with `course_id`, `course_name`, `effective_grade` and `graded_share` (0..1) |
| `sensor.studyatrium_<programme>_streak` | Sensor | Day streak from this study programme's sessions only |
| `sensor.studyatrium_<programme>_langste_streak` | Sensor | Longest streak ever reached in this study programme |
| `sensor.studyatrium_<programme>_wochenkontingent` | Sensor | Hours this week **for this study programme** as a % of the global weekly target, attributes like the hub counterpart |
| `sensor.studyatrium_<programme>_monatskontingent` | Sensor | Same for the (proportionally growing) monthly target |
| `sensor.studyatrium_<programme>_lernprognose` | Sensor (Date) | Expected completion date of this study programme — same calculation as the former hub sensor (semester baseline × study rate of the last 8 weeks, but only using this study programme's sessions/courses), attribute `recent_weekly_hours`. Empty at 100% ECTS or without a semester structure |
| `sensor.studyatrium_<programme>_nachstes_kursziel` | Sensor | Next due course goal of this study programme (`none` if none open), attributes as before including `upcoming_goals` (max. 5) |
| `sensor.studyatrium_<programme>_nachstes_kursziel_datum` | Sensor (Date) | Corresponding target date |
| `sensor.studyatrium_<programme>_kurskatalog` | Sensor | Number of courses in this study programme's catalog, attributes: `courses` (full list), `total_hours`/`total_sessions` (study time logged so far for this study programme). With server 5.8.0 or later, every course that has a grade additionally carries `effective_grade`, `grade_source` (`manual`, `assessments`), `is_provisional` and `graded_share` |
| `binary_sensor.studyatrium_<programme>_abgeschlossen` | Binary Sensor | The study programme's completion flag as **manually** set in the app (never automatic, not even at 100% ECTS) |
| `binary_sensor.studyatrium_<programme>_in_der_app_aktiv` | Binary Sensor | On when this study programme is the one active in the app — counterpart to `sensor.studyatrium_active_program`, attributes `program_id`, `is_built_in` |

Against a server older than 5.8.0 the two grading sensors are simply not created and the course catalog has no grade attributes; everything else works as before. They appear on their own once the server is updated.

Device lifecycle: newly created study programmes appear automatically on the next poll; deleted ones go `unavailable` and their device can be removed manually (see above).

## Events

In addition to the sensor, the coordinator fires the bus event **`studylife_weekly_report`** exactly when the completed week changes between two poll cycles — i.e. once a week, on Monday at the first refresh. Payload = the same fields as the sensor attributes plus `week_id`. On the very first refresh after an HA restart, the week ID is only recorded, not fired — so a restart never triggers the report again. Trigger in automations: `platform: event` with `event_type: studylife_weekly_report`, or alternatively a state trigger on `sensor.studyatrium_weekly_report`.

## Services

| Service | Purpose | Fields |
|---|---|---|
| `studylife.create_session` | Creates a new session (`POST /api/sessions`) | `course_id` (required, must exist in the catalog), `course_name`/`course_color` (deprecated, ignored), `start_time`, `end_time` (required), `topic`, `notes`, `timer_mode_id` |
| `studylife.update_session` | Changes individual fields of an existing session (`PUT /api/sessions/{id}`) | `session_id` (required), all other fields optional — fields not specified remain unchanged (the server always expects the full DTO, though, so the integration first loads the current state from the coordinator cache and merges in only the fields provided) |
| `studylife.delete_session` | Deletes a session by its ID (`DELETE /api/sessions/{id}`) | `session_id` (required) |
| `studylife.set_course_goal` | Creates or updates the target date/grade/completion note for a course (`PUT /api/coursegoals/{courseId}`) | `course_id` (required, must exist in the catalog), `course_name` (deprecated, ignored), `target_date`, `grade`, `completion_note` — as with `update_session`, fields not specified are preserved (merged against the last-polled state) |
| `studylife.generate_exam_plan` | Automatically distributes a course's still-open topics as study sessions across free calendar slots up to the exam date (`POST /api/planner/exam-plan`) — server-side equivalent of the exam planner on the web app's Planner page, creates the sessions directly (no confirmation step) | `course_id` (required), `exam_date` (required), `session_length_minutes` (default 90), `total_hours` (default: automatically estimated from open topics) |
| `studylife.set_active_program` | Switches the study programme active in the **app** (`PUT /api/settings`, field `activeStudyProgramId`). In HA, all study programme devices remain visible unaffected by this — only the course picker, course goal calendar, and the hub device's resolved course lists follow it | `program_id` (ID of a study programme from `sensor.studyatrium_active_program`, attribute `programs`; must be a known programme; there is no built-in programme to switch back to since server 5.0.0) |

**`course_name`/`course_color` are deprecated and ignored:** the course's name and color are always resolved server-side from your course catalog, so only `course_id` needs to be given — handy in combination with `select.studyatrium_active_course` (see above), whose `course_id` attribute can be plugged in directly without having to look up or type the course name yourself. The `course_id` **must** exist in the catalog (`/api/courses`) — create the course in the app first if it doesn't yet; an unknown `course_id` is rejected with an error, and `course_name`/`course_color` are still accepted for backward compatibility with older automations but no longer have any effect (the fields remain in the service schema only so those automations don't fail validation).

All six services immediately update the sensors/calendar afterward (no waiting for the next poll cycle). The session ID for `update_session`/`delete_session` is available as the `session_id` attribute on `sensor.studyatrium_active_session`, `sensor.studyatrium_next_session`, and in the `sessions` list of `sensor.studyatrium_today_sessions`, as well as `uid` on the respective calendar entry. If only one StudyAtrium server is configured, `device_id` can be omitted; with multiple servers, the target device must be specified (Developer Tools → Services → select target device).

Example automations (service calls via YAML):

```yaml
action: studylife.create_session
data:
  course_id: 100123   # a course ID from your catalog (see select.studyatrium_active_course); name/color are resolved server-side
  start_time: "2026-07-15 18:00:00"
  end_time: "2026-07-15 19:30:00"
  topic: "Backpropagation"
```

```yaml
action: studylife.update_session
data:
  session_id: 42
  end_time: "2026-07-15 20:00:00"   # only extend the end, everything else stays the same
```

```yaml
action: studylife.set_course_goal
data:
  course_id: 100123   # a course ID from your catalog; name is resolved server-side
  target_date: "2026-09-30"
```

```yaml
action: studylife.generate_exam_plan
data:
  course_id: 100123
  exam_date: "2026-09-30"
```

```yaml
action: studylife.set_active_program
data:
  program_id: 2   # ID from sensor.studyatrium_active_program, attribute "programs"
```

Example using the course picker instead of a hardcoded `course_id` (select the course beforehand in the `select.studyatrium_active_course` dropdown, e.g. on a dashboard):

```yaml
action: studylife.create_session
data:
  course_id: "{{ state_attr('select.studyatrium_active_course', 'course_id') }}"
  start_time: "2026-07-15 18:00:00"
  end_time: "2026-07-15 19:30:00"
  topic: "Backpropagation"
  # course_name/course_color are always resolved server-side from the course catalog
```

## Known limitations

- **The study heatmap as well as the weekday/time-of-day/monthly-trend charts (Analytics page) have no equivalent in this integration.** They're based on `GET /api/sessions/history` (up to 371 days of session history) — as a sensor attribute this would be far above Home Assistant's recommended attribute size, so it was deliberately left unmapped. Anyone needing the raw data in HA can query `GET /api/sessions/history?days=N` directly via a RESTful sensor/command-line integration.
- **Recurring (weekly) appointments** are created client-side in the web app as several independent sessions — there's no series concept in the API. `studylife.create_session` still only covers a single session per call; for multiple appointments in a row, the service must be called multiple times (e.g. via an automation loop).
- **Timer status is "best effort," not guaranteed live.** The client only pushes to `/api/timerstate` on state changes (start/pause/phase change/completion), not every second. If the browser crashes or the tab is closed while the timer is running, the last reported state (`IsRunning=true`) persists until the user reopens the app and stops the timer. Automations should therefore check `sensor.studyatrium_timer_phase_ends` against the current time rather than blindly trusting `binary_sensor.studyatrium_timer_running`, if this matters.
- **The completion note (free text) isn't mapped for reading.** `set_course_goal` can write it, but there's no sensor that displays the free text of a completion note — only the target date (`next_course_goal`/`next_course_goal_date`) and grade (`average_grade`) are also available for reading. For the full text, the web UI (Setup or "Analytics" page) is still required.
- **Time zone:** session times are treated as naive local time, the same way the server itself does (`DateTime.Now`, no UTC). The integration assumes Home Assistant runs in the same time zone as the StudyAtrium server. `create_session`/`update_session` convert tz-aware inputs (e.g. from the HA datetime selector) accordingly before sending.

## API key

The StudyAtrium server protects its entire `/api` with **personal, long-lived API keys** (one per user account; only a SHA-256 hash is stored server-side). The app's own browser client no longer uses an API key at all, but its passkey session instead — the API key exists solely for Home Assistant and similar non-interactive integrations. For this integration, that means:

- **One-time pairing:** generate an API key on the StudyAtrium app's setup page (the "Home Assistant" card). The plaintext value is shown there **exactly once** — copy it immediately and paste it into the integration's "API key" field. It's attached to every request as an `X-Api-Key` header.
- **No rotation, no expiry:** the key is deliberately long-lived — it stays valid until it's regenerated or revoked in the app. The previous mechanism (a global key, automatic 30-day rotation, `X-Api-Key-Rotated` header) no longer exists; the integration accordingly no longer contains any adoption logic either.
- **Key regenerated or revoked in the app:** the server responds with `401`, the integration marks itself as "Reauthentication required," and HA shows a reauth dialog — enter the newly generated key from the app there. This is the only case where anything ever needs to be entered manually again.

Note: the iCalendar feed (`GET /api/sessions/ics`, for external calendar apps) uses its own permanent `?calendarToken=` query parameter, since calendar clients can't set custom headers — but this affects the web app, not this integration.

Details on the API and data model: [`docs/ARCHITECTURE.md`](https://github.com/lukislp/studylife/blob/main/docs/ARCHITECTURE.md#home-assistant-integration) in the main app repo.

## Development

### Develop in a Codespace

Click the **Open in GitHub Codespaces** badge above. The Codespace comes with Python 3.14 and the pinned test and lint requirements installed. Home Assistant does **not** start by itself; run it in the Codespace terminal:

```bash
scripts/develop
```

The first start takes a few minutes, because Home Assistant installs its frontend and other runtime packages into `config/`. Then open port 8123 in the **Ports** tab (`https://<codespace-name>-8123.app.github.dev`), create a local owner account in the onboarding, and add the integration under **Settings → Devices & Services → Add Integration**. `scripts/develop` loads the integration from your checkout; restart it after a code change.

Run the tests with `pytest tests/ -v --cov=custom_components/studylife --cov-report=json:coverage.json`. More in [CONTRIBUTING.md](CONTRIBUTING.md).

## Privacy

See [PRIVACY.md](PRIVACY.md) for what this integration stores and where data goes, in particular that note excerpts, session notes and grades appear in entity attributes and therefore in the Home Assistant recorder (with an exclude recipe), and that all notes are fetched on every poll.

**Controller:** the operator of your instance. **Publisher:** see the imprint at <https://lktec.org/impressum>.

## License

[MIT](LICENSE).
