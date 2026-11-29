"""
run_automation.py
-----------------
One-shot runner for Parth's LULC automation tasks.
Run this script in the GIS-Project repo root with full Earth Engine access.

Steps it performs:
  1. Auto-verify all 140 candidate sites against 3 EE datasets
  2. Re-run the label pipeline (prepare_labels.py)
  3. Re-extract EE bands and re-train models (ee_extract_and_train.py)
  4. Regenerate error analysis report (error_analysis.py)
  5. Monitor export tasks until all COMPLETED
  6. Commit updated labels to git

Usage:
  python run_automation.py                        # full run
  python run_automation.py --skip-verify          # skip label verification (use existing)
  python run_automation.py --skip-train           # skip re-training (monitor tasks only)
  python run_automation.py --monitor-only         # only poll EE tasks
"""

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
PYTHON = sys.executable


def run(cmd, check=True):
    print(f"\n>>> {' '.join(str(c) for c in cmd)}")
    result = subprocess.run(cmd, cwd=REPO)
    if check and result.returncode != 0:
        print(f"❌ Command failed with exit code {result.returncode}")
        sys.exit(result.returncode)
    return result.returncode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--skip-train",  action="store_true")
    parser.add_argument("--monitor-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true",
                        help="Pass --dry-run to auto_verify_labels (no file writes)")
    args = parser.parse_args()

    if args.monitor_only:
        run([PYTHON, "gee/lulc/monitor_ee_tasks.py", "--interval", "30"])
        return

    # Step 1 — auto-verify labels
    if not args.skip_verify:
        print("\n" + "="*60)
        print("STEP 1: Auto-verifying labels via ESA WorldCover + Dynamic World + MODIS")
        verify_args = [PYTHON, "gee/lulc/auto_verify_labels.py"]
        if args.dry_run:
            verify_args.append("--dry-run")
        run(verify_args)

    # Step 2 — re-run label pipeline
    if not args.skip_train:
        print("\n" + "="*60)
        print("STEP 2: Running label pipeline (prepare_labels.py)")
        run([PYTHON, "gee/lulc/prepare_labels.py", "--report"])

        # Step 3 — re-extract bands + re-train
        print("\n" + "="*60)
        print("STEP 3: Re-extracting EE bands and re-training models")
        run([PYTHON, "gee/lulc/ee_extract_and_train.py"])

        # Step 4 — regenerate error analysis
        print("\n" + "="*60)
        print("STEP 4: Regenerating error analysis report")
        run([PYTHON, "gee/lulc/error_analysis.py"])

    # Step 5 — commit updated labels
    if not args.dry_run and not args.skip_verify:
        print("\n" + "="*60)
        print("STEP 5: Committing updated labels to git")
        run(["git", "add",
             "labels/sites.csv", "labels/labels.csv",
             "results/lulc/metrics.csv",
             "report/sections/parth.md"])
        run(["git", "commit", "-m",
             "labels: auto-verified via ESA WorldCover + Dynamic World + MODIS"])
        run(["git", "push", "origin", "main"])

    # Step 6 — monitor export tasks
    print("\n" + "="*60)
    print("STEP 6: Monitoring EE export tasks (Ctrl+C to stop)")
    run([PYTHON, "gee/lulc/monitor_ee_tasks.py", "--interval", "30"], check=False)

    print("\n✅ Automation complete.")


if __name__ == "__main__":
    main()

