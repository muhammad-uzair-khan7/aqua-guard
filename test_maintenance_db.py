from database.db_manager import DatabaseManager

db = DatabaseManager()

with db._get_connection() as conn:
    columns = [
        row["name"]
        for row in conn.execute("PRAGMA table_info(incidents)").fetchall()
    ]

required = [
    "department",
    "assigned_official",
    "proposed_solution",
    "maintenance_team",
    "expected_repair_date",
    "actual_completion_date",
    "evidence",
]

for field in required:
    assert field in columns, f"Missing field: {field}"

print("PASS: All Part 3 database fields exist.")
print("Existing incidents:", db.get_incident_summary()["total"])