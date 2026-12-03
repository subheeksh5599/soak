<div align="center">

# SOAK

### Did the planned watering reach the roots? One plain answer per watering, from the soil sensor's own readings.

[![Live demo](https://img.shields.io/badge/live-soak--psi.vercel.app-000?logo=vercel&logoColor=white)](https://soak-psi.vercel.app)
[![Demo video](https://img.shields.io/badge/demo-YouTube-FF0000?logo=youtube&logoColor=white)](https://youtu.be/ekzeizU0t3o)
[![CI](https://github.com/subheeksh5599/soak/actions/workflows/ci.yml/badge.svg)](https://github.com/subheeksh5599/soak/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](#tech-stack)
[![API](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](#http-surface)
[![Dashboard](https://img.shields.io/badge/dashboard-React%20%2B%20Vite-646CFF?logo=vite&logoColor=white)](#the-dashboard)

[![Run it](https://img.shields.io/badge/run%20it-locally-2ea44f)](#run-it-locally)
[![Limits](https://img.shields.io/badge/read-the%20limits-orange)](#honest-limits)
[![Helm](https://img.shields.io/badge/deploy-Helm%20chart-0F1689?logo=helm&logoColor=white)](#deploy-with-helm)

</div>

Soak is an agent that reads three Greek precision-agriculture pilot datasets through the DS2 Connector: the irrigation plan, the soil and weather sensors, and the crop yields. For every planned watering it looks at the Watermark soil sensor on that field and says one of four things: the water reached the roots, it was not needed, it left no sign in the soil, or it can't be judged. When a field's own rain gauge has no reading, it takes public rain from the Open-Meteo archive at the prefecture's capital, and says so. It says it in Greek, Slovenian, Romanian or English. Every number is computed in code. A language model, when one is configured, may only reword a sentence or answer a question from computed facts, and a checker throws the reply away if it contains a number that is not in the facts.

```
planned watering  +  soil tension before and after  =  one verdict, in the farmer's language
```

**Live:** [soak-psi.vercel.app](https://soak-psi.vercel.app) (landing) · [dashboard](https://soak-psi.vercel.app/dashboard/). The pages are served by Vercel; `/api` is proxied to the same Docker image running on a server, which reads the pilot data live through the DS2 Connector. After a restart it needs about 2 minutes to load before the dashboard fills.

## ▶ Demo video

[![Soak demo video](docs/demo-video-thumb.jpg)](https://youtu.be/ekzeizU0t3o)

**[Watch the 4-minute demo on YouTube](https://youtu.be/ekzeizU0t3o)**: one watering with its evidence, the same answer in Greek, Slovenian and Romanian, rain with its source, the fix list, the next-season plan, Ask, and the live Connector data.

## For judges: try it in 5 minutes

Open **https://soak-psi.vercel.app** and click **Open dashboard**. Nothing to install, no login. Everything below is live data read through the DS2 Connector.

| # | Do this | You should see |
|---|---|---|
| 1 | **Overview** | 7,260 planned waterings; 2,259 judged against a soil sensor; 690 reached the roots, 457 not needed, 1,112 no sign in the soil; the line explaining the 5,001 not judged |
| 2 | **Fields & waterings** → type `O1.2` → year **2023** → watering **2023-07-05** | A plain sentence, soil tension 19 → 0.3 cbar, the chart, and the rain with its source |
| 3 | Language menu (top right) → **Ελληνικά**, **Slovenščina**, **Română** | The same verdict and the same numbers in each language |
| 4 | **Overview** → **Fix list** → click **A57.1 · 2021** → any *No trace* watering | What to check first: the watering and the valve, or the sensor |
| 5 | **Season card** → **2023** → click **O1.2** → green **NEXT SEASON** block | Next season's plan: about 13,409 m³ instead of 17,565, the dates to check, when to skip watering |
| 6 | **Ask** → click an example, or type your own question in any of the four languages | An answer built only from computed facts; field names are links |
| 7 | **Data & checks** | Each Greek dataset, its record count and status, and every rule and threshold Soak uses |

**Questions to try in Ask:** "Which seasons got far more water than the crop needed?" · "Which field had the most waterings that left no sign in the soil?" · "How many waterings were not needed because of rain in 2023?" · "Ποια καλλιέργεια είχε τα περισσότερα ποτίσματα που έφτασαν στις ρίζες;" Ask a question the data can't answer (for example the weather tomorrow) and it says so instead of guessing.

**The same numbers as JSON:** [`/api/status`](https://soak-psi.vercel.app/api/status) · [`/api/overview?lang=el`](https://soak-psi.vercel.app/api/overview?lang=el) · [`/api/seasons`](https://soak-psi.vercel.app/api/seasons) · [`/api/field/5eda5e3463972c362fbc4e36/advice?year=2023&lang=ro`](https://soak-psi.vercel.app/api/field/5eda5e3463972c362fbc4e36/advice?year=2023&lang=ro)

**On the DS2 cluster (Marketplace asset `soak` v1.0.1):** set the three Greek dataset tokens (and optionally the model key) in the chart's `secret.data`; they were sent to the organisers by email. The app is then at `https://soakcomponent1.hackathon.ds2.icelab.cloud`; check `/api/status` says `ready`. Without the tokens it starts but shows "no data" instead of making numbers up. Full steps are in [Deploy with Helm](#deploy-with-helm).

**If something looks off:** right after a restart the header says "Reading the data" for about a minute, then the hourly re-check runs for a few more. If the model is busy (free tier), sentences fall back to the checked templates and Ask says it is unavailable; the verdicts and numbers don't change.

## Live status

Read from the running server's own API (`/api/status`, `/api/overview?lang=en`), data loaded at 2026-12-03 11:30 UTC.

| Surface | Status | The evidence |
|---|---|---|
| Public deployment | Live | [soak-psi.vercel.app](https://soak-psi.vercel.app): static pages on Vercel, API proxied to the `soak:1.0.1` container |
| Irrigation plan via the Connector | Live | 1,584 records, 2 pages, `total_reported` 1,584 |
| Soil and weather sensors via the Connector | Live | 124,972 daily rows over 27 pages, one request range per season 2020–2025 |
| Crop yields via the Connector | Live | 1,584 records |
| Public rain | Live | Open-Meteo Historical Weather API (ERA5 reanalysis), hourly rain at each prefecture's capital town, 14 prefectures, 736,512 hourly rows for 2020–2025. Used only when the field's own rain gauge has no reading around a watering |
| Rain citations | Live | Of 2,259 judged waterings, 1,419 cite the field rain gauge, 840 cite Open-Meteo, 0 have no rain data. 73 were "not needed" because of public rain |
| Connector weather dataset | None offered | The catalog offers no separate weather dataset, so public rain is used instead. `configured.weather` is `true` because public rain is on |
| Languages (three-language bonus) | Live | Every verdict, next-season plan and Ask answer in Greek, Slovenian and Romanian, plus English: the same question gets the same answer, with the same numbers |
| Verdicts | Live | 7,260 planned waterings logged, 2,259 judged on 158 fields, 2020–2025 |
| Hourly re-check | Done | 2,818 of 2,818 re-checked, 602 verdicts changed, 0 errors |
| Season water budget | Live | 404 of 1,068 complete seasons allocated more than 10% above crop need |
| Language model (Ask and rewording) | On | `openai/gpt-oss-120b` first, then a fallback chain of 8 models across Groq and OpenRouter free tiers and a third OpenAI-compatible provider. Since start: 8 calls, 7 accepted, 1 rejected by the number checker, 0 errors |
| Landing page | Live | `/` |
| Dashboard | Live | `/dashboard/` |

## The 20-second pitch

An irrigation plan says a field got 915 m³ on 22 July. The soil sensor on that field read 54 cbar before and 54.5 cbar after. Nothing moved. Soak turns that into one line a farmer can read: "the planned watering of 915 m³ left no sign in the soil. Check whether it happened, the valve, or the sensor." It does that for every planned watering that has sensor data around it, and it tells you plainly when it can't.

## Table of contents

- [Demo video](#-demo-video)
- [For judges: try it in 5 minutes](#for-judges-try-it-in-5-minutes)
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
- [Tests](#tests)
- [Deploy with Helm](#deploy-with-helm)
- [License](#license)

## ▶ See it in one command

With the server running on port 8000:

```
$ curl -s 'http://127.0.0.1:8000/api/overview?lang=en' | jq -c '.overview | {waterings_logged, waterings_judged, fields_judged, years, counts, m3_judged, m3_no_sign_or_not_needed, m3_no_sign, budget, refine: (.refine | {status, done, total, changed, errors})}'
{"waterings_logged":7260,"waterings_judged":2259,"fields_judged":158,"years":[2020,2025],"counts":{"reached_roots":690,"not_needed":457,"shallow":0,"too_deep":0,"no_trace":1112,"no_sensor":5001},"m3_judged":2364849.0,"m3_no_sign_or_not_needed":1354452.0,"m3_no_sign":763607.0,"budget":{"seasons":1068,"over_10":404,"allocated_m3":7495071,"need_m3":6731602},"refine":{"status":"done","done":2818,"total":2818,"changed":602,"errors":0}}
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

**For the farmer.** One sentence per planned watering, in their language, with the field name, the date, the volume and the two sensor readings that decided it. When a watering left no sign, the sentence names what to check, from the field's other waterings that season: if any of them reached the roots, the sensor works, so check whether this watering happened and whether the valve opened; if none reached the roots and at least two left no sign, check the sensor first (its depth and its contact with the soil); otherwise check whether it happened, the valve, or the sensor. On the live data after the hourly re-check: 444 no-sign waterings where the sensor works, 656 where the sensor should be checked first, 12 with too little to go on (`no_sign_hints` in `/api/overview`). When a field has at least two waterings that reached the roots, the sentence for a larger watering that left no sign says how much has usually been enough on that field (the median of those that worked).

**Next season, for the farmer.** Each field's season card ends with a short plan in their language. Example for field O1.2, 2023:

> Next season, plan about 13 409 m³ for this field instead of 17 565 m³: that is what the crop needed after rain. 2 planned waterings left no sign in the soil; other waterings on this field reached the roots this season, so the sensor works: check whether these waterings happened and whether the valve opened on 2023-06-06 and 2023-07-12. 2 planned waterings were not needed because the soil was already wet: skip watering when the soil sensor reads at or below 10 cbar.

The water figure is the plan's own crop need, the dates are the real no-sign waterings, and the cbar value is the wet threshold in force. Nothing in it is invented by a model.

**For the agronomist.** A fix list: fields with repeated "no sign in the soil" waterings in a season, sensors pinned at their limit, sensors stuck on one value for days, out-of-range readings, and days the root zone got clearly wetter with no logged watering and no rain. A season card per field and year with allocated water, crop need, yield per stremma, harvest per m³ and rank among fields with the same crop that year.

**In Greek, Slovenian and Romanian.** The same question gets the same answer in all three, plus English. This is the three-language bonus: the jury's bonus goes to an agent that explains two pilots side by side, or that "answers the same question in Greek, Slovenian and Romanian". Soak qualifies through the language route only; it does not compare two pilots. Verdict labels, sentences, the next-season plan, the whole dashboard and Ask follow the language switch, and the numbers never change between languages because they come from code, not from translation.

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
| Not needed | 5 mm or more of rain fell around that day (field rain gauge first, else public rain at the prefecture capital) |
| Not needed | Soil already wet: 10 cbar or less before the watering |
| Reached the roots | Tension fell by at least 3 cbar **and** at least 20% of the reading before |
| No sign in the soil | Anything else |

The engine also has "stayed shallow" and "went too deep" verdicts for sensors that report moisture percent at several depths. The Greek pilot fields have one Watermark sensor each, at one depth, so Soak cannot tell a shallow wetting from a deep one there. Both counts are 0 on this data by design, not by accident; they fire on multi-depth moisture probes and are covered by tests.

Water figures are planned allocations from the irrigation plan, not metered water. `m3_no_sign` is the planned water of waterings that left no sign in the soil. `m3_no_sign_or_not_needed` adds the waterings that were not needed. Neither is "water lost": a planned watering with no sign may not have happened, or the sensor may have missed it.

**Why 2,818 re-checked but 2,259 judged.** The hourly re-check takes every watering that had a soil tension reading before it: 2,818. The daily pass had judged 2,266 of them and set 552 aside because the sensor sat at its 200 cbar limit. After the hourly re-check, 2,259 are judged and 559 are set aside. 602 verdicts changed, most of them (377) from "no sign in the soil" to "reached the roots", where a short wetting showed up in hourly readings but not in daily means. `/api/status` lists every change type under `refine.transitions`.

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
- **On the Ask page**, the model answers from small, question-shaped facts built in `_ask_facts` in `app/main.py`: the overview, verdicts by year (with "not needed" split into rain and soil already wet), by crop, the 25 field-years with the most "no sign" waterings, the 12 seasons most over need, and the waterings of any field named in the question (up to 60, each with its rain and rain source). A year in the question narrows all of it. The facts stay small because the free model tiers allow about 8k tokens a minute.
- **The number checker runs on every answer.** A rejected answer is not shown; the page reports it was rejected and which numbers failed.
- **Fallback chain.** When a model is rate limited, errors or returns nothing, the next route is tried: `openai/gpt-oss-120b`, then `openai/gpt-oss-20b` and `qwen/qwen3.8-27b` on the Groq free tier, then `nvidia/nemotron-3-ultra-550b-a55b:free`, `google/gemma-4-31b-it:free` and `google/gemma-4-26b-a4b-it:free` on the OpenRouter free tier, then `free/deepseek-v4.1-flash`, `free/glm-5.3-flash` and `free/qwen-3.8-max` on a third OpenAI-compatible provider. When every route fails, the answer says so and lists each model's error.
- **Field names in an answer are links.** A name like A57.1 opens that field's page.
- **The chat is kept across pages and reloads.** The last 40 answered turns are stored in the browser's `localStorage`.

## Architecture

```mermaid
flowchart TB
  subgraph DS2["DS2 Connector (consumer side)"]
    direction LR
    I["Greek Irrigation Data<br/>planned waterings + season totals"]
    S["Greek Soil and Weather Sensor Data<br/>Watermark cbar, rain"]
    Y["Greek Crop Yield Data"]
  end
  OM["Open-Meteo archive<br/>rain at prefecture capitals"]
  subgraph Server["Soak server (FastAPI)"]
    direction LR
    C["connector.py<br/>paged fetch, fetch reports"]
    WX["weather.py<br/>public rain, cached"]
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
  LLM["Optional language model<br/>OpenAI-compatible, fallback chain"]
  I --> C
  S --> C
  Y --> C
  OM --> WX --> ST
  C --> N --> E --> ST --> M
  W --> M
  W -.reword, checked.-> LLM
  M --> L
  M --> D
```

Pilot data crosses into Soak only through the Connector endpoints, each with its own token. Public rain comes from the keyless Open-Meteo archive and is cached in `.cache/` so a restart does not fetch it again. Everything else lives in memory and is rebuilt on start or on `POST /api/refresh`.

## HTTP surface

| Route | What it returns |
|---|---|
| `GET /healthz` | `{ok, status}` |
| `GET /api/status` | Load status, per-dataset fetch reports (public rain coverage and rain citation counts under `weather`), which sources are configured, rules, hourly re-check progress, model name, fallback model names and accept/reject counts |
| `POST /api/refresh` | Reloads all data in the background |
| `GET /api/raw/{dataset}` | Fetch report plus the first records as the Connector returned them |
| `GET /api/overview?lang=` | Totals, verdict counts, worst field-season, fix list, budget summary |
| `GET /api/fields` | Every field with sensor flag, waterings, judged count, years |
| `GET /api/field/{id}?lang=&year=` | Verdicts with sentences, season rows, daily series, checks, unlogged wetting days |
| `GET /api/watering/{id}?lang=` | One watering: evidence window, template sentence, model sentence or why it was rejected |
| `GET /api/field/{id}/advice?year=&lang=` | Next-season plan for one field-season: water to plan against crop need, no-sign dates to check, waterings the wet soil made unnecessary |
| `GET /api/seasons` | Season cards with the water budget |
| `POST /api/ask` | `{question, lang, field}` answered from question-shaped computed facts, number-checked |

## The dashboard

At `/dashboard/`, with a language switch in the header (Ελληνικά, Slovenščina, Română, English).

| Page | What is on it |
|---|---|
| Overview | Waterings logged and judged, verdict counts, why the rest were not judged, the season water budget, hourly re-check progress, fields where waterings most often left no trace, the fix list |
| Fields & waterings | Searchable field list, soil tension chart per season, every watering with its verdict, before / lowest after / fell by, and the sentence |
| Season card | Water against harvest field by field: allocated, crop needed, over need, yield per stremma, rank in crop. On a field's page, the season card ends with the Next season plan |
| Ask | Free questions with example prompts, answered only from computed facts. Field names link to the field page; the chat survives page changes and reloads |
| Data & checks | Fetch report per dataset, raw records, the rules Soak uses, data checks, model status |

The dashboard UI is built from shadcn components. Their MIT licence is in `dashboard/LICENSE-shadcnstore`.

## Results on the Greek pilot data

| Figure | Value |
|---|---|
| Planned waterings logged | 7,260 |
| Judged (sensor data around them) | 2,259, on 158 fields, 2020–2025 |
| Reached the roots | 690 |
| Not needed | 457 |
| No sign in the soil | 1,112 |
| Not judged | 5,001: 714 on fields without a soil sensor, 3,785 with no readings around the watering, 502 with the sensor at its limit |
| Water judged | 2,364,849 m³, of which 1,354,452 m³ was in waterings judged no sign or not needed |
| Rain cited | 1,419 from the field gauge, 840 from Open-Meteo, 0 with no rain data |
| Hourly re-check | changed 602 of 2,818 daily verdicts |
| Seasons allocated >10% above need | 404 of 1,068 |
| Field-season with most "no sign" | A57.1, 2021: 9 waterings |

## Honest limits

- **Allocations, not applied water.** "No sign in the soil" can mean the watering never happened, a valve failed, or one sensor in one spot missed it. Soak names all three and does not pick.
- **Public rain is regional, not the field.** When a field's own gauge has no reading, Soak uses Open-Meteo rain at the prefecture's capital town. That is ERA5 reanalysis on a grid of about 10 km, so a local shower can be missed or a dry field credited with rain. Every rain figure names its source. 55 fields have no prefecture in the sensor API, so they get no public rain.
- **Most waterings are not judged.** 5,001 of 7,260 have no usable readings around them or a sensor pinned at its limit.
- **The thresholds are assumptions.** 10 cbar for wet, a 3 cbar and 20% fall for "reached", 199 cbar for the sensor ceiling and 5 mm of rain are common rules of thumb for Watermark sensors, not values calibrated on these fields. All of them are environment variables (`SOAK_WET_CBAR`, `SOAK_DROP_CBAR`, `SOAK_DROP_FRAC`, `SOAK_MAX_CBAR`, `SOAK_RAIN_MM`, ...) and the active values are shown on the Data & checks page.
- **One sensor per field.** Tension at one spot stands in for the whole field.
- **The budget trusts the plan's own inputs.** ETc, effective rain, efficiency and area come from the irrigation records. Soak does the arithmetic; it does not check those inputs.
- **Tests cover the rules, not the live pilot.** 223 unit tests check the verdict rules, configurable thresholds, the hourly re-check, the season budget, the next-season plan, the number checker and rain sources on hand-built inputs. They do not prove the thresholds suit these fields.

## Security

- Connector tokens and the model key are read from environment variables only and never returned by the API. `/api/status` reports `configured: true/false`, not the value.
- Pilot data is not written to disk. It stays in the server's memory. Only the public Open-Meteo rain is cached, in `.cache/`.
- The Ask endpoint truncates questions to 500 characters and sends the model only computed facts.
- `/api/status` lists model names only, never provider keys or URLs.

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
  weather.py     public rain from the Open-Meteo archive, one point per prefecture capital
  words.py       sentences in 4 languages, number checker, model calls with fallback routes
  main.py        HTTP API and static pages
  static/        built landing page and dashboard
dashboard/       React source for /dashboard/ (builds into app/static/dashboard)
landing/         art for the landing page
chart/soak/      Helm chart for the DS2 Marketplace
tests/           223 unit tests (pytest), run by GitHub Actions with helm lint, the dashboard build and the Docker build
Dockerfile       linux/amd64 image, non-root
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
| `SOAK_WEATHER_ENDPOINT`, `SOAK_WEATHER_TOKEN`, `SOAK_WEATHER_PARAMS` | Connector weather dataset (optional; the catalog offers none, so unset in the live run) |
| `SOAK_PUBLIC_RAIN` | Public rain from Open-Meteo when a field's gauge has no reading. On by default; `0` turns it off |
| `SOAK_PAGE_SIZE`, `SOAK_PAGING`, `SOAK_MAX_PAGES`, `SOAK_TIMEOUT_S` | Paging and timeouts |
| `SOAK_RISE_POINTS`, `SOAK_RAIN_MM`, `SOAK_WINDOW_AFTER_H`, `SOAK_WINDOW_BEFORE_H`, `SOAK_STUCK_HOURS` | Verdict settings |
| `SOAK_WET_CBAR` | Already wet at or below this tension, watering not needed. Default `10` |
| `SOAK_DRY_CBAR` | Dry at or above this tension. Default `30` |
| `SOAK_DROP_CBAR` | Smallest tension fall (cbar) that counts as reaching the roots. Default `3` |
| `SOAK_DROP_FRAC` | Smallest tension fall as a share of the reading before. Default `0.20` |
| `SOAK_MAX_CBAR` | Watermark limit; readings at or above it are pinned. Default `199` |
| `SOAK_AT_LIMIT_COUNT` | Root-zone days at the limit before the sensor is flagged. Default `7` |
| `SOAK_SENSOR_YEARS`, `SOAK_SEASON_FROM`, `SOAK_SEASON_TO` | Which seasons to read |
| `SOAK_RAIN_DAILY_MEAN`, `SOAK_HOURLY_REFINE`, `SOAK_REFINE_WORKERS` | Rain scaling, hourly re-check on/off, its parallel requests |
| `SOAK_FIELD_MAP` | Optional field-name overrides, JSON |
| `SOAK_LANG` | Default language: `el`, `sl`, `ro` or `en` |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Optional OpenAI-compatible model for Ask and rewording |
| `LLM_FALLBACK_MODELS` | Optional. Other models on the main provider, tried in order when the main one is rate limited or fails |
| `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_KEY_MODELS` | Optional second OpenAI-compatible provider and its models |
| `LLM3_BASE_URL`, `LLM3_API_KEY`, `LLM3_MODELS` | Optional third provider, tried last |

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q     # 223 passed
```

## Deploy with Helm

The chart is in `chart/soak`, built on the DS2 hackathon module template (`ds2modulebase4`, a Flux `HelmRelease`). It deploys one container, `soakcomponent1`, on port 8000 behind the module's service.

```bash
# image the Marketplace form takes as a file
docker buildx build --platform linux/amd64 -t soak:1.0.1 --load .
docker save -o soak-1.0.1.tar soak:1.0.1

# chart zip with the soak/ folder inside
cd chart && zip -r soak-1.0.1.zip soak -x '*.DS_Store'

# or install directly on a cluster that has the DS2 base charts
helm install soak chart/soak -n <namespace> \
  --set secret.data.SOAK_IRRIGATION_TOKEN='<token>' \
  --set secret.data.SOAK_SENSORS_TOKEN='<token>' \
  --set secret.data.SOAK_YIELDS_TOKEN='<token>' \
  --set secret.data.LLM_API_KEY='<key>'   # optional
```

| Values | What goes there |
|---|---|
| `soakcomponent1.config.*` | Plain settings: dataset endpoints, paging, rules, `SOAK_PUBLIC_RAIN`, `SOAK_LANG`, model URLs and names |
| `secret.data.SOAK_IRRIGATION_TOKEN`, `SOAK_SENSORS_TOKEN`, `SOAK_YIELDS_TOKEN` | Dataset access tokens from the DS2 Local Catalog. Without them the agent starts but shows "not configured" |
| `secret.data.LLM_API_KEY`, `LLM_FALLBACK_API_KEY`, `LLM3_API_KEY` | Optional model keys. Without them sentences come from templates and Ask says no model is set |
| `secret.create`, `secret.name` | Set `create: false` and a `name` to use a Secret you made yourself |

Tokens can also be set under `soakcomponent1.config` when only config values can be passed. Empty secret keys are not rendered, so they never override a config value. Keep real values out of git.

`/healthz` answers as soon as the server is up; a startup probe allows about 5 minutes. Data loading takes about 2 minutes, then `/api/status` says `ready` and the hourly re-check runs for about 2 more.

## License

MIT, see [LICENSE](LICENSE). The shadcn components under `dashboard/` keep their own MIT licence in `dashboard/LICENSE-shadcnstore`.
