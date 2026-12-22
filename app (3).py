import pandas as pd
import requests
import streamlit as st
import yfinance as yf

DEFAULT = """RELIANCE HDFCBANK ICICIBANK INFY TCS SBIN AXISBANK ITC
LT BHARTIARTL KOTAKBANK MARUTI SUNPHARMA TATASTEEL HINDUNILVR
BAJFINANCE WIPRO HCLTECH ONGC NTPC"""

st.set_page_config(page_title="Volume Scanner", page_icon="📈", layout="wide")

SCRIPS = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"


@st.cache_data(ttl=86400, show_spinner="F&O stocks ki list aa rahi hai...")
def fo_list():
    data = requests.get(SCRIPS, timeout=90).json()
    names = {x["name"] for x in data
             if x["exch_seg"] == "NFO" and x["instrumenttype"] == "FUTSTK"
             and "NSETEST" not in x["name"]}
    if not names:
        raise ValueError("list khali hai")
    return " ".join(sorted(names))


try:
    stocks = fo_list()
    st.sidebar.write(f"{len(stocks.split())} F&O stocks")
except Exception:
    stocks = DEFAULT
    st.warning("F&O list nahi mili, abhi sirf 20 stocks scan honge.")

st.title("Volume Scanner")
st.caption("Aakhri din ka volume, usse pehle ke 20 din ke average se kitna zyada hai")

min_pct = st.number_input("Volume kam se kam kitne % zyada ho", value=1.0, step=1.0)
with st.expander("Stocks ki list badlo"):
    text = st.text_area("NSE symbols (space se alag)", stocks, height=150)


@st.cache_data(ttl=300, show_spinner=False)
def load(symbols):
    return yf.download([x + ".NS" for x in symbols], period="3mo",
                       group_by="ticker", auto_adjust=True,
                       progress=False, threads=True)


if st.button("Run scan", type="primary", use_container_width=True):
    rows, failed = [], []
    with st.spinner("Scan ho raha hai..."):
        symbols = text.upper().split()
        data = load(tuple(symbols)) if symbols else pd.DataFrame()
        for s in symbols:
            try:
                d = data[s + ".NS"].dropna()
            except KeyError:
                failed.append(s)
                continue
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
                    "% Chg": round((c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
                    "Price": round(c.iloc[-1], 2),
                    "Volume": int(v.iloc[-1]),
                    "Volume %": round(pct, 1),
                    "Date": d.index[-1].strftime("%d-%m-%Y"),
                })

    if rows:
        t = pd.DataFrame(rows).sort_values("% Chg", ascending=False)
        st.subheader(f"{len(t)} stocks match hue")
        st.dataframe(t, hide_index=True, use_container_width=True)
        st.download_button("Download CSV", t.to_csv(index=False), "scan.csv")
    else:
        st.info("Koi stock match nahi hua. % kam karke dobara scan karo.")
    if failed:
        st.warning("Data nahi mila: " + ", ".join(failed))
