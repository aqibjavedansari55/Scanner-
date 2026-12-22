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

min_pct = st.number_input("Volume kam se kam kitne % zyada ho", value=0.0, step=1.0)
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


@st.cache_data(ttl=3600, show_spinner=False)
def load_old(symbols):
    return yf.download([x + ".NS" for x in symbols], period="1y",
                       group_by="ticker", auto_adjust=True,
                       progress=False, threads=True)


def timeline(symbols, pct_min, want):
    found = []
    for i in range(0, len(symbols), 250):
        part = tuple(symbols[i:i + 250])
        daily = load_old(part)
        intra = yf.download([x + ".NS" for x in part], start=want, end=want + pd.Timedelta(days=1),
                            interval="5m",
                            group_by="ticker", auto_adjust=True,
                            progress=False, threads=True)
        for s in part:
            try:
                d = daily[s + ".NS"].dropna()
                m = intra[s + ".NS"].dropna()
            except KeyError:
                continue
            if m.empty:
                continue
            m = m.tz_convert("Asia/Kolkata")
            day = m.index[-1].date()
            old = d[d.index.date < day]["Volume"].tail(20)
            if len(old) < 20 or old.mean() <= 0:
                continue
            total = m["Volume"].cumsum()
            hit = total[total > old.mean() * (1 + pct_min / 100)]
            if hit.empty:
                continue
            at = hit.index[0]
            found.append({
                "Time": (at + pd.Timedelta(minutes=5)).strftime("%H:%M"),
                "Symbol": s,
                "Chart": "https://www.tradingview.com/chart/?symbol=NSE:" + s.replace("&", "_").replace("-", "_"),
                "Volume % tab": round((total[at] - old.mean()) / old.mean() * 100, 1),
                "Volume % aakhri": round((total.iloc[-1] - old.mean()) / old.mean() * 100, 1),
                "Price tab": round(m.loc[at, "Close"], 2),
                "Price aakhri": round(m["Close"].iloc[-1], 2),
                "Date": day.strftime("%d-%m-%Y"),
            })
    return pd.DataFrame(found)


st.divider()
st.subheader("9:15 se kaunsa stock kab aaya")
now = pd.Timestamp.now(tz="Asia/Kolkata").date()
want = st.date_input("Timeline ki date", value=now,
                     min_value=now - pd.Timedelta(days=55), max_value=now)
if st.button("Timeline banao", use_container_width=True):
    with st.spinner("5 minute ka data aa raha hai..."):
        st.session_state["timeline"] = timeline(text.upper().split(), min_pct, want)

if "timeline" in st.session_state:
    found = st.session_state["timeline"]
    if found.empty:
        st.info("Koi stock nahi mila. Chhutti ho ya data na ho to doosri date chuno.")
    else:
        slots = pd.date_range("09:20", "15:30", freq="5min").strftime("%H:%M").tolist()
        pick = st.select_slider("Time", options=slots, value=found["Time"].max()
                                if found["Time"].max() in slots else slots[-1])
        new = found[found["Time"] == pick]
        upto = found[found["Time"] <= pick].sort_values("Time", ascending=False)
        st.write(f"**{pick} par naye: {len(new)}**, ab tak kul: {len(upto)}")
        st.dataframe(upto, hide_index=True, use_container_width=True,
                     column_config={"Chart": st.column_config.LinkColumn(
                         "Chart", display_text="Open")})


st.divider()
st.subheader("Purani date ka scan")
today = pd.Timestamp.now(tz="Asia/Kolkata").date()
day = st.date_input("Date chuno", value=today - pd.Timedelta(days=1),
                    min_value=today - pd.Timedelta(days=300), max_value=today)

if st.button("Us date ka scan", use_container_width=True):
    rows = []
    symbols = text.upper().split()
    with st.spinner("Purana data aa raha hai..."):
        for i in range(0, len(symbols), 250):
            part = tuple(symbols[i:i + 250])
            data = load_old(part)
            for s in part:
                try:
                    d = data[s + ".NS"].dropna()
                except KeyError:
                    continue
                d = d[d.index.date <= day]
                if len(d) < 21 or d.index[-1].date() != day:
                    continue
                sma = d["Volume"].iloc[-21:-1].mean()
                if sma <= 0:
                    continue
                pct = (d["Volume"].iloc[-1] - sma) / sma * 100
                if pct > min_pct:
                    rows.append({
                        "Symbol": s,
                        "Chart": "https://www.tradingview.com/chart/?symbol=NSE:" + s.replace("&", "_").replace("-", "_"),
                        "% Chg": round((d["Close"].iloc[-1] / d["Close"].iloc[-2] - 1) * 100, 2),
                        "Close": round(d["Close"].iloc[-1], 2),
                        "Volume %": round(pct, 1),
                    })
    if rows:
        t = pd.DataFrame(rows).sort_values("Volume %", ascending=False)
        st.write(f"{day.strftime('%d-%m-%Y')}: {len(t)} stocks")
        st.dataframe(t, hide_index=True, use_container_width=True,
                     column_config={"Chart": st.column_config.LinkColumn(
                         "Chart", display_text="Open")})
    else:
        st.info("Koi stock nahi mila. Chhutti wali date ho to doosri date chuno.")
