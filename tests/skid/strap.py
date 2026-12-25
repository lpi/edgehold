"""Straps far outside the usual range.   uv run python tests/skid/strap.py DIR...   (folders of .motion.npz)"""
import pathlib
import sys
import warnings

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
warnings.filterwarnings('ignore')
from signals import clocks
from sources import truth
from edgehold.analysis.attitude import attitude
from edgehold.analysis.skid import skid
from edgehold.analysis.types import TurnSeg
from edgehold.motion import Motion
from edgehold.sim.render import render
M = [Motion.load(f) for d in sys.argv[1:] for f in sorted(pathlib.Path(d).glob('*.motion.npz'))]
for name,kw in {'straight':dict(mount='straight'),'roll 45':dict(mount={'left':dict(roll_deg=45.),'right':dict(roll_deg=-45.)}),'lean 40':dict(mount={k:dict(lean_deg=40.) for k in ('left','right')}),'yaw 25':dict(mount={'left':dict(yaw_deg=25.),'right':dict(yaw_deg=-25.)}),'bend x2':dict(mount='straight',flex=dict(pitch_load_deg=10.,k_lat_Nm_per_deg=12.)),'no bend':dict(mount='straight',flex=dict(pitch_load_deg=0.,k_lat_Nm_per_deg=1e6)),'chatter 1':dict(mount='straight',chatter=1.)}.items():
    e=[];sw=n=0
    for m in M:
        r=render(m,'band',seed=3,**{**dict(chatter=.5,lowpass=False),**kw}); c=clocks(r.recording); T=[TurnSeg(x['t0'],x['t1'],x['dir'],.9) for x in r.motion.turns]
        for x,s in zip(r.motion.turns,skid(r.recording,c,attitude(r.recording,c),T)):
            q=truth(r.motion,x); n+=1; e.append(s.signals.get('slip_deg',np.nan)-q['slip']); sw+=(q['slip']>12 and s.cls=='carved') or (q['slip']<4 and s.cls=='skidded')
    e=np.array(e); print(f'{name:10s} {n} turns: error {np.nanmean(e):+.1f} sd {np.nanstd(e):.1f}, no value {np.mean(np.isnan(e)):.0%}, swapped {sw}',flush=True)
