"""Converte trades do Atlas (SQX / Python) e dados M5 do SQX para o formato do LAB (Profit CSV).
Resultados em R (1R = risco de um trade). Uso: python tools/atlas_to_lab.py"""
import pandas as pd,numpy as np,glob,os
L=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQ='C:/StrategyQuantX145BR/user'
HDR='Conta: ATLAS\nTitular: Atlas Quant\nData Inicial: -\nData Final: -\n\n'
br=lambda x:('%.4f'%x).replace('.',',')
def write(name,ativo,op,cl,side,r,po=None,pc=None,lots=None):
  d=pd.DataFrame({'Ativo':ativo,'Abertura':op.dt.strftime('%d/%m/%Y %H:%M:%S'),'Fechamento':cl.dt.strftime('%d/%m/%Y %H:%M:%S'),
    'Lado':side,'Res. Intervalo Bruto':[br(v) for v in r]})
  if po is not None:   # precos de entrada/saida e lote, usados na comparacao demo x backtest
    d['Preço Entrada']=[br(v) for v in po];d['Preço Saída']=[br(v) for v in pc];d['Qtd']=[br(v) for v in lots]
  with open(f'{L}/robots/{name}.csv','w',encoding='latin1',newline='') as f:f.write(HDR);d.to_csv(f,sep=';',index=False)
  print(name,len(d))
def sqx(f,risk,sep=';'):
  d=pd.read_csv(f,sep=sep);p=lambda c:pd.to_datetime(d[c],format='%Y.%m.%d %H:%M:%S')
  return p('Open time'),p('Close time'),np.where(d['Type'].str.startswith('C'),'C','V'),d['Profit/Loss']/risk,d['Open price'],d['Close price'],d['Size']
# US100 rompimentos (2015-23 custo 2x + 2024-26 custo 1x)
U=SQ+'/ATLAS/runs_us1/ATLAS_US1'
for i,n in enumerate(['0.64291','0.21762','0.61389','0.45351','0.46848','0.35067']):
  parts=[sqx(f'{U}/{w}/trades/Strategy {n}.csv',5000) for w in('p1/X2_H1','p3/h1x_H1')]
  write(f'ATLAS_US1_{n[2:]}_5200{i+1}','US100',*[pd.concat([pd.Series(p[k]) for p in parts],ignore_index=True) for k in range(7)])
# Zona de ruido (custo 1 bp)
x=pd.read_csv('C:/Users/carlo/AtlasQuant/indices_prop/A_NOISE.csv');x=x[x.m=='NQ']
dt=pd.to_datetime(x.d)+pd.to_timedelta(x.k0*5+990,unit='min');ct=pd.to_datetime(x.d)+pd.to_timedelta(np.minimum(x.k1*5+990,1379),unit='min')
write('ATLAS_US100_RUIDO_51001','US100',dt.reset_index(drop=True),ct.reset_index(drop=True),pd.Series(np.where(x.s>0,'C','V')),(x.g-0.5*x.c).reset_index(drop=True))
# Ouro CESTA26 (2020-2026, custos do .sqx)
# backtest ate 12/2026 com precisao de 1 minuto (PORTX_LIVE); se nao existir, usa PORTX
live=sorted(glob.glob(SQ+'/mcp-work/trades/ATLAS_US2-PORTX_LIVE-CESTA26_*.csv'))
for f in live or sorted(glob.glob(SQ+'/mcp-work/trades/ATLAS_US2-PORTX-CESTA26_*.csv')):
  d=pd.read_csv(f);p=lambda c:pd.to_datetime(d[c],format='%Y.%m.%d %H:%M:%S')
  write('ATLAS_'+os.path.basename(f).split('CESTA26_')[0].split('-')[-1].replace('PORTX_LIVE','').replace('PORTX','')+'CESTA26_'+os.path.basename(f).split('CESTA26_')[1][:-4],'XAUUSD',
        p('openTime'),p('closeTime'),pd.Series(np.where(d.type.str.startswith('C'),'C','V')),d.pl/50,d.openPrice,d.closePrice,d['size'])
# WIN W1-W8 (2013-2026, custo 2x; R = mediana da perda)
W={'W1':'0.120787','W2':'0.73613','W3':'0.45046','W4':'0.61639','W5':'0.148956','W6':'0.152425','W7':'0.167906','W8':'0.30351'}
for k,v in W.items():
  o,c,s,r,po,pc,q=sqx(f'{SQ}/ATLAS/runs_win1/ATLAS_WIN1_H1/FINAL/trades/Strategy {v}.csv',1);r=r/(-r[r<0].median())
  write(f'ATLAS_WIN_{k}','WINFUT',o,c,pd.Series(s),r,po,pc,q)
import sys
if '--sem-dados' in sys.argv:sys.exit()
# Dados M5 no formato do LAB (horario do servidor = NY+7)
for sym,ativo in(('NQ_M1_dukas','US100'),('XAUUSD_M1_dukas','XAUUSD')):
  d=pd.read_csv(f'{SQ}/mcp-work/csv/m5_2020/{sym}-M5-.csv',dtype={'Date':str})
  o=pd.DataFrame({'Ativo':ativo,'Data':pd.to_datetime(d.Date,format='%Y%m%d').dt.strftime('%d/%m/%Y'),'Hora':d.Time,
     'Abertura':d.Open.map(br),'Máximo':d.High.map(br),'Mínimo':d.Low.map(br),'Fechamento':d.Close.map(br)})
  o.to_csv(f'{L}/data/{ativo}_5min.csv',sep=';',index=False,encoding='latin1');print(ativo,len(o))
