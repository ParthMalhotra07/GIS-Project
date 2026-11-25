"""
monitor_ee_tasks.py
--------------------
Polls all active Earth Engine export tasks for the LULC project and waits
until they are COMPLETED (or FAILED/CANCELLED).

Prints live status every POLL_INTERVAL seconds. When all tasks finish,
prints download links for Google Drive.

Usage:
  python gee/lulc/monitor_ee_tasks.py                   # monitor all tasks
  python gee/lulc/monitor_ee_tasks.py --once            # print status once and exit
  python gee/lulc/monitor_ee_tasks.py --interval 60     # poll every 60 s (default 30)

No browser needed. Uses cached EE credentials.
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

EE_PROJECT  = "gis-landcover-bengaluru-515517"
DRIVE_FOLDER = "GIS_LULC"

# Task IDs submitted during the export_maps.py run
KNOWN_TASK_IDS = [
    "HTSE3QTIJQ6SK76I6WXRSNHM",   # lulc_2005
    "B2G2VCGG6NNPFO7ZXLSRNECM",   # lulc_2010
    "ASDEHKEJVYTNGASB5COY2K5N",   # lulc_2015
    "INJTBO2UMSYMDKP7JWAV6LKP",   # lulc_2020
    "SWG7V4LAETL5FUR3EIRNWWWQ",   # lulc_2025
]

TERMINAL_STATES = {"COMPLETED", "FAILED", "CANCELLED", "CANCEL_REQUESTED"}
RUNNING_STATES  = {"RUNNING", "READY", "UNSUBMITTED"}

STATUS_ICON = {
    "COMPLETED":        "✅",
    "FAILED":           "❌",
    "CANCELLED":        "🚫",
    "CANCEL_REQUESTED": "🚫",
    "RUNNING":          "🔄",
    "READY":            "⏳",
    "UNSUBMITTED":      "⏳",
    "UNKNOWN":          "❓",
}


def init_ee():
    import ee
    try:
        ee.Initialize(project=EE_PROJECT)
    except Exception:
        ee.Authenticate(auth_mode="localhost")
        ee.Initialize(project=EE_PROJECT)
    return ee


def get_statuses(ee):
    """Return list of dicts with task id, description, state, progress."""
    statuses = ee.data.getTaskStatus(KNOWN_TASK_IDS)
    rows = []
    for s in statuses:
        rows.append({
            "id":          s.get("id", "?"),
            "description": s.get("description", "?"),
            "state":       s.get("state", "UNKNOWN"),
            "progress":    s.get("progress", 0.0),
            "error":       s.get("error_message", ""),
        })
    return rows


def print_table(rows, timestamp):
    print(f"\n[{timestamp}] EE Task Status — {EE_PROJECT}")
    print(f"{'Task ID':<28} {'Description':<20} {'State':<20} {'Progress':>8}")
    print("-" * 82)
    for r in rows:
        icon  = STATUS_ICON.get(r["state"], "❓")
        prog  = f"{r['progress']*100:.0f}%" if r["progress"] else "—"
        state_str = f"{icon} {r['state']}"
        print(f"{r['id']:<28} {r['description']:<20} {state_str:<20} {prog:>8}")
        if r["error"]:
            print(f"  ⚠ Error: {r['error']}")
    print()


def all_done(rows):
    return all(r["state"] in TERMINAL_STATES for r in rows)


def print_drive_links(rows):
    print("="*60)
    print(f"All tasks finished! Check Google Drive → folder: {DRIVE_FOLDER}")
    print("Files to download:")
    for r in rows:
        name = r["description"] + ".tif" if not r["description"].endswith(".tif") else r["description"]
        icon = STATUS_ICON.get(r["state"], "❓")
        print(f"  {icon} {name}")
    print()
    print("Google Drive link (open in browser):")
    print("  https://drive.google.com/drive/folders/root?q=" + DRIVE_FOLDER)
    print()
    print("Alternatively, run this to list files via Drive API:")
    print("  python -c \"import subprocess; subprocess.run(['python', "
          "'gee/lulc/export_maps.py', '--list-tasks'])\"")


def main():
    parser = argparse.ArgumentParser(description="Monitor EE export tasks")
    parser.add_argument("--once",     action="store_true",
                        help="Print status once and exit (no polling loop)")
    parser.add_argument("--interval", type=int, default=30,
                        help="Poll interval in seconds (default: 30)")
    args = parser.parse_args()

    print("Initialising Earth Engine …")
    ee = init_ee()

    rows = get_statuses(ee)
    ts = datetime.now().strftime("%H:%M:%S")
    print_table(rows, ts)

    if args.once or all_done(rows):
        if all_done(rows):
            print_drive_links(rows)
        return

    print(f"Polling every {args.interval}s — press Ctrl+C to stop.\n")

    try:
        while True:
            time.sleep(args.interval)
            rows = get_statuses(ee)
            ts = datetime.now().strftime("%H:%M:%S")
            print_table(rows, ts)

            if all_done(rows):
                print_drive_links(rows)
                break

            # Short-circuit if any task failed — no point waiting
            failed = [r for r in rows if r["state"] in {"FAILED", "CANCELLED"}]
            if failed:
                print("⚠ Some tasks failed — stopping poll. Check EE console:")
                print("  https://code.earthengine.google.com/?project=" + EE_PROJECT)
                break

    except KeyboardInterrupt:
        print("\nStopped monitoring.")


if __name__ == "__main__":
    main()

