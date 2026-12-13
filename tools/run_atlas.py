"""Roda os engines do LAB para todos os robos ATLAS_*. Uso: python tools/run_atlas.py"""
import sys,os,glob,io,contextlib
L=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in('src','src/loaders','src/engines'):sys.path.insert(0,os.path.join(L,p))
import matplotlib;matplotlib.use('Agg')
import pandas as pd
from regime_engine import rodar_regime
from metrics_engine import rodar_metrics
from regime_cross_engine import rodar_cruzamento
MK={'US100':'US100_5min','XAUUSD':'XAUUSD_5min','WINFUT':'WINFUT_5min'}
q=lambda f,*a,**k:(lambda b:(contextlib.redirect_stdout(b).__enter__(),f(*a,**k),b))(io.StringIO())
for f,n in(('US100_5min.csv','US100_5min'),('XAUUSD_5min.csv','XAUUSD_5min'),('WINFUT_F_0_5min.csv','WINFUT_5min')):
  with contextlib.redirect_stdout(io.StringIO()):rodar_regime(f,n)
  print('regime ok',n)
for f in sorted(glob.glob(L+'/robots/ATLAS_*.csv')):
  r=os.path.basename(f)[:-4];ativo=open(f,encoding='latin1').read().split('\n')[6].split(';')[0]
  with contextlib.redirect_stdout(io.StringIO()):
    rodar_metrics(r);rodar_cruzamento(r,MK[ativo])
  print('ok',r)
