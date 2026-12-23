# AquaGuard

AquaGuard watches a water network for unusual sensor patterns and signs of leakage. It sends an
email (and, if switched on, a WhatsApp message) when it finds something, helps narrow down where a leak may be, and
tracks the repair. It is a university prototype that runs on the L-Town (BattLeDIM) benchmark data
for 2018 and 2019.

## Start it

Double-click `start_aquaguard.bat`, or run this in the project folder:

```
.venv\Scripts\python -m streamlit run app.py
```

It opens at http://localhost:8501. The first start scores two years of readings, which takes about
a minute. Later starts are quick.

## Pages

| Page | What it does |
|---|---|
| Dashboard | Risk, pressure, inflow, tank level and alerts for any day |
| Monitor | Checks readings one at a time, by replaying a past period or watching a live file |
| Incidents | Record, assign, plan the repair, resolve, download reports and history |
| Case tracking | Which officer and authority has each incident, what they did, its current status and where to look. Can email the officer |
| Alert messages | Email and WhatsApp set-up, a test button and a log of every message |
| Sensor readings | Charts and downloads for all 119 sensors |
| Network and leaks | Network map, leak location and what-if simulations |
| Model results | How well each model does against the real leaks |

## Turn on email (and WhatsApp, if you want it)

AquaGuard starts in test mode: messages are written to the log and nothing is sent.

1. Copy `.env.example` and name the copy `.env`.
2. Fill it in. Email needs a Gmail app password. WhatsApp is off unless `WHATSAPP_ENABLED=yes`.
3. Change `ALERT_MODE=test` to `ALERT_MODE=live` and restart.
4. Press the test button on the Alert messages page.

`.env` holds passwords. Git ignores it. Do not share it.

WhatsApp uses [pywa](https://pywa.readthedocs.io) and Meta's Cloud API. It needs a phone number ID and
a token from your Meta app. WhatsApp delivers plain text only within 24 hours of the phone's last
message to your number. To reach it at any time, get a template approved and set `WHATSAPP_TEMPLATE`.
`.env.example` has the exact text to use. When a template is set, every alert uses it.

"Accepted by WhatsApp" in the log means that WhatsApp took the message, not that it reached the phone.

## Send alerts without the web page

```
.venv\Scripts\python monitor.py                                      (watches data/live/readings.csv)
.venv\Scripts\python monitor.py --replay "2018-10-26 20:00" --hours 8   (replays a past period)
```

To see live monitoring without any sensors, open Monitor, choose "Watch the live file" and then the
built-in sample feed. It adds past readings to `data/live/sample_readings.csv`.

For real readings, your own program must write `data/live/readings.csv`. It needs a `Timestamp` column and one column per sensor. The Monitor page has an
example file. The computer must stay on while the monitor runs.

## When an alert is raised

Messages go out as soon as the monitor checks the reading that raises the alert. Nothing is sent unless
the monitor is running. In live mode, replays and the sample feed send real messages too, unless "Send
alert messages" is unticked on the Monitor page.

- **Unusual sensor pattern**: the anomaly detector flags a reading.
- **High leakage risk**: the risk model is above its alert level for three readings in a row.
- **Now critical**: either of these becomes critical.

The same alert does not repeat until it has been quiet for 24 hours (`ALERT_QUIET_HOURS`).

## Folders

| Folder | Contents |
|---|---|
| `ML/` | Isolation Forest anomaly detector (Muhammad Uzair) |
| `src/`, `models/`, `config/` | Leakage-risk models and scoring (Syed Umar Khalid) |
| `views/`, `database/`, `utils/` | Application and incident records (Shafique Ahmed) |
| `mohd_network/` | EPANET network reader and hourly baseline (Mohammed) |
| `services/` | Adapters between the parts, alerts, monitor, leak location, what-if, evaluation |
| `tests/` | Automated tests: `.venv\Scripts\python -m pytest` |
| `data/raw/` | Benchmark files (not in git because of their size) |
| `data/processed/` | Made by `build_data.py`. Safe to delete. |

## What the results mean

- **An alert is not proof of a leak**, and the two models do not say where a problem is.
- **Risk classifier:** 83.75% accuracy on 2019, but always answering "high leakage" would score
  85.73%. Use balanced accuracy (0.70) and ROC AUC (0.88) when presenting it.
- **Leak size:** R² is -1.00 on 2019, so sizes from that model are not shown in alerts.
- **Leak location:** for 2019 leaks of 15 m³/h or more, 5 of 8 were placed within 300 m. For smaller
  leaks it was 2 of 11. The start time of each leak was given to it.
- **Network baseline (`mohd_network`):** its precision of 1.0 on 2019 has no meaning, because there
  was a leak in every hour of that year.
- **Live data:** nothing is connected to a real water network.

## Changes to the original parts

The originals are in `_original_backup_2026-12-22.zip`, and Mohammed's original results are in
`mohd_network/submission_outputs_original/`.

- The demo mode with invented sensor positions and pipe links was removed. Positions, areas and
  pipe links now come from `L-TOWN.inp`.
- `mohd_network` now reads the original data files. Its own copies had lost zeros in the flow and
  tank readings ("44,04" had become "44, 4"). It also lists one leak per pipe instead of merging
  all of 2019 into one.
- No model was retrained and no threshold was changed.
