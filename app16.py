import io
import time

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

DEFAULT = """RELIANCE HDFCBANK ICICIBANK INFY TCS SBIN AXISBANK ITC
LT BHARTIARTL KOTAKBANK MARUTI SUNPHARMA TATASTEEL HINDUNILVR
BAJFINANCE WIPRO HCLTECH ONGC NTPC"""

st.set_page_config(page_title="10 Minute Breakout", page_icon="📈", layout="wide")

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


st.title("10 Minute Breakout Scanner")
st.caption("9:15 se 9:25 ka Volume x Close, phir us High ya Low ka breakout")

kind = st.radio("Kaunse stocks", ["Nifty 500", "F&O", "All NSE"], horizontal=True)
try:
    stocks = stock_list(kind)
    st.write(f"{len(stocks.split())} stocks")
except Exception:
    stocks = DEFAULT
    st.warning("List nahi mili, abhi sirf 20 stocks scan honge.")
with st.expander("Stocks ki list badlo"):
    text = st.text_area("NSE symbols (space se alag)", stocks, height=150)


@st.cache_data(ttl=3600, show_spinner=False)
def load_daily(symbols, want):
    return yf.download([x + ".NS" for x in symbols],
                       start=want - pd.Timedelta(days=60), end=want, interval="1d",
                       group_by="ticker", auto_adjust=True,
                       progress=False, threads=True)


def open10(m, want, min_value, avg, pct):
    m = m.tz_convert("Asia/Kolkata")
    day = m[m.index.date == want]
    clock = day.index.strftime("%H:%M")
    first = day[(clock >= "09:15") & (clock < "09:25")]
    if len(first) < 2:
        return None
    volume = first["Volume"].sum()
    value = volume * first["Close"].iloc[-1]
    if value <= min_value:
        return None
    high, low = first["High"].max(), first["Low"].min()
    row = {"Signal": "-", "Breakout time": "-",
           "Value (crore)": round(value / 1e7, 2),
           "10 min High": round(high, 2), "10 min Low": round(low, 2),
           "Price aakhri": round(day["Close"].iloc[-1], 2)}
    total = day["Volume"].cumsum()
    row["Volume %"] = round((total.iloc[-1] - avg) / avg * 100, 1)
    for at, c in day[clock >= "09:25"].iterrows():
        enough = total[at] > avg * (1 + pct / 100)
        if enough and (c["Close"] > high or c["Close"] < low):
            row["Volume %"] = round((total[at] - avg) / avg * 100, 1)
            row["Signal"] = "BUY" if c["Close"] > high else "SELL"
            row["Breakout time"] = (at + pd.Timedelta(minutes=5)).strftime("%H:%M")
            break
    return row


now = pd.Timestamp.now(tz="Asia/Kolkata").date()
want = st.date_input("Date", value=now,
                     min_value=now - pd.Timedelta(days=50), max_value=now)
min_value = st.number_input("Volume x Close kam se kam (rupaye)",
                            value=100000000, step=10000000)

vol_pct = st.number_input("Din ka volume 20 din average se kitne % zyada ho",
                          value=0.0, min_value=-99.0, step=10.0)

if st.button("Scan", type="primary", use_container_width=True):
    symbols, rows = text.upper().split(), []
    bar = st.progress(0.0)
    for i in range(0, len(symbols), 100):
        part = symbols[i:i + 100]
        intra = yf.download([x + ".NS" for x in part], start=want,
                            end=want + pd.Timedelta(days=1), interval="5m",
                            group_by="ticker", auto_adjust=True,
                            progress=False, threads=True)
        daily = load_daily(tuple(part), want)
        for s in part:
            try:
                d = daily[s + ".NS"].dropna()
                old = d[d.index.date < want]["Volume"].tail(20)
                if len(old) < 20 or old.mean() <= 0:
                    continue
                hit = open10(intra[s + ".NS"].dropna(), want, min_value,
                             old.mean(), vol_pct)
            except (KeyError, TypeError):
                continue
            if hit:
                rows.append({"Symbol": s, "Chart": "https://www.tradingview.com/chart/?symbol=NSE:"
                             + s.replace("&", "_").replace("-", "_"), **hit})
        bar.progress(min((i + 100) / len(symbols), 1.0))
    st.session_state["result"] = (want, pd.DataFrame(rows))

if "result" in st.session_state:
    day, t = st.session_state["result"]
    link = {"Chart": st.column_config.LinkColumn("Chart", display_text="Open")}
    st.subheader(f"History: {day.strftime('%d-%m-%Y')}")
    if t.empty:
        st.info("Koi stock nahi mila. Chhutti ho to doosri date chuno.")
    else:
        done = t[t["Signal"] != "-"]
        slots = pd.date_range("09:30", "15:30", freq="5min").strftime("%H:%M").tolist()
        last = done["Breakout time"].max() if not done.empty else slots[0]
        pick = st.select_slider("Time", options=slots,
                                value=last if last in slots else slots[-1])
        upto = done[done["Breakout time"] <= pick]
        new = upto[upto["Breakout time"] == pick]
        st.write(f"**{pick} par naye: {len(new)}**, ab tak kul: {len(upto)}")
        st.dataframe(upto.sort_values("Breakout time", ascending=False),
                     hide_index=True, use_container_width=True, column_config=link)
        with st.expander(f"Sabhi {len(t)} stocks jo value filter me aaye"):
            st.dataframe(t.sort_values("Value (crore)", ascending=False),
                         hide_index=True, use_container_width=True, column_config=link)
