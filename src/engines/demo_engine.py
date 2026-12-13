"""DEMO x BACKTEST: compara cada robo na conta demo com o backtest dele.

Para cada robo (config/demo_robots.json):
  1. le os trades fechados da demo (deals do AtlasMonitor) pelo magic number;
  2. pareia cada trade da demo com o trade do backtest no mesmo lado e com
     abertura a no maximo 1 candle do tempo grafico do robo;
  3. mede:
     - pareamento: % do backtest que apareceu na demo e trades "extras" na demo;
     - custo por trade: media de (R da demo - R do backtest) nos pareados;
     - diferenca de preco de entrada e de saida (demo - backtest, contra o trader);
     - derrapagem direta: preco executado contra o preco pedido (stop/SL/TP);
     - resultado da demo contra a faixa esperada (sorteio de trades do backtest);
     - regras de desligamento congeladas (queda maxima, piso apos 60 trades).
Saidas em outputs/DEMO/.

Uso: python src/engines/demo_engine.py
"""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "src" / "loaders"))
from mt5_deals_loader import carregar_conta  # noqa: E402

OUT = BASE / "outputs" / "DEMO"


def br(x):
    return pd.to_numeric(pd.Series(x).astype(str).str.replace(".", "", regex=False).str.replace(",", ".", regex=False), errors="coerce")


def carregar_backtest(nome):
    d = pd.read_csv(BASE / "robots" / f"{nome}.csv", sep=";", encoding="latin1", skiprows=5)
    d.columns = [c.strip() for c in d.columns]
    t = pd.DataFrame({
        "abertura": pd.to_datetime(d["Abertura"], dayfirst=True),
        "fechamento": pd.to_datetime(d["Fechamento"], dayfirst=True),
        "lado": d["Lado"].str.strip().str.upper(),
        "R": br(d["Res. Intervalo Bruto"]).values,
    })
    for c, n in (("Preço Entrada", "preco_entrada"), ("Preço Saída", "preco_saida"), ("Qtd", "lotes")):
        t[n] = br(d[c]).values if c in d.columns else np.nan
    return t.sort_values("abertura").reset_index(drop=True)


def parear(demo, bt, tol):
    usados, pares = set(), []
    for i, r in demo.iterrows():
        cand = bt[(bt["lado"] == r["lado"]) & ((bt["abertura"] - r["abertura"]).abs() <= tol)]
        cand = cand[~cand.index.isin(usados)]
        if cand.empty:
            continue
        j = (cand["abertura"] - r["abertura"]).abs().idxmin()
        usados.add(j)
        pares.append((i, j))
    return pares


def pf(x):
    g, p = x[x > 0].sum(), -x[x < 0].sum()
    return g / p if p > 0 else np.nan


def queda_max(r):
    e = np.r_[0, np.cumsum(r)]
    return float((np.maximum.accumulate(e) - e).max())


def faixa(bt_r, n, sims=5000, seed=1):
    if n == 0 or len(bt_r) == 0:
        return np.nan, np.nan
    s = np.random.default_rng(seed).choice(bt_r, (sims, n)).sum(1)
    return float(np.percentile(s, 5)), float(np.percentile(s, 95))


def analisar_robo(cfg, demo_all):
    bt = carregar_backtest(cfg["backtest"])
    linha = {"robo": cfg["id"], "grupo": cfg["grupo"], "conta": cfg.get("conta", ""), "magic": cfg["magic"]}
    demo = demo_all[demo_all["magic"] == cfg["magic"]].copy() if not demo_all.empty else pd.DataFrame()
    linha["trades_demo"] = len(demo)
    if demo.empty:
        linha["situacao"] = "sem trades na demo"
        return linha, pd.DataFrame()

    risco = cfg.get("risco") or 1.0
    demo["R"] = demo["lucro_liquido"] / risco
    tol = pd.Timedelta(minutes=cfg["tf_min"] + 1)
    ini, fim_demo, fim_bt = demo["abertura"].min() - tol, demo["abertura"].max(), bt["abertura"].max()
    janela = bt[(bt["abertura"] >= ini) & (bt["abertura"] <= min(fim_demo, fim_bt) + tol)]
    demo_cmp = demo[demo["abertura"] <= fim_bt + tol]
    pares = parear(demo_cmp, janela, tol)

    linha.update({
        "inicio_demo": demo["abertura"].min().strftime("%d/%m/%Y"),
        "R_demo": demo["R"].sum(), "PF_demo": pf(demo["R"]), "acerto_demo_%": 100 * (demo["R"] > 0).mean(),
        "PF_backtest": pf(bt["R"]), "acerto_backtest_%": 100 * (bt["R"] > 0).mean(),
        "backtest_ate": fim_bt.strftime("%d/%m/%Y"),
        "trades_backtest_no_periodo": len(janela), "pareados": len(pares),
        "pareamento_%": 100 * len(pares) / len(janela) if len(janela) else np.nan,
        "extras_demo": len(demo_cmp) - len(pares),
        "fora_do_backtest": len(demo) - len(demo_cmp),
    })
    lo, hi = faixa(bt["R"].values, len(demo))
    linha["faixa_esperada_p5"], linha["faixa_esperada_p95"] = lo, hi
    linha["dentro_da_faixa"] = "abaixo" if linha["R_demo"] < lo else "acima" if linha["R_demo"] > hi else "dentro"
    linha["queda_demo_R"] = queda_max(demo["R"].values)

    # derrapagem direta (preco executado x preco pedido), em preco do ativo
    linha["derrap_entrada_mediana"] = demo["derrapagem_entrada"].median()
    linha["derrap_saida_sl_mediana"] = demo.loc[demo["saida"] == "sl", "derrapagem_saida"].median()
    # mesma derrapagem convertida em R (independe da fonte de dados do backtest)
    dr = (demo["derrapagem_entrada"].fillna(0) + demo["derrapagem_saida"].where(demo["saida"] == "sl", 0).fillna(0)) * cfg.get("contrato", 1) * demo["lotes"] / risco
    linha["derrap_R_media"], linha["derrap_R_p90"] = dr.mean(), dr.quantile(0.9)

    det = pd.DataFrame()
    if pares:
        a = demo_cmp.loc[[i for i, _ in pares]].reset_index(drop=True)
        b = janela.loc[[j for _, j in pares]].reset_index(drop=True)
        sgn = np.where(a["lado"] == "C", 1.0, -1.0)
        det = pd.DataFrame({
            "robo": cfg["id"], "lado": a["lado"], "abertura_demo": a["abertura"], "abertura_bt": b["abertura"],
            "R_demo": a["R"], "R_bt": b["R"], "custo_R": b["R"] - a["R"],
            "dif_entrada": sgn * (a["preco_entrada"] - b["preco_entrada"]),
            "dif_saida": -sgn * (a["preco_saida"] - b["preco_saida"]),
            "lotes": a["lotes"],
        })
        linha["custo_por_trade_R"] = det["custo_R"].mean()
        linha["custo_por_trade_R_mediana"] = det["custo_R"].median()
        linha["dif_entrada_mediana"] = det["dif_entrada"].median()
        linha["dif_saida_mediana"] = det["dif_saida"].median()
        c = cfg.get("custo_1x")
        if c:  # custo 1x do criterio congelado, em R, para os mesmos lotes
            custo1x = ((c["spread"] + 2 * c["slippage"]) * cfg["contrato"] * det["lotes"] + c["comissao_lote"] * det["lotes"]) / risco
            linha["custo_1x_R"] = custo1x.mean()
            linha["custo_vs_1x"] = linha["custo_por_trade_R"] / linha["custo_1x_R"] if linha["custo_1x_R"] else np.nan

    # regras de desligamento
    reg = cfg.get("desligar", {})
    alertas = []
    if "queda_max_R" in reg and linha["queda_demo_R"] >= reg["queda_max_R"]:
        alertas.append(f"queda {linha['queda_demo_R']:.1f}R >= limite {reg['queda_max_R']}R")
    if "piso_60_trades_R" in reg and len(demo) >= 60 and demo["R"].iloc[:60].sum() < reg["piso_60_trades_R"]:
        alertas.append("abaixo do piso apos 60 trades")
    linha["alerta_desligar"] = "; ".join(alertas) if alertas else "nenhum"
    linha["situacao"] = "ok"
    return linha, det


def relatorio(res, det):
    f = lambda v, n=2: "-" if pd.isna(v) else f"{v:.{n}f}"
    L = ["# Demo x backtest", "", f"Gerado em {pd.Timestamp.now():%d/%m/%Y %H:%M}. Fonte: deals do AtlasMonitor; backtests em `robots/`.", "",
         "Poucos trades = muito ruido. O que mais importa no inicio e o **pareamento** (o robo da demo faz os mesmos trades?) e o **custo por trade**.", "",
         "Custo/trade = R do backtest menos R da demo nos trades pareados (positivo = a demo foi pior). Derrapagem = preco executado contra o pedido (ordem stop e stop loss), em R.", "",
         "| Robo | Trades demo | R demo | Faixa esperada (5%–95%) | Pareados | Extras na demo | Custo/trade (R) | Custo x 1x | Derrapagem media (R) | Alerta |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        if r.get("situacao") != "ok":
            L.append(f"| {r['robo']} | 0 | - | - | - | - | - | - | - | {r['situacao']} |")
            continue
        L.append(f"| {r['robo']} | {r['trades_demo']} | {f(r['R_demo'],1)} | {f(r['faixa_esperada_p5'],1)} a {f(r['faixa_esperada_p95'],1)} ({r['dentro_da_faixa']}) | "
                 f"{int(r['pareados'])}/{int(r['trades_backtest_no_periodo'])} | {int(r['extras_demo'])} | {f(r.get('custo_por_trade_R'),3)} | {f(r.get('custo_vs_1x'),1)} | {f(r.get('derrap_R_media'),3)} | {r['alerta_desligar']} |")
    if not det.empty:
        g = det.merge(res[["robo", "grupo"]], on="robo").groupby("grupo")
        L += ["", "## Por grupo (trades pareados)", "", "| Grupo | Pareados | Custo medio/trade (R) | Custo mediano/trade (R) | Dif. entrada (mediana) | Dif. saida (mediana) |", "|---|---|---|---|---|---|"]
        for k, x in g:
            L.append(f"| {k} | {len(x)} | {x['custo_R'].mean():.3f} | {x['custo_R'].median():.3f} | {x['dif_entrada'].median():.3f} | {x['dif_saida'].median():.3f} |")
        L += ["", "## Maiores diferencas (trades pareados)", "", "| Robo | Abertura demo | Lado | R demo | R backtest | Custo (R) | Dif. entrada |", "|---|---|---|---|---|---|---|"]
        for _, x in det.reindex(det["custo_R"].abs().sort_values(ascending=False).index).head(8).iterrows():
            L.append(f"| {x['robo']} | {x['abertura_demo']:%d/%m %H:%M} | {x['lado']} | {x['R_demo']:.2f} | {x['R_bt']:.2f} | {x['custo_R']:.2f} | {x['dif_entrada']:.2f} |")
    L += ["", "Dif. de preco: positivo = a demo pagou mais caro que o backtest (contra o trader), em preco do ativo.",
          "Atencao: o backtest usa dados da Dukascopy; a demo usa o preco da corretora. Parte da diferenca de preco vem das duas fontes. A derrapagem direta nao tem esse problema."]
    return "\n".join(L)


def rodar():
    cfg = json.load(open(BASE / "config" / "demo_robots.json", encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    contas = {r["conta"] for r in cfg["robos"] if r.get("conta")}
    demo = {c: carregar_conta(cfg["pasta_deals"], c) for c in contas}
    linhas, dets = [], []
    for r in cfg["robos"]:
        l, d = analisar_robo(r, demo.get(r.get("conta", ""), pd.DataFrame()))
        linhas.append(l)
        dets.append(d)
    res = pd.DataFrame(linhas)
    det = pd.concat([d for d in dets if not d.empty], ignore_index=True) if any(not d.empty for d in dets) else pd.DataFrame()
    res.to_csv(OUT / "resumo_robos.csv", sep=";", decimal=",", index=False)
    det.to_csv(OUT / "trades_pareados.csv", sep=";", decimal=",", index=False)
    (OUT / "relatorio_demo.md").write_text(relatorio(res, det), encoding="utf-8")
    print((OUT / "relatorio_demo.md").read_text(encoding="utf-8"))
    return res, det


if __name__ == "__main__":
    rodar()
