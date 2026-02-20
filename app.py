"""
Belt Conveyor Monitoring Dashboard
====================================
รันด้วย:  streamlit run app.py

ติดตั้ง dependencies ก่อน:
  pip install streamlit plotly pandas numpy requests

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
แหล่งข้อมูล (ลำดับความสำคัญ)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Google Sheets (ตั้งค่า GSHEET_ID ด้านล่าง + ตรวจสอบชื่อแท็บใน SHEET_NAMES)
   → Spreadsheet ต้อง Share: "Anyone with the link → Viewer"
2. ไฟล์ CSV ในโฟลเดอร์เดียวกับ app.py หรือในโฟลเดอร์ data/
3. Sample data สำหรับ demo (ถ้าไม่มีทั้งคู่)
"""

# ── Standard library ─────────────────────────────────────────────────────────
import os, glob, re, io, warnings
from datetime import datetime

# ── Third-party ──────────────────────────────────────────────────────────────
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

warnings.filterwarnings("ignore")

# ═════════════════════════════════════════════════════════════════════════════
#  ⚙️  CONFIG — แก้ค่าตรงนี้ให้ตรงกับ Google Sheets ของคุณ
# ═════════════════════════════════════════════════════════════════════════════

GSHEET_ID = "1r71wJW-eyhUrDeU-xPS1LApdbfNf7ROb0u4sTeJX_S8"

# ชื่อแท็บ (sheet tab names) ใน Google Sheets — แก้ให้ตรงกับชื่อจริง
SHEET_NAMES = {
    "belt_cv_line": "Belt CV Line",
    "belt_equip":   "Belt Equipment",
    "record":       "Record",
    "install_log":  "Install Log",
    "form_smu":     "Form SMU",
    # Data Line tabs: {line_label: tab_name_in_gsheet}
    "data_lines": {
        "S1":  "Data Line S1",
        "S2C": "Data Line S2C",
        "S3":  "Data Line S3",
        "S4A": "Data Line S4A",
        "S4B": "Data Line S4B",
        "S5":  "Data Line S5",
    },
    # Map tabs: {line_label: tab_name_in_gsheet}
    "maps": {
        "S1":  "Map S1",
        "S2C": "Map S2C",
        "S3":  "Map S3",
        "S4A": "Map S4A",
        "S4B": "Map S4B",
        "S5":  "Map S5",
    },
}

# SMU Thresholds (hours)
SMU_GREEN  = 15_000
SMU_YELLOW = 35_000

# Damage column keywords (Thai / English)
DAMAGE_KEYS_TH = ["รอยบาด", "รอยฉีก", "รูพรุน", "ขอบหลุด", "อื่นๆ"]
DAMAGE_KEYS_EN = ["cut", "tear", "hole", "edge", "damage", "other"]

# Color palette
C_OK   = "#2ecc71"
C_WARN = "#f39c12"
C_CRIT = "#e74c3c"
C_BLUE = "#3498db"
C_PURP = "#9b59b6"

# Page labels
P_OVERVIEW = "📊 Executive Overview"
P_WEAR     = "📈 Wear & Tear Trends"
P_MAP      = "🗺️ Belt Joint Map"
P_MAINT    = "🔧 Maintenance Logs"


# ═════════════════════════════════════════════════════════════════════════════
#  GOOGLE SHEETS FETCH
# ═════════════════════════════════════════════════════════════════════════════

def gsheet_csv_url(tab_name: str) -> str:
    """URL สำหรับ export CSV จากชื่อแท็บ"""
    encoded = tab_name.replace(" ", "%20")
    return (f"https://docs.google.com/spreadsheets/d/{GSHEET_ID}"
            f"/gviz/tq?tqx=out:csv&sheet={encoded}")


@st.cache_data(ttl=300, show_spinner=False)
def fetch_gsheet(tab_name: str) -> pd.DataFrame | None:
    """ดึงข้อมูลจาก Google Sheets แท็บที่ระบุ (cache 5 นาที)"""
    try:
        import requests
        resp = requests.get(gsheet_csv_url(tab_name), timeout=20)
        if resp.status_code == 200 and len(resp.content) > 50:
            df = pd.read_csv(io.StringIO(resp.text))
            df.columns = df.columns.str.strip()
            for col in df.select_dtypes("object"):
                df[col] = df[col].astype(str).str.strip().replace("nan", "")
            if df.empty or (len(df.columns) == 1 and "error" in df.columns[0].lower()):
                return None
            return df
    except Exception as e:
        st.sidebar.warning(f"⚠️ GSheet '{tab_name}': {e}")
    return None


# ═════════════════════════════════════════════════════════════════════════════
#  LOCAL FILE HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def _search_dirs():
    base = os.path.dirname(os.path.abspath(__file__))
    return [base, os.path.join(base, "data")]


def find_local(filename: str) -> str | None:
    for d in _search_dirs():
        for f in glob.glob(os.path.join(d, "*.csv")):
            if os.path.basename(f).lower() == filename.lower():
                return f
    return None


def _read_csv(path: str) -> pd.DataFrame:
    for enc in ("utf-8", "utf-8-sig", "cp874", "tis-620", "latin-1"):
        try:
            df = pd.read_csv(path, encoding=enc)
            df.columns = df.columns.str.strip()
            for col in df.select_dtypes("object"):
                df[col] = df[col].astype(str).str.strip().replace("nan", "")
            return df
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Cannot decode: {path}")


def discover_line_csvs(prefix: str) -> dict:
    pat = re.compile(rf"^{re.escape(prefix)}\s+(.+)\.csv$", re.I)
    result = {}
    for d in _search_dirs():
        for f in glob.glob(os.path.join(d, "*.csv")):
            m = pat.match(os.path.basename(f))
            if m:
                result[m.group(1).strip()] = f
    return result


# ═════════════════════════════════════════════════════════════════════════════
#  SAMPLE DATA (fallback เมื่อไม่มี GSheet / CSV)
# ═════════════════════════════════════════════════════════════════════════════

def _s_cv_line():
    rng = np.random.default_rng(42)
    lines = ["S1","S2C","S3","S4A","S4B","S5"]
    return pd.DataFrame({
        "Line": lines,
        "Total Length (m)": rng.integers(200, 1200, 6),
        "SMU (hrs)": rng.integers(5000, 55000, 6),
        "Status": rng.choice(["Active","Standby","Maintenance"], 6),
        "Operational %": rng.uniform(60, 100, 6).round(1),
    })

def _s_equip():
    rng = np.random.default_rng(7)
    lines = ["S1","S1","S2C","S2C","S3","S4A","S4B","S5"]
    return pd.DataFrame({
        "Equipment ID": [f"EQ-{i:03d}" for i in range(1,9)],
        "Line": lines,
        "SMU (hrs)": rng.integers(3000, 58000, 8),
        "Brand": rng.choice(["ContiTech","Fenner","Sempertrans","Bridgestone"], 8),
        "Width (mm)": rng.choice([800,1000,1200,1400], 8),
    })

def _s_data_line(line):
    rng = np.random.default_rng(hash(line) % 9999)
    q   = pd.date_range("2015-01-01", periods=36, freq="QE")
    t   = np.clip(rng.uniform(18,22) - np.linspace(0,rng.uniform(4,8),36) + rng.normal(0,.3,36), 8, 25)
    h   = np.clip(rng.uniform(60,75) - np.linspace(0,rng.uniform(5,12),36) + rng.normal(0,1,36), 40, 80)
    return pd.DataFrame({"Quarter":q, "Thickness":t.round(2), "Hardness":h.round(2), "Line":line})

def _s_map(line):
    rng = np.random.default_rng(hash(line+"map") % 9999)
    n   = int(rng.integers(6, 15))
    dmg = [rng.choice(["","","","บาดลึก 3cm","ฉีก 5cm","รูขนาด 2cm"],
                       p=[.5,.15,.15,.07,.07,.06]) for _ in range(n)]
    return pd.DataFrame({
        "Joint":      [f"J{i}" for i in range(1, n+1)],
        "Length (m)": rng.integers(20, 180, n),
        "Brand":      rng.choice(["ContiTech","Fenner","Sempertrans","Local"], n),
        "รอยบาด":     [d if "บาด" in d else "" for d in dmg],
        "รอยฉีก":     [d if "ฉีก" in d else "" for d in dmg],
        "รูพรุน":      [d if "รู"   in d else "" for d in dmg],
    })

def _s_record():
    rng = np.random.default_rng(11)
    d   = pd.date_range("2022-01-01", periods=30, freq="16D")
    return pd.DataFrame({
        "Date": d,
        "Line": rng.choice(["S1","S2C","S3","S4A"], 30),
        "Work Order": [f"WO-{i:04d}" for i in range(1,31)],
        "Type": rng.choice(["Replacement","Inspection","Emergency Repair","PM"], 30),
        "Technician": rng.choice(["Somchai K.","Prasert W.","Team A"], 30),
        "Remarks": rng.choice(["Completed OK","Pending parts","Escalated",""], 30),
    })

def _s_install():
    rng = np.random.default_rng(22)
    d   = pd.date_range("2023-01-01", periods=20, freq="20D")
    return pd.DataFrame({
        "Install Date": d,
        "Line": rng.choice(["S1","S2C","S3"], 20),
        "Brand": rng.choice(["ContiTech","Fenner","Sempertrans"], 20),
        "Width (mm)": rng.choice([800,1000,1200], 20),
        "Length (m)": rng.integers(50, 400, 20),
        "Stock Qty": rng.integers(0, 5, 20),
        "Notes": rng.choice(["New install","Replacement","Spare added",""], 20),
    })


# ═════════════════════════════════════════════════════════════════════════════
#  UNIFIED LOADERS  (GSheet → Local CSV → Sample)
# ═════════════════════════════════════════════════════════════════════════════

def _load(tab_key, local_fname, fallback_fn):
    tab_name = SHEET_NAMES.get(tab_key)
    if tab_name:
        df = fetch_gsheet(tab_name)
        if df is not None and not df.empty:
            return df
    path = find_local(local_fname)
    if path:
        return _read_csv(path)
    return fallback_fn()


@st.cache_data(ttl=300, show_spinner=False)
def load_cv_line(): return _load("belt_cv_line", "Belt CV Line.csv",  _s_cv_line)

@st.cache_data(ttl=300, show_spinner=False)
def load_equip():   return _load("belt_equip",   "Belt Equipment.csv", _s_equip)

@st.cache_data(ttl=300, show_spinner=False)
def load_record():  return _load("record",       "Record.csv",          _s_record)

@st.cache_data(ttl=300, show_spinner=False)
def load_install(): return _load("install_log",  "Install Log.csv",    _s_install)


@st.cache_data(ttl=300, show_spinner=False)
def load_data_line(line: str) -> pd.DataFrame:
    tab = SHEET_NAMES["data_lines"].get(line)
    if tab:
        df = fetch_gsheet(tab)
        if df is not None and not df.empty:
            return df
    for fname in [f"Data Line {line}.csv", f"Data Line_{line}.csv"]:
        p = find_local(fname)
        if p: return _read_csv(p)
    return _s_data_line(line)


@st.cache_data(ttl=300, show_spinner=False)
def load_map(line: str) -> pd.DataFrame:
    tab = SHEET_NAMES["maps"].get(line)
    if tab:
        df = fetch_gsheet(tab)
        if df is not None and not df.empty:
            return df
    for fname in [f"Map {line}.csv", f"Map_{line}.csv"]:
        p = find_local(fname)
        if p: return _read_csv(p)
    return _s_map(line)


# ═════════════════════════════════════════════════════════════════════════════
#  COLUMN RESOLUTION HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def rcol(df, candidates):
    lm = {c.lower(): c for c in df.columns}
    for c in candidates:
        if c in df.columns: return c
        if c.lower() in lm: return lm[c.lower()]
    return None

def smu_col(df):  return rcol(df, ["SMU (hrs)","SMU","SMU(hrs)","Hours","Working Hours","SMU_hrs","ชั่วโมง"])
def line_col(df): return rcol(df, ["Line","CV Line","Conveyor Line","line","สาย","สายพาน"])
def len_col(df):  return rcol(df, ["Total Length (m)","Length (m)","Length","length_m","ความยาว"])

def smu_stage(v):
    try: v = float(v)
    except: return "Unknown"
    if v < SMU_GREEN:  return f"< {SMU_GREEN//1000}k hrs ✅"
    if v < SMU_YELLOW: return f"{SMU_GREEN//1000}k–{SMU_YELLOW//1000}k hrs ⚠️"
    return f"> {SMU_YELLOW//1000}k hrs 🔴"


# ═════════════════════════════════════════════════════════════════════════════
#  PAGE 1 — EXECUTIVE OVERVIEW
# ═════════════════════════════════════════════════════════════════════════════

def page_overview():
    st.header("📊 Executive Overview")
    st.caption("ภาพรวม KPI จาก Belt CV Line และ Belt Equipment")

    with st.spinner("กำลังโหลดข้อมูล..."):
        cv = load_cv_line()
        eq = load_equip()

    cv.columns = cv.columns.str.strip()
    eq.columns = eq.columns.str.strip()

    sc = smu_col(cv);  lc = line_col(cv);  lenc = len_col(cv)
    se = smu_col(eq);  le = line_col(eq)

    total_lines  = cv[lc].nunique() if lc else len(cv)
    total_length = pd.to_numeric(cv[lenc], errors="coerce").sum() if lenc else 0

    if se:
        eq["_smu"] = pd.to_numeric(eq[se], errors="coerce")
        crit = int((eq["_smu"] >= SMU_YELLOW).sum())
        warn = int(((eq["_smu"] >= SMU_GREEN) & (eq["_smu"] < SMU_YELLOW)).sum())
        ok   = int(len(eq) - crit - warn)
    else:
        crit = warn = ok = 0

    # ── KPI Row ───────────────────────────────────────────────────────────────
    k1,k2,k3,k4,k5 = st.columns(5)
    k1.metric("🔗 Total Lines",        total_lines)
    k2.metric("📏 Belt Length (m)",    f"{total_length:,.0f}")
    k3.metric("✅ Healthy Units",       ok)
    k4.metric("⚠️ Monitor",            warn)
    k5.metric("🔴 Critical SMU",        crit,
              delta=f"≥{SMU_YELLOW//1000}k hrs" if crit else None,
              delta_color="inverse")

    st.divider()

    col_l, col_r = st.columns(2)

    # ── SMU Life Stage Stacked Bar ────────────────────────────────────────────
    with col_l:
        if se and le:
            eq["Stage"] = eq["_smu"].apply(smu_stage)
            s_order = [f"< {SMU_GREEN//1000}k hrs ✅",
                       f"{SMU_GREEN//1000}k–{SMU_YELLOW//1000}k hrs ⚠️",
                       f"> {SMU_YELLOW//1000}k hrs 🔴"]
            cmap = {s_order[0]: C_OK, s_order[1]: C_WARN, s_order[2]: C_CRIT}
            grp  = eq.groupby([le,"Stage"]).size().reset_index(name="Count")
            fig  = px.bar(grp, x=le, y="Count", color="Stage",
                          color_discrete_map=cmap,
                          category_orders={"Stage": s_order},
                          barmode="stack",
                          title="SMU Life Stage — Equipment per Line",
                          labels={le:"Line","Count":"# Equipment"},
                          template="plotly_dark")
            fig.update_layout(plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)",
                              legend_title="SMU Stage", legend=dict(orientation="h", y=-0.3))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("ไม่พบคอลัมน์ SMU/Line ใน Belt Equipment")

    # ── SMU Histogram ─────────────────────────────────────────────────────────
    with col_r:
        if se:
            fig2 = px.histogram(eq.dropna(subset=["_smu"]), x="_smu", nbins=15,
                                title="SMU Distribution (All Equipment)",
                                labels={"_smu":"SMU (hrs)","count":"# Equipment"},
                                template="plotly_dark",
                                color_discrete_sequence=[C_BLUE])
            fig2.add_vline(x=SMU_GREEN,  line_dash="dash", line_color=C_OK,
                           annotation_text=f"Healthy {SMU_GREEN//1000}k", annotation_position="top right")
            fig2.add_vline(x=SMU_YELLOW, line_dash="dash", line_color=C_CRIT,
                           annotation_text=f"Critical {SMU_YELLOW//1000}k", annotation_position="top right")
            fig2.update_layout(plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig2, use_container_width=True)

    # ── Operational % Bar ─────────────────────────────────────────────────────
    op = rcol(cv, ["Operational %","Operational","Availability %","Availability","ความพร้อมใช้"])
    if op and lc:
        cv["_op"] = pd.to_numeric(cv[op], errors="coerce")
        fig3 = px.bar(cv.dropna(subset=["_op"]), x=lc, y="_op",
                      color="_op",
                      color_continuous_scale=[C_CRIT, C_WARN, C_OK],
                      range_color=[50,100], text_auto=".1f",
                      title="Operational Availability (%) by Line",
                      labels={lc:"Line","_op":"Availability (%)"},
                      template="plotly_dark")
        fig3.update_layout(coloraxis_showscale=False, yaxis_range=[0,115],
                           plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)")
        fig3.update_traces(textposition="outside")
        st.plotly_chart(fig3, use_container_width=True)

    with st.expander("📄 Raw Data — Belt CV Line"):
        st.dataframe(cv, use_container_width=True)
    with st.expander("📄 Raw Data — Belt Equipment"):
        st.dataframe(eq, use_container_width=True)


# ═════════════════════════════════════════════════════════════════════════════
#  PAGE 2 — WEAR & TEAR TRENDS
# ═════════════════════════════════════════════════════════════════════════════

def page_wear():
    st.header("📈 Wear & Tear Trends")
    st.caption("ติดตามการสึกหรอของความหนา (Thickness) และความแข็ง (Hardness) ตามเวลา")

    configured = list(SHEET_NAMES["data_lines"].keys())
    discovered = list(discover_line_csvs("Data Line").keys())
    all_lines  = sorted(set(configured + discovered)) or ["S1","S2C","S3"]

    c1, c2 = st.columns([2,5])
    line   = c1.selectbox("เลือก Conveyor Line", all_lines)

    with st.spinner(f"กำลังโหลด Line {line}..."):
        df = load_data_line(line)
    df.columns = df.columns.str.strip()

    tcol = rcol(df, ["Quarter","Date","Period","Month","quarter","date","วันที่","ไตรมาส"])
    thk  = rcol(df, ["Thickness","thickness","Belt Thickness","Top Cover","ความหนา"])
    hrd  = rcol(df, ["Hardness","hardness","Shore A","ShoreA","Hard","ความแข็ง"])

    if not tcol:
        for col in df.columns:
            try: pd.to_datetime(df[col]); tcol = col; break
            except: pass

    if tcol:
        df[tcol] = pd.to_datetime(df[tcol], errors="coerce")
        df = df.sort_values(tcol)

    if not thk and not hrd:
        st.warning(f"ไม่พบคอลัมน์ Thickness/Hardness สำหรับ Line {line} | คอลัมน์: " + ", ".join(df.columns))
        st.dataframe(df, use_container_width=True)
        return

    if tcol:
        rng_str = f"{df[tcol].min().strftime('%b %Y')} → {df[tcol].max().strftime('%b %Y')}"
        c2.info(f"📅 {rng_str}  |  {len(df)} จุดข้อมูล")

    # ── Dual-axis chart ───────────────────────────────────────────────────────
    fig = go.Figure()
    x   = df[tcol] if tcol else df.index

    if thk:
        y_thk = pd.to_numeric(df[thk], errors="coerce")
        fig.add_trace(go.Scatter(x=x, y=y_thk, name="Thickness (mm)",
                                 mode="lines+markers",
                                 line=dict(color=C_BLUE, width=2.5),
                                 marker=dict(size=7), yaxis="y1"))
        valid = y_thk.dropna()
        if len(valid) > 2:
            idx  = np.arange(len(df))
            z    = np.polyfit(idx, pd.to_numeric(df[thk], errors="coerce").fillna(method="ffill"), 1)
            fig.add_trace(go.Scatter(x=x, y=np.poly1d(z)(idx),
                                     name="Trend (Thickness)",
                                     mode="lines", opacity=0.5,
                                     line=dict(color=C_BLUE, dash="dash", width=1.5),
                                     yaxis="y1"))

    if hrd:
        fig.add_trace(go.Scatter(x=x, y=pd.to_numeric(df[hrd], errors="coerce"),
                                 name="Hardness (Shore A)",
                                 mode="lines+markers",
                                 line=dict(color=C_WARN, width=2.5),
                                 marker=dict(size=7, symbol="diamond"),
                                 yaxis="y2"))

    fig.update_layout(
        title=f"Belt Wear & Hardness Trend — Line {line}",
        template="plotly_dark",
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(title="Quarter / Date", showgrid=True, gridcolor="rgba(255,255,255,0.08)"),
        yaxis=dict(title="Thickness (mm)", titlefont=dict(color=C_BLUE),
                   tickfont=dict(color=C_BLUE), showgrid=True, gridcolor="rgba(255,255,255,0.08)"),
        yaxis2=dict(title="Hardness (Shore A)", titlefont=dict(color=C_WARN),
                    tickfont=dict(color=C_WARN), overlaying="y", side="right", showgrid=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified", height=450,
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Health meters ─────────────────────────────────────────────────────────
    if thk:
        try:
            nums    = pd.to_numeric(df[thk], errors="coerce").dropna()
            initial = float(nums.iloc[0]);  latest = float(nums.iloc[-1])
            pct     = max(0, min(100, latest / initial * 100)) if initial else 0
            wear    = (initial - latest) / max(len(df)-1, 1)
            label   = "🟢 ดี" if pct>60 else ("🟡 เฝ้าระวัง" if pct>35 else "🔴 วิกฤต")

            m1,m2,m3 = st.columns(3)
            m1.metric("ความหนาเริ่มต้น",  f"{initial:.2f} mm")
            m2.metric("ความหนาล่าสุด",   f"{latest:.2f} mm",
                      delta=f"{latest-initial:.2f} mm", delta_color="inverse")
            m3.metric("อัตราสึกหรอ",      f"{wear:.3f} mm/quarter")
            st.markdown(f"**Remaining Thickness: {pct:.1f}% — {label}**")
            st.progress(int(pct))
        except (IndexError, ValueError):
            pass

    with st.expander("📄 ดูข้อมูลดิบ"):
        st.dataframe(df.reset_index(drop=True), use_container_width=True)


# ═════════════════════════════════════════════════════════════════════════════
#  PAGE 3 — BELT JOINT MAP
# ═════════════════════════════════════════════════════════════════════════════

def page_map():
    st.header("🗺️ Belt Joint Map")
    st.caption("🟢 สีเขียว = ไม่มีความเสียหาย  |  🔴 สีแดง = มีรายการความเสียหาย")

    configured = list(SHEET_NAMES["maps"].keys())
    discovered = list(discover_line_csvs("Map").keys())
    all_lines  = sorted(set(configured + discovered)) or ["S1","S2C","S3"]

    line = st.selectbox("เลือก Conveyor Line", all_lines, key="map_line")

    with st.spinner("กำลังโหลด Joint Map..."):
        df = load_map(line)
    df.columns = df.columns.str.strip()

    jcol = rcol(df, ["Joint","Joint ID","joint","Segment","ข้อต่อ","จุด"])
    lcol = rcol(df, ["Length (m)","Length","length","Len (m)","ความยาว"])
    bcol = rcol(df, ["Brand","brand","Manufacturer","ยี่ห้อ"])
    dmg  = [c for c in df.columns if any(k in c for k in DAMAGE_KEYS_TH + DAMAGE_KEYS_EN)]

    if not jcol or not lcol:
        st.warning("ไม่พบคอลัมน์ Joint หรือ Length — คอลัมน์: " + ", ".join(df.columns))
        st.dataframe(df)
        return

    df["_len"]  = pd.to_numeric(df[lcol], errors="coerce").fillna(0)
    df["_dmg"]  = (df[dmg].apply(
        lambda r: any(str(v).strip() not in ("","0","nan","-") for v in r), axis=1)
    ) if dmg else False
    df["_color"]  = df["_dmg"].map({True: C_CRIT, False: C_OK})
    df["_status"] = df["_dmg"].map({True: "⚠️ เสียหาย", False: "✅ ปกติ"})

    def hover(row):
        parts = [f"<b>{row[jcol]}</b>", f"ความยาว: {row['_len']:.0f} m"]
        if bcol: parts.append(f"Brand: {row[bcol]}")
        for d in dmg:
            v = str(row.get(d,"")).strip()
            if v and v not in ("","0","nan","-"): parts.append(f"{d}: {v}")
        parts.append(row["_status"])
        return "<br>".join(parts)

    df = df.reset_index(drop=True)
    df["_hover"] = df.apply(hover, axis=1)
    df["_start"] = df["_len"].cumsum().shift(1).fillna(0)
    total_m      = df["_len"].sum()

    # ── Gantt-style bar ───────────────────────────────────────────────────────
    fig = go.Figure()
    for _, row in df.iterrows():
        fig.add_trace(go.Bar(
            x=[row["_len"]], y=["Belt"], base=row["_start"],
            orientation="h",
            marker_color=row["_color"],
            marker_line=dict(color="rgba(255,255,255,0.35)", width=0.8),
            hovertemplate=row["_hover"] + "<extra></extra>",
            name=row[jcol], showlegend=False,
            text=row[jcol] if row["_len"] > total_m * 0.035 else "",
            textposition="inside", insidetextanchor="middle",
            textfont=dict(color="white", size=10),
        ))
    for name, color in [("✅ ไม่มีความเสียหาย", C_OK), ("⚠️ มีความเสียหาย", C_CRIT)]:
        fig.add_trace(go.Bar(x=[0], y=["Belt"], orientation="h",
                             marker_color=color, name=name, showlegend=True))

    fig.update_layout(
        title=f"Belt Joint Map — Line {line}  |  รวม {total_m:,.0f} m  |  {len(df)} ข้อต่อ",
        barmode="stack", template="plotly_dark",
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(title="ระยะทางตามสายพาน (m)", showgrid=True,
                   gridcolor="rgba(255,255,255,0.1)"),
        yaxis=dict(showticklabels=False), height=230,
        margin=dict(l=20,r=20,t=60,b=20),
        legend=dict(orientation="h", y=-0.45, x=0),
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Summary KPIs ──────────────────────────────────────────────────────────
    n_dmg   = int(df["_dmg"].sum())
    n_ok    = len(df) - n_dmg
    dmg_len = df.loc[df["_dmg"], "_len"].sum()

    a,b,c,d = st.columns(4)
    a.metric("ข้อต่อทั้งหมด",        len(df))
    b.metric("✅ ข้อต่อปกติ",        n_ok)
    c.metric("⚠️ ข้อต่อเสียหาย",     n_dmg)
    d.metric("📏 ความยาวที่เสียหาย",  f"{dmg_len:,.0f} m")

    # ── Filter table ──────────────────────────────────────────────────────────
    show_all = st.toggle("แสดงทั้งหมด (รวมข้อต่อปกติ)", value=False)
    disp     = df if show_all else df[df["_dmg"]]
    show_cols = [c for c in [jcol, lcol, bcol] + dmg + ["_status"] if c and c in disp.columns]
    show_df   = disp[show_cols].rename(columns={"_status":"Status"}).reset_index(drop=True)

    def hl(row):
        clr = "background-color:rgba(231,76,60,0.18)" if "เสียหาย" in str(row.get("Status","")) else ""
        return [clr]*len(row)

    st.dataframe(show_df.style.apply(hl, axis=1), use_container_width=True, height=350)

    if bcol:
        with st.expander("📊 Brand Distribution by Length"):
            bg = df.groupby(bcol)["_len"].sum().reset_index()
            fp = px.pie(bg, names=bcol, values="_len", hole=0.5,
                        title="สัดส่วน Brand ตามความยาวสายพาน",
                        template="plotly_dark",
                        color_discrete_sequence=px.colors.qualitative.Set2)
            fp.update_layout(plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fp, use_container_width=True)


# ═════════════════════════════════════════════════════════════════════════════
#  PAGE 4 — MAINTENANCE LOGS
# ═════════════════════════════════════════════════════════════════════════════

def page_maint():
    st.header("🔧 Maintenance Logs")

    tab1, tab2 = st.tabs(["📋 Maintenance Records", "📦 Install Log & Inventory"])

    # ── TAB 1: Records ────────────────────────────────────────────────────────
    with tab1:
        with st.spinner("กำลังโหลด Record..."):
            rec = load_record()
        rec.columns = rec.columns.str.strip()

        dc  = rcol(rec, ["Date","date","Work Date","วันที่"])
        lc  = line_col(rec)
        tyc = rcol(rec, ["Type","Work Type","Category","ประเภท"])

        if dc: rec[dc] = pd.to_datetime(rec[dc], errors="coerce")

        f1,f2,f3 = st.columns(3)
        filt = rec.copy()

        if lc:
            opts = ["ทั้งหมด"] + sorted(filt[lc].dropna().unique().tolist())
            sel  = f1.selectbox("Line", opts, key="r_line")
            if sel != "ทั้งหมด": filt = filt[filt[lc]==sel]

        if tyc:
            opts = ["ทั้งหมด"] + sorted(filt[tyc].dropna().unique().tolist())
            sel  = f2.selectbox("ประเภทงาน", opts, key="r_type")
            if sel != "ทั้งหมด": filt = filt[filt[tyc]==sel]

        if dc and pd.api.types.is_datetime64_any_dtype(filt[dc]):
            try:
                mn = filt[dc].min().date(); mx = filt[dc].max().date()
                dr = f3.date_input("ช่วงวันที่", value=(mn,mx), key="r_date")
                if len(dr)==2:
                    filt = filt[(filt[dc].dt.date >= dr[0]) & (filt[dc].dt.date <= dr[1])]
            except Exception:
                pass

        st.info(f"แสดง **{len(filt)}** / **{len(rec)}** รายการ")
        st.dataframe(filt.reset_index(drop=True), use_container_width=True, height=350)

        if dc and pd.api.types.is_datetime64_any_dtype(filt[dc]) and len(filt)>0:
            freq = filt.set_index(dc).resample("ME").size().reset_index(name="Count")
            fig  = px.bar(freq, x=dc, y="Count",
                          title="ปริมาณงาน Maintenance รายเดือน",
                          template="plotly_dark",
                          color_discrete_sequence=[C_BLUE])
            fig.update_layout(plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True)

    # ── TAB 2: Install Log ────────────────────────────────────────────────────
    with tab2:
        with st.spinner("กำลังโหลด Install Log..."):
            inst = load_install()
        inst.columns = inst.columns.str.strip()

        lci  = line_col(inst)
        bci  = rcol(inst, ["Brand","ยี่ห้อ","Manufacturer"])
        stki = rcol(inst, ["Stock Qty","Stock","Qty","Quantity","สต็อก"])
        dci  = rcol(inst, ["Install Date","Date","วันที่ติดตั้ง"])

        if dci: inst[dci] = pd.to_datetime(inst[dci], errors="coerce")

        g1,g2 = st.columns(2)
        fi = inst.copy()

        if lci:
            opts = ["ทั้งหมด"] + sorted(fi[lci].dropna().unique().tolist())
            sel  = g1.selectbox("Line", opts, key="i_line")
            if sel!="ทั้งหมด": fi = fi[fi[lci]==sel]

        if bci:
            opts = ["ทั้งหมด"] + sorted(fi[bci].dropna().unique().tolist())
            sel  = g2.selectbox("Brand", opts, key="i_brand")
            if sel!="ทั้งหมด": fi = fi[fi[bci]==sel]

        st.dataframe(fi.reset_index(drop=True), use_container_width=True, height=300)

        if stki:
            fi["_s"] = pd.to_numeric(fi[stki], errors="coerce").fillna(0)
            ts = int(fi["_s"].sum()); zs = int((fi["_s"]==0).sum())
            s1,s2 = st.columns(2)
            s1.metric("📦 สต็อกรวม (ที่กรอง)", ts)
            s2.metric("🚨 รายการที่สต็อก = 0",  zs,
                      delta=f"{zs} items" if zs else None, delta_color="inverse")

            if bci and ts>0:
                bd = fi.groupby(bci)["_s"].sum().reset_index()
                fp = px.pie(bd, names=bci, values="_s", hole=0.5,
                            title="สต็อกสำรองแยกตาม Brand",
                            template="plotly_dark",
                            color_discrete_sequence=px.colors.qualitative.Set2)
                fp.update_layout(plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(fp, use_container_width=True)

        if dci and pd.api.types.is_datetime64_any_dtype(fi[dci]) and len(fi)>0:
            with st.expander("📈 Timeline การติดตั้ง"):
                tl = fi.dropna(subset=[dci]).set_index(dci).resample("ME").size().reset_index(name="Count")
                ft = px.line(tl, x=dci, y="Count", markers=True,
                             title="จำนวนการติดตั้งรายเดือน",
                             template="plotly_dark",
                             color_discrete_sequence=[C_OK])
                ft.update_layout(plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)")
                st.plotly_chart(ft, use_container_width=True)


# ═════════════════════════════════════════════════════════════════════════════
#  MAIN APP SHELL
# ═════════════════════════════════════════════════════════════════════════════

def main():
    st.set_page_config(
        page_title="Belt Conveyor Dashboard",
        page_icon="⚙️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    st.markdown("""
    <style>
    [data-testid="stSidebar"] { background: #0d1117; }
    [data-testid="stMetric"] {
        background: rgba(255,255,255,0.04);
        border-radius: 12px;
        padding: 14px 18px;
        border: 1px solid rgba(255,255,255,0.07);
    }
    .stProgress > div > div { border-radius: 8px; }
    </style>
    """, unsafe_allow_html=True)

    with st.sidebar:
        st.markdown("## ⚙️ Belt Conveyor")
        st.markdown("**Monitoring Dashboard**")
        st.divider()

        page = st.radio("เมนู", [P_OVERVIEW, P_WEAR, P_MAP, P_MAINT],
                        label_visibility="collapsed")
        st.divider()

        st.markdown("**🌐 Data Source**")
        st.caption(f"Google Sheets ID:\n`{GSHEET_ID[:12]}...`")
        st.caption("Fallback: Local CSV → Sample data")

        if st.button("🔄 Reload / Clear Cache"):
            st.cache_data.clear()
            st.rerun()

        st.divider()
        st.caption(
            f"SMU Thresholds:\n"
            f"🟢 < {SMU_GREEN//1000}k hrs (Healthy)\n"
            f"🟡 < {SMU_YELLOW//1000}k hrs (Monitor)\n"
            f"🔴 ≥ {SMU_YELLOW//1000}k hrs (Critical)"
        )
        st.caption(f"🕐 {datetime.now().strftime('%d %b %Y  %H:%M')}")

    if   page == P_OVERVIEW: page_overview()
    elif page == P_WEAR:     page_wear()
    elif page == P_MAP:      page_map()
    elif page == P_MAINT:    page_maint()


if __name__ == "__main__":
    main()
