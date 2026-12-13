from itertools import combinations
import hashlib
import io

import pandas as pd
import streamlit as st

from src.analytics import INVENTORY_ALIASES, compatibility_check, detect_inventory_columns, prepare_inventory
from src.repository import activate_business_dataset, get_model_configurations, list_compatibility_rules, list_dataset_versions, log_activity, save_compatibility_rule, save_dataset_version
from src.state import ROLE_ADMIN, active_inventory, active_sales, activate_inventory, current_business_id, current_business_permissions, current_role, signed_in_user
from src.ui import finish_action, page_header

page_header("Inventory", "Inspect product, price, stock, and supplied technical attributes.")
if current_role() == ROLE_ADMIN:
    st.info("Admin-owned inventory datasets are managed in Admin Overview > System datasets.")
    st.stop()
business_id = current_business_id()
permissions = current_business_permissions()
with st.expander("Inventory version history"):
    inventory_versions = [row for row in list_dataset_versions(signed_in_user(), business_id) if row["dataset_type"] == "INVENTORY"]
    if inventory_versions:
        st.dataframe(pd.DataFrame(inventory_versions)[["name", "version", "is_active", "source_name", "checksum", "created_at"]], hide_index=True, width="stretch")
        if permissions.get("modify"):
            labels = {f"{row['name']} · v{row['version']} · {'Active' if row['is_active'] else 'Saved'}": row for row in inventory_versions}
            selected_label = st.selectbox("Saved inventory version", list(labels), key=f"saved_inventory_version_{business_id}")
            selected_version = labels[selected_label]
            confirm_saved_activation = st.checkbox("Are you sure you want to make this saved version active for the business?", key=f"confirm_saved_inventory_{business_id}_{selected_version['id']}_{selected_version['version']}")
            if st.button("Activate selected saved inventory", disabled=not confirm_saved_activation, key=f"activate_saved_inventory_{business_id}"):
                activate_business_dataset(signed_in_user(), business_id, selected_version["id"], selected_version["version"])
                st.session_state.pop("active_inventory", None)
                st.session_state.pop("active_inventory_name", None)
                finish_action("Saved inventory version activated for this business.")
                st.rerun()
    else:
        st.caption("No inventory versions saved for this business.")
not_mapped = "— Not mapped —"
inventory_upload = st.file_uploader("Upload or replace inventory CSV", type=["csv"], max_upload_size=100, key="inventory_catalog_csv") if permissions.get("upload") else None
if not permissions.get("upload"):
    st.info("Your business access is view-only. Ask its owner to grant upload permission.")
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
    try:
        duplicate_policy = get_model_configurations()["cleaning"]["duplicate_policy"]
        cleaned, summary = prepare_inventory(raw, mapping, duplicate_policy)
        st.subheader("Inventory validation report", anchor=False)
        st.metric("Data quality score", f"{summary['quality_score']:.1f}/100")
        st.json({key: value for key, value in summary.items() if key != "excluded_records"})
        if summary.get("excluded_records"):
            st.download_button("Download excluded inventory rows", pd.DataFrame(summary["excluded_records"]).to_csv(index=False).encode(), "inventory_excluded_rows.csv", "text/csv")
        inventory_fingerprint = hashlib.sha256(inventory_upload.getvalue()).hexdigest()[:16]
        confirm_inventory_save = st.checkbox("I reviewed this inventory. Are you sure you want to save this version?", key=f"confirm_inventory_upload_{business_id}_{inventory_fingerprint}")
        if st.button("Approve and activate this inventory" if permissions.get("modify") else "Save inventory for owner review", type="primary", disabled=not confirm_inventory_save, key="catalog_activate_inventory"):
            with st.spinner("Saving and preparing the inventory version…"):
                saved = save_dataset_version(signed_in_user(), "INVENTORY", inventory_upload.name, inventory_upload.getvalue(), cleaned, summary, business_id)
            if permissions.get("modify"):
                activate_business_dataset(signed_in_user(), business_id, saved["dataset_id"], saved["version"])
                activate_inventory(cleaned, inventory_upload.name)
                log_activity(signed_in_user(), "dataset_activation", f"business:{business_id}:inventory_dataset", {"source_name": inventory_upload.name, "quality_score": summary["quality_score"]})
                finish_action(f"Inventory activated: {summary['retained_rows']:,} products retained.")
            else:
                finish_action("Inventory version saved for the business owner to review and activate.")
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
compatibility_policy = get_model_configurations()["compatibility"]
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
        result = compatibility_check(inventory, first_id, second_id, compatibility_policy["require_all_known"], compatibility_policy.get("attributes"))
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
    result = compatibility_check(inventory, first, second, compatibility_policy["require_all_known"], compatibility_policy.get("attributes"))
    st.write(f"**Technical result:** {result['status']} — {result['explanation']}")
    together = pair_counts.get(tuple(sorted((first, second))), 0)
    st.write(f"**Bundle evidence:** {together:,} of {order_total:,} orders" if order_total else "**Bundle evidence:** no sales evidence")
    decision = st.radio("Custom decision", ["COMPATIBLE", "INCOMPATIBLE"], horizontal=True, key="catalog_custom_decision")
    rationale = st.text_area("Reason for your custom decision", key="catalog_custom_rationale")
    if permissions.get("modify"):
        confirm_rule = st.checkbox("Are you sure you want to save this compatibility decision for the business?", key=f"catalog_confirm_rule_{business_id}_{first}_{second}_{decision}")
        if st.button("Save custom compatibility rule", disabled=not rationale.strip() or not confirm_rule, key="catalog_save_rule"):
            save_compatibility_rule(signed_in_user(), first, second, decision, rationale, business_id)
            finish_action("Custom compatibility rule saved.")
            st.rerun()
    else:
        st.caption("You can review compatibility, but need modify permission to save a custom decision.")

rules = list_compatibility_rules(signed_in_user(), business_id)
if rules:
    st.subheader("Saved compatibility rules", anchor=False)
    saved = pd.DataFrame(rules)
    saved["first_product"] = saved["first_product"].map(lambda value: labels.get(value, value))
    saved["second_product"] = saved["second_product"].map(lambda value: labels.get(value, value))
    st.dataframe(saved, width="stretch", hide_index=True)
