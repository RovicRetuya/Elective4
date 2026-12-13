import io
import json

import pandas as pd
import streamlit as st

from src.analytics import INVENTORY_ALIASES, REQUIRED, detect_columns, detect_inventory_columns, prepare_inventory, prepare_sales
from src.repository import (
    LIFECYCLE_STATES, get_model_configurations, list_accounts, list_activity,
    list_all_compatibility_rules, list_system_datasets, save_model_configuration,
    save_system_dataset_version, set_account_active, set_account_role,
    system_overview, update_system_version_lifecycle,
)
from src.state import ROLE_ADMIN, activate, activate_inventory, active_name, active_sales, current_role, signed_in_user, sign_out
from src.ui import explainer, page_header

page_header("Admin workspace", "Operate users, system datasets, quality controls, model settings, and security in one place.")
if current_role() != ROLE_ADMIN:
    st.error("Admin access is required for this workspace.")
    st.stop()

actor = signed_in_user()
overview = system_overview()
with st.container(horizontal=True, gap="medium"):
    st.metric("Users", f"{overview['users']:,}")
    st.metric("System datasets", f"{overview['datasets']:,}")
    st.metric("Dataset versions", f"{overview['versions']:,}")
    st.metric("Activity events", f"{overview['activity']:,}")
explainer("Governance console", "System datasets require validation review and approval before activation. Passwords, tokens, and private transaction details are never written to activity logs.", "⚙")

overview_tab, accounts_tab, datasets_tab, config_tab, activity_tab = st.tabs(["Overview", "Users & roles", "System datasets", "Configuration", "Activity & security"])

with overview_tab:
    sales = active_sales()
    st.subheader("Active system workspace", anchor=False)
    with st.container(horizontal=True):
        st.metric("Active dataset", active_name())
        st.metric("Rows loaded", f"{len(sales):,}")
        st.metric("Orders", f"{sales['transaction_id'].nunique():,}" if not sales.empty else "0")
        st.metric("Products", f"{sales['product_id'].nunique():,}" if not sales.empty else "0")
    st.caption("The user workspace never receives a system dataset automatically. Users must upload and activate their own sales history.")
    st.subheader("Lifecycle summary", anchor=False)
    lifecycle_rows = list_system_datasets()
    if lifecycle_rows:
        lifecycle = pd.DataFrame(lifecycle_rows)
        st.dataframe(lifecycle[["name", "dataset_type", "version", "lifecycle", "checksum", "version_created_at"]], width="stretch", hide_index=True)
    else:
        st.info("No administrator-owned datasets are registered.")

with accounts_tab:
    st.subheader("User and role management", anchor=False)
    st.caption("The single protected Admin account cannot be deactivated or demoted. All new accounts are normal Users.")
    accounts = list_accounts()
    st.dataframe(accounts, width="stretch", hide_index=True)
    editable = [row for row in accounts if row["role"] == "User"]
    if editable:
        selected_email = st.selectbox("Account", [row["email"] for row in editable], key="admin_account_email")
        selected = next(row for row in editable if row["email"] == selected_email)
        col1, col2 = st.columns(2)
        with col1:
            role = st.selectbox("Role", ["User", "Admin"], index=0, key="admin_selected_role")
            if st.button("Save role", key="admin_save_role"):
                try:
                    set_account_role(selected_email, role)
                    if role == ROLE_ADMIN:
                        sign_out()
                        st.session_state["role_transfer_notice"] = "Administrator role transferred. Sign in again as a User account."
                        st.rerun()
                    st.success("Role updated.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        with col2:
            action = "Deactivate account" if selected["active"] else "Reactivate account"
            if st.button(action, key="admin_account_action"):
                set_account_active(selected_email, not bool(selected["active"]))
                st.success("Account status updated.")
                st.rerun()

with datasets_tab:
    st.subheader("System dataset management", anchor=False)
    st.caption("Administrator-owned datasets support validation, approval, activation, versioning, and archiving.")
    with st.expander("Upload a system dataset", expanded=False):
        dataset_name = st.text_input("Dataset name", placeholder="Olist electronics experiment")
        dataset_type = st.radio("Dataset type", ["SALES", "INVENTORY"], horizontal=True)
        upload = st.file_uploader("System CSV", type=["csv"], key="admin_system_upload")
        if upload is not None:
            raw = pd.read_csv(io.BytesIO(upload.getvalue()), encoding="utf-8-sig", dtype=str)
            if dataset_type == "SALES":
                mapping = detect_columns(raw.columns)
                st.write("Detected sales mapping")
                st.json(mapping)
                missing = [field for field in REQUIRED if field not in mapping]
                if missing:
                    st.error(f"Required fields not detected: {', '.join(missing)}")
                    cleaned = None
                else:
                    cleaned, quality = prepare_sales(raw, mapping)
            else:
                mapping = detect_inventory_columns(raw.columns)
                st.write("Detected inventory mapping")
                st.json(mapping)
                try:
                    cleaned, quality = prepare_inventory(raw, mapping)
                except ValueError as error:
                    st.error(str(error))
                    cleaned = None
            if cleaned is not None:
                st.write("Validation report")
                st.json(quality)
                st.dataframe(cleaned.head(25), width="stretch", hide_index=True)
                if st.button("Save as Needs Review", type="primary", key="admin_save_system_dataset"):
                    if not dataset_name.strip():
                        st.error("Enter a dataset name.")
                    else:
                        saved = save_system_dataset_version(actor, dataset_name, dataset_type, upload.name, upload.getvalue(), cleaned, quality)
                        st.success(f"Saved version {saved['version']} as Needs Review. Review it below before approval.")
                        st.rerun()
    system_rows = list_system_datasets()
    if system_rows:
        st.dataframe(pd.DataFrame(system_rows)[["name", "dataset_type", "version", "lifecycle", "source_name", "checksum", "review_note"]], width="stretch", hide_index=True)
        choices = {f"{row['name']} · v{row['version']} · {row['lifecycle']}": row for row in system_rows if row["version"] is not None}
        selected_label = st.selectbox("Review version", list(choices), key="admin_system_version")
        selected = choices[selected_label]
        st.caption(f"Source: {selected['source_name']} · SHA-256: {selected['checksum']}")
        st.json(json.loads(selected["validation_json"]))
        note = st.text_input("Review note", value=selected["review_note"], key="admin_review_note")
        action_cols = st.columns(4)
        with action_cols[0]:
            if st.button("Approve", disabled=selected["lifecycle"] not in {"Needs Review", "Ready for Approval"}, key="admin_approve"):
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Ready for Approval", note)
                st.rerun()
        with action_cols[1]:
            if st.button("Reject", disabled=selected["lifecycle"] in {"Active", "Archived"}, key="admin_reject"):
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Validation Failed", note)
                st.rerun()
        with action_cols[2]:
            can_activate = selected["lifecycle"] == "Ready for Approval" and bool(selected["cleaned_path"])
            if st.button("Activate", disabled=not can_activate, key="admin_activate"):
                cleaned = pd.read_csv(selected["cleaned_path"])
                if selected["dataset_type"] == "SALES":
                    cleaned["sales_date"] = pd.to_datetime(cleaned["sales_date"], errors="coerce")
                    cleaned["quantity"] = pd.to_numeric(cleaned["quantity"], errors="coerce")
                    cleaned["unit_price"] = pd.to_numeric(cleaned["unit_price"], errors="coerce")
                    cleaned["revenue"] = cleaned["quantity"] * cleaned["unit_price"]
                    activate(cleaned, f"System: {selected['name']} v{selected['version']}")
                else:
                    activate_inventory(cleaned, f"System: {selected['name']} v{selected['version']}")
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Active", note)
                st.rerun()
        with action_cols[3]:
            if st.button("Archive", disabled=selected["lifecycle"] == "Archived", key="admin_archive"):
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Archived", note)
                st.rerun()

with config_tab:
    st.subheader("Cleaning and model configuration", anchor=False)
    config = get_model_configurations()
    with st.form("admin_model_configuration"):
        st.markdown("**Apriori bundle rules**")
        c1, c2, c3, c4 = st.columns(4)
        with c1: min_support = st.number_input("Support", 0.001, 1.0, float(config["apriori"]["min_support"]), 0.01)
        with c2: min_confidence = st.number_input("Confidence", 0.0, 1.0, float(config["apriori"]["min_confidence"]), 0.01)
        with c3: min_lift = st.number_input("Lift", 0.0, 100.0, float(config["apriori"]["min_lift"]), 0.1)
        with c4: max_itemset = st.number_input("Max itemset length", 2, 20, int(config["apriori"]["max_itemset_length"]))
        st.markdown("**Clustering**")
        c1, c2, c3, c4 = st.columns(4)
        with c1: clusters = st.number_input("K-means clusters", 2, 50, int(config["kmeans"]["clusters"]))
        with c2: seed = st.number_input("K-means seed", 0, 999999, int(config["kmeans"]["seed"]))
        with c3: eps = st.number_input("DBSCAN epsilon", 0.01, 100.0, float(config["dbscan"]["eps"]), 0.1)
        with c4: min_samples = st.number_input("DBSCAN min samples", 1, 100, int(config["dbscan"]["min_samples"]))
        st.markdown("**Cleaning and compatibility policy**")
        duplicate_policy = st.selectbox("Duplicate handling", ["Remove exact duplicates", "Retain exact duplicates for review"], index=0 if config["cleaning"]["duplicate_policy"] == "Remove exact duplicates" else 1)
        missing_specs = st.checkbox("Require all technical attributes for compatibility", value=bool(config["compatibility"]["require_all_known"]))
        save_config = st.form_submit_button("Save configuration", type="primary")
    if save_config:
        save_model_configuration(actor, "apriori", {"min_support": min_support, "min_confidence": min_confidence, "min_lift": min_lift, "max_itemset_length": max_itemset})
        save_model_configuration(actor, "kmeans", {"clusters": clusters, "seed": seed})
        save_model_configuration(actor, "dbscan", {"eps": eps, "min_samples": min_samples})
        save_model_configuration(actor, "cleaning", {"duplicate_policy": duplicate_policy, "date_policy": "Keep missing dates as unknown"})
        save_model_configuration(actor, "compatibility", {"match_case_sensitive": False, "require_all_known": missing_specs})
        st.success("Configuration saved and logged.")
    st.subheader("Compatibility rules", anchor=False)
    rules = list_all_compatibility_rules()
    st.dataframe(rules if rules else [{"status": "No user-defined compatibility rules"}], width="stretch", hide_index=True)

with activity_tab:
    st.subheader("Activity and monitoring", anchor=False)
    st.caption("Logs contain actor, event, entity, and safe metadata only. Passwords, tokens, and transaction contents are excluded.")
    events = list_activity(200)
    st.dataframe(events if events else [{"status": "No activity events recorded yet"}], width="stretch", hide_index=True)
    st.subheader("Security controls", anchor=False)
    st.write("Authentication: persistent hashed passwords. Role verification: Admin page checks the authenticated role. Storage: uploaded artifacts are kept under protected local storage. Session expiry: enforced by the application session policy.")
