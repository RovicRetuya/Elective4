import hashlib
import io
import pandas as pd
import streamlit as st
from src.analytics import FIELDS, REQUIRED, detect_columns, prepare_sales, product_match_report
from src.repository import activate_business_dataset, get_model_configurations, list_dataset_versions, list_user_dataset_guides, log_activity, save_dataset_version
from src.state import ROLE_ADMIN, SAMPLE_NAME, activate, active_inventory, active_name, current_business_id, current_business_permissions, current_role, signed_in_user, use_sample
from src.ui import page_header

NOT_MAPPED = "— Not mapped —"
MAX_UPLOAD_MB = 100
is_admin = current_role() == ROLE_ADMIN
page_header("Sales Data", "Upload historical sales data for the workspace and improve product bundling." if is_admin else "Upload your sales history for personalized product bundling.")
if is_admin:
    st.info("Admin-owned sales datasets are managed in Admin Overview → System datasets.")
    st.stop()
business_id = current_business_id()
permissions = current_business_permissions()

with st.expander("Dataset version history"):
    versions = list_dataset_versions(signed_in_user(), business_id)
    if versions:
        history = pd.DataFrame(versions)
        history["validation_json"] = history["validation_json"].map(lambda value: "Recorded")
        st.dataframe(history[["dataset_type", "name", "version", "is_active", "source_name", "checksum", "created_at"]], width="stretch", hide_index=True)
        saved_sales_versions = [row for row in versions if row["dataset_type"] == "SALES"]
        if permissions.get("modify") and saved_sales_versions:
            version_labels = {f"{row['name']} · v{row['version']} · {'Active' if row['is_active'] else 'Saved'}": row for row in saved_sales_versions}
            selected_version_label = st.selectbox("Saved sales version", list(version_labels), key=f"saved_sales_version_{business_id}")
            selected_version = version_labels[selected_version_label]
            confirm_saved_activation = st.checkbox("Are you sure you want to activate this saved sales version for the business?", key=f"confirm_saved_sales_{business_id}_{selected_version['id']}_{selected_version['version']}")
            if st.button("Activate selected saved version", disabled=not confirm_saved_activation, key=f"activate_saved_sales_{business_id}"):
                with st.spinner("Activating the saved sales version…"):
                    activate_business_dataset(signed_in_user(), business_id, selected_version["id"], selected_version["version"])
                for key in ("active_sales", "active_dataset_name", "basket_result"):
                    st.session_state.pop(key, None)
                st.session_state["upload_notice"] = "Saved sales version activated for this business."
                st.rerun()
    else:
        st.caption("No persistent uploads recorded for this account yet.")

with st.expander("CSV examples and templates"):
    st.caption("Download an example to see the expected columns. Example data is not added to your analysis unless you upload it yourself.")
    st.download_button("Download sales CSV template", pd.DataFrame(columns=["transaction_id", "product_id", "product_name", "category", "quantity", "unit_price", "sales_date"]).to_csv(index=False).encode(), "sales_template.csv", "text/csv")
    st.download_button("Download two order sample", pd.DataFrame([
        {"transaction_id": "ORDER-001", "product_id": "SKU-A", "product_name": "Example cable", "category": "Accessories", "quantity": 1, "unit_price": 250, "sales_date": "2026-01-01"},
        {"transaction_id": "ORDER-001", "product_id": "SKU-B", "product_name": "Example adapter", "category": "Accessories", "quantity": 1, "unit_price": 500, "sales_date": "2026-01-01"},
        {"transaction_id": "ORDER-002", "product_id": "SKU-A", "product_name": "Example cable", "category": "Accessories", "quantity": 1, "unit_price": 250, "sales_date": "2026-01-02"},
    ]).to_csv(index=False).encode(), "sales_example.csv", "text/csv")
    for guide in list_user_dataset_guides():
        st.download_button(f"Download Admin guide: {guide['name']} v{guide['active_version']}", guide["content"], guide["source_name"], "text/csv", key=f"user_guide_{guide['name']}")

def read_csv(uploaded):
    data = uploaded.getvalue()
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            # Keep IDs such as 001 and SKUs such as 0005 intact.
            return pd.read_csv(io.BytesIO(data), encoding=encoding, dtype=str)
        except UnicodeDecodeError:
            continue
    raise ValueError("Save the file as UTF-8 CSV and try again.")

def clear_pending():
    for key in ("pending_sales", "pending_summary", "pending_name"):
        st.session_state.pop(key, None)

def new_upload():
    clear_pending()
    for field in FIELDS:
        st.session_state.pop(f"map_{field}", None)

notice = st.session_state.pop("upload_notice", None)
if notice:
    st.success(notice)
step = 3 if "pending_sales" in st.session_state else (2 if st.session_state.get("sales_csv") else 1)
steps = ["Upload", "Map columns", "Review & activate"]
st.html('<div class="bk-steps">' + '<i></i>'.join(f'<{"b" if i == step else "span"}>{i}. &nbsp; {label}</{"b" if i == step else "span"}>' for i,label in enumerate(steps,1)) + '</div>')
with st.container(key="panel_upload"):
    st.html('<div class="bk-upload-intro"><div class="bk-upload-icon">↥</div><h2>Upload your sales CSV</h2><p>Drop your file here, or choose it from your computer.<br>We will help you check it before your active dataset changes.</p></div>')
    if permissions.get("upload"):
        uploaded = st.file_uploader("Drag and drop your CSV here", type=["csv"], max_upload_size=MAX_UPLOAD_MB, key="sales_csv", on_change=new_upload)
    else:
        uploaded = None
        st.info("Your business access is view-only. Ask its owner to grant upload permission.")
    if uploaded is None:
        st.caption("Explore the current dataset using the link below. Use the CSV guide to prepare your own file.")
        st.page_link("src/views/sales.py", label="Explore the active dataset →", icon=":material/dashboard:")
    with st.expander("What should my file include? View CSV guide"):
        st.write("Use one row per product in an order. Required: order ID, product name, quantity, and unit price. Optional: SKU, category, and sales date.")
        st.info("Inventory-only files cannot create bundles. Include order or transaction IDs so the system can learn which products were purchased together.")
        st.info("Items with the same order ID form one basket. Keep original order IDs; do not assign a new ID to each row.")
        st.table(pd.DataFrame({"Order ID":["1001","1001"],"Product":["Coffee","Milk"],"Quantity":[1,2],"Unit price":[80,50]}))
        st.caption("This example is one basket. Apriori counts each product once, even when quantity is greater than one. Avoid including customer names or contact details.")

if uploaded is not None:
    try:
        raw = read_csv(uploaded)
    except Exception as error:
        st.error(f"Unable to read this file as CSV. Check that it is comma-separated text. Details: {error}")
        st.stop()
    with st.container(key="panel_mapping"):
        st.subheader("Map columns", anchor=False)
        st.caption("Step 2 of 3 · Check the detected matches. Columns marked * are required.")
        with st.expander("Preview uploaded rows"):
            st.dataframe(raw.head(20), width="stretch", hide_index=True)
        detected = detect_columns(raw.columns)
        options = [NOT_MAPPED, *map(str, raw.columns)]
        mapping = {}
        columns = st.columns(2)
        for index, field in enumerate(FIELDS):
            label = field.replace("_"," ").capitalize() + (" *" if field in REQUIRED else "")
            default = str(detected[field]) if field in detected else NOT_MAPPED
            with columns[index % 2]:
                choice = st.selectbox(label, options, index=options.index(default), key=f"map_{field}", on_change=clear_pending)
            if choice != NOT_MAPPED:
                mapping[field] = raw.columns[options.index(choice)-1]
        if st.button("Check and clean data", type="primary", icon=":material/cleaning_services:"):
            try:
                cleaning = get_model_configurations()["cleaning"]
                cleaned, summary = prepare_sales(raw, mapping, cleaning["duplicate_policy"], cleaning.get("financial_policy", "Gross (quantity × price)"), cleaning.get("required_fields", []), cleaning.get("date_policy", "Keep missing dates as unknown"))
            except ValueError as error:
                clear_pending()
                st.error(str(error))
            else:
                st.session_state.update(pending_sales=cleaned, pending_summary=summary, pending_name=uploaded.name)
                st.rerun()
    if st.session_state.get("pending_name") == uploaded.name and "pending_sales" in st.session_state:
        cleaned, summary = st.session_state["pending_sales"], st.session_state["pending_summary"]
        with st.container(key="panel_cleaning"):
            st.subheader("Review & activate", anchor=False)
            st.caption("Step 3 of 3 · Review changes before replacing the active dataset.")
            with st.container(horizontal=True):
                for label,key in [("Input rows","input_rows"),("Invalid rows removed","invalid_rows_removed"),("Duplicates removed","duplicates_removed"),("Rows kept","retained_rows"),("Rows without a date","rows_without_date")]:
                    st.metric(label,f"{summary[key]:,}",width="stretch")
            st.caption("Invalid rows have missing order IDs or product names, or missing, infinite, zero, or negative quantities/prices. Exact duplicate lines are removed. Rows without dates are retained for basket analysis but excluded from period-based views.")
            st.metric("Data quality score", f"{summary['quality_score']:.1f}/100", help=summary["quality_formula"])
            st.json({key: value for key, value in summary.items() if key != "excluded_records"})
            match_report = product_match_report(cleaned, active_inventory())
            with st.expander("Product catalog match report"):
                st.json(match_report)
            if summary.get("excluded_records"):
                st.download_button("Download excluded row report", pd.DataFrame(summary["excluded_records"]).to_csv(index=False).encode(), "excluded_rows.csv", "text/csv", key="user_excluded_rows")
            st.dataframe(cleaned.head(30),width="stretch",hide_index=True)
            upload_fingerprint = hashlib.sha256(uploaded.getvalue()).hexdigest()[:16]
            confirm_sales_save = st.checkbox("I reviewed the cleaned rows. Are you sure you want to save this version?", key=f"confirm_sales_upload_{business_id}_{upload_fingerprint}")
            with st.container(horizontal=True):
                activate_clicked = st.button("Activate this dataset" if permissions.get("modify") else "Save version for owner review", type="primary", icon=":material/check:", disabled=not confirm_sales_save)
                st.download_button("Download cleaned CSV",cleaned.to_csv(index=False).encode(),"baisket_cleaned.csv","text/csv")
            if activate_clicked:
                with st.spinner("Saving and preparing the sales version…"):
                    saved = save_dataset_version(signed_in_user(), "SALES", uploaded.name, uploaded.getvalue(), cleaned, summary, business_id)
                if permissions.get("modify"):
                    activate_business_dataset(signed_in_user(), business_id, saved["dataset_id"], saved["version"])
                    activate(cleaned, uploaded.name)
                    log_activity(signed_in_user(), "dataset_activation", f"business:{business_id}:sales_dataset", {"source_name": uploaded.name, "quality_score": summary["quality_score"]})
                clear_pending()
                st.session_state["upload_notice"] = "Dataset activated for this business." if permissions.get("modify") else "Version saved for the business owner to review and activate."
                st.rerun()

if is_admin and active_name() != SAMPLE_NAME:
    if st.button("Switch back to built-in sample",icon=":material/undo:"):
        use_sample()
        st.session_state["upload_notice"] = "Built-in sample activated."
        st.rerun()

