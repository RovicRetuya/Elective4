from itertools import combinations
import io

import pandas as pd
import streamlit as st

from src.analytics import INVENTORY_ALIASES, compatibility_check, detect_inventory_columns, prepare_inventory
from src.repository import list_compatibility_rules, save_compatibility_rule, save_dataset_version
from src.state import active_inventory, active_sales, activate_inventory, signed_in_user
from src.ui import page_header

page_header("Inventory", "Inspect product, price, stock, and supplied technical attributes.")
not_mapped = "— Not mapped —"
inventory_upload = st.file_uploader("Upload or replace inventory CSV", type=["csv"], max_upload_size=100, key="inventory_catalog_csv")
if inventory_upload is not None:
    raw = pd.read_csv(io.BytesIO(inventory_upload.getvalue()), encoding="utf-8-sig", dtype=str)
    detected = detect_inventory_columns(raw.columns)
    options = [not_mapped, *map(str, raw.columns)]
    mapping = {}
    columns = st.columns(2)
    for index, field in enumerate(INVENTORY_ALIASES):
        default = str(detected[field]) if field in detected else not_mapped
        with columns[index % 2]:
            choice = st.selectbox(field.replace("_", " ").capitalize(), options, index=options.index(default), key=f"catalog_map_{field}")
        if choice != not_mapped:
            mapping[field] = raw.columns[options.index(choice) - 1]
    if st.button("Validate and activate inventory", type="primary", key="catalog_activate_inventory"):
        try:
            cleaned, summary = prepare_inventory(raw, mapping)
            save_dataset_version(signed_in_user(), "INVENTORY", inventory_upload.name, inventory_upload.getvalue(), cleaned, summary)
            activate_inventory(cleaned, inventory_upload.name)
            st.success(f"Inventory activated: {summary['retained_rows']:,} products retained.")
            st.rerun()
        except ValueError as error:
            st.error(str(error))
inventory = active_inventory()
if inventory.empty:
    st.info("No inventory catalog is active. Upload an inventory CSV above.")
    st.stop()

with st.container(horizontal=True):
    st.metric("Products", f"{len(inventory):,}")
    stock = inventory["stock_quantity"].sum(min_count=1)
    st.metric("Units on hand", "Not supplied" if stock != stock else f"{stock:,.0f}")
    st.metric("Categories", f"{inventory['category'].nunique(dropna=True):,}")

st.dataframe(inventory, width="stretch", hide_index=True)
st.download_button("Download catalog", inventory.to_csv(index=False).encode("utf-8"), "baisket_inventory.csv", "text/csv")

st.divider()
st.subheader("Compatibility and bundle rationale", anchor=False)
st.caption("Compatibility uses catalog specifications. Co-purchase data explains bundle opportunity but does not prove technical compatibility.")

labels = dict(zip(inventory["product_id"], inventory["product_name"]))
ids = inventory["product_id"].tolist()
sales = active_sales()
order_total = int(sales["transaction_id"].nunique()) if not sales.empty else 0
pair_counts = {}
if not sales.empty:
    for order_products in sales.groupby("transaction_id")["product_id"].apply(lambda values: set(values)):
        for first_id, second_id in combinations(sorted(order_products), 2):
            pair_counts[(first_id, second_id)] = pair_counts.get((first_id, second_id), 0) + 1

if len(ids) <= 250:
    compatible = []
    for first_id, second_id in combinations(ids, 2):
        result = compatibility_check(inventory, first_id, second_id)
        if result["status"] == "No conflict found":
            together = pair_counts.get(tuple(sorted((first_id, second_id))), 0)
            evidence = f"{together:,} of {order_total:,} orders" if order_total else "No sales evidence"
            compatible.append({"Product 1": labels[first_id], "Product 2": labels[second_id], "Why compatible": result["explanation"], "Bundle evidence": evidence})
    if compatible:
        st.dataframe(pd.DataFrame(compatible), width="stretch", hide_index=True)
    else:
        st.info("No compatible pair detected from the supplied catalog specifications.")
else:
    st.info("Compatibility pair discovery is limited to catalogs with 250 or fewer products. Use the pair checker below for larger catalogs.")

if len(ids) >= 2:
    left, right = st.columns(2)
    with left:
        first = st.selectbox("First product", ids, format_func=lambda value: labels.get(value, value), key="catalog_compat_first")
    with right:
        second_ids = [value for value in ids if value != first]
        second = st.selectbox("Second product", second_ids, format_func=lambda value: labels.get(value, value), key="catalog_compat_second")
    result = compatibility_check(inventory, first, second)
    st.write(f"**Technical result:** {result['status']} — {result['explanation']}")
    together = pair_counts.get(tuple(sorted((first, second))), 0)
    st.write(f"**Bundle evidence:** {together:,} of {order_total:,} orders" if order_total else "**Bundle evidence:** no sales evidence")
    decision = st.radio("Custom decision", ["COMPATIBLE", "INCOMPATIBLE"], horizontal=True, key="catalog_custom_decision")
    rationale = st.text_area("Reason for your custom decision", key="catalog_custom_rationale")
    if st.button("Save custom compatibility rule", disabled=not rationale.strip(), key="catalog_save_rule"):
        save_compatibility_rule(signed_in_user(), first, second, decision, rationale)
        st.success("Custom compatibility rule saved.")

rules = list_compatibility_rules(signed_in_user())
if rules:
    st.subheader("Saved compatibility rules", anchor=False)
    saved = pd.DataFrame(rules)
    saved["first_product"] = saved["first_product"].map(lambda value: labels.get(value, value))
    saved["second_product"] = saved["second_product"].map(lambda value: labels.get(value, value))
    st.dataframe(saved, width="stretch", hide_index=True)
