# orthotracker.py
import streamlit as st
import pandas as pd
import datetime as dt
from io import BytesIO
import sqlite3
import os
from fpdf import FPDF

st.set_page_config(page_title="Orthotracker", layout="wide")

# -----------------------
# Config / Constants
# -----------------------
DB_FILE = "orthotracker.db"
DEFAULT_REGIONS = ["Eldoret", "Nairobi", "Meru", "Mombasa", "Kisumu", "Other"]

# -----------------------
# SQLite helpers
# -----------------------
def init_db(conn):
    c = conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            rep TEXT,
            region TEXT,
            hospital TEXT,
            surgeon TEXT,
            procedure TEXT,
            implants TEXT,
            instruments TEXT,
            cssd INTEGER,
            amount REAL,
            notes TEXT
        )
        """
    )
    conn.commit()

def insert_case_sqlite(conn, case):
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO cases (date, rep, region, hospital, surgeon, procedure, implants, instruments, cssd, amount, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            case["Date"],
            case["Rep"],
            case["Region"],
            case["Hospital"],
            case["Surgeon"],
            case["Procedure"],
            case["Implants"],
            case["Instruments"],
            1 if case["CSSD"] else 0,
            case["Amount"],
            case["Notes"],
        ),
    )
    conn.commit()

def load_cases_sqlite(conn):
    df = pd.read_sql_query("SELECT * FROM cases ORDER BY date DESC, id DESC", conn)
    # convert cssd from 0/1 to bool
    if not df.empty:
        df["CSSD"] = df["cssd"].fillna(0).astype(int).map({0: False, 1: True})
        df = df.rename(columns={
            "date": "Date",
            "rep": "Rep",
            "region": "Region",
            "hospital": "Hospital",
            "surgeon": "Surgeon",
            "procedure": "Procedure",
            "implants": "Implants",
            "instruments": "Instruments",
            "amount": "Amount",
            "notes": "Notes",
            "id": "id"
        })
        # keep order of columns stable
        cols = ["id","Date","Rep","Region","Hospital","Surgeon","Procedure","Implants","Instruments","CSSD","Amount","Notes"]
        df = df[[c for c in cols if c in df.columns]]
    return df

def delete_all_sqlite(conn):
    c = conn.cursor()
    c.execute("DELETE FROM cases")
    conn.commit()

# -----------------------
# PDF export helper
# -----------------------
def df_to_pdf_bytes(df: pd.DataFrame, title: str = "Orthotracker cases"):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 8, title, ln=True)
    pdf.ln(4)
    pdf.set_font("Arial", size=9)

    # prepare table header
    cols = list(df.columns)
    # small selected columns if too wide
    display_cols = cols
    widths = []
    page_width = pdf.w - 2*pdf.l_margin

    # auto width distribution (rough)
    col_width = page_width / max(1, len(display_cols))
    widths = [col_width]*len(display_cols)

    # header
    pdf.set_font(style="B")
    for i, col in enumerate(display_cols):
        pdf.cell(widths[i], 7, str(col), border=1)
    pdf.ln()

    pdf.set_font(style="")
    # rows (limit to avoid extremely long PDFs)
    for idx, row in df.iterrows():
        for i, col in enumerate(display_cols):
            txt = str(row[col]) if pd.notna(row[col]) else ""
            # truncate if too long
            if len(txt) > 40:
                txt = txt[:37] + "..."
            pdf.cell(widths[i], 7, txt, border=1)
        pdf.ln()

    return pdf.output(dest="S").encode("latin-1")

# -----------------------
# UI: Sidebar / Storage mode
# -----------------------
st.sidebar.title("Orthotracker • Orthomedics")
storage_mode = st.sidebar.selectbox("Storage mode", ["Session (demo)", "SQLite (persistent)"])
st.sidebar.markdown("---")
st.sidebar.markdown("Quick links:")
st.sidebar.markdown("- Add Case\n- Dashboard\n- Data Export\n- Admin")
st.sidebar.markdown("---")
st.sidebar.info("This app stores data locally. For production you may connect to Supabase or a managed DB.")

# Initialize DB if using SQLite
conn = None
if storage_mode == "SQLite (persistent)":
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    init_db(conn)

# Data access helpers
def load_cases():
    if storage_mode == "Session (demo)":
        if "cases" not in st.session_state:
            st.session_state.cases = []
        df = pd.DataFrame(st.session_state.cases)
        if not df.empty and "CSSD" not in df.columns:
            df["CSSD"] = False
        return df
    else:
        return load_cases_sqlite(conn)

def save_case(case):
    if storage_mode == "Session (demo)":
        if "cases" not in st.session_state:
            st.session_state.cases = []
        # preprend
        st.session_state.cases.insert(0, case)
    else:
        insert_case_sqlite(conn, case)

def clear_all_data():
    if storage_mode == "Session (demo)":
        st.session_state.cases = []
    else:
        delete_all_sqlite(conn)

# -----------------------
# Pages
# -----------------------
page = st.sidebar.radio("Navigation", ["Add Case", "Dashboard", "Data Export", "Admin"])

# -------- Add Case Page --------
if page == "Add Case":
    st.title("Record Procedure Case")
    st.markdown("Quickly log theatre support, implants, instruments and income (no caps).")

    col1, col2 = st.columns([1,1])
    with col1:
        date = st.date_input("Date", dt.date.today())
        rep = st.text_input("Rep Name")
        region = st.selectbox("Region", DEFAULT_REGIONS)
        hospital = st.text_input("Hospital")
        procedure_type = st.selectbox("Procedure Type", ["Arthroplasty", "Trauma", "Spine", "Other"])
    with col2:
        surgeon = st.text_input("Surgeon")
        implants_used = st.text_area("Implants Used (comma separated)")
        instruments = st.text_area("Instrument sets used")
        cssd = st.checkbox("CSSD Support Required")
        amount = st.number_input("Income / Amount (KSh)", min_value=0.0, step=100.0, format="%.2f")

    notes = st.text_area("Theatre / Case Notes (optional)")

    if st.button("Save Case"):
        if not rep.strip():
            st.error("Rep Name is required.")
        elif not hospital.strip():
            st.error("Hospital is required.")
        else:
            case = {
                "Date": date.isoformat(),
                "Rep": rep.strip(),
                "Region": region,
                "Hospital": hospital.strip(),
                "Surgeon": surgeon.strip(),
                "Procedure": procedure_type,
                "Implants": implants_used.strip(),
                "Instruments": instruments.strip(),
                "CSSD": bool(cssd),
                "Amount": float(amount),
                "Notes": notes.strip(),
            }
            save_case(case)
            st.success("Case saved successfully.")
            st.experimental_rerun()

# -------- Dashboard Page --------
if page == "Dashboard":
    st.title("Dashboard Analytics")
    df = load_cases()
    if df.empty:
        st.info("No data available yet. Add cases in the 'Add Case' page.")
    else:
        # ensure Amount column numeric
        if "Amount" in df.columns:
            df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0.0)

        st.metric("Total cases", len(df))
        st.metric("Total income (KSh)", f"{df['Amount'].sum():,.2f}")

        # filters
        cols_top = st.columns(3)
        with cols_top[0]:
            reps = sorted(df["Rep"].dropna().unique().tolist()) if "Rep" in df.columns else []
            rep_filter = st.selectbox("Filter by Rep", ["(All)"] + reps)
        with cols_top[1]:
            proc_types = sorted(df["Procedure"].dropna().unique().tolist()) if "Procedure" in df.columns else []
            proc_filter = st.selectbox("Filter by Procedure", ["(All)"] + proc_types)
        with cols_top[2]:
            date_min = pd.to_datetime(df["Date"]).min().date() if "Date" in df.columns else dt.date.today()
            date_max = pd.to_datetime(df["Date"]).max().date() if "Date" in df.columns else dt.date.today()
            daterange = st.date_input("Date range", value=(date_min, date_max))

        # apply filters
        dff = df.copy()
        if rep_filter != "(All)":
            dff = dff[dff["Rep"] == rep_filter]
        if proc_filter != "(All)":
            dff = dff[dff["Procedure"] == proc_filter]
        dff["Date_parsed"] = pd.to_datetime(dff["Date"])
        dff = dff[(dff["Date_parsed"].dt.date >= daterange[0]) & (dff["Date_parsed"].dt.date <= daterange[1])]

        # charts and KPIs
        col1, col2 = st.columns([2,1])
        with col1:
            st.subheader("Income by month")
            dff_group = dff.copy()
            dff_group["month"] = dff_group["Date_parsed"].dt.to_period("M").astype(str)
            monthly = dff_group.groupby("month")["Amount"].sum().reset_index()
            st.bar_chart(monthly.rename(columns={"month":"index"}).set_index("month"))
        with col2:
            st.subheader("Procedure breakdown")
            proc_counts = dff["Procedure"].value_counts()
            st.table(proc_counts)

        st.subheader("Top reps by income")
        top_reps = dff.groupby("Rep")["Amount"].sum().sort_values(ascending=False).reset_index().head(10)
        st.table(top_reps)

        st.subheader("Raw data")
        # reorder display columns for readability
        display_cols = ["Date","Rep","Region","Hospital","Surgeon","Procedure","Implants","Instruments","CSSD","Amount","Notes"]
        display_cols = [c for c in display_cols if c in dff.columns]
        st.dataframe(dff[display_cols].sort_values(by="Date_parsed", ascending=False).reset_index(drop=True))

# -------- Data Export Page --------
if page == "Data Export":
    st.title("Export Data")
    df = load_cases()
    if df.empty:
        st.info("No data to export.")
    else:
        # ensure Amount numeric
        if "Amount" in df.columns:
            df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce").fillna(0.0)

        # CSV
        csv = df.to_csv(index=False).encode("utf-8")
        st.download_button("Download CSV", data=csv, file_name="orthotracker_cases.csv", mime="text/csv")

        # Excel
        towrite = BytesIO()
        with pd.ExcelWriter(towrite, engine="xlsxwriter") as writer:
            df.to_excel(writer, index=False, sheet_name="Cases")
            writer.save()
        towrite.seek(0)
        st.download_button("Download Excel (.xlsx)", data=towrite, file_name="orthotracker_cases.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        # PDF (simple)
        try:
            pdf_bytes = df_to_pdf_bytes(df[["Date","Rep","Hospital","Procedure","Amount","Notes"]].head(500))
            st.download_button("Download PDF (first 500 rows)", data=pdf_bytes, file_name="orthotracker_cases.pdf", mime="application/pdf")
        except Exception as e:
            st.warning("PDF export is not available (fpdf may be missing or content too wide). Error: " + str(e))

# -------- Admin Page --------
if page == "Admin":
    st.title("Admin Tools")
    st.markdown("Bulk import, inspect and manage dataset.")

    df = load_cases()
    st.subheader("Current dataset")
    if df.empty:
        st.info("No cases recorded.")
    else:
        st.dataframe(df.head(200))

    st.markdown("---")
    st.subheader("Import JSON (array of objects matching the app fields)")
    uploaded = st.file_uploader("Upload JSON file", type=["json"])
    if uploaded:
        try:
            imported = pd.read_json(uploaded)
            # normalize expected columns if present
            expected = ["Date","Rep","Region","Hospital","Surgeon","Procedure","Implants","Instruments","CSSD","Amount","Notes"]
            missing = [c for c in expected if c not in imported.columns]
            # Try to accept lowercase/alt names
            imported = imported.rename(columns={c.lower(): c for c in expected if c.lower() in imported.columns})
            # fill missing optional columns
            for c in expected:
                if c not in imported.columns:
                    imported[c] = None
            # coerce columns
            imported["CSSD"] = imported["CSSD"].fillna(False).astype(bool)
            imported["Amount"] = pd.to_numeric(imported["Amount"], errors="coerce").fillna(0.0)
            # insert rows
            for _, row in imported.iterrows():
                case = {
                    "Date": str(row["Date"]),
                    "Rep": str(row["Rep"]) if pd.notna(row["Rep"]) else "",
                    "Region": str(row["Region"]) if pd.notna(row["Region"]) else "",
                    "Hospital": str(row["Hospital"]) if pd.notna(row["Hospital"]) else "",
                    "Surgeon": str(row["Surgeon"]) if pd.notna(row["Surgeon"]) else "",
                    "Procedure": str(row["Procedure"]) if pd.notna(row["Procedure"]) else "",
                    "Implants": str(row["Implants"]) if pd.notna(row["Implants"]) else "",
                    "Instruments": str(row["Instruments"]) if pd.notna(row["Instruments"]) else "",
                    "CSSD": bool(row["CSSD"]),
                    "Amount": float(row["Amount"]),
                    "Notes": str(row["Notes"]) if pd.notna(row["Notes"]) else "",
                }
                save_case(case)
            st.success("Import completed.")
            st.experimental_rerun()
        except Exception as e:
            st.error("Failed to import JSON: " + str(e))

    st.markdown("---")
    st.subheader("Danger zone")
    if st.button("Delete ALL data (irreversible)"):
        if st.confirm("Are you sure you want to permanently delete all cases?"):
            clear_all_data()
            st.success("All data deleted.")
            st.experimental_rerun()

# Close DB connection on exit if used
if conn:
    conn.close()
