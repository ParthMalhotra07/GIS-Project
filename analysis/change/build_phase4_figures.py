"""Editable SVG and 300-dpi scientific map exports from verified GIS outputs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import textwrap

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection,LineCollection
from matplotlib.colors import ListedColormap,BoundaryNorm,Normalize,PowerNorm
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter,MaxNLocator
import numpy as np
import rasterio

from .grid import ROOT,load_contract,eligible_pixels,projected_aoi,fingerprint
from .hotspot_validation import annual_rows
from .phase4 import read_features
from .transitions import read_csv


class Figures:
    def __init__(self,root,output):
        self.root=Path(root); self.output=Path(output); self.output.mkdir(parents=True,exist_ok=True)
        self.grid,self.aoi,_=load_contract(root); self.mask=eligible_pixels(self.grid,self.aoi)
        self.outline=np.asarray(projected_aoi(self.grid,self.aoi).exterior.coords)
        self.layout=json.loads((self.root/'maps/layouts/phase4.json').read_text())
        plt.rcParams.update({'font.family':self.layout['font'],'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none'})
        self.p4=self.root/'results/change/phase4/final/v1'; self.p3=self.root/'results/change/phase3/final/v1'
        self.p2=self.root/'results/change/phase2/final/v1'; self.years=(2005,2010,2015,2020,2025)
        self.features={300:read_features(self.root/'analysis/change/cells.gpkg'),600:read_features(self.p4/'scale600/cells.gpkg')}
        self.polys={s:[f['geometry']['coordinates'][0] for f in features] for s,features in self.features.items()}
        self.classes=read_csv(self.root/'config/classes.csv'); self.class_colors=[r['color_hex'] for r in self.classes]
        self.class_names=['Built-up','Vegetation','Agriculture / barren','Water']; self.short=['Built','Veg','Ag/bare','Water']
        self.extent=(self.grid.affine.c,self.grid.affine.c+self.grid.width*30,self.grid.affine.f-self.grid.height*30,self.grid.affine.f)
        self.items=[]
        from .lulc_inputs import resolve_inputs
        from .thermal_inputs import resolve_temperatures
        _,_,config=load_contract(root); data_dir=Path(os.getenv('GIS_DATA_DIR',self.root/'GIS_DATA_DIR'))
        self.lulc_sources,_=resolve_inputs(self.root,data_dir,self.grid,config,'aligned_v4',False)
        self.thermal_sources,_=resolve_temperatures(self.root,data_dir,self.grid,'final',False)

    def map_axes(self,ax,title):
        west,east,south,north=self.extent
        ax.set_xlim(west,east); ax.set_ylim(south,north); ax.set_aspect('equal'); ax.set_title(title,fontweight='bold',fontsize=12)
        ax.plot(self.outline[:,0],self.outline[:,1],color=self.layout['aoi_outline'],linewidth=.7)
        ax.xaxis.set_major_formatter(FuncFormatter(lambda x,p:f'{x/1000:.0f}')); ax.yaxis.set_major_formatter(FuncFormatter(lambda y,p:f'{y/1000:.0f}'))
        ax.xaxis.set_major_locator(MaxNLocator(4)); ax.yaxis.set_major_locator(MaxNLocator(4))
        ax.tick_params(labelsize=8); ax.set_xlabel('Easting (km)',fontsize=8); ax.set_ylabel('Northing (km)',fontsize=8)
        x=west+.06*(east-west); y=south+.045*(north-south); length=self.layout['scale_bar_metres']
        ax.plot([x,x+length],[y,y],color='black',linewidth=2)
        ax.text(x+length/2,y+380,'5 km',ha='center',fontsize=7,bbox=dict(facecolor='white',edgecolor='none',alpha=.85,pad=1))
        ax.annotate('N',xy=(.94,.95),xytext=(.94,.82),xycoords='axes fraction',textcoords='axes fraction',ha='center',fontsize=9,
                    arrowprops=dict(arrowstyle='-|>',color='black',linewidth=1))

    def finish(self,fig,name,title,caption,sources):
        fig.suptitle(title,fontsize=18,fontweight='bold',y=.98)
        footer='EPSG:32643 | AOI dayal-bbox-v1 | '+caption
        fig.text(.035,.022,textwrap.fill(footer,155),fontsize=8,va='bottom',ha='left')
        fig.canvas.draw()
        fig.tight_layout(rect=(.015,getattr(fig,'_extra_bottom',.10),.985,.93),h_pad=3.2,w_pad=2.2)
        files={}
        for suffix in ('png','svg'):
            path=self.output/f'{name}.{suffix}'; fig.savefig(path,dpi=self.layout['figure_dpi'],facecolor='white')
            files[suffix]=dict(path=str(path.resolve()),sha256=fingerprint(path))
        plt.close(fig)
        self.items.append(dict(id=name,title=title,caption=footer,files=files,
                               sources={str(p.relative_to(self.root)):fingerprint(p) for p in map(Path,sources)}))

    def study(self):
        fig,axes=plt.subplots(1,2,figsize=(13,7))
        for ax,size in zip(axes,(300,600)):
            ax.add_collection(LineCollection(self.polys[size],colors='#3893b5',linewidths=.18 if size==300 else .3))
            self.map_axes(ax,f'{size} m canonical grid')
        self.finish(fig,'01_study_grid','Study area and exact source-aligned analysis grids',
            'WGS84 AOI 77.55-77.85 E, 12.65-12.95 N; 30 m source origin (776640,1433340). Full squares define adjacency; eligible source centres define area. 300 m grid V1 and 600 m V1.',
            [self.root/'analysis/change/cells.gpkg',self.p4/'scale600/cells.gpkg',self.root/'config/aoi.geojson'])

    def lulc(self):
        refs=json.loads((self.p2/'run.json').read_text())['input_references']
        cmap=ListedColormap(self.class_colors); cmap.set_bad(self.layout['missing_color']); norm=BoundaryNorm([.5,1.5,2.5,3.5,4.5],4)
        fig,axes=plt.subplots(2,3,figsize=(14,10))
        for ax,year in zip(axes.flat,self.years):
            with rasterio.open(self.lulc_sources[year]) as src: values=src.read(1); valid=(src.read_masks(1)>0)&np.isin(values,[1,2,3,4])&self.mask
            ax.imshow(np.ma.array(values,mask=~valid),origin='upper',extent=self.extent,cmap=cmap,norm=norm,interpolation='nearest')
            self.map_axes(ax,str(year))
        axes.flat[5].axis('off'); axes.flat[5].legend([Patch(color=c) for c in self.class_colors]+[Patch(color=self.layout['missing_color'])],self.class_names+['Missing / outside study'],loc='center',frameon=False,fontsize=12)
        self.finish(fig,'02_land_cover','Five target-year land-cover maps',
            'Source: Parth final/aligned_v4. Year-specific valid classes; 0/masks excluded. Season/execution not embedded; original code uses Jan-Apr (owner confirmation pending). Class errors and weak water/agriculture support remain.',
            [self.p2/'run.json',self.root/'config/classes.csv'])

    def trends(self):
        rows=[r for r in read_csv(self.p2/'class_area.csv') if r['mask_basis']=='all_years_common']
        values=np.array([[float(next(r['area_km2'] for r in rows if int(r['year'])==year and int(r['class_id'])==c)) for year in self.years] for c in (1,2,3,4)])
        fig,axes=plt.subplots(1,2,figsize=(14,6))
        axes[0].stackplot(self.years,*values,colors=self.class_colors,labels=self.class_names,alpha=.9); axes[0].legend(loc='upper right',fontsize=9)
        axes[0].set_title('Class composition, identical valid footprint'); axes[0].set_ylabel('Mapped area (km²)')
        axes[1].plot(self.years,values[0],color=self.class_colors[0],marker='o',linewidth=2)
        for x,y in zip(self.years,values[0]): axes[1].annotate(f'{y:.2f}',(x,y),xytext=(0,8),textcoords='offset points',ha='center',fontsize=9)
        axes[1].set_title('Mapped built-up area'); axes[1].set_ylabel('Mapped area (km²)'); axes[1].margins(y=.15)
        for ax in axes: ax.set_xticks(self.years); ax.grid(alpha=.2)
        self.finish(fig,'03_class_area_trends','Class areas on the all-years-common LULC footprint',
            '1,202,699 eligible valid-class source pixels = 1082.4291 km² in every year. Parth aligned_v4; mapped changes inherit classification error. Target-year points are connected for display; no annual interpolation was analysed.',[self.p2/'class_area.csv'])

    def matrices(self):
        rows=read_csv(self.p2/'transitions.csv'); pairs=[(2005,2010),(2010,2015),(2015,2020),(2020,2025),(2005,2025)]
        matrices=[np.array([float(r['area_km2']) for r in rows if (int(r['y0']),int(r['y1']))==pair]).reshape(4,4) for pair in pairs]
        norm=PowerNorm(.5,vmin=0,vmax=max(m.max() for m in matrices)); fig,axes=plt.subplots(2,3,figsize=(14,9))
        for ax,pair,matrix in zip(axes.flat,pairs,matrices):
            image=ax.imshow(matrix,cmap='Blues',norm=norm); ax.set_title(f'{pair[0]} → {pair[1]}',fontweight='bold')
            ax.set_xticks(range(4),self.short,rotation=25); ax.set_yticks(range(4),self.short); ax.set_xlabel('Ending class'); ax.set_ylabel('Starting class')
            for i in range(4):
                for j in range(4): ax.text(j,i,f'{matrix[i,j]:.2f}',ha='center',va='center',fontsize=9,color='white' if norm(matrix[i,j])>.6 else 'black')
        axes.flat[5].axis('off'); cax=axes.flat[5].inset_axes([.15,.25,.75,.1]); fig.colorbar(image,cax=cax,orientation='horizontal',ticks=[0,50,200,400],label='Mapped area (km²)\nSquare-root colour scale')
        self.finish(fig,'04_transition_matrices','Mapped land-cover transition matrices',
            'Parth aligned_v4; each matrix uses its own endpoint-valid footprint (areas reconcile to Phase 2). All 16 combinations included, rows=start / columns=end. Values rounded to 0.01 km²; underlying integer counts are exact. Source season provenance pending.',[self.p2/'transitions.csv'])

    def builtup(self):
        rows=read_csv(self.p2/'builtup_change.csv'); labels=[f'{r["y0"]}\n{r["y1"]}' for r in rows]; x=np.arange(5)
        fig,axes=plt.subplots(1,2,figsize=(14,6))
        axes[0].bar(x,[float(r['gross_gain_km2']) for r in rows],color='#b2182b',label='Gross gain')
        axes[0].bar(x,[-float(r['gross_loss_km2']) for r in rows],color='#2166ac',label='Gross loss (plotted negative)')
        axes[0].axhline(0,color='black',linewidth=.7); axes[0].legend(); axes[0].set_ylabel('Mapped built-up transition area (km²)'); axes[0].set_title('Gains and losses on each pairwise footprint')
        values=[float(r['annual_net_change_km2']) for r in rows]; axes[1].bar(x,values,color=['#b2182b' if v>0 else '#2166ac' for v in values]); axes[1].axhline(0,color='black',linewidth=.7)
        axes[1].set_ylabel('Net mapped area / elapsed years (km²/year)'); axes[1].set_title('Annual net mapped change (not percent/year)')
        for ax in axes: ax.set_xticks(x,labels); ax.set_xlabel('Comparison start / end year'); ax.grid(axis='y',alpha=.2)
        self.finish(fig,'05_builtup_change','Mapped built-up change and elapsed-year rates',
            'Parth aligned_v4; pairwise-valid footprints, not the all-years-common trend footprint. Large mapped losses require classification/source review and are not established real-world urban decline. AOI centre mask; source season provenance pending.',[self.p2/'builtup_change.csv'])

    def temperatures(self):
        refs=json.loads((self.p3/'run.json').read_text())['input_references']; fig,axes=plt.subplots(2,3,figsize=(14,10))
        cmap=plt.get_cmap('inferno').copy(); cmap.set_bad(self.layout['missing_color']); norm=Normalize(20,55); clipped=0
        for ax,year in zip(axes.flat,self.years):
            with rasterio.open(self.thermal_sources[year]) as src:
                band=src.descriptions.index('lst_c')+1; values=src.read(band); valid=(src.read_masks(band)>0)&np.isfinite(values)&(values!=-9999)&self.mask
            clipped+=int((valid&((values<20)|(values>55))).sum())
            image=ax.imshow(np.ma.array(values,mask=~valid),extent=self.extent,origin='upper',cmap=cmap,norm=norm,interpolation='nearest'); self.map_axes(ax,str(year))
        axes.flat[5].axis('off'); cax=axes.flat[5].inset_axes([.15,.25,.72,.08]); fig.colorbar(image,cax=cax,orientation='horizontal',label='Daytime land-surface temperature (°C)')
        axes.flat[5].text(.15,.55,'Common scale: 20–55°C\nGrey: missing or outside study\nNot air temperature',transform=axes.flat[5].transAxes,fontsize=12)
        if clipped: raise ValueError('Unexpected temperature clipping; revise shared display limits')
        self.finish(fig,'06_surface_temperature','Clear-sky daytime surface temperature: one common scale',
            'Navya env final (EE thermal/final/v1), Jan-Apr composites; 2025 Landsat 9 only. Original named lst_c, °C; source masks/-9999/nonfinite excluded. No values clipped at 20–55°C. Gi* uses separately aggregated eligible cell means converted to Kelvin.',[self.p3/'run.json',self.root/'maps/layouts/phase4.json'])

    def hotspots(self):
        rows=annual_rows(self.p3/'annual_cells.csv'); fig,axes=plt.subplots(2,3,figsize=(14,10))
        for ax,year in zip(axes.flat,self.years):
            lookup={r['cell_id']:r for r in rows if r['year']==year}
            colors=[self.layout['hot_color'] if lookup[f['properties']['cell_id']]['hot'] is True else self.layout['tested_nonhot_color'] if lookup[f['properties']['cell_id']]['hot'] is False else self.layout['untested_color'] for f in self.features[300]]
            ax.add_collection(PolyCollection(self.polys[300],facecolors=colors,edgecolors='none')); self.map_axes(ax,str(year))
        axes.flat[5].axis('off'); axes.flat[5].legend([Patch(color=self.layout[k]) for k in ['hot_color','tested_nonhot_color','untested_color']],['Significant heat hotspot','Tested non-hotspot','Ineligible / untested'],loc='center',frameon=False,fontsize=12)
        self.finish(fig,'07_annual_hotspots','Annual 300 m heat hotspots: primary inference',
            'Navya final LST; Jan-Apr. Binary Queen Gi*, Kelvin means, B999, seed42, analytical z>0 and annual BH q<=.05. All 12,211 cells tested each year; no cell exclusions. Source-pixel AOI coverage >=.5. Canonical squares retained; permutation sensitivity is material.',[self.p3/'annual_cells.csv'])

    def persistent(self):
        dirs={300:self.p3,600:self.p4/'scale600/b999'}; compare=json.loads((self.p4/'common_footprint_b999.json').read_text()); fig,axes=plt.subplots(1,2,figsize=(13,7))
        for ax,size in zip(axes,(300,600)):
            lookup={r['cell_id']:r for r in read_csv(dirs[size]/'persistence.csv')}
            colors=[self.layout['hot_color'] if lookup[f['properties']['cell_id']]['persistent']=='True' else self.layout['tested_nonhot_color'] if lookup[f['properties']['cell_id']]['persistent']=='False' else self.layout['untested_color'] for f in self.features[size]]
            ax.add_collection(PolyCollection(self.polys[size],facecolors=colors,edgecolors='none'))
            self.map_axes(ax,f'{size} m: {compare[f"persistent_{size}_area_km2"]:.2f} km² persistent')
        fig._extra_bottom=.20
        fig.legend([Patch(color=self.layout[k]) for k in ['hot_color','tested_nonhot_color','untested_color']],['Persistent (>=3/5 hot)','Definitively nonpersistent','Undefined five-year result'],loc='lower center',bbox_to_anchor=(.5,.09),ncol=3,fontsize=9,frameon=False)
        self.finish(fig,'08_persistence_scales','Five-year persistent heat patterns at two spatial scales',
            '2005/2010/2015/2020/2025; B999, seed42, Navya final Jan-Apr LST. Require five eligible AND tested years before classification. Area counts in-AOI source centres, not whole square area. Both scales share 1082.4363 km² of definitive thermal footprint; no undefined cells.',[self.p3/'persistence.csv',self.p4/'scale600/b999/persistence.csv',self.p4/'common_footprint_b999.json'])

    def synthesis(self):
        directory=self.p4/'synthesis/300m_b999'; rows=read_csv(directory/'hotspot_transitions.csv'); built=read_csv(directory/'builtup_by_persistence.csv'); fig,axes=plt.subplots(2,2,figsize=(14,11))
        for ax,group in zip(axes.flat[:2],('persistent','nonpersistent')):
            subset=[r for r in rows if r['group']==group]; values=np.array([float(r['within_group_fraction'])*100 if r['within_group_fraction'] else np.nan for r in subset]).reshape(4,4)
            image=ax.imshow(values,cmap='YlOrRd',vmin=0,vmax=100); ax.set_title(f'{group.title()}: % of its own valid area')
            self.matrix_labels(ax,values)
        subset=[r for r in rows if r['group']=='persistent']; values=np.array([float(r['share_of_transition_across_definitive_groups'])*100 if r['share_of_transition_across_definitive_groups'] else np.nan for r in subset]).reshape(4,4)
        axes[1,0].imshow(np.ma.masked_invalid(values),cmap='Purples',vmin=0,vmax=100); axes[1,0].set_title('% of each transition located inside persistent cells'); self.matrix_labels(axes[1,0],values)
        ax=axes[1,1]; x=np.arange(2)
        for dx,key,label,color in [(-.25,'gross_gain_km2','Gain','#b2182b'),(0,'gross_loss_km2','Loss','#2166ac'),(.25,'net_change_km2','Net','#444444')]: ax.bar(x+dx,[float(r[key]) for r in built],width=.23,label=label,color=color)
        ax.set_xticks(x,[r['group'] for r in built]); ax.set_ylabel('Mapped built-up area (km²)'); ax.set_title('Built-up changes: groups have different valid areas'); ax.legend(fontsize=8); ax.axhline(0,color='black',linewidth=.5)
        for pos,r in enumerate(built): ax.text(pos,ax.get_ylim()[1]*.85,f'{float(r["comparison_area_km2"]):.2f} km²\nvalid group area',ha='center',fontsize=8)
        self.finish(fig,'09_hotspot_transition_comparison','2005–2025 transitions and definitive persistent heat cells',
            '300 m B999 persistence, Navya Jan-Apr LST; Parth aligned_v4 LULC season provenance pending. Top: transition/group-valid area (%). Lower left: inside transition/(inside+outside same transition) (%), NA for zero total. Endpoint nodata and undefined persistence excluded; no causal inference.',[directory/'hotspot_transitions.csv',directory/'builtup_by_persistence.csv'])

    def matrix_labels(self,ax,values):
        ax.set_xticks(range(4),self.short,rotation=20); ax.set_yticks(range(4),self.short); ax.set_xlabel('Ending class'); ax.set_ylabel('Starting class')
        for i in range(4):
            for j in range(4): ax.text(j,i,'NA' if not np.isfinite(values[i,j]) else f'{values[i,j]:.1f}',ha='center',va='center',fontsize=9,color='white' if np.isfinite(values[i,j]) and values[i,j]>55 else 'black')

    def sensitivity(self):
        fig,axes=plt.subplots(1,2,figsize=(14,6)); allrows={B:read_csv(self.p4/f'scale_comparison_b{B}.csv') for B in (999,4999)}
        for B in (999,4999):
            for size,color in ((300,'#b2182b'),(600,'#2166ac')):
                rows=[r for r in allrows[B] if int(r['scale_m'])==size]; axes[0].plot(self.years,[float(r['significant_hot_eligible_area_km2']) for r in rows],marker='o',color=color,linestyle='-' if B==999 else '--',label=f'{size} m, B={B}')
        axes[0].set_xticks(self.years); axes[0].set_ylabel('Significant-hotspot eligible area (km²)'); axes[0].legend(fontsize=9); axes[0].set_title('Annual hotspot area (cell counts are not comparable)')
        for dx,B,color in [(-.18,999,'#444444'),(.18,4999,'#aaaaaa')]:
            data=json.loads((self.p4/f'common_footprint_b{B}.json').read_text()); axes[1].bar(np.arange(2)+dx,[data[f'persistent_{size}_area_km2'] for size in (300,600)],width=.34,label=f'B={B}',color=color)
        axes[1].set_xticks([0,1],['300 m','600 m']); axes[1].set_ylabel('Persistent eligible area (km²)'); axes[1].legend(); axes[1].set_title('Five-year persistence: scale and permutation sensitivity')
        for ax in axes: ax.grid(axis='y',alpha=.2)
        self.finish(fig,'10_scale_and_permutation_sensitivity','Heat-pattern sensitivity: compare areas on a shared footprint',
            'Eligible/tested area = 1082.4363 km² at each scale and year; identical common definitive source-pixel footprint. Native-source temperatures recomputed for 600 m (20x20), same Kelvin/BH/seed definitions. B999 primary; B4999 separately predeclared. Results are sensitive to both choices.',[self.p4/'scale_comparison_b999.csv',self.p4/'scale_comparison_b4999.csv',self.p4/'common_footprint_b999.json',self.p4/'common_footprint_b4999.json'])

    def coverage(self):
        rows=read_csv(self.root/'results/change/phase3/review/v1/coverage_summary.csv'); fig,axes=plt.subplots(1,2,figsize=(14,6))
        values=[int(r['excluded_lst_pixels']) for r in rows]; axes[0].bar(self.years,values,width=2,color='#595959')
        for year,value in zip(self.years,values): axes[0].text(year,value+1,str(value),ha='center')
        axes[0].set_xticks(self.years); axes[0].set_ylabel('Missing/invalid eligible LST source pixels'); axes[0].set_ylim(0,45); axes[0].set_title('Source-pixel thermal gaps remain excluded from means')
        footprint=read_csv(self.p4/'synthesis/300m_b999/footprint.csv'); missing=[r for r in footprint if r['category'] not in ('eligible','persistent','nonpersistent')]
        axes[1].axis('off'); text=['Synthesis exclusions (endpoint first):']+[f'{r["category"].replace("_"," ")}: {int(r["n_pixels"]):,} pixels / {float(r["area_km2"]):.4f} km²' for r in missing]
        text+=['','Coverage-eligible/tested area: 1082.4363 km²','No excluded cells at either scale in any year.','Missing persistence never becomes outside.']
        axes[1].text(.02,.92,'\n'.join(text),transform=axes[1].transAxes,va='top',fontsize=11,linespacing=1.7)
        self.finish(fig,'11_coverage_and_exclusions','Coverage and exclusions: pixels, cells and comparison footprint',
            'AOI pixel centres, 900 m² each; Navya final LST Jan-Apr, Parth aligned_v4 endpoints 2005/2025. Thermal cell threshold >=50% of eligible centres; small pixel gaps do not necessarily exclude a cell. Group comparisons exclude missing endpoints first, then incomplete/undefined persistence.',[self.root/'results/change/phase3/review/v1/coverage_summary.csv',self.p4/'synthesis/300m_b999/footprint.csv'])

    def build(self):
        for method in (self.study,self.lulc,self.trends,self.matrices,self.builtup,self.temperatures,self.hotspots,self.persistent,self.synthesis,self.sensitivity,self.coverage): method()
        manifest=dict(producing_code_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=self.root,text=True).strip(),
                      builder_sha256=fingerprint(Path(__file__)),layout_sha256=fingerprint(self.root/'maps/layouts/phase4.json'),
                      dpi=300,editable_sources='SVG text + maps/layouts/phase4.json + analysis/change/build_phase4_figures.py; original verified rasters remain immutable',figures=self.items)
        (self.output/'figure_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        print(json.dumps(dict(output=str(self.output.resolve()),figures=len(self.items))))


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=ROOT); p.add_argument('--output',type=Path,required=True); args=p.parse_args()
    if args.output.exists(): raise FileExistsError(args.output)
    Figures(args.root,args.output).build()


if __name__=='__main__': main()
