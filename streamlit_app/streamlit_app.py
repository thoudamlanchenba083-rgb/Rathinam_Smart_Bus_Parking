"""
Rathinam Smart Bus Parking - Streamlit dashboard
================================================
Standalone version of the project's parking logic (no Django / database needed).

* Blocking rule  : a parked bus is BLOCKED when another parked bus in the same
                   row has a lower slot number (it sits between it and the gate).
* Optimiser      : earliest-departing buses go to the slots nearest the gate
                   (lowest slot numbers), same idea as optimization/engine.py.

Run locally:   streamlit run streamlit_app.py
"""
from datetime import time
from string import ascii_uppercase

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Rathinam Smart Bus Parking", page_icon="🚌", layout="wide")

# --------------------------------------------------------------------------- #
# Demo data (replace in the UI or by uploading a CSV)
# --------------------------------------------------------------------------- #
DEMO_BUSES = [
    # bus_number, route, departure, slot
    ("TN-01", "Gandhipuram", "16:30", "A1"),
    ("TN-02", "Pollachi", "15:45", "A2"),
    ("TN-03", "Singanallur", "16:00", "A3"),
    ("TN-04", "Saibaba Colony", "17:00", "B1"),
    ("TN-05", "Ukkadam", "15:30", "B2"),
    ("TN-06", "Peelamedu", "16:15", "B3"),
    ("TN-07", "Mettupalayam", "16:45", "C1"),
    ("TN-08", "Kinathukadavu", "15:40", "C2"),
]


def demo_df() -> pd.DataFrame:
    return pd.DataFrame(DEMO_BUSES, columns=["bus_number", "route", "departure", "slot"])


# --------------------------------------------------------------------------- #
# Core logic
# --------------------------------------------------------------------------- #
def slot_label(row: str, n: int) -> str:
    return f"{row}{n}"


def parse_slot(label):
    """'B3' -> ('B', 3); anything invalid / empty -> None."""
    if not isinstance(label, str) or len(label) < 2:
        return None
    row, num = label[0].upper(), label[1:]
    return (row, int(num)) if row.isalpha() and num.isdigit() else None


def to_minutes(hhmm: str) -> int:
    try:
        h, m = str(hhmm).strip().split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return 24 * 60  # unknown departure -> treat as last


def compute_blocked(parked: pd.DataFrame) -> pd.DataFrame:
    """Add `blocked` and `blocked_by_later` columns to rows that have a slot."""
    df = parked.copy()
    df["row_"], df["num_"] = zip(*df["slot"].map(parse_slot)) if len(df) else ([], [])
    df["dep_min"] = df["departure"].map(to_minutes)
    blocked, bad = [], []
    for _, r in df.iterrows():
        in_front = df[(df.row_ == r.row_) & (df.num_ < r.num_)]
        blocked.append(len(in_front) > 0)
        # "Bad" block: the bus in front leaves LATER than this one -> real delay.
        bad.append(bool((in_front.dep_min > r.dep_min).any()))
    df["blocked"], df["blocked_by_later"] = blocked, bad
    return df


def optimise(parked: pd.DataFrame, rows: list, per_row: int, strategy: str) -> pd.DataFrame:
    buses = parked.assign(dep_min=parked["departure"].map(to_minutes)).sort_values(
        ["dep_min", "bus_number"]
    )
    out = []
    if strategy == "Fill row by row (project engine)":
        slots = [slot_label(r, n) for r in rows for n in range(1, per_row + 1)]
        for (_, b), s in zip(buses.iterrows(), slots):
            out.append({**b.to_dict(), "slot": s})
    else:  # spread across rows: fewest buses stuck behind others
        counters = {r: 0 for r in rows}
        for i, (_, b) in enumerate(buses.iterrows()):
            r = rows[i % len(rows)]
            counters[r] += 1
            out.append({**b.to_dict(), "slot": slot_label(r, counters[r])})
    return pd.DataFrame(out)


def ground_figure(df: pd.DataFrame, rows: list, per_row: int, length_m: float, width_m: float, title: str):
    x_step, y_step = length_m / (per_row + 1), width_m / (len(rows) + 1)
    pos = {
        slot_label(r, n): (x_step * n, y_step * (i + 1))
        for i, r in enumerate(rows)
        for n in range(1, per_row + 1)
    }
    fig = go.Figure()
    # empty slots
    empty = [s for s in pos if s not in set(df["slot"])]
    fig.add_trace(go.Scatter(
        x=[pos[s][0] for s in empty], y=[pos[s][1] for s in empty], mode="markers+text",
        text=empty, textposition="middle center", name="Free",
        marker=dict(symbol="square", size=44, color="rgba(150,150,150,0.15)",
                    line=dict(color="gray", width=1, dash="dot")),
        hovertemplate="%{text}: free<extra></extra>"))
    for name, mask, color in [
        ("Parked - clear", ~df["blocked"], "#2da44e"),
        ("Blocked (leaves earlier than bus in front)", df["blocked_by_later"], "#cf222e"),
        ("Blocked (bus in front leaves first)", df["blocked"] & ~df["blocked_by_later"], "#d4a72c"),
    ]:
        d = df[mask]
        if d.empty:
            continue
        fig.add_trace(go.Scatter(
            x=[pos[s][0] for s in d.slot], y=[pos[s][1] for s in d.slot], mode="markers+text",
            text=d.bus_number, textposition="middle center", name=name,
            marker=dict(symbol="square", size=44, color=color),
            textfont=dict(color="white", size=10),
            customdata=d[["slot", "route", "departure"]].values,
            hovertemplate="<b>%{text}</b><br>Slot %{customdata[0]}<br>%{customdata[1]}"
                          "<br>Departs %{customdata[2]}<extra></extra>"))
    fig.update_layout(
        title=title, height=150 + 110 * len(rows), margin=dict(l=10, r=10, t=50, b=10),
        xaxis=dict(range=[0, length_m], title="Ground length (m) - gate on the left", showgrid=False),
        yaxis=dict(range=[0, width_m], title="Width (m)", showgrid=False),
        legend=dict(orientation="h", y=-0.25),
    )
    return fig


# --------------------------------------------------------------------------- #
# Sidebar: ground configuration
# --------------------------------------------------------------------------- #
st.sidebar.title("🚌 Bus Ground")
n_rows = st.sidebar.number_input("Rows (A, B, C...)", 1, 10, 3)
per_row = st.sidebar.number_input("Slots per row", 1, 20, 4)
length_m = st.sidebar.number_input("Ground length (m)", 10.0, 500.0, 80.0)
width_m = st.sidebar.number_input("Ground width (m)", 10.0, 500.0, 40.0)
rows = list(ascii_uppercase[: int(n_rows)])
all_slots = [slot_label(r, n) for r in rows for n in range(1, int(per_row) + 1)]
st.sidebar.caption(f"{len(all_slots)} slots · slot 1 of each row is nearest the gate.")

up = st.sidebar.file_uploader("Load buses (CSV)", type="csv",
                              help="Columns: bus_number, route, departure (HH:MM), slot (optional)")
if up is not None and st.session_state.get("_loaded") != up.name:
    try:
        loaded = pd.read_csv(up, dtype=str).fillna("")
        for col in ["bus_number", "route", "departure", "slot"]:
            if col not in loaded:
                loaded[col] = ""
        st.session_state.buses = loaded[["bus_number", "route", "departure", "slot"]]
        st.session_state["_loaded"] = up.name
    except Exception as e:
        st.sidebar.error(f"Could not read CSV: {e}")
if "buses" not in st.session_state:
    st.session_state.buses = demo_df()
if st.sidebar.button("Reset to demo data"):
    st.session_state.buses = demo_df()
    st.session_state.pop("_loaded", None)
    st.rerun()

# --------------------------------------------------------------------------- #
# Main page
# --------------------------------------------------------------------------- #
st.title("Rathinam Smart Bus Parking")
st.caption("See which buses are boxed in, and get a better parking order so early departures are never blocked.")

tab_map, tab_buses, tab_opt, tab_find = st.tabs(
    ["🗺️ Live ground", "🚌 Buses & slots", "⚙️ Optimiser", "🔎 Find my bus"]
)

# ---- Buses & slots (edit here) ----
with tab_buses:
    st.write("Edit buses, departure times (HH:MM, 24h) and parking slot. Leave slot empty if the bus is not inside.")
    edited = st.data_editor(
        st.session_state.buses,
        num_rows="dynamic",
        width="stretch",
        key="editor",
        column_config={
            "bus_number": st.column_config.TextColumn("Bus number", required=True),
            "route": st.column_config.TextColumn("Route"),
            "departure": st.column_config.TextColumn("Departure (HH:MM)", required=True),
            "slot": st.column_config.SelectboxColumn("Slot", options=[""] + all_slots),
        },
    )
    st.session_state.buses = edited
    st.download_button("⬇️ Download buses CSV", edited.to_csv(index=False), "buses.csv", "text/csv")

buses = st.session_state.buses.copy().fillna("")
buses = buses[buses["bus_number"].astype(str).str.strip() != ""]
parked = buses[buses["slot"].map(lambda s: parse_slot(s) is not None and s in all_slots)].copy()

problems = []
dup = parked[parked.duplicated("slot", keep=False)]
if not dup.empty:
    problems.append(f"Two buses share a slot: {', '.join(sorted(set(dup.slot)))}.")
if buses["bus_number"].duplicated().any():
    problems.append("Duplicate bus numbers in the table.")
bad_time = buses[buses["departure"].map(to_minutes) == 24 * 60]
if not bad_time.empty:
    problems.append(f"Unreadable departure time for: {', '.join(bad_time.bus_number)} (use HH:MM).")
for p in problems:
    st.warning(p)
if not dup.empty:
    parked = parked.drop_duplicates("slot", keep="first")

current = compute_blocked(parked) if len(parked) else parked.assign(blocked=False, blocked_by_later=False)

# ---- Live ground ----
with tab_map:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Buses in ground", len(parked))
    c2.metric("Free slots", len(all_slots) - len(parked))
    c3.metric("Blocked buses", int(current["blocked"].sum()))
    c4.metric("Blocked by a later bus", int(current["blocked_by_later"].sum()),
              help="Buses that must leave BEFORE the bus parked in front of them - these cause delays.")
    st.plotly_chart(ground_figure(current, rows, int(per_row), length_m, width_m, "Current layout"),
                    width="stretch")
    if current["blocked_by_later"].any():
        st.error("Red buses are stuck behind a bus that leaves later. Open the Optimiser tab for a fix.")
    elif len(parked):
        st.success("No bus is stuck behind a later-departing bus.")

# ---- Optimiser ----
with tab_opt:
    if parked.empty:
        st.info("Assign at least one bus to a slot in 'Buses & slots' first.")
    else:
        strategy = st.radio(
            "Strategy",
            ["Fill row by row (project engine)", "Spread across rows (fewest blocked buses)"],
            horizontal=True,
        )
        rec = compute_blocked(optimise(parked, rows, int(per_row), strategy))
        cur_map = dict(zip(current.bus_number, current.slot))
        moved = sum(cur_map.get(n) != s for n, s in zip(rec.bus_number, rec.slot))
        a, b, c = st.columns(3)
        a.metric("Blocked by later bus", int(rec["blocked_by_later"].sum()),
                 int(rec["blocked_by_later"].sum() - current["blocked_by_later"].sum()), delta_color="inverse")
        b.metric("Blocked buses (any)", int(rec["blocked"].sum()),
                 int(rec["blocked"].sum() - current["blocked"].sum()), delta_color="inverse")
        c.metric("Buses to move", moved)
        st.plotly_chart(ground_figure(rec, rows, int(per_row), length_m, width_m, "Recommended layout"),
                        width="stretch")
        plan = current[["bus_number", "departure", "slot"]].rename(columns={"slot": "from"}).merge(
            rec[["bus_number", "slot"]].rename(columns={"slot": "to"}), on="bus_number")
        plan = plan[plan["from"] != plan["to"]].sort_values("departure")
        st.subheader("Move list")
        st.dataframe(plan, width="stretch", hide_index=True)
        if st.button("✅ Apply recommended layout"):
            new = st.session_state.buses.copy()
            mapping = dict(zip(rec.bus_number, rec.slot))
            new["slot"] = [mapping.get(n, s) for n, s in zip(new.bus_number, new.slot)]
            st.session_state.buses = new
            st.rerun()

# ---- Find my bus ----
with tab_find:
    q = st.text_input("Bus number or route")
    if q:
        hit = buses[buses.apply(lambda r: q.lower() in f"{r.bus_number} {r.route}".lower(), axis=1)]
        if hit.empty:
            st.info("No bus matches.")
        for _, r in hit.iterrows():
            row = current[current.bus_number == r.bus_number]
            if row.empty:
                st.write(f"**{r.bus_number}** ({r.route}) - not parked in the ground. Departs {r.departure}.")
            else:
                r0 = row.iloc[0]
                state = "🔴 blocked" if r0.blocked else "🟢 clear"
                st.write(f"**{r.bus_number}** ({r.route}) - slot **{r0.slot}**, departs {r.departure}, {state}.")
