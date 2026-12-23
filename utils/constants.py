from pathlib import Path

APP_NAME = "AquaGuard"
APP_SUBTITLE = "Intelligent Water Distribution Network Monitoring & Incident Management"
APP_VERSION = "1.0.0"

PROJECT_ROOT = Path(__file__).resolve().parent.parent

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
LIVE_FILE = PROJECT_ROOT / "data" / "live" / "readings.csv"
# The built-in sample feed has its own file, so it never touches real readings.
SAMPLE_FEED_FILE = PROJECT_ROOT / "data" / "live" / "sample_readings.csv"
NETWORK_FILE = RAW_DIR / "L-TOWN.inp"
YEARS = (2018, 2019)

# The Isolation Forest was trained on January to August 2018, so its output for
# those months is not a fair test and is never shown as an alert.
ANOMALY_TEST_START = "2018-09-01"

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
SAMPLING_INTERVAL_MINUTES = 5
EXPECTED_TIMESTAMPS_PER_YEAR = 105_120

SENSOR_CHANNEL_COUNTS = {
    "pressure": 33,
    "demand": 82,
    "flow": 3,
    "water_level": 1,
    "total": 119,
}

HISTORICAL_BADGE = "HISTORICAL L-TOWN BENCHMARK DATA (SIMULATED NETWORK), NOT LIVE MONITORING"

INCIDENT_STATUSES = [
    "Pending",
    "Under Investigation",
    "In Progress",
    "Resolved",
]

# Stand-ins shown until real officers are added on the Case tracking page.
SAMPLE_OFFICERS = [
    {"name": "Executive Engineer (demo)", "post": "Network operations", "authority": "City Water Authority (demo)"},
    {"name": "Leak Control Officer (demo)", "post": "Leak detection", "authority": "City Water Authority (demo)"},
    {"name": "Works Supervisor (demo)", "post": "Pipe repairs", "authority": "Municipal Works Department (demo)"},
]

SEVERITIES = ["Critical", "High", "Moderate", "Low"]

# Reserved status colours. Always shown together with a text label.
RISK_COLORS = {
    "Low": "#0aac23",
    "Moderate": "#fbb315",
    "High": "#f18a59",
    "Critical": "#dc3c3d",
    "Unknown": "#95A5A6",
}

# Colour-blind-safe series colours, used in this order.
SERIES_COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05"]
AREA_COLORS = {"Area A": "#338ced", "Area B": "#e76624", "Area C": "#00a888", "Inlet": "#95A5A6"}
