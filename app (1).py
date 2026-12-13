# Mon terminal de trading - 100 % gratuit
# Installation : pip install streamlit yfinance plotly pandas numpy scipy feedparser requests
# Lancement    : streamlit run app.py

import math
import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import feedparser
import streamlit as st
import yfinance as yf
import plotly.graph_objects as go
from scipy.stats import norm

st.set_page_config(page_title="Mon terminal", layout="wide")
UA = {"User-Agent": "Mozilla/5.0"}

# ---------- Réglages (modifiez librement) ----------
WATCH = {
    "S&P 500": "^GSPC", "Nasdaq": "^IXIC", "CAC 40": "^FCHI", "DAX": "^GDAXI",
    "VIX": "^VIX", "Dollar index": "DX-Y.NYB", "US 10 ans": "^TNX",
    "Or": "GC=F", "Argent": "SI=F", "Pétrole WTI": "CL=F", "Gaz naturel": "NG=F",
    "Cuivre": "HG=F", "EUR/USD": "EURUSD=X", "USD/JPY": "JPY=X",
    "Bitcoin": "BTC-USD", "Ethereum": "ETH-USD",
    "Apple": "AAPL", "Nvidia": "NVDA", "Tesla": "TSLA",
}
FJ_RSS = "https://www.financialjuice.com/feed.ashx?xy=rss"
FF_JSON = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
TZ = ZoneInfo("Europe/Paris")


# ---------- Données ----------
@st.cache_data(ttl=60)
def prix(tickers):
    df = yf.download(list(tickers), period="10d", interval="1d",
                     auto_adjust=True, progress=False)["Close"]
    out = []
    for nom, tk in WATCH.items():
        if tk in df.columns:
            s = df[tk].dropna()
            if len(s) >= 2:
                out.append((nom, tk, s.iloc[-1], (s.iloc[-1] / s.iloc[-2] - 1) * 100))
    return pd.DataFrame(out, columns=["Actif", "Ticker", "Dernier", "Var %"])


@st.cache_data(ttl=120)
def news():
    flux = feedparser.parse(FJ_RSS, request_headers=UA)
    return [(e.get("title", ""), e.get("published", ""), e.get("link", ""))
            for e in flux.entries[:40]]


@st.cache_data(ttl=900)
def calendrier():
    r = requests.get(FF_JSON, headers=UA, timeout=10)
    r.raise_for_status()
    df = pd.DataFrame(r.json())
    df["date"] = pd.to_datetime(df["date"], utc=True).dt.tz_convert(TZ)
    return df.sort_values("date")


@st.cache_data(ttl=600)
def gex(symbole, nb_echeances=4):
    """GEX approximatif depuis la chaîne d'options Yahoo (open interest de la veille)."""
    t = yf.Ticker(symbole)
    spot = float(t.history(period="1d")["Close"].iloc[-1])
    today = dt.date.today()
    morceaux = []
    for exp in t.options[:nb_echeances]:
        chaine = t.option_chain(exp)
        T = max((dt.date.fromisoformat(exp) - today).days, 0.5) / 365
        for typ, d in (("C", chaine.calls), ("P", chaine.puts)):
            d = d[(d.impliedVolatility > 0.01) & (d.openInterest > 0)]
            d = d[(d.strike > spot * 0.85) & (d.strike < spot * 1.15)]
            if d.empty:
                continue
            K, sig = d.strike.values, d.impliedVolatility.values
            d1 = (np.log(spot / K) + 0.5 * sig ** 2 * T) / (sig * np.sqrt(T))
            gamma = norm.pdf(d1) / (spot * sig * np.sqrt(T))
            g = gamma * d.openInterest.values * 100 * spot ** 2 * 0.01 / 1e9  # Md$ par 1 %
            morceaux.append(pd.DataFrame({"strike": K, "gex": g if typ == "C" else -g}))
    df = pd.concat(morceaux).groupby("strike", as_index=False).gex.sum()
    return spot, df


def gamma_flip(df):
    cum = df.sort_values("strike").assign(c=lambda x: x.gex.cumsum())
    signe = np.sign(cum.c.values)
    idx = np.where(np.diff(signe) != 0)[0]
    return float(cum.strike.iloc[idx[0] + 1]) if len(idx) else None


@st.cache_data(ttl=3600)
def fear_greed_crypto():
    return requests.get("https://api.alternative.me/fng/", timeout=10).json()["data"][0]


# ---------- Lune ----------
CYCLE = 29.530588853


def lune():
    ref = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)
    age = ((dt.datetime.now(dt.timezone.utc) - ref).total_seconds() / 86400) % CYCLE
    illum = (1 - math.cos(2 * math.pi * age / CYCLE)) / 2 * 100
    phases = [(1.85, "Nouvelle lune 🌑"), (5.54, "Premier croissant 🌒"),
              (9.23, "Premier quartier 🌓"), (12.92, "Gibbeuse croissante 🌔"),
              (16.61, "Pleine lune 🌕"), (20.30, "Gibbeuse décroissante 🌖"),
              (23.99, "Dernier quartier 🌗"), (27.68, "Dernier croissant 🌘"),
              (99, "Nouvelle lune 🌑")]
    nom = next(n for lim, n in phases if age < lim)
    now = dt.datetime.now(TZ)
    pleine = now + dt.timedelta(days=(CYCLE / 2 - age) % CYCLE)
    nouvelle = now + dt.timedelta(days=(CYCLE - age) % CYCLE)
    return nom, illum, age, pleine, nouvelle


# ---------- Sessions de marché ----------
SESSIONS = {
    "Tokyo": ("Asia/Tokyo", dt.time(9, 0), dt.time(18, 0)),
    "Londres": ("Europe/London", dt.time(8, 0), dt.time(16, 30)),
    "New York": ("America/New_York", dt.time(9, 30), dt.time(16, 0)),
}


def sessions():
    res = {}
    for nom, (tz, o, f) in SESSIONS.items():
        n = dt.datetime.now(ZoneInfo(tz))
        res[nom] = n.weekday() < 5 and o <= n.time() <= f
    return res


# ---------- Interface ----------
st.title("📟 Mon terminal de trading")
c1, c2 = st.columns([4, 1])
c1.caption(f"Mis à jour : {dt.datetime.now(TZ):%d/%m/%Y %H:%M:%S} (heure de Paris)")
if c2.button("🔄 Rafraîchir"):
    st.cache_data.clear()
    st.rerun()

# Bandeau sessions + lune
s = sessions()
cols = st.columns(5)
for col, (nom, ouvert) in zip(cols, s.items()):
    col.metric(nom, "🟢 Ouvert" if ouvert else "🔴 Fermé")
nom_l, illum, age, pleine, nouvelle = lune()
cols[3].metric("Lune", nom_l, f"{illum:.0f} % éclairée")
cols[4].metric("Prochaine pleine / nouvelle", f"{pleine:%d/%m}", f"nouvelle : {nouvelle:%d/%m}",
               delta_color="off")

tabs = st.tabs(["📈 Marchés", "📰 News", "📅 Calendrier", "🧲 GEX", "📊 Graphique", "🌙 Divers"])

with tabs[0]:
    try:
        df = prix(tuple(WATCH.values()))
        n = 4
        for i in range(0, len(df), n):
            ligne = st.columns(n)
            for col, (_, r) in zip(ligne, df.iloc[i:i + n].iterrows()):
                col.metric(r.Actif, f"{r.Dernier:,.2f}", f"{r['Var %']:+.2f} %")
    except Exception as e:
        st.warning(f"Prix indisponibles : {e}")

with tabs[1]:
    try:
        items = news()
        if not items:
            st.info("Flux vide (FinancialJuice peut bloquer certaines requêtes).")
        for titre, date, lien in items:
            st.markdown(f"**{titre}**  \n<small>{date}</small> · [lien]({lien})",
                        unsafe_allow_html=True)
    except Exception as e:
        st.warning(f"News indisponibles : {e}")

with tabs[2]:
    try:
        cal = calendrier()
        impacts = st.multiselect("Impact", ["High", "Medium", "Low"], default=["High", "Medium"])
        devises = st.multiselect("Devises", sorted(cal.country.unique()),
                                 default=[c for c in ["USD", "EUR"] if c in set(cal.country)])
        vue = cal[cal.impact.isin(impacts) & cal.country.isin(devises)].copy()
        vue["Heure"] = vue.date.dt.strftime("%a %d/%m %H:%M")
        st.dataframe(vue[["Heure", "country", "impact", "title", "forecast", "previous"]]
                     .rename(columns={"country": "Devise", "impact": "Impact", "title": "Événement",
                                      "forecast": "Prévu", "previous": "Précédent"}),
                     use_container_width=True, hide_index=True)
    except Exception as e:
        st.warning(f"Calendrier indisponible (limite de requêtes possible, réessayez plus tard) : {e}")

with tabs[3]:
    sym = st.selectbox("Sous-jacent", ["SPY", "QQQ", "IWM", "^SPX", "AAPL", "NVDA", "TSLA"])
    try:
        spot, g = gex(sym)
        flip = gamma_flip(g)
        total = g.gex.sum()
        call_wall = g.loc[g.gex.idxmax(), "strike"]
        put_wall = g.loc[g.gex.idxmin(), "strike"]
        a, b, c, d = st.columns(4)
        a.metric("Spot", f"{spot:,.2f}")
        b.metric("GEX net (Md$/1 %)", f"{total:+.2f}", "régime stabilisant" if total > 0 else "régime volatil",
                 delta_color="normal" if total > 0 else "inverse")
        c.metric("Call wall / Put wall", f"{call_wall:,.0f} / {put_wall:,.0f}")
        d.metric("Gamma flip (approx.)", f"{flip:,.0f}" if flip else "n/a")
        fig = go.Figure(go.Bar(x=g.strike, y=g.gex,
                               marker_color=np.where(g.gex >= 0, "#2ecc71", "#e74c3c")))
        fig.add_vline(x=spot, line_dash="dash", annotation_text="Spot")
        fig.update_layout(height=450, xaxis_title="Strike", yaxis_title="GEX (Md$ / 1 %)")
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Calcul maison : Black-Scholes sur les 4 prochaines échéances, open interest Yahoo "
                   "(données de la veille), hypothèse classique calls = dealers long gamma, puts = short. "
                   "C'est une estimation, pas la valeur exacte des fournisseurs payants.")
    except Exception as e:
        st.warning(f"GEX indisponible : {e}")

with tabs[4]:
    tk = st.text_input("Ticker Yahoo", "^GSPC")
    per = st.selectbox("Période", ["5d", "1mo", "6mo", "1y", "5y"], index=2)
    inter = st.selectbox("Intervalle", ["1h", "1d", "1wk"], index=1)
    try:
        h = yf.download(tk, period=per, interval=inter, auto_adjust=True, progress=False)
        h.columns = h.columns.get_level_values(0)
        h["SMA20"] = h.Close.rolling(20).mean()
        h["SMA50"] = h.Close.rolling(50).mean()
        fig = go.Figure([
            go.Candlestick(x=h.index, open=h.Open, high=h.High, low=h.Low, close=h.Close, name="Prix"),
            go.Scatter(x=h.index, y=h.SMA20, name="SMA 20"),
            go.Scatter(x=h.index, y=h.SMA50, name="SMA 50"),
        ])
        fig.update_layout(height=550, xaxis_rangeslider_visible=False)
        st.plotly_chart(fig, use_container_width=True)
    except Exception as e:
        st.warning(f"Graphique indisponible : {e}")

with tabs[5]:
    st.subheader("🌙 Lune")
    st.write(f"**{nom_l}**, {illum:.0f} % éclairée, âge du cycle : {age:.1f} j")
    st.write(f"Prochaine pleine lune : {pleine:%d/%m/%Y} · prochaine nouvelle lune : {nouvelle:%d/%m/%Y}")
    st.subheader("😱 Fear & Greed crypto")
    try:
        fg = fear_greed_crypto()
        st.metric("Indice", fg["value"], fg["value_classification"])
    except Exception as e:
        st.warning(f"Indisponible : {e}")
