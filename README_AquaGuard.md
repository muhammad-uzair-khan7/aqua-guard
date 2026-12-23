# AquaGuard
## AI-Powered Water Network Anomaly Detection and Investigation

AquaGuard is a university project prototype for monitoring a water-distribution network using historical SCADA measurements, machine learning, hydraulic network information, and Retrieval-Augmented Generation (RAG).

The intended system will:

1. Read pressure, flow, demand, tank-level, and leakage-related data.
2. Detect unusual sensor behaviour using machine learning.
3. Estimate whether detected patterns are consistent with leakage when suitable labels are available.
4. use the EPANET network model to relate events to physical network components.
5. Retrieve relevant engineering information and generate evidence-based investigation guidance.
6. Display readings, alerts, network information, and investigation reports in an interactive dashboard.
7. Replay historical readings at an accelerated rate to demonstrate real-time-style monitoring.

> **Project status:** This README describes the intended implementation and development plan. It does not claim that the models, dashboard, RAG pipeline, or leak-localization method have already been completed or validated.

---

## 1. Team

| Name | Registration number |
|---|---|
| Muhammad Uzair | 25108260 |
| Syed Umar Khalid | 25108272 |
| Shafique Ahmed | 25108266 |

## 2. Problem

Water distribution networks contain pipes, junctions, pumps, tanks, reservoirs, and valves. Failures such as leakage, abnormal pressure, unusual flow, equipment problems, and sensor faults can cause water loss and service disruption.

A conventional monitoring screen may display sensor readings, but an operator still needs to interpret the readings, investigate possible causes, and consult technical documents.

AquaGuard aims to combine data-driven detection with network context and technical-document retrieval. It is an investigation-support prototype, not an autonomous system that controls real water infrastructure.

## 3. Main objectives

- Explore and validate the supplied L-Town/BattLeDIM benchmark data.
- Build a reliable timestamp-aligned SCADA dataset.
- Detect anomalous sensor behaviour.
- Train and evaluate a leakage classifier only if the leakage data supports defensible labels.
- Parse and visualize the EPANET network topology.
- Relate sensor locations and leakage-related pipe IDs to network components.
- Build a RAG knowledge base from relevant engineering documents.
- Generate investigation reports that distinguish measured evidence from possible explanations.
- Build a Streamlit dashboard with historical replay.
- Evaluate the ML, retrieval, and end-to-end system rather than relying only on a visual demo.

## 4. Dataset inventory

The project uses the 2018 L-Town/BattLeDIM benchmark files supplied to the team.

### SCADA and leakage files

| File | Expected contents | Known details |
|---|---|---|
| `2018_SCADA_Pressures.csv` | Pressure sensor readings | Previously inspected: 105,120 rows, 33 measurement columns, five-minute interval |
| `2018_SCADA_Demands.csv` | Demand meter readings | Previously inspected: 105,120 rows, 82 measurement columns, five-minute interval |
| `2018_SCADA_Flows.csv` | Flow and pump-related measurements | Inspected: 105,120 rows; columns `Timestamp`, `p227`, `p235`, `PUMP_1` |
| `2018_SCADA_Levels.csv` | Tank-level measurements | Inspected: 105,120 rows; columns `Timestamp`, `T1` |
| `2018_Leakages.csv` | Time-dependent leakage-related measurements by pipe ID | Inspected: 105,120 rows; 14 pipe columns plus `Timestamp` |
| `2018_Fixed_Leakages_Report.txt` | Fixed leakage pipe IDs and recorded end times | Contains 10 records |
| `L-TOWN.inp` | EPANET hydraulic network model | Parsed counts are listed below |

The four SCADA measurement files contain 33 + 82 + 3 + 1 = **119 measurement channels**, plus the timestamp. Do not describe this as 120 channels.

The CSV files inspected so far use a semicolon delimiter and comma decimal separator. Load them with:

```python
pd.read_csv(path, sep=";", decimal=",")
```

Always inspect the actual file before assuming that every CSV has the same formatting.

### Leakage data: important caution

`2018_Leakages.csv` has these columns:

```text
Timestamp,
p31, p158, p183, p232, p257, p369, p427,
p461, p538, p628, p654, p673, p810, p866
```

It contains numerical values for each pipe over time. Do **not** automatically assume that every non-zero value is a binary label or that every column has identical semantics. First inspect:

- Units and meaning of each value.
- Whether values represent leakage rate, leak magnitude, or another quantity.
- The meaning of zero and non-zero values.
- The start and end times of each event.
- Whether fixed and evolving leakage events are represented differently.
- Whether the report's end times align exactly with the CSV timestamps.

The fixed leakage report lists these pipe IDs and end times:

| Pipe ID | End time |
|---|---|
| p461 | 2018-04-02 11:40 |
| p232 | 2018-02-10 09:20 |
| p673 | 2018-03-23 10:25 |
| p628 | 2018-05-29 21:20 |
| p538 | 2018-06-02 06:05 |
| p866 | 2018-06-12 03:00 |
| p31 | 2018-08-12 17:30 |
| p183 | 2018-09-01 17:10 |
| p158 | 2018-10-23 13:35 |
| p369 | 2018-11-08 20:25 |

The end-time report alone does not establish the start time or provide a complete per-timestamp classification label. Do not invent missing event boundaries.

### EPANET network model

The supplied `L-TOWN.inp` file was parsed and contains:

| Component | Count |
|---|---:|
| Junctions | 782 |
| Pipes | 905 |
| Reservoirs | 2 |
| Tanks | 1 |
| Pumps | 1 |
| Valves | 3 |
| Coordinate records | 785 |

The model includes a tank named `T1` and a pump named `PUMP_1`, which also appear in the SCADA measurements. Pipe IDs in the leakage records, such as `p31`, `p158`, and `p461`, should be checked against the pipe IDs in the EPANET model.

These counts are useful for an initial integrity check. Re-parse the model in code and verify the counts rather than hardcoding them as facts.

### Keep raw files unchanged

Store original files in `data/raw/`. Never overwrite the supplied raw datasets. Save cleaned and derived data separately in `data/processed/`.

If a file is missing from the local project, do not silently create a replacement or download a different dataset. Ask the team to place the original file in the expected location.

---

## 5. Proposed technology stack

Use only the tools that are needed. Do not add agents, voice interfaces, computer vision, or unnecessary services to the first version.

| Technology | Planned role |
|---|---|
| Python | Main development language |
| Pandas / NumPy | Data loading, cleaning, feature preparation |
| Matplotlib / Seaborn / Plotly | Exploratory and dashboard visualizations |
| Scikit-learn | Baselines, preprocessing, anomaly detection, evaluation |
| XGBoost (optional) | Candidate supervised classifier if labels are reliable |
| EPANET / WNTR (if compatible) | Hydraulic network model parsing and simulation |
| NetworkX (optional) | Graph representation and topology analysis |
| Sentence Transformers | Embeddings for engineering-document retrieval |
| FAISS | Local vector similarity search |
| BM25 (optional) | Keyword retrieval for hybrid search |
| LLM | Natural-language explanation based on retrieved evidence |
| Streamlit | User interface and historical replay controls |
| FastAPI (optional) | Separate backend API if the application needs one |
| Joblib | Save and load fitted ML models and preprocessing objects |
| Pytest (optional) | Automated tests |

### Hardware and cost constraints

The development machine may be a modest laptop (Intel Core i5 8th generation, 8 GB RAM, integrated graphics). Therefore:

- Prefer CPU-compatible models.
- Start with small, efficient models.
- Avoid loading the full dataset repeatedly.
- Use batch processing where appropriate.
- Do not require a paid API for core ML functionality.
- If an LLM API is used, make it optional and keep the rest of the pipeline functional without it.
- Do not assume a local LLM will run comfortably on 8 GB RAM.

---

## 6. Proposed repository structure

Create the project in a folder named `AquaGuard`.

```text
AquaGuard/
│
├── README.md
├── requirements.txt
├── .gitignore
├── app.py
│
├── data/
│   ├── raw/
│   │   ├── 2018_SCADA_Pressures.csv
│   │   ├── 2018_SCADA_Demands.csv
│   │   ├── 2018_SCADA_Flows.csv
│   │   ├── 2018_SCADA_Levels.csv
│   │   ├── 2018_Leakages.csv
│   │   ├── 2018_Fixed_Leakages_Report.txt
│   │   └── L-TOWN.inp
│   │
│   └── processed/
│
├── notebooks/
│   ├── 01_AquaGuard_Dataset_Exploration.ipynb
│   ├── 02_Data_Preprocessing_and_Labels.ipynb
│   ├── 03_Anomaly_Detection.ipynb
│   ├── 04_Leakage_Classification.ipynb
│   └── 05_Model_Evaluation.ipynb
│
├── src/
│   └── aquaguard/
│       ├── __init__.py
│       ├── config.py
│       ├── data_loader.py
│       ├── preprocessing.py
│       ├── features.py
│       ├── labels.py
│       ├── anomaly_model.py
│       ├── leakage_model.py
│       ├── network.py
│       ├── replay.py
│       ├── investigation.py
│       └── evaluation.py
│
├── models/
│   ├── anomaly_model.joblib
│   ├── leakage_model.joblib
│   └── preprocessing_pipeline.joblib
│
├── rag/
│   ├── documents/
│   ├── vector_store/
│   └── build_knowledge_base.py
│
├── reports/
│   ├── figures/
│   └── evaluation/
│
└── tests/
    ├── test_data_loading.py
    ├── test_timestamp_alignment.py
    └── test_replay.py
```

This is a proposed structure, not a requirement to create every file immediately. Build it in phases. Keep notebooks for exploration and move stable reusable logic into `src/aquaguard/`.

Do not commit large raw datasets, generated model files, API keys, or private credentials to a public Git repository. Configure `.gitignore` appropriately.

---

## 7. How the complete system should work

### Stage 1 — Load and inspect data

Load each CSV independently. Parse timestamps consistently, inspect columns and data types, and verify:

- Row and column counts.
- Minimum and maximum timestamps.
- Sampling interval.
- Missing values.
- Duplicate timestamps.
- Duplicate column names.
- Numeric ranges and unusual values.
- Whether all files cover the same timestamps.

Do not merge files until these checks have passed.

### Stage 2 — Align SCADA measurements

Use `Timestamp` as the key to combine pressure, demand, flow, and tank-level measurements.

Expected initial combined dataset:

- One row per timestamp.
- 119 measurement channels.
- One timestamp column.
- Approximately 105,120 rows if all files align perfectly.

Check the result explicitly:

```python
assert combined["Timestamp"].is_unique
assert combined["Timestamp"].is_monotonic_increasing
```

Also verify that no rows were unexpectedly lost or duplicated during the join. Report any mismatch rather than hiding it with an inner join.

### Stage 3 — Understand and construct leakage labels

This is a critical research task.

The leakage measurements and fixed leakage report must be studied before creating labels. Determine whether labels should represent:

- Any leakage somewhere in the network at a timestamp.
- A leakage event associated with a specific pipe.
- A numerical leakage magnitude.
- A particular event type.

Possible target definitions include:

- Network-level binary label: leakage present / not present.
- Pipe-level labels: leakage associated with a given pipe.
- Regression target: leakage magnitude, only if the data semantics support it.

Do not mix these tasks into one target. Do not infer a leakage start time from an end time without supporting evidence.

Keep a record of all labeling assumptions in a dedicated document or notebook section.

### Stage 4 — Exploratory Data Analysis (EDA)

Create graphs and summaries for:

- Pressure trends over time.
- Flow trends over time.
- Tank-level trends.
- Demand patterns.
- Leakage measurements by pipe.
- Sensor correlations.
- Changes around known leakage periods.
- Normal versus leakage-related periods, if defensible labels can be created.

Investigate whether pressure and flow changes are associated with leakage events, but do not assume correlation proves causation.

### Stage 5 — Feature engineering

Start with understandable features. Potential features include:

- Current sensor value.
- Difference from previous reading.
- Percentage change.
- Rolling mean.
- Rolling standard deviation.
- Minimum and maximum over a recent window.
- Pressure/flow changes across selected sensors.
- Time-of-day and day-of-week features, if useful.

For time-window features, ensure that each feature uses only information that would have been available at the prediction timestamp. Do not use future readings to predict the past.

Fit scalers and other preprocessing steps on training data only. Save the fitted preprocessing pipeline and apply the same pipeline during inference.

### Stage 6 — Machine-learning models

Build a simple baseline before trying more complex models.

#### Anomaly detection

Candidate approach: Isolation Forest from Scikit-learn.

Purpose:
- Learn patterns in normal sensor behaviour.
- Flag observations that differ from learned patterns.

Important:
- An anomaly is not automatically a leak.
- Normal demand variation, equipment changes, and sensor faults can also produce anomalies.
- Tune thresholds using validation data, not the final test set.

#### Leakage classification

Only build a supervised leakage classifier if the label construction is supported by the dataset.

Candidate models:
- Random Forest.
- XGBoost, if installed and justified.
- Logistic Regression as a simple baseline.

Compare models using a chronological train/validation/test split. Avoid randomly splitting adjacent time-series rows because it can cause temporal leakage and overly optimistic results.

For imbalanced classes, report precision, recall, F1-score, confusion matrix, and precision-recall performance. Accuracy alone is not sufficient.

### Stage 7 — EPANET network integration

Parse the `L-TOWN.inp` model and create a structured representation of:

- Junctions.
- Pipes and their start/end nodes.
- Reservoirs.
- Tanks.
- Pumps.
- Valves.
- Coordinates.

Validate that pipe IDs from the leakage records exist in the network model.

Use the model to:
- Display network topology.
- Find neighboring nodes and connected pipes.
- Associate available sensors with network components.
- Explore candidate affected regions.
- Run hydraulic simulations if the chosen EPANET tooling and model configuration support it.

Do not claim pipe-level leak localization merely because a pipe can be highlighted on a map. A localization algorithm must be developed and evaluated against known leak locations.

If simulated leakage scenarios are generated, label them clearly as simulated and keep them separate from benchmark observations.

### Stage 8 — RAG knowledge base

Collect relevant and permitted technical documents, such as:

- Water distribution engineering manuals.
- EPANET documentation.
- Relevant research papers.
- Maintenance and troubleshooting guidance.

RAG pipeline:

1. Extract text from documents.
2. Split text into useful chunks.
3. Generate embeddings using Sentence Transformers.
4. Store embeddings and metadata in FAISS.
5. Retrieve relevant chunks for an investigation question.
6. Pass the retrieved evidence and structured event information to an LLM.
7. Generate a concise explanation with document references.

The generated answer must:
- Distinguish observed data from hypotheses.
- Avoid asserting that an anomaly proves a leak.
- Cite the retrieved document title and page/section where available.
- State when the knowledge base does not contain enough evidence.
- Avoid inventing sensor readings, pipe IDs, or engineering facts.

RAG should not run for every five-minute reading. Trigger retrieval when an operator requests an investigation or when the system creates an event requiring explanation.

### Stage 9 — Historical replay

The dashboard should support historical replay so the professor can see how the system responds over time.

The CSV is loaded locally. The replay engine advances through its rows and passes each row, or the required rolling window, to the already-trained model.

Example:

```text
CSV file
   |
   v
Replay engine
   |
   v
Read next timestamp and sensor values
   |
   v
Apply saved preprocessing pipeline
   |
   v
Run model inference
   |
   v
Update dashboard and alert state
   |
   v
Wait for configured replay interval
   |
   v
Read next row
```

The original measurements are recorded every five minutes. For a presentation, one historical row may be displayed every 1, 2, or 5 seconds. The display interval is only an accelerated playback speed; it does not change the original timestamps.

The replay controls should include:
- Select dataset or event period.
- Play.
- Pause.
- Stop/reset.
- Replay speed.
- Current historical timestamp.
- Current row/progress.
- Latest model result.

Do not load the entire year into the model as one prediction if the goal is to demonstrate streaming behaviour. Batch processing may be used for offline evaluation, but replay should advance through the data in timestamp order.

A model that uses rolling windows must wait until enough prior readings are available. Handle the first rows explicitly.

### Stage 10 — Dashboard

Use Streamlit for the first working interface.

Suggested pages or sections:

1. **Overview:** system status, selected dataset, current replay timestamp, latest event.
2. **Sensor Monitoring:** pressure, flow, demand, and tank-level graphs.
3. **Detection:** anomaly score, prediction, and alert history.
4. **Network View:** EPANET topology and selected components.
5. **Investigation:** event evidence, retrieved documents, and generated explanation.
6. **Evaluation:** metrics, confusion matrix, and model comparison.

A file upload option can be added, but the uploaded file must match the expected schema. For the main demo, use a known, prevalidated dataset and event period so that the demonstration is repeatable.

### Stage 11 — Investigation report

For a selected event, create a report containing:

- Event timestamp and selected time range.
- Relevant sensor measurements.
- Anomaly detection result and score.
- Leakage classification result, if supported.
- Relevant network components.
- Potentially affected area, only if the method supports it.
- Retrieved technical evidence.
- Possible explanations.
- Suggested inspection steps.
- Limitations and confidence caveats.

Keep raw model output, retrieved evidence, and LLM-generated interpretation distinguishable.

---

## 8. How the professor demo should work

The recommended demo is a local application on the development laptop. Internet deployment is not required for historical replay or local ML inference.

Suggested demonstration:

1. Open the AquaGuard Streamlit dashboard.
2. Select a prepared normal historical period.
3. Start replay and show normal sensor readings and model output.
4. Pause and select a known leakage-related period.
5. Start replay and show how the sensor patterns and model output change.
6. Open the event details.
7. Show the related EPANET network components.
8. Request an investigation.
9. Show retrieved engineering evidence and the generated report.
10. Finish with evaluation metrics from a separate unseen test period.

Prepare the event period and verify the entire flow before the presentation. Do not depend on an untested random event or an internet API being available during the demo.

The demo must not fabricate values or force an alert just to make the interface look impressive. Use a documented benchmark event or a clearly labeled EPANET-generated simulation.

---

## 9. Evaluation plan

Evaluate each subsystem separately.

### ML evaluation

For classification:
- Precision.
- Recall.
- F1-score.
- Confusion matrix.
- Precision-recall curve / PR-AUC where appropriate.

For anomaly detection:
- Precision and recall against defensible event labels.
- False alarms per time period.
- Missed events.
- Detection delay, if event boundaries are known.

For regression, only if predicting a meaningful continuous leakage magnitude:
- MAE.
- RMSE.

Use chronological splits and keep the final test period untouched until model selection is complete.

### RAG evaluation

Create a small set of questions with known relevant source documents. Evaluate:
- Whether relevant documents are retrieved.
- Recall@K or MRR where a labeled retrieval set is available.
- Whether generated statements are supported by retrieved passages.
- Whether citations point to the correct document and passage.
- Whether the system admits when evidence is insufficient.

### System evaluation

Test:
- CSV loading and schema validation.
- Timestamp alignment.
- Missing and duplicate data handling.
- Replay order and pause/resume/reset.
- Model inference consistency.
- Network ID matching.
- RAG retrieval and citation display.
- Report generation.
- Behaviour when files or optional services are unavailable.

---

## 10. Development roadmap

Work in this order. Do not start by building the full dashboard or adding an LLM.

| Phase | Work | Deliverable |
|---|---|---|
| 1 | Dataset inspection and integrity checks | Exploration notebook |
| 2 | Timestamp alignment and leakage-label investigation | Clean dataset and documented label rules |
| 3 | EDA and feature engineering | Graphs and feature dataset |
| 4 | Baseline anomaly detection | Saved baseline model and evaluation |
| 5 | Leakage classification, if labels are reliable | Classifier and evaluation |
| 6 | EPANET parsing and network visualization | Network data and topology view |
| 7 | RAG document processing and retrieval | Working retrieval pipeline |
| 8 | ML/network/RAG integration | Investigation workflow |
| 9 | Streamlit dashboard and historical replay | Repeatable local demo |
| 10 | Testing, evaluation, documentation | Final report and presentation |

At the end of every phase, save outputs and document decisions before moving forward.

---

## 11. Setup and running

### Requirements

- Python 3.10 or a compatible version supported by the selected dependencies.
- Git (recommended).
- VS Code or another Python IDE.
- The project data files in `data/raw/`.

### Create an environment

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Install project dependencies after `requirements.txt` has been created:

```bash
pip install -r requirements.txt
```

Do not invent package versions. Pin and test versions after the project dependencies are selected.

### Run the dashboard

Once `app.py` has been implemented:

```bash
streamlit run app.py
```

The initial version should run locally. A cloud deployment is optional and should only be considered after the local application is stable.

### Portable file paths

The code must work in both Google Colab and VS Code. Avoid hardcoded paths such as `/content/drive/MyDrive/...`.

Use a configurable project root and `pathlib`:

```python
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
```

Adjust the root calculation according to the location of the Python file. In notebooks, provide a simple configurable project root rather than assuming a particular Colab directory.

---

## 12. Coding rules for contributors and Codex

When implementing this repository:

1. Inspect the existing files and folders before editing.
2. Do not delete, rename, or overwrite raw datasets.
3. Do not fabricate data, labels, metrics, or completed features.
4. Do not assume leakage semantics; investigate and document them first.
5. Use readable beginner-friendly Python and small functions.
6. Avoid unnecessary classes, frameworks, agents, and abstractions.
7. Keep data loading, preprocessing, model inference, network analysis, RAG, and UI code separated.
8. Use relative/configurable paths with `pathlib`.
9. Make the code compatible with both Colab and VS Code where practical.
10. Save trained models and preprocessing objects; do not retrain whenever the dashboard starts.
11. Ensure training and inference use identical feature order and preprocessing.
12. Prevent temporal leakage in feature engineering and train/test splitting.
13. Add schema checks and useful error messages.
14. Keep optional API keys in environment variables or a local `.env` file; never hardcode secrets.
15. Keep the core ML and replay workflow usable without a paid API.
16. Clearly label simulated data and historical replay.
17. Add tests for important data and replay functions.
18. Update this README when the architecture or commands materially change.
19. Before adding a dependency, explain why it is needed and whether a simpler existing library can do the job.
20. Do not claim exact pipe localization unless it has been implemented and evaluated.

### Important implementation principle

Build the smallest end-to-end working version first:

```text
Load data
  -> Validate timestamps
  -> Align sensor readings
  -> Understand leakage records
  -> Train a baseline model
  -> Save model
  -> Replay a known period
  -> Display prediction
```

Only after this works should the team add EPANET investigation, RAG, and report generation.

---

## 13. Risks and limitations

### Label quality

The largest technical risk is creating incorrect training labels from leakage measurements and fixed leakage end-time records. Incorrect labels can make a model appear to work while teaching it the wrong relationship.

### Class imbalance

Leakage events may occupy a small portion of the dataset. A model can achieve high accuracy by predicting normal most of the time. Always inspect class distribution and report precision and recall.

### False alarms

Unusual pressure or flow behaviour may be caused by demand changes, pump operation, valve operation, or sensor faults. An anomaly is an investigation trigger, not proof of leakage.

### Localization

Network topology helps connect IDs and explore affected regions, but exact leak localization needs a validated method and suitable ground truth.

### RAG reliability

An LLM can produce unsupported statements. Ground responses in retrieved source passages, show citations, and allow the system to say that evidence is insufficient.

### Historical data versus live operation

The supplied data is historical benchmark data. Accelerated replay simulates a stream for demonstration; it is not a live connection to a water utility's SCADA system.

### Simulation versus measured data

EPANET-generated scenarios must be identified as simulations. Do not mix them with benchmark records without tracking their source.

---

## 14. Definition of a successful first milestone

The first milestone is complete when the team can:

- Load all supplied raw files without modifying them.
- Validate timestamps and schemas.
- Produce a timestamp-aligned sensor table.
- Explain the meaning of the leakage values and the label-generation rules.
- Match relevant pipe IDs to the EPANET model.
- Produce basic EDA plots.
- Save a reproducible processed dataset.
- Document any data-quality issues and unresolved assumptions.

Do not move to model training until the leakage-label investigation is documented.

## 15. Final project summary

AquaGuard combines machine learning, water-network topology, and retrieval-augmented generation to support the detection and investigation of possible water-distribution network failures.

Machine learning will analyze sensor readings and flag abnormal patterns. EPANET network information will provide physical context for investigation. RAG will retrieve engineering documentation to support explanations and recommended inspection steps. Streamlit will bring the workflow together in a dashboard with historical replay.

The intended outcome is a reproducible, evaluated prototype that demonstrates how AI can assist water-network operators. It is not intended to replace engineering judgment or directly control real infrastructure.
