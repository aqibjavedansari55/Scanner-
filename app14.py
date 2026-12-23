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


def pivot_levels(d, day, freq, name):
    key = d.index.tz_localize(None).to_period(freq)
    prev = d[key < pd.Period(day, freq)]
    if prev.empty:
        return {}
    key = prev.index.tz_localize(None).to_period(freq)
    last = prev[key == key[-1]]
    h, l, c = last["High"].max(), last["Low"].min(), last["Close"].iloc[-1]
    p = (h + l + c) / 3
    return {name + " R1": 2 * p - l, name + " S1": 2 * p - h}


def find_setup(d, want, near):
    old = d[d.index.date < want]
    if len(old) < 45:
        return None
    y, before = old.iloc[-1], old.iloc[-21:-1]
    small_range = (y["High"] - y["Low"]) < (before["High"] - before["Low"]).mean()
    low_volume = y["Volume"] < before["Volume"].mean()
    if not (small_range and low_volume):
        return None
    day = old.index[-1].date()
    levels = {**pivot_levels(old, day, "W", "Weekly"),
              **pivot_levels(old, day, "M", "Monthly")}
    if not levels:
        return None
    name, level = min(levels.items(), key=lambda x: abs(y["Close"] - x[1]))
    if abs(y["Close"] - level) / y["Close"] * 100 > near:
        return None
    return {"Level": name, "Level price": round(level, 2),
            "Kal High": round(y["High"], 2), "Kal Low": round(y["Low"], 2),
            "day": day}


def find_breakout(m, setup, want, times, last_time):
    m = m.tz_convert("Asia/Kolkata")
    today = m[m.index.date == want]
    past = m[m.index.date < want]
    usual = past.groupby(past.index.time)["Volume"].mean()
    for at, c in today.iterrows():
        end = at + pd.Timedelta(minutes=5)
        if end.strftime("%H:%M") > last_time:
            break
        avg = usual.get(at.time(), 0)
        if not avg or c["Volume"] < times * avg:
            continue
        if c["Close"] > setup["Kal High"]:
            side = "BUY"
        elif c["Close"] < setup["Kal Low"]:
            side = "SELL"
        else:
            continue
        return {"Signal": side, "Time": end.strftime("%H:%M"),
                "Breakout price": round(c["Close"], 2),
                "Volume guna": round(c["Volume"] / avg, 1)}
    return None


st.divider()
st.header("Pivot Breakout scanner")
st.caption("Kal: chhoti range, kam volume, weekly/monthly R1 ya S1 ke paas. "
           "Aaj subah: kal ka High/Low zyada volume se toote.")
now = pd.Timestamp.now(tz="Asia/Kolkata").date()
want = st.date_input("Breakout ki date", value=now, key="bo_date",
                     min_value=now - pd.Timedelta(days=20), max_value=now)
near = st.number_input("Level se doori (% tak)", value=0.7, step=0.1)
times = st.number_input("Volume usual se kitne guna", value=1.5, step=0.1)
last_time = st.select_slider("Breakout kab tak", options=["09:30", "09:45", "10:00",
                             "10:30", "11:00", "12:00", "15:30"], value="10:30")

if st.button("Breakout scan", type="primary", use_container_width=True):
    symbols = text.upper().split()
    setups = {}
    with st.spinner("Kal ka setup dhoond rahe hain..."):
        for i in range(0, len(symbols), 250):
            part = tuple(symbols[i:i + 250])
            data = load_old(part)
            for s in part:
                try:
                    found = find_setup(data[s + ".NS"].dropna(), want, near)
                except KeyError:
                    continue
                if found:
                    setups[s] = found
    done, waiting = [], []
    if setups:
        with st.spinner("Aaj ka breakout check ho raha hai..."):
            intra = yf.download([x + ".NS" for x in setups],
                                start=want - pd.Timedelta(days=30),
                                end=want + pd.Timedelta(days=1), interval="5m",
                                group_by="ticker", auto_adjust=True,
                                progress=False, threads=True)
        for s, setup in setups.items():
            row = {"Symbol": s, "Chart": "https://www.tradingview.com/chart/?symbol=NSE:"
                   + s.replace("&", "_").replace("-", "_")}
            row.update({k: v for k, v in setup.items() if k != "day"})
            try:
                hit = find_breakout(intra[s + ".NS"].dropna(), setup, want,
                                    times, last_time)
            except KeyError:
                hit = None
            if hit:
                done.append({**row, **hit})
            else:
                waiting.append(row)
    link = {"Chart": st.column_config.LinkColumn("Chart", display_text="Open")}
    for title, rows in [("Breakout ho gaya", done),
                        ("Setup bana hai, breakout nahi", waiting)]:
        st.subheader(f"{title}: {len(rows)}")
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True,
                         use_container_width=True, column_config=link)


def box_breakout(m, want, n, width, times):
    m = m.tz_convert("Asia/Kolkata")
    high = m["High"].shift(1).rolling(n).max()
    low = m["Low"].shift(1).rolling(n).min()
    usual = m["Volume"].shift(1).rolling(n).mean()
    tight = (high - low) / low * 100 <= width
    loud = (usual > 0) & (m["Volume"] >= times * usual)
    side = pd.Series("", index=m.index)
    side[tight & loud & (m["Close"] > high)] = "BUY"
    side[tight & loud & (m["Close"] < low)] = "SELL"
    hits = side[(side != "") & (m.index.date == want)]
    if hits.empty:
        return None
    at = hits.index[0]
    return {"Signal": hits.iloc[0],
            "Time": (at + pd.Timedelta(minutes=5)).strftime("%H:%M"),
            "Box High": round(high[at], 2), "Box Low": round(low[at], 2),
            "Breakout price": round(m.loc[at, "Close"], 2),
            "Volume guna": round(m.loc[at, "Volume"] / usual[at], 1),
            "Price aakhri": round(m[m.index.date == want]["Close"].iloc[-1], 2)}


def two_day_breakout(m, d, want, width, times):
    old = d[d.index.date < want]
    if len(old) < 22:
        return None
    box, before = old.iloc[-2:], old.iloc[-22:-2]
    high, low = box["High"].max(), box["Low"].min()
    if (high - low) / low * 100 > width:
        return None
    if not (box["Volume"] < before["Volume"].mean()).all():
        return None
    m = m.tz_convert("Asia/Kolkata")
    days = set(box.index.date)
    usual = m[[x in days for x in m.index.date]]["Volume"].mean()
    if not usual > 0:
        return None
    for at, c in m[m.index.date == want].iterrows():
        if c["Volume"] < times * usual or low <= c["Close"] <= high:
            continue
        return {"Signal": "BUY" if c["Close"] > high else "SELL",
                "Time": (at + pd.Timedelta(minutes=5)).strftime("%H:%M"),
                "Box High": round(high, 2), "Box Low": round(low, 2),
                "Breakout price": round(c["Close"], 2),
                "Volume guna": round(c["Volume"] / usual, 1),
                "Price aakhri": round(m[m.index.date == want]["Close"].iloc[-1], 2)}
    return None


st.divider()
st.header("Box Breakout scanner")
st.caption("5 minute chart: chhoti range aur kam volume, phir bade volume se breakout")
now = pd.Timestamp.now(tz="Asia/Kolkata").date()
want = st.date_input("Date", value=now, key="box_date",
                     min_value=now - pd.Timedelta(days=50), max_value=now)
two = st.toggle("2 din ki tight range aur kam volume", value=False)
width2 = st.number_input("2 din ki range kitne % se chhoti ho", value=3.0, step=0.5)
n = st.number_input("Range me kitni candles", value=36, min_value=6, step=1)
width = st.number_input("Range kitne % se chhoti ho", value=2.5, step=0.1)
times = st.number_input("Breakout volume kitne guna", value=3.0, step=0.5,
                        key="box_times")

if st.button("Box scan", type="primary", use_container_width=True):
    symbols, rows = text.upper().split(), []
    bar = st.progress(0.0)
    for i in range(0, len(symbols), 100):
        part = symbols[i:i + 100]
        intra = yf.download([x + ".NS" for x in part],
                            start=want - pd.Timedelta(days=7),
                            end=want + pd.Timedelta(days=1), interval="5m",
                            group_by="ticker", auto_adjust=True,
                            progress=False, threads=True)
        daily = load_old(tuple(part)) if two else None
        for s in part:
            try:
                hit = two_day_breakout(
                    intra[s + ".NS"].dropna(), daily[s + ".NS"].dropna(),
                    want, width2, times) if two else box_breakout(intra[s + ".NS"].dropna(), want, n, width, times)
            except (KeyError, TypeError):
                continue
            if hit:
                rows.append({"Symbol": s, "Chart": "https://www.tradingview.com/chart/?symbol=NSE:"
                             + s.replace("&", "_").replace("-", "_"), **hit})
        bar.progress(min((i + 100) / len(symbols), 1.0))
    if rows:
        t = pd.DataFrame(rows).sort_values("Time", ascending=False)
        st.subheader(f"{len(t)} stocks")
        st.dataframe(t, hide_index=True, use_container_width=True,
                     column_config={"Chart": st.column_config.LinkColumn(
                         "Chart", display_text="Open")})
    else:
        st.info("Koi box breakout nahi mila.")


def open10(m, want, min_value):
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
    for at, c in day[clock >= "09:25"].iterrows():
        if c["Close"] > high or c["Close"] < low:
            row["Signal"] = "BUY" if c["Close"] > high else "SELL"
            row["Breakout time"] = (at + pd.Timedelta(minutes=5)).strftime("%H:%M")
            break
    return row


st.divider()
st.header("Pehle 10 minute ka breakout")
st.caption("9:15 se 9:25 ka Volume x Close, phir us High ya Low ka breakout")
now = pd.Timestamp.now(tz="Asia/Kolkata").date()
want = st.date_input("Date", value=now, key="o_date",
                     min_value=now - pd.Timedelta(days=50), max_value=now)
min_value = st.number_input("Volume x Close kam se kam (rupaye)",
                            value=100000000, step=10000000)

if st.button("10 minute scan", type="primary", use_container_width=True):
    symbols, rows = text.upper().split(), []
    bar = st.progress(0.0)
    for i in range(0, len(symbols), 100):
        part = symbols[i:i + 100]
        intra = yf.download([x + ".NS" for x in part], start=want,
                            end=want + pd.Timedelta(days=1), interval="5m",
                            group_by="ticker", auto_adjust=True,
                            progress=False, threads=True)
        for s in part:
            try:
                hit = open10(intra[s + ".NS"].dropna(), want, min_value)
            except (KeyError, TypeError):
                continue
            if hit:
                rows.append({"Symbol": s, "Chart": "https://www.tradingview.com/chart/?symbol=NSE:"
                             + s.replace("&", "_").replace("-", "_"), **hit})
        bar.progress(min((i + 100) / len(symbols), 1.0))
    if rows:
        t = pd.DataFrame(rows).sort_values("Value (crore)", ascending=False)
        st.subheader(f"{len(t)} stocks, breakout: {(t['Signal'] != '-').sum()}")
        st.dataframe(t, hide_index=True, use_container_width=True,
                     column_config={"Chart": st.column_config.LinkColumn(
                         "Chart", display_text="Open")})
    else:
        st.info("Koi stock nahi mila. Chhutti ho to doosri date chuno.")
