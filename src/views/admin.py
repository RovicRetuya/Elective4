import io
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src.analytics import FIELDS, INVENTORY_ALIASES, REQUIRED, detect_columns, detect_inventory_columns, prepare_inventory, prepare_sales, product_match_report
from src.repository import (
    LIFECYCLE_STATES, create_user_account, get_model_configurations, list_accounts, list_activity, system_dataset_lifecycle_history,
    list_all_compatibility_rules, list_system_datasets, save_model_configuration,
    save_system_dataset_version, set_account_active, set_account_role,
    list_admin_businesses, list_business_members, list_business_requests,
    list_business_recovery_requests, resolve_business_recovery_request,
    resolve_business_request, system_overview, update_system_version_lifecycle,
)
from src.state import ROLE_ADMIN, activate, activate_inventory, active_inventory, active_name, active_sales, current_role, signed_in_user, sign_out
from src.ui import confirmation_key, explainer, finish_action, page_header, reset_confirmation

page_header("Admin workspace", "Operate users, system datasets, quality controls, model settings, and security in one place.")
if current_role() != ROLE_ADMIN:
    st.error("Admin access is required for this workspace.")
    st.stop()

actor = signed_in_user()
overview = system_overview()
with st.container(horizontal=True, gap="medium"):
    st.metric("Users", f"{overview['users']:,}")
    st.metric("Businesses", f"{overview['businesses']:,}")
    st.metric("System datasets", f"{overview['datasets']:,}")
    st.metric("Dataset versions", f"{overview['versions']:,}")
    st.metric("Activity events", f"{overview['activity']:,}")
explainer("Governance console", "System datasets require validation review and approval before activation. Passwords, tokens, and private transaction details are never written to activity logs.", "⚙")

overview_tab, accounts_tab, datasets_tab, businesses_tab, config_tab, activity_tab = st.tabs(["Overview", "Users & roles", "System datasets", "Businesses & requests", "Configuration", "Activity & security"])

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
    with st.expander("Create a User account"):
        create_user_action = "admin_create_user"
        with st.form("admin_create_user"):
            new_email = st.text_input("Email address", key="admin_new_user_email")
            new_password = st.text_input("Temporary password", type="password", key="admin_new_user_password")
            confirm_user = st.checkbox("Are you sure you want to create this User account?", key=confirmation_key(create_user_action))
            create_user = st.form_submit_button("Create User")
        if create_user:
            try:
                if not confirm_user:
                    st.warning("Confirm the new User account, then submit again.")
                else:
                    create_user_account(new_email, new_password, actor)
                    reset_confirmation(create_user_action)
                    finish_action("User account created.")
                    st.rerun()
            except ValueError as error:
                st.error(str(error))
    accounts = list_accounts()
    st.dataframe(accounts, width="stretch", hide_index=True)
    editable = [row for row in accounts if row["role"] == "User"]
    if editable:
        selected_email = st.selectbox("Account", [row["email"] for row in editable], key="admin_account_email")
        selected = next(row for row in editable if row["email"] == selected_email)
        col1, col2 = st.columns(2)
        with col1:
            role = st.selectbox("Role", ["User", "Admin"], index=0, key="admin_selected_role")
            confirm_role = st.checkbox(f"Are you sure you want to assign the {role} role to {selected_email}?", key=f"admin_confirm_role_{selected_email}_{role}")
            if st.button("Save role", disabled=not confirm_role, key="admin_save_role"):
                try:
                    set_account_role(selected_email, role, actor)
                    if role == ROLE_ADMIN:
                        sign_out()
                        st.session_state["role_transfer_notice"] = "Administrator role transferred. Sign in again as a User account."
                        st.rerun()
                    finish_action("Account role updated.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        with col2:
            action = "Deactivate account" if selected["active"] else "Reactivate account"
            confirm_account_status = st.checkbox(f"Are you sure you want to {action.lower()} for {selected_email}?", key=f"admin_confirm_status_{selected_email}_{selected['active']}")
            if st.button(action, disabled=not confirm_account_status, key="admin_account_action"):
                set_account_active(selected_email, not bool(selected["active"]), actor)
                status_text = "reactivated" if not selected["active"] else "deactivated"
                finish_action(f"{selected_email} account {status_text}.")
                st.rerun()

with datasets_tab:
    st.subheader("System dataset management", anchor=False)
    st.caption("Administrator-owned datasets support validation, approval, activation, versioning, and archiving.")
    with st.expander("Upload a system dataset", expanded=False):
        dataset_name = st.text_input("Dataset name", placeholder="Olist electronics experiment")
        dataset_type = st.radio("Dataset type", ["SALES", "INVENTORY"], horizontal=True)
        user_guide = st.checkbox("Make the approved sample downloadable as a user CSV guide", help="Only approved, active guide datasets are shown to users. The dataset is downloaded as an example; it is not added to their analysis.")
        upload = st.file_uploader("System CSV", type=["csv"], key="admin_system_upload")
        if upload is not None:
            raw = pd.read_csv(io.BytesIO(upload.getvalue()), encoding="utf-8-sig", dtype=str)
            policies = get_model_configurations()
            duplicate_policy = policies["cleaning"]["duplicate_policy"]
            if dataset_type == "SALES":
                mapping = detect_columns(raw.columns)
                st.caption("Confirm or change each detected column mapping.")
                mapping = {}
                options = ["— Not mapped —", *map(str, raw.columns)]
                map_columns = st.columns(2)
                for index, field in enumerate(FIELDS):
                    detected = str(mapping.get(field, detect_columns(raw.columns).get(field, "— Not mapped —")))
                    with map_columns[index % 2]:
                        choice = st.selectbox(field.replace("_", " ").capitalize() + (" *" if field in REQUIRED else ""), options, index=options.index(detected), key=f"system_sales_map_{field}")
                    if choice != "— Not mapped —":
                        mapping[field] = raw.columns[options.index(choice) - 1]
                configured_required = list(dict.fromkeys([*REQUIRED, *policies["cleaning"].get("required_fields", [])]))
                missing = [field for field in configured_required if field not in mapping]
                if missing:
                    st.error(f"Required fields not mapped: {', '.join(missing)}")
                    cleaned = None
                else:
                    try:
                        cleaned, quality = prepare_sales(raw, mapping, duplicate_policy, policies["cleaning"].get("financial_policy", "Gross (quantity × price)"), policies["cleaning"].get("required_fields", []), policies["cleaning"].get("date_policy", "Keep missing dates as unknown"))
                    except ValueError as error:
                        st.error(str(error))
                        cleaned = None
            else:
                mapping = detect_inventory_columns(raw.columns)
                st.caption("Confirm or change the detected inventory columns.")
                options = ["— Not mapped —", *map(str, raw.columns)]
                mapped = {}
                map_columns = st.columns(2)
                for index, field in enumerate(INVENTORY_ALIASES):
                    detected = str(mapping.get(field, "— Not mapped —"))
                    with map_columns[index % 2]:
                        choice = st.selectbox(field.replace("_", " ").capitalize(), options, index=options.index(detected), key=f"system_inventory_map_{field}")
                    if choice != "— Not mapped —":
                        mapped[field] = raw.columns[options.index(choice) - 1]
                mapping = mapped
                try:
                    cleaned, quality = prepare_inventory(raw, mapping, duplicate_policy)
                except ValueError as error:
                    st.error(str(error))
                    cleaned = None
            if cleaned is not None:
                st.write("Validation report")
                quality["source_name"] = upload.name
                st.json(quality)
                st.metric("Data quality score", f"{quality['quality_score']:.1f}/100")
                st.dataframe(cleaned.head(25), width="stretch", hide_index=True)
                confirm_system_upload = st.checkbox("Are you sure you want to save this system dataset for review?", key=f"confirm_system_upload_{dataset_type}_{dataset_name}_{upload.name}")
                if st.button("Save as Needs Review", type="primary", disabled=not confirm_system_upload, key="admin_save_system_dataset"):
                    if not dataset_name.strip():
                        st.error("Enter a dataset name.")
                    else:
                        saved = save_system_dataset_version(actor, dataset_name, dataset_type, upload.name, upload.getvalue(), cleaned, quality, user_guide)
                        finish_action(f"Saved version {saved['version']} as Needs Review. Review it below before approval.")
                        st.rerun()
    system_rows = list_system_datasets()
    if system_rows:
        st.dataframe(pd.DataFrame(system_rows)[["name", "dataset_type", "version", "lifecycle", "source_name", "checksum", "review_note"]], width="stretch", hide_index=True)
        choices = {f"{row['name']} · v{row['version']} · {row['lifecycle']}": row for row in system_rows if row["version"] is not None}
        selected_label = st.selectbox("Review version", list(choices), key="admin_system_version")
        selected = choices[selected_label]
        st.caption(f"Source: {selected['source_name']} · SHA-256: {selected['checksum']}")
        validation = json.loads(selected["validation_json"])
        with st.expander("Version lifecycle history"):
            history = system_dataset_lifecycle_history(selected["id"], selected["version"])
            st.dataframe(history, width="stretch", hide_index=True)
        st.subheader("Validation and quality report", anchor=False)
        with st.container(horizontal=True):
            st.metric("Quality score", f"{validation.get('quality_score', 0):.1f}/100")
            st.metric("Rows received", f"{validation.get('input_rows', 0):,}")
            st.metric("Rows retained", f"{validation.get('retained_rows', 0):,}")
            st.metric("Invalid / duplicate", f"{validation.get('invalid_rows_removed', 0):,} / {validation.get('duplicates_removed', 0):,}")
        st.json(validation)
        if selected["dataset_type"] == "SALES" and selected["cleaned_path"] and Path(selected["cleaned_path"]).is_file():
            clean_for_match = pd.read_csv(selected["cleaned_path"], dtype={"product_id": str})
            match_report = product_match_report(clean_for_match, active_inventory())
            with st.expander("Sales to inventory product matching"):
                st.json(match_report)
        source_path = Path(selected["source_path"])
        if source_path.is_file():
            st.download_button("Download original source", source_path.read_bytes(), selected["source_name"], "text/csv", key="admin_download_system_source")
        if validation.get("excluded_records"):
            st.download_button("Download excluded row report", pd.DataFrame(validation["excluded_records"]).to_csv(index=False).encode(), "excluded_rows.csv", "text/csv", key="admin_download_excluded")
        note = st.text_input("Review note", value=selected["review_note"], key="admin_review_note")
        version_suffix = f"{selected['id']}_{selected['version']}"
        approve_action = f"system_approve_{version_suffix}"
        reject_action = f"system_reject_{version_suffix}"
        activate_action = f"system_activate_{version_suffix}"
        archive_action = f"system_archive_{version_suffix}"
        restore_action = f"system_restore_{version_suffix}"
        action_cols = st.columns(4)
        with action_cols[0]:
            confirm_approve = st.checkbox("Are you sure you want to approve this version?", key=confirmation_key(approve_action))
            if st.button("Approve", disabled=selected["lifecycle"] not in {"Needs Review", "Ready for Approval"} or not confirm_approve, key="admin_approve"):
                with st.spinner("Approving the system dataset version…"):
                    update_system_version_lifecycle(actor, selected["id"], selected["version"], "Ready for Approval", note)
                reset_confirmation(approve_action)
                finish_action("System dataset version approved for activation.")
                st.rerun()
        with action_cols[1]:
            confirm_reject = st.checkbox("Are you sure you want to reject this version?", key=confirmation_key(reject_action))
            if st.button("Reject", disabled=selected["lifecycle"] in {"Active", "Archived"} or not confirm_reject, key="admin_reject"):
                with st.spinner("Recording validation rejection…"):
                    update_system_version_lifecycle(actor, selected["id"], selected["version"], "Validation Failed", note)
                reset_confirmation(reject_action)
                finish_action("System dataset version rejected.")
                st.rerun()
        with action_cols[2]:
            can_activate = selected["lifecycle"] == "Ready for Approval" and bool(selected["cleaned_path"])
            confirm_activate = st.checkbox("Are you sure you want to make this version active system-wide?", key=confirmation_key(activate_action))
            if st.button("Activate", disabled=not can_activate or not confirm_activate, key="admin_activate"):
                cleaned = pd.read_csv(selected["cleaned_path"])
                if selected["dataset_type"] == "SALES":
                    cleaned["sales_date"] = pd.to_datetime(cleaned["sales_date"], errors="coerce")
                    cleaned["quantity"] = pd.to_numeric(cleaned["quantity"], errors="coerce")
                    cleaned["unit_price"] = pd.to_numeric(cleaned["unit_price"], errors="coerce")
                    if "revenue" not in cleaned:
                        cleaned["revenue"] = cleaned["quantity"] * cleaned["unit_price"]
                    activate(cleaned, f"System: {selected['name']} v{selected['version']}")
                else:
                    activate_inventory(cleaned, f"System: {selected['name']} v{selected['version']}")
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Active", note)
                reset_confirmation(activate_action)
                finish_action("System dataset version activated.")
                st.rerun()
        with action_cols[3]:
            confirm_archive = st.checkbox("Are you sure you want to archive this version?", key=confirmation_key(archive_action))
            if st.button("Archive", disabled=selected["lifecycle"] == "Archived" or not confirm_archive, key="admin_archive"):
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Archived", note)
                reset_confirmation(archive_action)
                if active_name() == f"System: {selected['name']} v{selected['version']}":
                    st.session_state.pop("active_sales", None)
                    st.session_state.pop("active_dataset_name", None)
                    st.session_state.pop("active_inventory", None)
                    st.session_state.pop("active_inventory_name", None)
                finish_action("System dataset version archived.")
                st.rerun()
        if selected["lifecycle"] == "Archived":
            confirm_restore = st.checkbox("Are you sure you want to restore this archived version to review?", key=confirmation_key(restore_action))
            if st.button("Restore to approval review", disabled=not confirm_restore, key="admin_restore_dataset_version"):
                update_system_version_lifecycle(actor, selected["id"], selected["version"], "Needs Review", note)
                reset_confirmation(restore_action)
                finish_action("System dataset version restored to review.")
                st.rerun()

with businesses_tab:
    st.subheader("Business communities", anchor=False)
    st.caption("Review active businesses, owners, creation times, member lists, and each member's join time.")
    businesses = list_admin_businesses()
    if businesses:
        st.dataframe(pd.DataFrame(businesses), width="stretch", hide_index=True)
        selected_business_id = st.selectbox("Inspect business", [row["id"] for row in businesses], format_func=lambda value: next(f"{row['name']} · {row['status']}" for row in businesses if row["id"] == value), key="admin_business_inspect")
        members = list_business_members(selected_business_id, actor)
        st.dataframe(pd.DataFrame([{"email": row["email"], "display_name": row["display_name"], "joined_at": row["joined_at"], "active": row["active"], "permissions": row["permissions"], "invited_by": row["invited_by"]} for row in members]), width="stretch", hide_index=True)
    else:
        st.info("No businesses have been created.")
    st.subheader("Owner requests", anchor=False)
    requests = list_business_requests()
    pending_requests = [row for row in requests if row["status"] == "Pending"]
    if requests:
        st.dataframe(pd.DataFrame(requests)[["id", "business_name", "request_type", "requested_by", "target_email", "request_note", "status", "created_at", "reviewed_by", "reviewed_at", "review_note"]], width="stretch", hide_index=True)
    if pending_requests:
        selected_request = st.selectbox("Request to review", [row["id"] for row in pending_requests], format_func=lambda value: next(f"{row['business_name']} · {row['request_type']} · {row['requested_by']}" for row in pending_requests if row["id"] == value), key="admin_business_request")
        request = next(row for row in pending_requests if row["id"] == selected_request)
        if request["request_type"] == "DELETE":
            st.markdown("**Owner's deletion reason**")
            st.info(request["request_note"] or "No reason was provided.")
        review_note = st.text_input("Review note", key="admin_business_request_note")
        if request["request_type"] == "DELETE":
            confirm_delete = st.checkbox("Confirm permanent removal of this business's uploaded data and member access.", key="admin_business_delete_confirm")
            approve_disabled = not confirm_delete
        else:
            confirm_transfer = st.checkbox(f"Are you sure you want to transfer this business to {request['target_email']}?", key=f"admin_business_transfer_confirm_{request['id']}")
            approve_disabled = not confirm_transfer
        confirm_decision = st.checkbox("Are you sure you want to record this Admin decision?", key=f"admin_business_decision_confirm_{request['id']}")
        approve_disabled = approve_disabled or not confirm_decision
        approve_col, reject_col = st.columns(2)
        with approve_col:
            if st.button("Approve request", type="primary", disabled=approve_disabled, key="admin_business_request_approve"):
                try:
                    with st.spinner("Applying the approved business request…"):
                        resolve_business_request(actor, request["id"], True, review_note)
                    finish_action("Business request approved.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        with reject_col:
            if st.button("Reject request", disabled=not confirm_decision, key="admin_business_request_reject"):
                with st.spinner("Recording the Admin decision…"):
                    resolve_business_request(actor, request["id"], False, review_note)
                finish_action("Business request rejected.")
                st.rerun()
    elif not requests:
        st.caption("No deletion or ownership transfer requests have been submitted.")

    st.subheader("Business recovery requests", anchor=False)
    st.caption("Owners may ask for restoration during the 30-day recovery window. Approval restores the saved business and member access.")
    recovery_requests = list_business_recovery_requests(actor)
    pending_recoveries = [row for row in recovery_requests if row["status"] == "Pending"]
    if recovery_requests:
        st.dataframe(pd.DataFrame(recovery_requests)[["id", "business_name", "owner_email", "request_note", "status", "created_at", "deleted_at", "purge_at", "days_remaining", "reviewed_by", "reviewed_at", "review_note"]], width="stretch", hide_index=True)
    else:
        st.caption("No business recovery requests have been submitted.")
    if pending_recoveries:
        recovery_id = st.selectbox("Recovery request to review", [row["id"] for row in pending_recoveries], format_func=lambda value: next(f"{row['business_name']} · {row['owner_email']} · {row['days_remaining']} day(s) left" for row in pending_recoveries if row["id"] == value), key="admin_business_recovery_request")
        recovery = next(row for row in pending_recoveries if row["id"] == recovery_id)
        st.info(f"Owner's reason: {recovery['request_note']}\n\nDeleted: {recovery['deleted_at']}\n\nPermanent removal deadline: {recovery['purge_at']}")
        recovery_note = st.text_input("Admin review note", key=f"admin_recovery_note_{recovery_id}")
        approve_recovery_confirm = st.checkbox("Are you sure you want to restore this business and its saved data?", key=f"admin_recovery_approve_confirm_{recovery_id}")
        reject_recovery_confirm = st.checkbox("Are you sure you want to reject this recovery request?", key=f"admin_recovery_reject_confirm_{recovery_id}")
        approve_col, reject_col = st.columns(2)
        with approve_col:
            if st.button("Approve and restore", type="primary", disabled=not approve_recovery_confirm, key=f"admin_recovery_approve_{recovery_id}"):
                try:
                    with st.spinner("Restoring business and access…"):
                        resolve_business_recovery_request(actor, recovery_id, True, recovery_note)
                    finish_action("Business restored. Its owner and members can access it again.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        with reject_col:
            if st.button("Reject request", disabled=not reject_recovery_confirm, key=f"admin_recovery_reject_{recovery_id}"):
                try:
                    with st.spinner("Recording the Admin decision…"):
                        resolve_business_recovery_request(actor, recovery_id, False, recovery_note)
                    finish_action("Business recovery request rejected.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))

with config_tab:
    st.subheader("Cleaning and model configuration", anchor=False)
    config = get_model_configurations()
    config_action = "admin_system_configuration"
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
        additional_required = st.multiselect("Additional required sales fields", [field for field in FIELDS if field not in REQUIRED], default=config["cleaning"].get("required_fields", []), format_func=lambda field: field.replace("_", " ").title())
        financial_policy = st.selectbox("Revenue calculation", ["Gross (quantity × price)", "Net of line discount", "Net plus line shipping"], index=["Gross (quantity × price)", "Net of line discount", "Net plus line shipping"].index(config["cleaning"].get("financial_policy", "Gross (quantity × price)")))
        date_options = ["Keep missing dates as unknown", "Exclude rows with missing or invalid dates"]
        saved_date_policy = config["cleaning"].get("date_policy", date_options[0])
        date_policy = st.selectbox("Date handling", date_options, index=date_options.index(saved_date_policy) if saved_date_policy in date_options else 0)
        compatibility_attributes = st.multiselect("Technical attributes to compare", ["connector_type", "voltage", "operating_system", "device_type", "compatibility_model"], default=config["compatibility"].get("attributes", ["connector_type", "voltage", "operating_system"]), format_func=lambda field: field.replace("_", " ").title())
        missing_specs = st.checkbox("Require all technical attributes for compatibility", value=bool(config["compatibility"]["require_all_known"]))
        confirm_config = st.checkbox("Are you sure you want to save these system defaults?", key=confirmation_key(config_action))
        save_config = st.form_submit_button("Save configuration", type="primary")
    if save_config:
        if not confirm_config:
            st.warning("Confirm that you want to save these system defaults, then submit again.")
        else:
            save_model_configuration(actor, "apriori", {"min_support": min_support, "min_confidence": min_confidence, "min_lift": min_lift, "max_itemset_length": max_itemset})
            save_model_configuration(actor, "kmeans", {"clusters": clusters, "seed": seed})
            save_model_configuration(actor, "dbscan", {"eps": eps, "min_samples": min_samples})
            save_model_configuration(actor, "cleaning", {"duplicate_policy": duplicate_policy, "financial_policy": financial_policy, "date_policy": date_policy, "required_fields": additional_required})
            save_model_configuration(actor, "compatibility", {"match_case_sensitive": False, "require_all_known": missing_specs, "attributes": compatibility_attributes})
            reset_confirmation(config_action)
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
