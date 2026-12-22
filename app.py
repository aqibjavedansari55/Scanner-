import io
import time

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

DEFAULT = """RELIANCE HDFCBANK ICICIBANK INFY TCS SBIN AXISBANK ITC
LT BHARTIARTL KOTAKBANK MARUTI SUNPHARMA TATASTEEL HINDUNILVR
BAJFINANCE WIPRO HCLTECH ONGC NTPC"""

st.set_page_config(page_title="Volume Scanner", page_icon="📈", layout="wide")

NIFTY500 = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
SCRIPS = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"


@st.cache_data(ttl=86400, show_spinner="Stocks ki list aa rahi hai...")
def stock_list(kind):
    if kind == "Nifty 500":
        try:
            r = requests.get(NIFTY500, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
            r.raise_for_status()
            t = pd.read_csv(io.StringIO(r.text))
        except Exception:
            t = pd.read_csv("ind_nifty500list.csv")
        return " ".join(t["Symbol"].astype(str).str.strip())
    data = requests.get(SCRIPS, timeout=90).json()
    if kind == "F&O":
        names = {x["name"] for x in data
                 if x["exch_seg"] == "NFO" and x["instrumenttype"] == "FUTSTK"}
    else:
        names = {x["symbol"][:-3] for x in data
                 if x["exch_seg"] == "NSE" and x["symbol"].endswith("-EQ")}
    names = {n for n in names if "NSETEST" not in n}
    if not names:
        raise ValueError("list khali hai")
    return " ".join(sorted(names))


kind = st.radio("Kaunse stocks", ["Nifty 500", "F&O", "All NSE"], horizontal=True)
try:
    stocks = stock_list(kind)
    st.write(f"{len(stocks.split())} stocks")
except Exception:
    stocks = DEFAULT
    st.warning("List nahi mili, abhi sirf 20 stocks scan honge.")

st.title("Volume Scanner")
st.caption("Aakhri din ka volume, usse pehle ke 20 din ke average se kitna zyada hai")

min_pct = st.number_input("Volume kam se kam kitne % zyada ho", value=1.0, step=1.0)
with st.expander("Stocks ki list badlo"):
    text = st.text_area("NSE symbols (space se alag)", stocks, height=150)


@st.cache_data(ttl=150, show_spinner=False)
def load(symbols):
    return yf.download([x + ".NS" for x in symbols], period="2mo",
                       group_by="ticker", auto_adjust=True,
                       progress=False, threads=True)


auto = st.toggle("Auto refresh (har 3 minute)")


@st.fragment(run_every="3m" if auto else None)
def scan():
    clicked = st.button("Run scan", type="primary", use_container_width=True)
    if not (clicked or auto):
        return
    now = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%H:%M:%S")
    st.caption(f"Aakhri scan: {now}")
    rows, failed = [], []
    with st.spinner("Scan ho raha hai..."):
        symbols = text.upper().split()
        bar = st.progress(0.0)
        data = {}
        for i in range(0, len(symbols), 250):
            part = symbols[i:i + 250]
            try:
                got = load(tuple(part))
                for x in part:
                    if x + ".NS" in got.columns.get_level_values(0):
                        data[x] = got[x + ".NS"]
            except Exception:
                pass
            bar.progress(min((i + 250) / len(symbols), 1.0))
            time.sleep(0.2)
        for s in symbols:
            if s not in data:
                failed.append(s)
                continue
            d = data[s].dropna()
            if len(d) < 21:
                failed.append(s)
                continue
            v, c = d["Volume"], d["Close"]
            sma = v.iloc[-21:-1].mean()
            if sma <= 0:
                failed.append(s)
                continue
            pct = (v.iloc[-1] - sma) / sma * 100
            if pct > min_pct:
                rows.append({
                    "Symbol": s,
                    "Chart": "https://www.tradingview.com/chart/?symbol=NSE:" + s.replace("&", "_").replace("-", "_"),
                    "% Chg": round((c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
                    "Price": round(c.iloc[-1], 2),
                    "Volume": int(v.iloc[-1]),
                    "Volume %": round(pct, 1),
                    "Date": d.index[-1].strftime("%d-%m-%Y"),
                })

    if rows:
        t = pd.DataFrame(rows).sort_values("% Chg", ascending=False)
        st.subheader(f"{len(t)} stocks match hue")
        st.dataframe(t, hide_index=True, use_container_width=True,
                     column_config={"Chart": st.column_config.LinkColumn(
                         "Chart", display_text="Open")})
        st.download_button("Download CSV", t.to_csv(index=False), "scan.csv")
    else:
        st.info("Koi stock match nahi hua. % kam karke dobara scan karo.")
    if failed:
        st.warning(f"{len(failed)} stocks ka data nahi mila: " + ", ".join(failed[:30]))


scan()
