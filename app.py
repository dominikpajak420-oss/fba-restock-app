
import streamlit as st
import pandas as pd
import numpy as np
from io import StringIO, BytesIO

st.set_page_config(page_title="FBA Dosyłki (Restock Planner)", layout="wide")

st.title("FBA Dosyłki — wrzuć raporty z Amazona i dostaniesz listę co dosłać")

st.markdown("""
**Obsługiwane pliki (CSV/TXT):**
- Restock report (Inventory Planning → Restock Inventory) — zwykle `.txt` (TAB) albo `.csv`
- Business Report (Sales & Traffic) — `.csv`
- Inventory snapshot / FBA Inventory — `.csv`

Możesz wrzucić 1–3 pliki. Najlepsze wyniki są z **Restock + Business + Inventory snapshot**.
""")

uploaded_files = st.file_uploader("Wgraj raporty", type=["csv","txt"], accept_multiple_files=True)

with st.sidebar:
    st.header("Parametry liczenia")
    lead_time = st.number_input("Lead time (dni) — od decyzji do dostępności w FBA", min_value=0, value=14)
    safety_days = st.number_input("Bufor (dni)", min_value=0, value=7)
    target_days = st.number_input("Docelowe pokrycie (dni)", min_value=1, value=35)
    default_casepack = st.number_input("Domyślna wielokrotność kartonu / MOQ", min_value=1, value=1)
    st.divider()
    sales_source = st.selectbox("Źródło sprzedaży (tempo)", ["Restock (Units Sold 30d)", "Business Report (Units ordered)"], index=0)
    country_filter = st.text_input("Filtr kraju z Restock (np. DE, PL, GB) — opcjonalnie", value="").strip().upper()

def sniff_read(file) -> pd.DataFrame:
    name = file.name.lower()
    raw = file.getvalue()
    text = raw.decode("utf-8", errors="ignore")
    # separator sniff
    if name.endswith(".txt"):
        sep = "\t"
    else:
        # quick sniff: if tabs > commas, use tab
        sep = "\t" if text[:5000].count("\t") > text[:5000].count(",") else ","
    df = pd.read_csv(StringIO(text), sep=sep)
    return df

def to_num(series):
    # handles "9,884", "9.63%", "€7,085.55"
    s = series.astype(str)
    s = s.str.replace("€", "", regex=False).str.replace("%", "", regex=False).str.replace("\u00a0","", regex=False)
    # remove thousands separators (both , and .) cautiously:
    # if there are both ',' and '.', assume ',' is thousands
    def parse(x):
        x = x.strip()
        if x in ("", "nan", "None"):
            return np.nan
        # cases: 9,884 ; 7,085.55 ; 0.75%
        if re.match(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$", x):
            x = x.replace(",", "")
            return float(x)
        # cases: 9.884,55 (EU format)
        if re.match(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$", x):
            x = x.replace(".", "").replace(",", ".")
            return float(x)
        # cases: 0,75
        if re.match(r"^-?\d+,\d+$", x):
            return float(x.replace(",", "."))
        # normal float/int
        try:
            return float(x)
        except:
            return np.nan
    return s.apply(parse)

restock = None
business = None
inv = None

if uploaded_files:
    for f in uploaded_files:
        df = sniff_read(f)
        cols = set(df.columns.str.lower())
        # classify
        if "merchant sku" in cols and "units sold last 30 days" in cols and "recommended replenishment qty" in cols:
            restock = df
        elif "sku" in cols and "(child) asin" in cols and "units ordered" in cols:
            business = df
        elif "snapshot-date" in cols and "available" in cols and "fnsku" in cols:
            inv = df

    if restock is None and business is None and inv is None:
        st.error("Nie rozpoznałem żadnego z plików. Upewnij się, że wrzucasz raport Restock/Business/Inventory.")
        st.stop()

    # --- normalize Restock ---
    if restock is not None:
        r = restock.copy()
        if country_filter and "Country" in r.columns:
            r = r[r["Country"].astype(str).str.upper() == country_filter]

        # numeric columns
        for c in ["Available","Inbound","Working","Shipped","Receiving","Customer Order","FC transfer","FC Processing","Unfulfillable","Total Units","Sales last 30 days","Units Sold Last 30 Days","Recommended replenishment qty"]:
            if c in r.columns:
                r[c] = pd.to_numeric(r[c], errors="coerce").fillna(0)

        r["sku"] = r["Merchant SKU"].astype(str)
        r["asin"] = r["ASIN"].astype(str)
        r["country"] = r["Country"].astype(str) if "Country" in r.columns else ""
        r["available_restock"] = r.get("Available", 0)
        r["inbound_restock"] = r.get("Inbound", 0)
        r["reserved_restock"] = r.get("Customer Order", 0) + r.get("FC transfer", 0) + r.get("FC Processing", 0)
        r["units_sold_30d_restock"] = r.get("Units Sold Last 30 Days", 0)
        r["amazon_reco_qty"] = r.get("Recommended replenishment qty", 0)
        r["amazon_alert"] = r.get("Alert", "")
        r["amazon_reco_ship_date"] = r.get("Recommended ship date", "")

        restock_norm = r[[
            "sku","asin","country","Product Name","Condition",
            "available_restock","inbound_restock","reserved_restock",
            "units_sold_30d_restock","amazon_alert","amazon_reco_qty","amazon_reco_ship_date"
        ]].rename(columns={"Product Name":"product_name"})
    else:
        restock_norm = None

    # --- normalize Business ---
    if business is not None:
        b = business.copy()
        b["sku"] = b["SKU"].astype(str)
        b["asin"] = b["(Child) ASIN"].astype(str)
        b["units_ordered_30d_business"] = to_num(b["Units ordered"]).fillna(0).astype(float)
        business_norm = b[["sku","asin","Title","units_ordered_30d_business"]].rename(columns={"Title":"product_title"})
    else:
        business_norm = None

    # --- normalize Inventory snapshot ---
    if inv is not None:
        i = inv.copy()
        i["sku"] = i["sku"].astype(str)
        i["asin"] = i["asin"].astype(str)
        for c in ["available","Reserved FC Transfer","Reserved FC Processing","Reserved Customer Order","Inventory Supply at FBA","days-of-supply","units-shipped-t30"]:
            if c in i.columns:
                i[c] = pd.to_numeric(i[c], errors="coerce").fillna(0)
        i["available_snapshot"] = i.get("available", 0)
        i["reserved_snapshot"] = i.get("Reserved FC Transfer", 0) + i.get("Reserved FC Processing", 0) + i.get("Reserved Customer Order", 0)
        i["days_of_supply_snapshot"] = i.get("days-of-supply", np.nan)
        i["units_shipped_t30_snapshot"] = i.get("units-shipped-t30", np.nan)
        inv_norm = i[["sku","asin","product-name","available_snapshot","reserved_snapshot","days_of_supply_snapshot","units_shipped_t30_snapshot"]].rename(columns={"product-name":"product_name_snapshot"})
    else:
        inv_norm = None

    # --- merge ---
    base = None
    if restock_norm is not None:
        base = restock_norm
    elif inv_norm is not None:
        base = inv_norm
    else:
        base = business_norm

    merged = base.copy()

    for other in [business_norm, inv_norm, restock_norm]:
        if other is None or other is base:
            continue
        merged = merged.merge(other, on=["sku","asin"], how="outer")

    # fill name
    if "product_name" not in merged.columns:
        merged["product_name"] = merged.get("product_name_snapshot", merged.get("product_title",""))
    merged["product_name"] = merged["product_name"].fillna(merged.get("product_name_snapshot","")).fillna(merged.get("product_title",""))

    # choose available/inbound/reserved
    merged["available"] = merged.get("available_restock", np.nan)
    merged["available"] = merged["available"].fillna(merged.get("available_snapshot", np.nan)).fillna(0)

    merged["inbound"] = merged.get("inbound_restock", 0).fillna(0)

    merged["reserved"] = merged.get("reserved_restock", np.nan)
    merged["reserved"] = merged["reserved"].fillna(merged.get("reserved_snapshot", np.nan)).fillna(0)

    merged["effective_stock"] = merged["available"] + merged["inbound"] - merged["reserved"]

    # sales velocity source
    if sales_source.startswith("Restock"):
        merged["units_30d"] = merged.get("units_sold_30d_restock", np.nan)
        merged["units_30d"] = merged["units_30d"].fillna(merged.get("units_ordered_30d_business", np.nan)).fillna(0)
    else:
        merged["units_30d"] = merged.get("units_ordered_30d_business", np.nan)
        merged["units_30d"] = merged["units_30d"].fillna(merged.get("units_sold_30d_restock", np.nan)).fillna(0)

    merged["daily_sales"] = merged["units_30d"] / 30.0

    merged["rop_units"] = merged["daily_sales"] * (lead_time + safety_days)
    merged["target_units"] = merged["daily_sales"] * target_days

    merged["replen_qty_raw"] = np.where(
        (merged["daily_sales"] > 0) & (merged["effective_stock"] < merged["rop_units"]),
        np.maximum(0, merged["target_units"] - merged["effective_stock"]),
        0
    )

    merged["case_pack"] = default_casepack

    merged["final_qty"] = np.where(
        merged["replen_qty_raw"] > 0,
        np.ceil(merged["replen_qty_raw"] / merged["case_pack"]) * merged["case_pack"],
        0
    ).astype(int)

    merged["days_to_oos_est"] = np.where(
        merged["daily_sales"] > 0,
        merged["effective_stock"] / merged["daily_sales"],
        np.inf
    )

    merged["status"] = np.where(merged["final_qty"] > 0, "DOSŁAĆ", "OK")

    # view
    view_cols = [
        "status","country","sku","asin","product_name",
        "final_qty","effective_stock","available","inbound","reserved",
        "daily_sales","days_to_oos_est","rop_units","target_units",
        "amazon_alert","amazon_reco_qty","amazon_reco_ship_date"
    ]
    for c in view_cols:
        if c not in merged.columns:
            merged[c] = "" if c in ("amazon_alert","amazon_reco_ship_date","country","product_name") else 0

    view = merged[view_cols].copy()
    view = view.sort_values(by=["status","days_to_oos_est","final_qty"], ascending=[False, True, False])

    st.subheader("Wynik: lista dosyłek")
    st.dataframe(view, use_container_width=True, height=520)

    # downloads
    to_ship = view[view["status"] == "DOSŁAĆ"][["country","sku","asin","final_qty","amazon_reco_qty","days_to_oos_est"]].copy()
    to_ship = to_ship.sort_values(by=["days_to_oos_est","final_qty"], ascending=[True, False])

    out_csv = to_ship.to_csv(index=False).encode("utf-8")
    st.download_button("Pobierz plan dosyłki (CSV)", data=out_csv, file_name="fba_restock_plan.csv", mime="text/csv")

    # xlsx
    try:
        import openpyxl  # noqa
        bio = BytesIO()
        with pd.ExcelWriter(bio, engine="openpyxl") as writer:
            view.to_excel(writer, index=False, sheet_name="All")
            to_ship.to_excel(writer, index=False, sheet_name="ToShip")
        st.download_button("Pobierz raport (XLSX)", data=bio.getvalue(), file_name="fba_restock_report.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception:
        st.caption("XLSX wymaga openpyxl (jeśli nie działa, użyj CSV).")

else:
    st.warning("Wgraj raporty, żeby zobaczyć wynik.")
