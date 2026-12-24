import io
import time

import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

DEFAULT = """RELIANCE HDFCBANK ICICIBANK INFY TCS SBIN AXISBANK ITC
LT BHARTIARTL KOTAKBANK MARUTI SUNPHARMA TATASTEEL HINDUNILVR
BAJFINANCE WIPRO HCLTECH ONGC NTPC"""

st.set_page_config(page_title="Flag Breakout", page_icon="📈", layout="wide")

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


st.title("Flag Breakout Scanner")
st.caption("Daily flag pattern, 10 minute High breakout aur 10 crore value")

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
                       start=want - pd.Timedelta(days=150), end=want, interval="1d",
                       group_by="ticker", auto_adjust=True,
                       progress=False, threads=True)


def flag_distance(closes, pattern):
    """15 point ke pattern se sabse kam farak (22 se 80 din ki window me)."""
    p = np.array(pattern, dtype=float)
    p = (p - p.min()) / (p.max() - p.min())
    best = 9.0
    for n in range(22, min(80, len(closes)) + 1):
        w = closes[-n:]
        if w.max() == w.min():
            continue
        r = np.interp(np.linspace(0, n - 1, len(p)), np.arange(n), w)
        r = (r - r.min()) / (r.max() - r.min())
        best = min(best, float(np.abs(r - p).mean()))
    return best


def check(m, want, past, pattern, min_value, limit):
    m = m.tz_convert("Asia/Kolkata")
    day = m[m.index.date == want]
    clock = day.index.strftime("%H:%M")
    first = day[(clock >= "09:15") & (clock < "09:25")]
    if len(first) < 2:
        return None
    high = first["High"].max()
    bucket = (day.index - pd.Timedelta(minutes=15)).floor("10min")
    volume10 = day["Volume"].groupby(bucket).cumsum()
    for at, c in day[clock >= "09:25"].iterrows():
        value = c["Close"] * volume10[at]
        if c["Close"] <= high or value <= min_value:
            continue
        distance = flag_distance(np.append(past, c["Close"]), pattern)
        if distance > limit:
            continue
        return {"Time": (at + pd.Timedelta(minutes=5)).strftime("%H:%M"),
                "Price tab": round(c["Close"], 2),
                "Price aakhri": round(day["Close"].iloc[-1], 2),
                "10 min High": round(high, 2),
                "Value (crore)": round(value / 1e7, 2),
                "Flag farak": round(distance, 3)}
    return None


now = pd.Timestamp.now(tz="Asia/Kolkata").date()
want = st.date_input("Date", value=now,
                     min_value=now - pd.Timedelta(days=50), max_value=now)
min_value = st.number_input("10 minute Volume x Close (rupaye)",
                            value=100000000, step=10000000)

limit = st.number_input("Flag match threshold", value=0.15, step=0.01)
points = st.text_input("Flag pattern (15 number)",
                       "196,217,238,258,279,300,321,341,353,364,374,380,370,352,20")

if st.button("Scan", type="primary", use_container_width=True):
    pattern = [float(x) for x in points.split(",") if x.strip()]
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
                past = d[d.index.date < want]["Close"].to_numpy()
                if len(past) < 21:
                    continue
                hit = check(intra[s + ".NS"].dropna(), want, past,
                            pattern, min_value, limit)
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
        done = t
        slots = pd.date_range("09:30", "15:30", freq="5min").strftime("%H:%M").tolist()
        last = done["Time"].max()
        pick = st.select_slider("Time", options=slots,
                                value=last if last in slots else slots[-1])
        upto = done[done["Time"] <= pick]
        new = upto[upto["Time"] == pick]
        st.write(f"**{pick} par naye: {len(new)}**, ab tak kul: {len(upto)}")
        st.dataframe(upto.sort_values("Time", ascending=False),
                     hide_index=True, use_container_width=True, column_config=link)


st.divider()
st.header("Pichle dinon ki history")
days = st.number_input("Kitne trading din", value=10, min_value=1, max_value=30, step=1)

if st.button("History nikalo", use_container_width=True):
    pattern = [float(x) for x in points.split(",") if x.strip()]
    symbols, rows = text.upper().split(), []
    end = now + pd.Timedelta(days=1)
    bar = st.progress(0.0)
    for i in range(0, len(symbols), 100):
        part = symbols[i:i + 100]
        intra = yf.download([x + ".NS" for x in part], period=f"{days}d",
                            interval="5m", group_by="ticker", auto_adjust=True,
                            progress=False, threads=True)
        daily = load_daily(tuple(part), end)
        for s in part:
            try:
                m = intra[s + ".NS"].dropna().tz_convert("Asia/Kolkata")
                d = daily[s + ".NS"].dropna()
            except (KeyError, TypeError):
                continue
            for one in sorted(set(m.index.date)):
                past = d[d.index.date < one]["Close"].to_numpy()
                if len(past) < 21:
                    continue
                hit = check(m, one, past, pattern, min_value, limit)
                if hit:
                    rows.append({"date": one, "Date": one.strftime("%d-%m-%Y"),
                                 "Symbol": s, "Chart": "https://www.tradingview.com/chart/?symbol=NSE:"
                                 + s.replace("&", "_").replace("-", "_"), **hit})
        bar.progress(min((i + 100) / len(symbols), 1.0))
    st.session_state["history"] = pd.DataFrame(rows)

if "history" in st.session_state:
    h = st.session_state["history"]
    if h.empty:
        st.info("In dinon me koi stock match nahi hua.")
    else:
        h = h.sort_values(["date", "Time"], ascending=[False, True]).drop(columns="date")
        h = h.rename(columns={"Price aakhri": "Us din ka close"})
        st.write(f"Kul signals: {len(h)}")
        st.dataframe(h, hide_index=True, use_container_width=True,
                     column_config={"Chart": st.column_config.LinkColumn(
                         "Chart", display_text="Open")})
        st.download_button("Download CSV", h.to_csv(index=False), "history.csv")
