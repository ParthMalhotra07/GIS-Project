"""Heat-risk decision-support layer for the Electronic City–Anekal corridor.

Builds on the committed thermal release
``results/thermal/release/navya_thermal_stats_v2_shared_contract_v2_lulc_v8`` and the
300 m analysis lattice ``analysis/change/cells.gpkg``. Land cover is not an end
product here; LST, indices, hotspots, exposure, metro catchments, building
height and cooling reach are.

Navya Sharma's workstream. Does not modify producer (Dayal) or consumer
(Pulkit) modules; ``analysis.change.hotspots`` is imported read-only.
"""

YEARS = (2005, 2010, 2015, 2020, 2025)
