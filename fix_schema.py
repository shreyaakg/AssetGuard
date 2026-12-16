"""
Safe, non-destructive schema migration for AssetGuard development database.
Adds missing columns to sensor_readings. All existing data is preserved.
"""
import sqlite3
import os
import shutil

DB_PATH = os.path.join("instance", "assetguard.db")
BACKUP_PATH = os.path.join("instance", "assetguard_backup.db")

# Step 1: Backup
shutil.copy2(DB_PATH, BACKUP_PATH)
print(f"Backup created: {BACKUP_PATH}")

con = sqlite3.connect(DB_PATH)
cur = con.cursor()

# Step 2: Check existing sensor_readings columns
cur.execute("PRAGMA table_info(sensor_readings)")
existing = {row[1] for row in cur.fetchall()}
print(f"Existing sensor_readings columns: {sorted(existing)}")

# Step 3: Add missing columns (all nullable or with safe defaults)
migrations = [
    ("power_consumption", "ALTER TABLE sensor_readings ADD COLUMN power_consumption FLOAT"),
    ("operating_hours",   "ALTER TABLE sensor_readings ADD COLUMN operating_hours FLOAT"),
    ("data_source",       "ALTER TABLE sensor_readings ADD COLUMN data_source VARCHAR(32) NOT NULL DEFAULT 'manual'"),
    ("condition",         "ALTER TABLE sensor_readings ADD COLUMN condition VARCHAR(16) NOT NULL DEFAULT 'normal'"),
]

added = []
for col_name, sql in migrations:
    if col_name not in existing:
        cur.execute(sql)
        added.append(col_name)
        print(f"  Added column: {col_name}")
    else:
        print(f"  Already exists: {col_name}")

con.commit()

# Step 4: Verify final schema
cur.execute("PRAGMA table_info(sensor_readings)")
final_cols = cur.fetchall()
print("\nFinal sensor_readings schema:")
for c in final_cols:
    print(f"  {c[1]:30s} {c[2]:20s} notnull={c[3]} default={c[4]!r}")

# Step 5: Check all other tables against expected model columns
expected = {
    "alerts":                ["id","title","message","severity","status","created_at","acknowledged_at","resolved_at","asset_id","acknowledged_by_id"],
    "assets":                ["id","asset_name","asset_code","asset_type","asset_location","manufacturer","model_number","installation_date","operating_status","created_at","updated_at","building_id"],
    "buildings":             ["id","building_name","building_code","location","description","created_at"],
    "maintenance_schedules": ["id","title","description","frequency","next_due","last_performed","is_active","created_at","asset_id","created_by_id"],
    "predictions":           ["id","prediction_type","predicted_value","confidence_score","model_version","input_features","predicted_at","asset_id"],
    "users":                 ["id","full_name","email","password_hash","role","is_active","created_at","updated_at"],
    "work_orders":           ["id","title","description","status","priority","scheduled_date","completed_date","estimated_hours","actual_hours","notes","created_at","updated_at","asset_id","assigned_to_id","created_by_id"],
}

print("\nChecking other tables for mismatches:")
all_ok = True
for table, expected_cols in expected.items():
    cur.execute(f"PRAGMA table_info({table})")
    actual = {row[1] for row in cur.fetchall()}
    missing = [c for c in expected_cols if c not in actual]
    if missing:
        print(f"  MISSING in {table}: {missing}")
        all_ok = False
    else:
        print(f"  OK: {table}")

if all_ok:
    print("\nAll other tables match their models.")

# Step 6: Row counts to confirm data preserved
print("\nRow counts (data preservation check):")
for table in ["users","buildings","assets","sensor_readings","alerts","predictions","work_orders","maintenance_schedules"]:
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    print(f"  {table}: {cur.fetchone()[0]} rows")

con.close()
print("\nMigration complete.")
