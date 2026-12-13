import json
import re

import pandas as pd
import streamlit as st

from src.analytics import (
    ALL_CATEGORIES, association_rules, cluster_products,
    dated_sales, flag_slow_movers, max_clusters, product_match_report,
    product_table, rank_products, sales_summary,
)
from src.repository import (
    get_model_configurations, get_user_model_preferences, list_dataset_versions,
    list_system_datasets,
)
from src.reporting import csv_bytes, pdf_bytes, xlsx_bytes
from src.state import (
    ROLE_ADMIN, ROLE_USER, active_inventory, active_name, active_sales, current_business_id,
    current_role, signed_in_user,
)
from src.ui import page_header


page_header("Reports", "Export clear, reusable reports from the active dataset in your workspace.")
owner = signed_in_user()
role = current_role()
sales = active_sales()
inventory = active_inventory()
model_defaults = get_model_configurations()
personal = get_user_model_preferences(owner) if role == ROLE_USER else {"apriori": {}, "kmeans": {}, "dbscan": {}}
apriori = {**model_defaults["apriori"], **personal["apriori"]}
kmeans = {**model_defaults["kmeans"], **personal["kmeans"]}
dbscan = {**model_defaults["dbscan"], **personal["dbscan"]}

REPORTS = [
    "Sales Performance", "Product Performance", "Clustering",
    "Market Basket Analysis", "Product Bundling", "Cross-Selling",
    "Data Quality", "Inventory Catalog",
]
report_type = st.selectbox("Choose a report", REPORTS, key="report_type")
report_sales = sales.copy()
period_name = "All active sales data"

if report_type not in {"Data Quality", "Inventory Catalog"} and not sales.empty:
    dated = dated_sales(sales)
    if not dated.empty:
        period_mode = st.radio("Report range", ["All active data", "Choose date range"], horizontal=True, key="report_period_mode")
        if period_mode == "Choose date range":
            earliest, latest = dated["sales_date"].min().date(), dated["sales_date"].max().date()
            chosen = st.date_input("Sales dates", value=(earliest, latest), min_value=earliest, max_value=latest, key="report_dates", format="DD/MM/YYYY")
            if isinstance(chosen, (tuple, list)) and len(chosen) == 2:
                report_sales = dated[dated["sales_date"].dt.date.between(chosen[0], chosen[1])].copy()
                period_name = f"{chosen[0]} to {chosen[1]}"
        else:
            period_name = "All active data"
    else:
        st.caption("This dataset has no usable dates; the report uses all sales rows.")
    categories = [ALL_CATEGORIES, *sorted(report_sales["category"].dropna().astype(str).unique())]
    category = st.selectbox("Category", categories, key="report_category")
    if category != ALL_CATEGORIES:
        report_sales = report_sales[report_sales["category"].astype(str).eq(category)].copy()
        period_name += f" · {category}"

report = None

if report_type == "Sales Performance":
    if sales.empty:
        st.info("Upload and activate sales data before exporting this report.")
    else:
        detail_columns = [column for column in ["transaction_id", "sales_date", "product_id", "product_name", "category", "quantity", "unit_price", "gross_revenue", "revenue"] if column in report_sales]
        summary = sales_summary(report_sales)
        summary.update({"Dataset": active_name(), "Report range": period_name, "Distinct products": int(report_sales["product_id"].nunique()) if not report_sales.empty else 0})
        report = {"title": "Sales Performance", "summary": summary, "tables": {"Sales Lines": report_sales[detail_columns].copy()}, "primary": "Sales Lines"}

elif report_type == "Product Performance":
    if sales.empty:
        st.info("Upload and activate sales data before exporting this report.")
    else:
        products = product_table(report_sales, as_of=report_sales["sales_date"].max() if not report_sales.empty else None)
        if not products.empty:
            products["revenue_share_pct"] = products["revenue"].div(products["revenue"].sum()).mul(100) if products["revenue"].sum() else 0
            products["sales_activity"] = flag_slow_movers(products).map({True: "Slow mover", False: "Selling"})
            products = rank_products(products)
        summary = {"Dataset": active_name(), "Report range": period_name, "Products": len(products), "Revenue": float(products["revenue"].sum()) if not products.empty else 0}
        report = {"title": "Product Performance", "summary": summary, "tables": {"Products": products}, "primary": "Products"}

elif report_type == "Clustering":
    if sales.empty or report_sales["product_id"].nunique() < 3:
        st.info("Clustering export needs at least three distinct products in the selected data.")
    else:
        algorithm = st.selectbox("Clustering method", ["K-means", "DBSCAN"], key="report_cluster_algorithm")
        if algorithm == "K-means":
            upper = max_clusters(report_sales["product_id"].nunique())
            clusters = min(max(int(kmeans["clusters"]), 2), upper)
            params = {"n_clusters": clusters, "seed": int(kmeans["seed"])}
        else:
            params = {"eps": float(dbscan["eps"]), "min_samples": int(dbscan["min_samples"])}
        try:
            members, profiles, scores = cluster_products(report_sales, algorithm, **params)
            feature_names = scores.get("features", [])
            parameters = {"Algorithm": algorithm, **params}
            summary = {"Dataset": active_name(), "Report range": period_name, "Products": len(members), **parameters,
                       "Features": ", ".join(feature_names), "Silhouette": scores.get("silhouette", "Not available"),
                       "Davies-Bouldin": scores.get("davies_bouldin", "Not available")}
            member_table = members[["product_id", "product_name", "category", "units", "revenue", "orders", "avg_price", "days_since_sale", "cluster"]].copy()
            report = {"title": "Clustering", "summary": summary, "tables": {"Product Clusters": member_table, "Cluster Profiles": profiles.drop(columns=["cluster_id"], errors="ignore")}, "primary": "Product Clusters"}
        except ValueError as error:
            st.warning(f"Could not prepare this clustering report: {error}")

elif report_type in {"Market Basket Analysis", "Product Bundling", "Cross-Selling"}:
    if sales.empty:
        st.info("Upload and activate sales data before exporting this report.")
    else:
        rules = association_rules(report_sales, float(apriori["min_support"]), float(apriori["min_confidence"]), float(apriori["min_lift"]), max_itemset_length=int(apriori["max_itemset_length"]))
        if report_type == "Product Bundling":
            rules = rules[rules["type"].eq("Bundle")].copy()
        elif report_type == "Cross-Selling":
            rules = rules[rules["type"].eq("Cross-sell")].copy()
        summary = {"Dataset": active_name(), "Report range": period_name,
                   "Eligible orders": len({str(value) for value in report_sales["transaction_id"].dropna()}),
                   "Minimum support": apriori["min_support"], "Minimum confidence": apriori["min_confidence"],
                   "Minimum lift": apriori["min_lift"], "Maximum itemset length": apriori["max_itemset_length"],
                   "Matching rules": len(rules)}
        rules = rules.assign(antecedent=rules["antecedent"].map(" + ".join), consequent=rules["consequent"].map(" + ".join))
        report = {"title": report_type, "summary": summary, "tables": {"Rules": rules}, "primary": "Rules"}

elif report_type == "Inventory Catalog":
    if inventory.empty:
        st.info("Upload and activate an inventory catalog before exporting this report.")
    else:
        matches = product_match_report(sales, inventory)
        report = {"title": "Inventory Catalog", "summary": {"Dataset": active_name(), "Products": len(inventory), "Matched sales products": matches["matched_products"], "Unmatched sales products": len(matches["unmatched_products"])}, "tables": {"Inventory": inventory.copy()}, "primary": "Inventory"}

elif report_type == "Data Quality":
    if role == ROLE_ADMIN:
        versions = [row for row in list_system_datasets() if row.get("version") is not None]
        choices = {f"{row['name']} · v{row['version']} · {row['lifecycle']}": row for row in versions}
    else:
        versions = list_dataset_versions(owner, current_business_id())
        choices = {f"{row['dataset_type']} · {row['source_name']} · v{row['version']} · {row['created_at']}": row for row in versions}
    if not choices:
        st.info("No uploaded dataset validation report is available for this account yet.")
    else:
        selected_label = st.selectbox("Dataset version", list(choices), key="report_quality_version")
        selected = choices[selected_label]
        validation = json.loads(selected["validation_json"])
        quality_items = {key: validation[key] for key in ["input_rows", "retained_rows", "invalid_rows_removed", "duplicates_found", "duplicates_removed", "missing_required_cells", "rows_without_date", "missing_specifications", "quality_score", "quality_formula", "duplicate_policy", "financial_policy", "date_policy"] if key in validation}
        quality_items.update({"Dataset": selected.get("name", selected.get("source_name", "Dataset")), "Version": selected.get("version"), "Source file": selected.get("source_name"), "SHA-256": selected.get("checksum")})
        mappings = validation.get("mapping", {})
        mapping_table = pd.DataFrame([{"System field": field, "Source column": column} for field, column in mappings.items()], columns=["System field", "Source column"])
        warnings = pd.DataFrame([{"Warning": value} for value in validation.get("warnings", [])], columns=["Warning"])
        excluded = pd.DataFrame(validation.get("excluded_records", []))
        quality_summary = pd.DataFrame([{"Check": key.replace("_", " ").title(), "Result": value} for key, value in quality_items.items()])
        report = {"title": "Data Quality", "summary": {key: value for key, value in quality_items.items() if key in {"Dataset", "Version", "Source file", "SHA-256", "quality_score"}},
                  "tables": {"Quality Summary": quality_summary, "Field Mapping": mapping_table, "Warnings": warnings, "Excluded Records": excluded}, "primary": "Quality Summary"}

if report:
    st.divider()
    st.subheader("Report preview", anchor=False)
    st.caption(f"Source: {active_name()}. CSV, Excel, and PDF include the report summary and all report tables. PDF tables show up to 300 rows each; CSV and Excel include every row.")
    if report["summary"]:
        st.dataframe(pd.DataFrame([{"Metric": key, "Value": value} for key, value in report["summary"].items()]), hide_index=True, width="stretch")
    primary = report["tables"][report["primary"]]
    st.dataframe(primary.head(50), hide_index=True, width="stretch")
    output_format = st.radio("Download format", ["CSV", "Excel workbook", "PDF"], horizontal=True, key="report_export_format")
    slug = re.sub(r"[^a-z0-9]+", "_", report["title"].casefold()).strip("_")
    if output_format == "CSV":
        file_bytes, extension, mime = csv_bytes(report), "csv", "text/csv"
    elif output_format == "Excel workbook":
        file_bytes, extension, mime = xlsx_bytes(report), "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        file_bytes, extension, mime = pdf_bytes(report), "pdf", "application/pdf"
    st.download_button("Download report", file_bytes, f"baisket_{slug}.{extension}", mime, type="primary", icon=":material/download:")
