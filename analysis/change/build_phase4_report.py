"""Attributed, data-bound integrated Markdown/PDF review report and figure atlas."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import textwrap
from xml.sax.saxutils import escape

from PIL import Image as PILImage
import matplotlib
import numpy as np
import rasterio
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4,A3,landscape
from reportlab.lib.styles import ParagraphStyle,getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate,Frame,PageTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,NextPageTemplate,Image

from .grid import ROOT,load_contract,eligible_pixels,fingerprint
from .thermal_inputs import resolve_temperatures
from .transitions import read_csv,write_csv


def md_table(headers,rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join('---' for _ in headers)+'|',*['| '+' | '.join(map(str,r))+' |' for r in rows]])+'\n'


def content(root,output,figures):
    p4=root/'results/change/phase4/final/v1'; p2=root/'results/change/phase2/final/v1'
    data=json.loads((p4/'run.json').read_text()); group=read_csv(p4/'synthesis/300m_b999/builtup_by_persistence.csv')
    sixgroup=read_csv(p4/'synthesis/600m_b999/builtup_by_persistence.csv')
    area=read_csv(p4/'scale_comparison_b999.csv'); high=read_csv(p4/'scale_comparison_b4999.csv')
    footprint=data['shared_footprint_primary']; higher=data['shared_footprint_higher']
    reproduction=json.loads((root/'results/change/phase4/reproduction/v1/reproduction.json').read_text())
    if not reproduction['passed']: raise ValueError('Isolated reproduction not passed')
    grid,aoi,_=load_contract(root); mask=eligible_pixels(grid,aoi)
    sources,_=resolve_temperatures(root,Path(os.getenv('GIS_DATA_DIR',root/'GIS_DATA_DIR')),grid,'final',False)
    temperatures=[]
    for year,path in sources.items():
        with rasterio.open(path) as src:
            idx=src.descriptions.index('lst_c')+1; vals=src.read(idx); valid=mask&(src.read_masks(idx)>0)&np.isfinite(vals)&(vals!=-9999)
        temperatures.append(dict(year=year,valid_pixels=int(valid.sum()),mean_c=float(vals[valid].mean(dtype='float64')),
                                 median_c=float(np.median(vals[valid])),minimum_c=float(vals[valid].min()),maximum_c=float(vals[valid].max())))
    write_csv(output/'verified_temperature_summary.csv',temperatures)
    rf=[r for r in read_csv(root/'results/lulc/metrics.csv') if r['model']=='RF' and r['class_id']=='1']
    transitions=read_csv(p2/'builtup_change.csv')
    syn=read_csv(p4/'synthesis/300m_b999/hotspot_transitions.csv')
    example=next(r for r in syn if (r['group'],r['from_id'],r['to_id'])==('persistent','2','1'))
    headers=['Scale / group','Endpoint-valid km²','Gain km²','Loss km²','Net km²']
    groups_table=md_table(headers,[[f'{size} m / {r["group"]}',*[f'{float(r[k]):.4f}' for k in ('comparison_area_km2','gross_gain_km2','gross_loss_km2','net_change_km2')]] for size,rows in [(300,group),(600,sixgroup)] for r in rows])
    annual_table=md_table(['Year','Hot area 300 m (km²)','Hot area 600 m (km²)','Hot cells 300 m','Hot cells 600 m'],[
        [year,*[f'{float(next(r["significant_hot_eligible_area_km2"] for r in area if int(r["year"])==year and int(r["scale_m"])==size)):.4f}' for size in (300,600)],
         *[next(r['hot_cells'] for r in area if int(r['year'])==year and int(r['scale_m'])==size) for size in (300,600)]] for year in (2005,2010,2015,2020,2025)])
    source_sections=[root/'report/sections'/name for name in ('dayal.md','parth.md','navya.md','pulkit.md','pulkit_phase4.md')]
    md=f'''# Electronic City–Anekal: mapped land cover and surface heat

Integrated review draft | 28 November 2026 | 2005, 2010, 2015, 2020, 2025

## Contribution and review status

Dayal Gupta owns imagery/preprocessing and implements Pulkit Pandey's assigned change/hotspot/integration workstream under the user's takeover instruction. Parth Malhotra retains authorship of labels, classifiers, maps and accuracy evidence. Navya Sharma retains authorship of LST, indices and producer environmental methods/statistics. Pulkit retains original workstream attribution. Original author files remain preserved; this integrated synthesis is assembled by Dayal.

All required downstream analyses and the real isolated pilot reproduction have run. This is a **reviewable technical draft**, not an independently approved submission. Producer season/execution/unit provenance, weak classification support, permutation/scale sensitivity and the legacy Navya boundary-mask difference remain explicit. No review is invented.

## Problem and objectives

Describe mapped land-cover transitions, seasonal daytime land-surface temperature clusters and their spatial association over the declared study rectangle. Reconcile missing-data footprints, test 300 m versus 600 m spatial scale, and supply auditable maps and a reproducible pilot. These descriptive comparisons do not establish that land-cover change caused heat or that the mapped trajectory equals ground truth.

## Study area, source products and verified footprints

The user-defined WGS84 rectangle is 77.55–77.85 E, 12.65–12.95 N, AOI `dayal-bbox-v1`. Analysis uses EPSG:32643, 1100 columns × 1120 rows, EE affine `[30,0,776640,0,-30,1433340]`. Eligible source pixel centres total 1,202,707; each contributes 900 m², giving 1082.4363 km². Fractional boundary-pixel areas are not used. The canonical 300 m squares retain stable global IDs; 600 m squares group exactly 20×20 source pixels from the same origin with distinct `S600_rNNN_cNNN` IDs.

'''
    md+=md_table(['Contributor / release','Product / method','Season and limitation'],[
        ['Dayal final/v1','Seven-band reflectance/LST stack and independent optical/thermal QA','Jan 1–Apr 1 exclusive; Landsat 5/8/9 adapters; 2025 mixes 8+9'],
        ['Parth aligned_v4','Byte class_id: 1 built-up, 2 vegetation, 3 agriculture/barren, 4 water, 0 nodata','Exact execution season not embedded; source code uses Jan 1–Apr 30 exclusive'],
        ['Navya manifest final; EE thermal/final/v1','Named lst_c plus independent spectral-index masks','Jan 1–May 1 exclusive; 2025 Landsat 9 only; embedded execution/unit properties absent']])
    md+='''
Dayal's verified preprocessing excludes adverse QA before scaling, preserves independent thermal/optical support and records scene inventories. Parth's selected RF classifier and held-out block-split metrics are retained with their original limitations. Navya's formulas use already-scaled reflectance and one Kelvin-to-Celsius subtraction; these products supply the new verified heat analysis.

The following masks are distinct and must not be interchanged:

'''
    md+=md_table(['Footprint','Pixels','Area km²'],[
        ['Eligible study centres','1,202,707','1082.4363'],['Five-year common-valid LULC trend','1,202,699','1082.4291'],
        ['2005–2025 endpoint-valid LULC','1,202,704','1082.4336'],['Definitively tested thermal persistence at both scales','1,202,707','1082.4363'],
        ['300 m persistent AND endpoint-valid group','94,782','85.3038']])
    md+='''
## Reproducible methods

### Land-cover transitions

Each pair counts all 16 starting/ending class combinations in order [1,2,3,4], retaining the unchanged diagonal. Pair validity is in-AOI AND valid class/mask in both years. Five-year trends use validity in all five years. Unknown exposed class codes, fractional classes and incompatible grids are rejected; nodata/masked pixels are not unchanged land. Integer counts are primary, followed by area conversion from the verified affine determinant. Built-up gain is 2/3/4→1, loss is 1→2/3/4 and net is gain minus loss; annual net units are km²/year.

### Annual heat Gi* and persistence

Cell means use finite unmasked Navya LST, excluding -9999. Eligibility is valid LST / eligible in-AOI pixel centres >=0.5; a partial boundary cell uses its actual denominator. Means remain Celsius for reporting and receive +273.15 once for the positive Kelvin Gi* input. Queen neighbours are built on canonical eligible cells, sorted by cell_id, with binary weights and self included exactly once. Islands and undefined cases are untested, not non-hotspots.

The implementation uses esda.G_Local with star=True, transform=B, seed42 and n_jobs1. Observed statistics and the library's analytical Zs are independently checked. Heating p=(1+count(actual simulated Gi* >= observed))/(B+1). BH is applied separately to valid tested statistics in each year; hot requires analytical z>0 and q<=0.05. Default folded-tail library p-values and permutation z-scores are not substituted. Five-year persistence requires five eligible AND five tested years and hot in at least three; missing/untested years produce null.

### Hotspot–transition synthesis and scale sensitivity

Inside means endpoint-valid source pixels in definitively persistent cells; outside means endpoint-valid pixels in definitively nonpersistent cells. Unknown persistence never becomes outside. Missing endpoint class is excluded first, then incomplete thermal coverage, untested/undefined persistence or a missing record. The within-group fraction is transition pixels / that group's valid pixels. Transition allocation is group transition pixels / the same transition's total across the two definitive groups. A zero denominator is missing, not zero.

The 600 m run recomputes eligibility, raw-temperature means, Queen adjacency, Gi*, annual BH, persistence and synthesis from source pixels. It never averages 300 m statistics or flags. Both scales use primary B999 and supplementary B4999, chosen before interpreting the rerun. Comparison uses eligible source-pixel areas rather than cell counts; additional group tables use the common definitively tested source-pixel footprint.

## Verified results

### Mapped class change

'''
    md+=md_table(['Pair','Valid area km²','Built-up gain km²','Built-up loss km²','Net km²'],[[f'{r["y0"]}–{r["y1"]}',*[f'{float(r[k]):.4f}' for k in ('comparison_area_km2','gross_gain_km2','gross_loss_km2','net_change_km2')]] for r in transitions])
    md+='''
The large mapped losses require Parth's source/classification review and are not established physical urban decline. Common-footprint class-area trends are shown in the figure atlas; their denominator differs from each pair's footprint.

### Verified Celsius summaries from Navya's products

These integration summaries are recomputed on the canonical in-AOI mask from the frozen Celsius rasters. They do not replace Navya's independently authored methods or imply harmonisation of her legacy regression tables.

'''
    md+=md_table(['Year','Valid pixels','Mean °C','Median °C','Minimum °C','Maximum °C'],[[r['year'],f'{r["valid_pixels"]:,}',*[f'{r[k]:.3f}' for k in ('mean_c','median_c','minimum_c','maximum_c')]] for r in temperatures])
    md+='''
### Annual heat and scale sensitivity

All 12,211 cells at 300 m and all 3080 cells at 600 m are coverage-eligible and tested in every year; no islands or undefined results occur in these full-study runs. Tested eligible area is 1082.4363 km² at both scales. Small missing-LST pixel counts (38, 34, 0, 0, 15) still remain excluded from means.

'''+annual_table
    md+=f'''
Primary 300 m persistence is 970 cells / {footprint['persistent_300_area_km2']:.4f} km²; 600 m persistence is 137 cells / {footprint['persistent_600_area_km2']:.4f} km². Their common persistent overlap is {footprint['overlap_persistent_common_area_km2']:.4f} km², and {footprint['different_persistence_common_area_km2']:.4f} km² has different persistence labels on an identical definitive source-pixel footprint. Thus the scale difference here is not caused by different excluded area.

With B4999, persistence is 1162 cells / {higher['persistent_300_area_km2']:.4f} km² at 300 m and 188 cells / {higher['persistent_600_area_km2']:.4f} km² at 600 m. The B999 p floor is .001; B4999 lowers it to .0002. The 300 m persistence labels change in 204 cells between B values. These are material scale/permutation sensitivities; no claim of stable boundaries or selective promotion of significant cells is made.

### Endpoint transitions inside and outside persistent cells

'''+groups_table
    md+=f'''
At 300 m, vegetation→built-up inside persistent cells counts **{int(example['n_pixels']):,} pixels / {float(example['area_km2']):.4f} km²**. This is **{100*float(example['within_group_fraction']):.4f}% of the persistent group's valid comparison area**, but **{100*float(example['share_of_transition_across_definitive_groups']):.4f}% of that transition's total definitive-footprint area**. The two percentages answer different questions.

Inside plus outside counts reconcile with independently recomputed, restricted Phase 2 counts. In these data every thermal cell is definitive, so the synthesis footprint equals the unrestricted 2005–2025 endpoint-valid footprint. Three missing endpoint pixels (0.0027 km²) are excluded: two from the 300 m persistent group and one from the nonpersistent group. No pixel is assigned outside merely because persistence is unknown. Complete 16-combination tables exist for each group, both scales and both B values, including zero-count transitions.

## Classification, temperature and inference uncertainty

'''
    md+=md_table(['Year','Published RF test OA','Test support: agriculture/barren','Test support: water'],[[year,
        next(r['oa'] for r in rf if int(r['year'])==year),
        next(r['support'] for r in read_csv(root/'results/lulc/metrics.csv') if r['model']=='RF' and int(r['year'])==year and r['class_id']=='3'),
        next(r['support'] for r in read_csv(root/'results/lulc/metrics.csv') if r['model']=='RF' and int(r['year'])==year and r['class_id']=='4')] for year in (2005,2010,2015,2020,2025)])
    md+='''
Each annual test set has only 20 observations. Spectral-threshold Landsat labels are not independent external validation; weak/absent class support limits confidence in apparent conversion, including large built-up losses. No unsupported confidence intervals or error-corrected areas are inferred.

These are clear-sky daytime land-surface temperatures, not air temperatures. Cloud sampling, sensor differences, acquisition counts and separate producer seasons constrain cross-year interpretation. Celsius units are supported by the declared contract, derivation and actual values; absent embedded asset properties do not establish independent calibration or exact historical execution.

Navya's legacy cell tables use 1,202,711 eligible pixels versus the canonical 1,202,707, with 46 boundary differences per year. Her producer regression/class summaries remain attributed and available for review, but are not silently treated as harmonised to this mask or used in synthesis. Formal producer/consumer agreement and independent review are pending. Pulkit's original plan/source-links ZIP was unavailable. No causal explanation, final submission approval or independent peer review is invented.

## Validation and actual isolated reproduction

All 16 transition entries, areas, marginals, gain/loss identities and group denominators reconcile. Scalar counting independently checks synthesis. The 600 m cells partition eligible source centres once, have unique resolution-aware IDs and no area overlap. Raw-pixel means/Kelvin, Queen/self, actual simulation p-values, independent SciPy BH and persistence records are checked. Spatial/CSV outputs reopen with correct geometry, fields and null treatment. There are 130 passing Python tests plus the existing JavaScript checks. The isolated checkout below ran the 128 tests present at its recorded commit; two additional provenance/alignment checks pass in the final suite.

'''
    md+=f'''A temporary clone at commit `{reproduction['isolated_commit']}` created a fresh virtual environment and installed the pinned 70-package release environment. Source status was clean before and after. Ten manifest-bound real consumer TIFFs and their sidecars were transferred by exact hash; no credentials or cloud exports were copied/rerun. The full grid was actually regenerated, the real 2015–2020 transition pilot recomputed and independently checked, and the real 2020 hotspot pilot recomputed. All 2000 hotspot-pilot cells and their means/z/p/q/flags matched the reference within documented tolerance; the transition counts/areas matched. Frozen verified five-year annual statistics were reused to recompute persistence and synthesis; full five-year annual Gi* was not rerun in this isolated step. Actual records are in `results/change/phase4/reproduction/v1/`.

## Conclusions and review state

The implementation supplies reconciled mapped transitions, real annual heat inference, persistence and pixel-exact association tables, with area-based scale and permutation checks. Persistent area is appreciably smaller at 600 m on the same eligible footprint. That sensitivity and classification uncertainty preclude a strong causal urban-growth narrative. The technical package is review-ready; source provenance, classification interpretation, boundary-mask agreement and independent team review remain open before submission approval.

## Attributed source contributions and reproduction appendix

'''
    md+=md_table(['Author / role','Preserved source section'],[[label,str(p.relative_to(root))] for label,p in zip(['Dayal Gupta — imagery/grid/QA','Parth Malhotra — labels/classification','Navya Sharma — thermal/indices','Pulkit workstream implemented by Dayal — Phases 1–3','Pulkit workstream implemented by Dayal — Phase 4'],source_sections)])
    md+='''
Original sections are preserved as the attributed contribution record, including historical milestone notes. Current verified release status, mask distinctions and caveats above govern this integrated draft. The figure atlas reuses verified source data and consistent class colours, with shared 20–55°C display limits and no temperature clipping. Editable SVGs, layout JSON and Python sources accompany 300-dpi exports. Scale bars, CRS, source versions, seasons and missing-data indications are retained.

```bash
python -m pip install -r analysis/change/requirements-release.txt
python -m analysis.change.phase4 validate --output results/change/phase4/final/v1
python -m analysis.change.reproduce_phase4 run --commit RECORDED_COMMIT --output /absolute/new/reproduction
python -m analysis.change.build_phase4_figures --output /absolute/new/maps
python -m analysis.change.build_phase4_report --figures maps/phase4/v1 --output /absolute/new/report
```

Set GIS_DATA_DIR to the transferred, manifest-bound consumer data directory. Existing output paths are protected. The release inventory identifies the exact producing commits and data hashes. Real reproduction records specify the actual committed revision rather than a guessed release tag. Tagging/publication remains a separate reviewed step.

## References

- USGS Landsat Collection 2 quality assessment: https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands
- Earth Engine Landsat 5 Collection 2 L2: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LT05_C02_T1_L2
- Earth Engine Landsat 8 Collection 2 L2: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2
- Earth Engine Landsat 9 Collection 2 L2: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2
- PySAL G_Local API and installed implementation: https://pysal.org/esda/stable/generated/esda.G_Local.html
- libpysal Queen API: https://pysal.org/libpysal/stable/generated/libpysal.weights.Queen.html
- SciPy BH verification API: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.false_discovery_control.html
- Project source records: config/, manifests/, results/change/phase1–phase4/, results/prep/, results/lulc/, results/thermal/.

## Figure atlas

The following maps and figures carry their own legends, source versions, units, spatial/season context and coverage notes. Detailed per-cell/per-transition values remain in the versioned CSVs/GeoPackages.

'''
    manifest=json.loads((figures/'figure_manifest.json').read_text())
    for item in manifest['figures']:
        path=figures/(item['id']+'.png'); md+=f'![{item["title"]}]({os.path.relpath(path,output)})\n\n'
    return md,source_sections


def pdf_report(markdown,pdf_path):
    fonts=Path(matplotlib.get_data_path())/'fonts/ttf'
    for name,file in [('Body','DejaVuSans.ttf'),('Body-Bold','DejaVuSans-Bold.ttf'),('Body-Oblique','DejaVuSans-Oblique.ttf'),('Mono','DejaVuSansMono.ttf')]: pdfmetrics.registerFont(TTFont(name,str(fonts/file)))
    pdfmetrics.registerFontFamily('Body',normal='Body',bold='Body-Bold',italic='Body-Oblique',boldItalic='Body-Bold')
    styles={
        'body':ParagraphStyle('body',fontName='Body',fontSize=9.2,leading=13.4,spaceAfter=7,splitLongWords=True,allowWidows=False,allowOrphans=False),
        'h1':ParagraphStyle('h1',fontName='Body-Bold',fontSize=20,leading=25,spaceAfter=16,spaceBefore=8,keepWithNext=True),
        'h2':ParagraphStyle('h2',fontName='Body-Bold',fontSize=13.5,leading=17,spaceAfter=8,spaceBefore=13,keepWithNext=True),
        'h3':ParagraphStyle('h3',fontName='Body-Bold',fontSize=11,leading=14,spaceAfter=6,spaceBefore=9,keepWithNext=True),
        'cell':ParagraphStyle('cell',fontName='Body',fontSize=8,leading=10.5,spaceAfter=0,splitLongWords=True),
        'code':ParagraphStyle('code',fontName='Mono',fontSize=7.3,leading=10,spaceAfter=8,leftIndent=8,splitLongWords=True),
        'caption':ParagraphStyle('caption',fontName='Body',fontSize=8,leading=10,spaceBefore=4)}
    normal=A4; wide=landscape(A3)
    def page(canvas,doc):
        width,height=doc.pageTemplate.pagesize; canvas.saveState(); canvas.setFont('Body',7); canvas.setFillColor(colors.HexColor('#555555'))
        canvas.drawString(38,height-24,'Electronic City–Anekal | Integrated technical review draft | Dayal takeover of Pulkit workstream')
        canvas.drawRightString(width-38,22,f'{doc.page}'); canvas.restoreState()
    doc=BaseDocTemplate(str(pdf_path),pagesize=normal,title='Electronic City-Anekal: integrated land-cover and heat analysis',author='Dayal Gupta; original team contributions attributed',leftMargin=42,rightMargin=42,topMargin=42,bottomMargin=42)
    doc.addPageTemplates([PageTemplate(id='normal',pagesize=normal,frames=[Frame(42,42,normal[0]-84,normal[1]-84,id='text')],onPage=page),
                          PageTemplate(id='figure',pagesize=wide,frames=[Frame(35,35,wide[0]-70,wide[1]-70,id='atlas')],onPage=page)])
    def inline(value):
        value=escape(value)
        value=re.sub(r'\*\*(.*?)\*\*',r'<b>\1</b>',value)
        value=re.sub(r'`([^`]+)`',r'<font name="Mono">\1</font>',value)
        return value
    story=[]; lines=markdown.read_text().splitlines(); index=0; layout='normal'
    while index<len(lines):
        line=lines[index].strip()
        if not line: index+=1; continue
        image=re.fullmatch(r'!\[(.*?)\]\((.*?)\)',line)
        if image:
            if layout!='figure': story.append(NextPageTemplate('figure')); layout='figure'
            story.append(PageBreak()); path=(markdown.parent/image.group(2)).resolve(); im=PILImage.open(path); w,h=im.size
            ratio=min(1100/w,680/h); story.append(Image(str(path),width=w*ratio,height=h*ratio))
            story.append(Paragraph(inline(f'Editable SVG and 300-dpi PNG: maps/phase4/v1/{path.stem}'),styles['caption'])); index+=1; continue
        if line.startswith('```'):
            block=[]; index+=1
            while index<len(lines) and not lines[index].startswith('```'): block.extend(textwrap.wrap(lines[index],95,replace_whitespace=False,drop_whitespace=False) or [' ']); index+=1
            story.append(Paragraph('<br/>'.join(escape(x) for x in block),styles['code'])); index+=1; continue
        if line.startswith('|'):
            table=[]
            while index<len(lines) and lines[index].strip().startswith('|'):
                cells=[c.strip() for c in lines[index].strip().strip('|').split('|')]
                if not all(re.fullmatch(r'[-: ]+',c) for c in cells): table.append(cells)
                index+=1
            widths=[(normal[0]-96)/len(table[0])]*len(table[0])
            values=[[Paragraph(('<b>'+inline(c)+'</b>') if n==0 else inline(c),styles['cell']) for c in row] for n,row in enumerate(table)]
            t=Table(values,colWidths=widths,repeatRows=1,hAlign='LEFT',splitByRow=0); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#dfe9ef')),('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),.25,colors.HexColor('#c5c5c5')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)])); story.extend([t,Spacer(1,9)]); continue
        if line.startswith('#'):
            count=len(line)-len(line.lstrip('#')); story.append(Paragraph(inline(line.lstrip('#').strip()),styles['h1' if count==1 else 'h2' if count==2 else 'h3'])); index+=1; continue
        if line.startswith('- '):
            story.append(Paragraph(inline(line[2:]),styles['body'],bulletText='-')); index+=1; continue
        paragraph=[line]; index+=1
        while index<len(lines) and lines[index].strip() and not lines[index].lstrip().startswith(('#','|','```','![','- ')):
            paragraph.append(lines[index].strip()); index+=1
        story.append(Paragraph(inline(' '.join(paragraph)),styles['body']))
    doc.build(story)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--figures',type=Path,required=True); p.add_argument('--output',type=Path,required=True); args=p.parse_args()
    if args.output.exists(): raise FileExistsError(args.output)
    args.output.mkdir(parents=True)
    markdown,sections=content(args.root,args.output,args.figures)
    path=args.output/'integrated_report.md'; path.write_text(markdown)
    pdf_report(path,args.output/'integrated_report.pdf')
    script=Path(__file__); blob=subprocess.run(['git','show','HEAD:analysis/change/build_phase4_report.py'],cwd=args.root,capture_output=True)
    committed=not blob.returncode and hashlib.sha256(blob.stdout).hexdigest()==fingerprint(script)
    manifest=dict(created_at_utc=datetime.now(timezone.utc).isoformat(),status='integrated technical review draft; independent approval pending',
                  producing_builder_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=args.root,text=True).strip() if committed else None,
                  builder_sha256=fingerprint(script),source_section_sha256={str(s.relative_to(args.root)):fingerprint(s) for s in sections},
                  figure_manifest_sha256=fingerprint(args.figures/'figure_manifest.json'),
                  output_sha256={p.name:fingerprint(p) for p in args.output.iterdir() if p.is_file()})
    (args.output/'report_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(dict(output=str(args.output.resolve()),pdf=str((args.output/'integrated_report.pdf').resolve()))))


if __name__=='__main__': main()
