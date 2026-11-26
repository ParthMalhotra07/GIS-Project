"""Render real reopened pilot TIFFs; no generated imagery or gap filling."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer

from .pilot import ROOT, RESULTS, contract


def main():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-dir',default=str(ROOT/'GIS_DATA_DIR'))
    args=p.parse_args()
    run=json.loads((RESULTS/'run.json').read_text())
    directory=Path(args.data_dir)/'pilot'/run['version']
    g,_=contract()
    with rasterio.open(directory/'stack_2020.tif') as s, rasterio.open(directory/'qa_2020.tif') as q:
        rgb=s.read([3,2,1],masked=True).filled(np.nan)
        rgb=np.moveaxis(np.sqrt(np.clip(rgb/0.3,0,1)),0,-1)
        temp=s.read(7,masked=True)
        counts=q.read(2)
    fig,axes=plt.subplots(1,3,figsize=(13,6),layout='constrained')
    axes[0].imshow(rgb);axes[0].set_title('2020 reflectance RGB\nDisplay: 0–0.3, square-root stretch')
    im=axes[1].imshow(temp,cmap='inferno',vmin=290,vmax=320)
    axes[1].set_title('Surface temperature (K)\nMasked gaps retained')
    fig.colorbar(im,ax=axes[1],shrink=.65,label='kelvin')
    im=axes[2].imshow(counts,cmap='viridis',vmin=0,vmax=run['scene_count'])
    axes[2].set_title('Valid thermal observations\nZero means no observations')
    fig.colorbar(im,ax=axes[2],shrink=.65,label='n_temp')
    tr=Transformer.from_crs(4326,g['crs'],always_xy=True)
    transform=g['pilot_grid']['transform']
    for site in csv.DictReader((ROOT/'config/pilot_samples.csv').open()):
        x,y=tr.transform(float(site['lon']),float(site['lat']))
        col=(x-transform[2])/30-.5;row=(transform[5]-y)/30-.5
        for ax in axes:
            ax.plot(col,row,'+',color='cyan',ms=8)
            ax.annotate(site['site_id'],(col,row),xytext=(4,4),textcoords='offset points',
                        color='cyan',fontsize=8,bbox=dict(facecolor='black',alpha=.5,pad=1))
    for ax in axes:
        ax.set_xlabel('Pilot column');ax.set_ylabel('Pilot row (north to south)')
    fig.suptitle(f"Real Landsat 8 L2SP pilot {run['version']} | 2020-01-01 ≤ acquisition < 2020-04-01\n"
                 'Candidate sample sites; mixed 30 m pixels are not independent land-cover ground truth')
    fig.savefig(RESULTS/'pilot_2020_preview.png',dpi=160)


if __name__=='__main__': main()
