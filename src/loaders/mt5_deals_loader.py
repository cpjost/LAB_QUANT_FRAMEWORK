"""Le o historico de negocios (deals) do MetaTrader 5 exportado pelo AtlasMonitor
(arquivos account_<login>_deals.csv) e monta uma linha por trade fechado.

Colunas usadas (por nome; a ordem varia entre corretoras):
time, type, entry, symbol, volume, price, order_price, position, magic, comment,
profit, commission, swap, fee.
"""
from pathlib import Path
import numpy as np
import pandas as pd


def carregar_deals(caminho) -> pd.DataFrame:
    d = pd.read_csv(caminho, sep=";", encoding="latin1")
    d.columns = [c.strip() for c in d.columns]
    d["time"] = pd.to_datetime(d["time"], format="%Y.%m.%d %H:%M:%S", errors="coerce")
    for c in ("volume", "price", "order_price", "profit", "commission", "swap", "fee"):
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0.0)
        else:
            d[c] = 0.0
    d["magic"] = pd.to_numeric(d["magic"], errors="coerce").fillna(0).astype(np.int64)
    return d[d["type"].isin(["buy", "sell"])].copy()


def montar_trades(deals: pd.DataFrame) -> pd.DataFrame:
    """Agrupa os deals por posicao. So entram posicoes ja fechadas."""
    linhas = []
    for pos, g in deals.groupby("position"):
        ent = g[g["entry"] == "in"]
        sai = g[g["entry"].isin(["out", "out_by"])]
        if ent.empty or sai.empty or sai["volume"].sum() + 1e-9 < ent["volume"].sum():
            continue
        vol = ent["volume"].sum()
        p_in = (ent["price"] * ent["volume"]).sum() / vol
        p_out = (sai["price"] * sai["volume"]).sum() / sai["volume"].sum()
        lado = "C" if ent["type"].iloc[0] == "buy" else "V"
        # preco pedido: ordem pendente (stop/limit) ou nivel de SL/TP na saida
        ped_in = ent["order_price"].iloc[0]
        ped_out = sai["order_price"].iloc[-1]
        coment_out = str(sai["comment"].iloc[-1])
        linhas.append({
            "position": pos,
            "magic": int(ent["magic"].iloc[0]),
            "symbol": ent["symbol"].iloc[0],
            "comentario": str(ent["comment"].iloc[0]),
            "lado": lado,
            "abertura": ent["time"].min(),
            "fechamento": sai["time"].max(),
            "lotes": vol,
            "preco_entrada": p_in,
            "preco_saida": p_out,
            "preco_pedido_entrada": ped_in if ped_in > 0 else np.nan,
            "preco_pedido_saida": ped_out if ped_out > 0 else np.nan,
            "saida": "sl" if coment_out.startswith("[sl") else "tp" if coment_out.startswith("[tp") else "robo",
            "lucro_bruto": g["profit"].sum(),
            "custos": g["commission"].sum() + g["swap"].sum() + g["fee"].sum(),
        })
    t = pd.DataFrame(linhas)
    if t.empty:
        return t
    t["lucro_liquido"] = t["lucro_bruto"] + t["custos"]
    # derrapagem contra o trader, em preco (positivo = pior que o pedido)
    sgn = np.where(t["lado"] == "C", 1.0, -1.0)
    t["derrapagem_entrada"] = sgn * (t["preco_entrada"] - t["preco_pedido_entrada"])
    t["derrapagem_saida"] = -sgn * (t["preco_saida"] - t["preco_pedido_saida"])
    return t.sort_values("abertura").reset_index(drop=True)


def carregar_conta(pasta, conta: str) -> pd.DataFrame:
    caminho = Path(pasta) / f"account_{conta}_deals.csv"
    if not caminho.exists():
        return pd.DataFrame()
    t = montar_trades(carregar_deals(caminho))
    if not t.empty:
        t["conta"] = conta
    return t
