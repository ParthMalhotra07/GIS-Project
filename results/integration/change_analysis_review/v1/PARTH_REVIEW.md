# Integrated change-analysis review and closure gates

Review basis: `main` at `a21a21c4fb81dd9a1438d722df5b1bd5ff69a1a9`, plus the
current release manifests and the Phase 4 validation/inventory records. This is
a Parth technical read-through, not a teammate sign-off or independent approval.

## Finding

The Phase 4 implementation and report are technically complete for the verified
input snapshot they used, but they are not a current integration of the latest
canonical LULC and thermal releases. `results/change/phase4/release_inventory.json`
identifies Parth `aligned_v4` and Navya `final` as the analysis inputs. The newer
LULC v8 and thermal statistics v2 releases were merged afterward. Thermal v2 is
a statistics release, not a replacement bundle of environmental rasters; issue
#9 requests the additional integration QA and records the remaining array/read
access dependency. Therefore the existing Phase 4 tables, maps and conclusions
must not be represented as recalculated on LULC v8 / thermal v2.

## What the records establish

- Dayal's Phase 4 stack/QA delivery is manifest-bound to commit
  `a48154617422ed3832383608d9cc4c753b3574e9`. The stack declares reflectance in
  bands 1–6 and Kelvin in `lst_k`; the documented collection window is Jan 1
  inclusive–Apr 1 exclusive. Reopened data checks exist for that delivery.
- The older Parth `aligned_v4` maps were checked for grid/type/band/mask/code
  consistency, but the Phase 1 audit says their exact source-season provenance
  still needs owner confirmation. The local Drive GeoTIFFs were not reopened in
  that audit; EE metadata was checked.
- The older Navya `final` environmental products declare `lst_c,ndvi,ndbi,ndwi`
  with Celsius and unitless indices. The audit says this published workflow
  differs from Dayal's Jan–Mar window, uses Landsat 9 only in 2025, and needs
  producer confirmation. Local GeoTIFF nodata/masks were not reopened there.
- The newer LULC v8 release records fixed Jan 1–May 1-exclusive inputs, sensor
  variants and producing commit `4c0674800e4419725ca8f819c0e81505954f8ff3`.
  Thermal v2 records exact shared-contract-v2/LULC-v8 input assets and producing
  commit `5b7141b9d6578b5b7ee052e1bed5c76039d0c3d6`; its outputs are annual
  statistics and diagnostics, not exported environment arrays.

These records establish declared lineage and technical checks. They do not by
themselves establish that each producer confirms the exact historical execution,
season and units used for the older integration, nor do they constitute team
acceptance.

## Required closure work

1. **Version-match the integration.** Complete issue #9's new versioned QA
   release against shared contract v2, LULC v8 and thermal statistics v2. Record
   which spatial arrays are available, derived or unavailable. Recompute the
   analyses that have compatible inputs; preserve historic Phase 4 outputs and
   identify any comparisons that cannot be rerun.
2. **Get producer confirmations for the actual analyzed inputs.** Dayal confirms
   the stack/QA execution and Jan–Mar window; Navya confirms the final raster
   derivation, Jan–Apr window, 2025 Landsat 9-only source and temperature/index
   units; Parth confirms the season and execution for the exact LULC maps used.
   If the integration is fully rebuilt on v8/v2, record those release-bound
   sources instead of implying the older products were used.
3. **Record team grid/mask acceptance.** A reconciliation in tables is useful
   evidence but does not substitute for explicit producer/consumer acceptance.
4. **Obtain an independent review.** A teammate who did not produce the
   integration checks the versioned manifest, support/denominators, transition
   and hotspot outputs, report claims, provenance and attribution; record their
   name, reviewed commit, scope, findings and disposition.

## Current gate

`technical implementation: complete for verified historical inputs`;
`latest-release integration: pending issue #9`;
`producer execution/season/unit attestations: pending`;
`team grid/mask acceptance: pending`;
`independent teammate review: pending`;
`final submission approval: pending`.

Do not remove the technical-draft status or publish the change analysis as
independently accepted until these gates have evidence in the repository. This
review changes no producer data, analysis module, class label, grid or result.
