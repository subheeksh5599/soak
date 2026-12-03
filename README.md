<div align="center">

# SOAK

### Did the planned watering reach the roots? One plain answer per watering, from the soil sensor's own readings.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](#tech-stack)
[![API](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](#http-surface)
[![Dashboard](https://img.shields.io/badge/dashboard-React%20%2B%20Vite-646CFF?logo=vite&logoColor=white)](#the-dashboard)

[![Run it](https://img.shields.io/badge/run%20it-locally-2ea44f)](#run-it-locally)
[![Limits](https://img.shields.io/badge/read-the%20limits-orange)](#honest-limits)
[![Helm](https://img.shields.io/badge/deploy-Helm%20chart-0F1689?logo=helm&logoColor=white)](#deploy-with-helm)

</div>

Soak is an agent that reads three Greek precision-agriculture pilot datasets through the DS2 Connector: the irrigation plan, the soil and weather sensors, and the crop yields. For every planned watering it looks at the Watermark soil sensor on that field and says one of four things: the water reached the roots, it was not needed, it left no sign in the soil, or it can't be judged. It says it in Greek, Slovenian, Romanian or English. Every number is computed in code. A language model, when one is configured, may only reword a sentence, and a checker throws the rewording away if it contains a number that is not in the facts.

```
planned watering  +  soil tension before and after  =  one verdict, in the farmer's language
```

<!-- demo video link here -->

## Live status

Read from the running server's own API (`/api/status`, `/api/overview?lang=en`, `/api/seasons`), data loaded at 2026-12-03 10:26 UTC.

| Surface | Status | The evidence |
|---|---|---|
| Irrigation plan via the Connector | Live | 1,584 records, 2 pages, `total_reported` 1,584 |
| Soil and weather sensors via the Connector | Live | 124,972 daily rows over 27 pages, one request range per season 2020–2025 |
| Crop yields via the Connector | Live | 1,584 records |
| Separate weather dataset | Not configured | `configured.weather: false` |
| Verdicts | Live | 7,260 planned waterings logged, 2,259 judged on 158 fields, 2020–2025 |
| Hourly re-check | Done | 2,818 of 2,818 re-checked, 616 verdicts changed, 0 errors |
| Season water budget | Live | 404 of 1,068 complete seasons allocated more than 10% above crop need |
| Language model rewording | On | `writer.enabled: true`; rejected rewordings are counted in `writer.rejected` |
| Landing page | Live | `/` |
| Dashboard | Live | `/dashboard/` |

## The 20-second pitch

An irrigation plan says a field got 915 m³ on 22 July. The soil sensor on that field read 54 cbar before and 54.5 cbar after. Nothing moved. Soak turns that into one line a farmer can read: "the planned watering of 915 m³ left no sign in the soil. Check whether it happened, the valve, or the sensor." It does that for every planned watering that has sensor data around it, and it tells you plainly when it can't.

## Table of contents

- [Live status](#live-status)
- [The 20-second pitch](#the-20-second-pitch)
- [See it in one command](#-see-it-in-one-command)
- [What Soak is NOT](#what-soak-is-not)
- [The problem](#the-problem)
- [What it does for each reader](#what-it-does-for-each-reader)
- [How a verdict is reached](#how-a-verdict-is-reached)
- [The season water budget](#the-season-water-budget)
- [Where the model sits](#where-the-model-sits)
- [Architecture](#architecture)
- [HTTP surface](#http-surface)
- [The dashboard](#the-dashboard)
- [Results on the Greek pilot data](#results-on-the-greek-pilot-data)
- [Honest limits](#honest-limits)
- [Security](#security)
- [Tech stack](#tech-stack)
- [Project layout](#project-layout)
- [Run it locally](#run-it-locally)
- [Deploy with Helm](#deploy-with-helm)
- [License](#license)

## ▶ See it in one command

With the server running on port 8000:

```
$ curl -s 'http://127.0.0.1:8000/api/overview?lang=en' | jq -c '.overview | {waterings_logged, waterings_judged, fields_judged, years, counts, budget, refine}'
{"waterings_logged":7260,"waterings_judged":2259,"fields_judged":158,"years":[2020,2025],"counts":{"reached_roots":707,"not_needed":392,"shallow":0,"too_deep":0,"no_trace":1160,"no_sensor":5001},"budget":{"seasons":1068,"over_10":404,"allocated_m3":7495071,"need_m3":6731602},"refine":{"status":"done","done":2818,"total":2818,"changed":616,"errors":0}}
```

One watering, in English and Greek:

```
$ curl -s 'http://127.0.0.1:8000/api/watering/6217d10c8d1c1a0ab6b0b128-4684?lang=en' | jq -r '.label, .template'
No trace
Field A57.1, 2020-07-22: the planned watering of 915 m³ left no sign in the soil. Tension stayed at 54 to 54.5 cbar. Check whether it happened, the valve, or the sensor.

$ curl -s 'http://127.0.0.1:8000/api/watering/6217d10c8d1c1a0ab6b0b128-4684?lang=el' | jq -r '.template'
Χωράφι A57.1, 2020-07-22: το προγραμματισμένο πότισμα των 915 m³ δεν άφησε ίχνος στο έδαφος. Η τάση έμεινε από 54 έως 54.5 cbar. Ελέγξτε αν έγινε, τη βάνα ή τον αισθητήρα.
```

## What Soak is NOT

- **Not a measure of applied water.** The irrigation dataset holds planned, allocated waterings. Soak checks whether the soil shows a sign of each one. It does not know how much water actually left the pipe.
- **Not a forecast.** It looks back at what the sensor recorded. Rain in a sentence is rain that already fell.
- **Not a chatbot that makes up numbers.** The rules and the arithmetic are plain Python in `app/engine.py`. A model reply that carries a number not found in the computed facts is thrown away.
- **Not a verdict on every watering.** 5,001 of the 7,260 planned waterings have no usable sensor data around them, and Soak says "can't judge" for those instead of guessing.

## The problem

The pilot data answers "what was planned" and "what did the sensor read", in two separate datasets with thousands of rows each. A farmer wants to know whether last Tuesday's watering did anything. An agronomist wants to know which fields keep getting water that never shows up in the soil. Neither wants to line up timestamps against cbar readings by hand.

## What it does for each reader

**For the farmer.** One sentence per planned watering, in their language, with the field name, the date, the volume and the two sensor readings that decided it. When a watering left no sign, the sentence names what to check: whether it happened, the valve, or the sensor. When a field has at least two waterings that reached the roots, the sentence for a larger watering that did nothing says how much has usually been enough on that field (the median of those that worked).

**For the agronomist.** A fix list: fields with repeated "no sign in the soil" waterings in a season, sensors pinned at their limit, sensors stuck on one value for days, out-of-range readings, and days the root zone got clearly wetter with no logged watering and no rain. A season card per field and year with allocated water, crop need, yield per stremma, harvest per m³ and rank among fields with the same crop that year.

**For the data user.** Every dataset's fetch report (rows, pages, seconds, errors) and its first raw records exactly as the Connector returned them, the rules in force, sensor gaps, duplicate log rows, and a JSON API for all of it.

## How a verdict is reached

Watermark sensors report soil water tension in cbar. Lower means wetter.

1. **Daily check.** Soak takes the last daily mean tension before the planned watering day and the lowest daily mean over the watering day and the next two days.
2. **Hourly re-check.** For each watering the daily check could read, Soak asks the Connector for hourly tension over that watering's own four-day window, smooths it with a 3-hour rolling median so one odd hour can't decide anything, and judges again.
3. **The rules, in order:**

| Verdict | Rule |
|---|---|
| Can't judge | No readings around the watering, or no sensor on the field |
| Can't judge (sensor at limit) | Before and after are both at or above 199 cbar, the sensor's ceiling |
| Not needed | 5 mm or more of rain fell around that day |
| Not needed | Soil already wet: 10 cbar or less before the watering |
| Reached the roots | Tension fell by at least 3 cbar **and** at least 20% of the reading before |
| No sign in the soil | Anything else |

The engine also has "stayed shallow" and "went too deep" verdicts for sensors that report moisture percent at several depths. The Greek pilot sensors report one tension value, so those two never fire here (both counts are 0).

## The season water budget

The irrigation records carry their own seasonal totals. For each complete season Soak computes:

```
need_mm = (crop evapotranspiration ETc − effective rain) / irrigation efficiency
need_m3 = need_mm × area in stremma        (1 mm on 1 stremma = 1 m³)
over %  = allocated_m3 / need_m3 − 1
```

Across 1,068 complete seasons, 7,495,071 m³ was allocated against a computed need of 6,731,602 m³. 404 seasons were allocated more than 10% above need.

## Where the model sits

The model is optional. With `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` unset, every sentence comes from a written template in `app/words.py` and the Ask page says no model is configured.

With a model configured:

- **Per watering**, the model gets the computed facts and the template sentence and is asked to reword it. `app/words.py` pulls every number out of the reply and checks it against the facts. One number that isn't there and the reply is dropped; the template is shown instead. The API returns which one you got (`"source": "model"` or `"template"`) and, when rejected, the numbers that failed.
- **On the Ask page**, the model answers a free question from a JSON bundle of the computed overview, seasons, fix list and up to 250 judged waterings. The same number check runs. A rejected answer is not shown; the page reports it was rejected.

## Architecture

```mermaid
flowchart TB
  subgraph DS2["DS2 Connector (consumer side)"]
    direction LR
    I["Greek Irrigation Data<br/>planned waterings + season totals"]
    S["Greek Soil and Weather Sensor Data<br/>Watermark cbar, rain"]
    Y["Greek Crop Yield Data"]
  end
  subgraph Server["Soak server (FastAPI)"]
    direction LR
    C["connector.py<br/>paged fetch, fetch reports"]
    N["normalize.py<br/>records to waterings, readings, yields"]
    E["engine.py<br/>verdicts, budget, checks"]
    ST["state.py<br/>in-memory results, hourly re-check"]
    W["words.py<br/>templates + number checker"]
    M["main.py<br/>JSON API + static pages"]
  end
  subgraph Clients["Browser"]
    direction LR
    L["Landing /"]
    D["Dashboard /dashboard/"]
  end
  LLM["Optional language model<br/>OpenAI-compatible chat API"]
  I --> C
  S --> C
  Y --> C
  C --> N --> E --> ST --> M
  W --> M
  W -.reword, checked.-> LLM
  M --> L
  M --> D
```

Data crosses into Soak only through the Connector endpoints, each with its own token. Nothing is written to disk: results live in memory and are rebuilt on start or on `POST /api/refresh`.

## HTTP surface

| Route | What it returns |
|---|---|
| `GET /healthz` | `{ok, status}` |
| `GET /api/status` | Load status, per-dataset fetch reports, which sources are configured, rules, hourly re-check progress, model on/off and accept/reject counts |
| `POST /api/refresh` | Reloads all data in the background |
| `GET /api/raw/{dataset}` | Fetch report plus the first records as the Connector returned them |
| `GET /api/overview?lang=` | Totals, verdict counts, worst field-season, fix list, budget summary |
| `GET /api/fields` | Every field with sensor flag, waterings, judged count, years |
| `GET /api/field/{id}?lang=&year=` | Verdicts with sentences, season rows, daily series, checks, unlogged wetting days |
| `GET /api/watering/{id}?lang=` | One watering: evidence window, template sentence, model sentence or why it was rejected |
| `GET /api/seasons` | Season cards with the water budget |
| `POST /api/ask` | `{question, lang, field}` answered from computed facts, number-checked |

## The dashboard

At `/dashboard/`, with a language switch in the header (Ελληνικά, Slovenščina, Română, English).

| Page | What is on it |
|---|---|
| Overview | Waterings logged and judged, verdict counts, the season water budget, hourly re-check progress, fields where waterings most often left no trace, the fix list |
| Fields & waterings | Searchable field list, soil tension chart per season, every watering with its verdict, before / lowest after / fell by, and the sentence |
| Season card | Water against harvest field by field: allocated, crop needed, over need, yield per stremma, rank in crop |
| Ask | Free questions with example prompts, answered only from computed facts |
| Data & checks | Fetch report per dataset, raw records, the rules Soak uses, data checks, model status |

The dashboard UI is built from shadcn components. Their MIT licence is in `dashboard/LICENSE-shadcnstore`.

## Results on the Greek pilot data

| Figure | Value |
|---|---|
| Planned waterings logged | 7,260 |
| Judged (sensor data around them) | 2,259, on 158 fields, 2020–2025 |
| Reached the roots | 707 |
| Not needed | 392 |
| No sign in the soil | 1,160 |
| Not judged | 5,001 |
| Hourly re-check | changed 616 of 2,818 daily verdicts |
| Seasons allocated >10% above need | 404 of 1,068 |
| Field-season with most "no sign" | A57.1, 2021: 9 waterings |

## Honest limits

- **Allocations, not applied water.** "No sign in the soil" can mean the watering never happened, a valve failed, or one sensor in one spot missed it. Soak names all three and does not pick.
- **No separate rain dataset is configured.** Rain comes only from the rain gauge readings inside the sensor dataset. On fields without them there is no rain check, so a watering that fell on a rainy day can be credited with wetting the soil when the rain did it.
- **Most waterings are not judged.** 5,001 of 7,260 have no usable readings around them or a sensor pinned at its limit.
- **The thresholds are assumptions.** 10 cbar for wet, a 3 cbar and 20% fall for "reached", 199 cbar for the sensor ceiling and 5 mm of rain are common rules of thumb for Watermark sensors, not values calibrated on these fields. The tension thresholds are fixed in `app/engine.py`; only the rain threshold (`SOAK_RAIN_MM`) is an environment variable.
- **One sensor per field.** Tension at one spot stands in for the whole field.
- **The budget trusts the plan's own inputs.** ETc, effective rain, efficiency and area come from the irrigation records. Soak does the arithmetic; it does not check those inputs.
- **No automated tests are in the repo yet.**

## Security

- Connector tokens and the model key are read from environment variables only and never returned by the API. `/api/status` reports `configured: true/false`, not the value.
- Nothing is written to disk. Data stays in the server's memory.
- The Ask endpoint truncates questions to 500 characters and sends the model only computed facts.

## Tech stack

Python 3.12, FastAPI, httpx, pydantic, uvicorn. Dashboard: React 19, Vite, Tailwind CSS 4, shadcn components, Recharts, zustand.

## Project layout

```
app/
  config.py      every setting, from environment variables
  connector.py   paged reads from the DS2 Connector, fetch reports
  normalize.py   raw records to waterings, readings, yields
  engine.py      verdict rules, hourly re-judge, budget, data checks
  state.py       loads data, holds results in memory, runs the hourly re-check
  words.py       sentences in 4 languages, number checker, model calls
  main.py        HTTP API and static pages
  static/        built landing page and dashboard
dashboard/       React source for /dashboard/ (builds into app/static/dashboard)
landing/         build script and art for the landing page
```

## Run it locally

```bash
git clone https://github.com/subheeksh5599/soak.git
cd soak
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
# set the environment variables below, then:
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/` for the landing page and `http://127.0.0.1:8000/dashboard/` for the dashboard. The first load reads every season from the Connector and takes about a minute; the hourly re-check then runs in the background.

To rebuild the dashboard: `cd dashboard && npm ci && npm run build`.

Environment variables (from `app/config.py`). Endpoints and tokens come from the DS2 Local Catalog for each acquired dataset.

| Variable | What it sets |
|---|---|
| `SOAK_IRRIGATION_ENDPOINT`, `SOAK_IRRIGATION_TOKEN`, `SOAK_IRRIGATION_PARAMS` | Irrigation dataset (required) |
| `SOAK_SENSORS_ENDPOINT`, `SOAK_SENSORS_TOKEN`, `SOAK_SENSORS_PARAMS` | Soil and weather sensor dataset (required) |
| `SOAK_YIELDS_ENDPOINT`, `SOAK_YIELDS_TOKEN`, `SOAK_YIELDS_PARAMS` | Crop yield dataset |
| `SOAK_WEATHER_ENDPOINT`, `SOAK_WEATHER_TOKEN`, `SOAK_WEATHER_PARAMS` | Separate weather dataset (optional, not used in the live run) |
| `SOAK_PAGE_SIZE`, `SOAK_PAGING`, `SOAK_MAX_PAGES`, `SOAK_TIMEOUT_S` | Paging and timeouts |
| `SOAK_RISE_POINTS`, `SOAK_RAIN_MM`, `SOAK_WINDOW_AFTER_H`, `SOAK_WINDOW_BEFORE_H`, `SOAK_STUCK_HOURS` | Verdict settings |
| `SOAK_SENSOR_YEARS`, `SOAK_SEASON_FROM`, `SOAK_SEASON_TO` | Which seasons to read |
| `SOAK_RAIN_DAILY_MEAN`, `SOAK_HOURLY_REFINE`, `SOAK_REFINE_WORKERS` | Rain scaling, hourly re-check on/off, its parallel requests |
| `SOAK_FIELD_MAP` | Optional field-name overrides, JSON |
| `SOAK_LANG` | Default language: `el`, `sl`, `ro` or `en` |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Optional OpenAI-compatible model for rewording |
| `LLM_FALLBACK_MODELS` | Optional. Other models on the main provider, tried in order when the main one is rate limited or fails |
| `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_KEY_MODELS` | Optional second OpenAI-compatible provider and its models |
| `LLM3_BASE_URL`, `LLM3_API_KEY`, `LLM3_MODELS` | Optional third provider, tried last |

## Deploy with Helm

The chart lives in `chart/soak`. Set the same variables as above in its values; put tokens and the model key in values you keep out of git.

## License

MIT, see [LICENSE](LICENSE). The shadcn components under `dashboard/` keep their own MIT licence in `dashboard/LICENSE-shadcnstore`.
