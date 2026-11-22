## Pull Request Template

**Branch:** `feat/parth-` or as per guide  
**Author:** Parth Malhotra (BT2024197)  

---

### What this PR does

_One sentence._

---

### Input versions

| Input | Version / Commit | URI / Path |
|---|---|---|
| labels/sites.csv | | |
| Dayal stack_YYYY.tif | | |
| config/classes.csv | | |

---

### Run commands (exact)

```bash
python --version
pip show scikit-learn pandas numpy rasterio

python gee/lulc/prepare_labels.py --fixture
python gee/lulc/compare.py --year 2020 --fixture
python -m pytest tests/ -v
```

---

### Output locations

| File | Path | Status |
|---|---|---|
| labels.csv | labels/labels.csv | ✅ / ⏳ |
| split.csv | labels/split.csv | ✅ / ⏳ |
| metrics.csv | results/lulc/metrics.csv | ✅ / ⏳ |
| confusion matrices | results/lulc/confusion_*.csv | ✅ / ⏳ |
| manifests/parth.csv | manifests/parth.csv | ✅ / ⏳ |

---

### Checks completed

- [ ] `[OK] Zero block overlap` printed by prepare_labels.py
- [ ] All class_ids in {1,2,3,4}
- [ ] All years in {2005,2010,2015,2020,2025}
- [ ] pytest tests/ — all pass
- [ ] Model selected on training CV only (not test)
- [ ] Test labels frozen before modelling
- [ ] map codes verified in {1,2,3,4} with nodata=0
- [ ] manifests/parth.csv updated

---

### Evidence / notes

_Record class support per year, any absent classes, weak water support, model selection rationale._

---

### Reviewer

**Downstream consumer:** Pulkit (overlays LULC on Dayal's grid), Navya (LST join)  
**Who to tag:** `@ParthMalhotra07` author; `@Pulkit` reviewer  
**What this unlocks:** Pulkit's transition matrices, Navya's class-temperature summaries

---

### Blocked items (if any)

_If any item is blocked, state: who must do what, and which phase it unlocks._
