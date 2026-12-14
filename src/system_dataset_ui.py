"""Upload and activate administrator-owned sales and inventory datasets."""

import io
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src.analytics import (
    FIELDS, INVENTORY_ALIASES, REQUIRED, detect_columns,
    detect_inventory_columns, prepare_inventory, prepare_sales,
)
from src.repository import (
    get_model_configurations, list_system_datasets, save_system_dataset_version,
    update_system_version_lifecycle,
)
from src.state import ROLE_ADMIN, activate, activate_inventory, current_role, signed_in_user
from src.ui import finish_action


def render_admin_dataset(dataset_type: str) -> None:
    if current_role() != ROLE_ADMIN or dataset_type not in {"SALES", "INVENTORY"}:
        st.error("Admin access is required.")
        st.stop()

    label = "sales" if dataset_type == "SALES" else "inventory"
    key = f"admin_{label}"
    actor = signed_in_user()
    st.subheader(f"Upload {label} data", anchor=False)
    st.caption("Upload a CSV, check the cleaned rows, then approve and activate the saved version.")
    dataset_name = st.text_input("Dataset name", key=f"{key}_name")
    upload = st.file_uploader(f"{label.title()} CSV", type=["csv"], key=f"{key}_csv")
    user_guide = st.checkbox("Make this an example CSV for users", key=f"{key}_guide")

    if upload is not None:
        try:
            raw = pd.read_csv(io.BytesIO(upload.getvalue()), encoding="utf-8-sig", dtype=str)
        except (ValueError, UnicodeError, pd.errors.ParserError) as error:
            st.error(f"Could not read this CSV: {error}")
        else:
            detected = detect_columns(raw.columns) if dataset_type == "SALES" else detect_inventory_columns(raw.columns)
            fields = FIELDS if dataset_type == "SALES" else INVENTORY_ALIASES
            options = ["— Not mapped —", *map(str, raw.columns)]
            mapping = {}
            st.markdown("**Check column mapping**")
            columns = st.columns(2)
            for index, field in enumerate(fields):
                initial = detected.get(field, options[0])
                with columns[index % 2]:
                    choice = st.selectbox(
                        field.replace("_", " ").capitalize() + (" *" if dataset_type == "SALES" and field in REQUIRED else ""),
                        options, index=options.index(initial), key=f"{key}_map_{field}",
                    )
                if choice != options[0]:
                    mapping[field] = raw.columns[options.index(choice) - 1]

            policies = get_model_configurations()["cleaning"]
            try:
                if dataset_type == "SALES":
                    required = list(dict.fromkeys([*REQUIRED, *policies.get("required_fields", [])]))
                    missing = [field for field in required if field not in mapping]
                    if missing:
                        raise ValueError("Map the required columns: " + ", ".join(missing))
                    cleaned, quality = prepare_sales(
                        raw, mapping, policies["duplicate_policy"],
                        policies.get("financial_policy", "Gross (quantity × price)"),
                        policies.get("required_fields", []),
                        policies.get("date_policy", "Keep missing dates as unknown"),
                    )
                else:
                    cleaned, quality = prepare_inventory(raw, mapping, policies["duplicate_policy"])
            except ValueError as error:
                st.error(str(error))
            else:
                quality["source_name"] = upload.name
                st.metric("Data quality score", f"{quality['quality_score']:.1f}/100")
                st.caption(f"{len(cleaned):,} cleaned rows ready to save")
                st.dataframe(cleaned.head(25), hide_index=True, width="stretch")
                with st.expander("Full validation report"):
                    st.json(quality)
                confirm_save = st.checkbox("I reviewed the cleaned rows and want to save this version.", key=f"{key}_confirm_save")
                if st.button("Save for review", type="primary", disabled=not confirm_save, key=f"{key}_save"):
                    if not dataset_name.strip():
                        st.error("Enter a dataset name.")
                    elif any(row["name"] == dataset_name.strip() and row["dataset_type"] != dataset_type for row in list_system_datasets()):
                        st.error("This name already belongs to a different dataset type. Choose another name.")
                    else:
                        saved = save_system_dataset_version(
                            actor, dataset_name, dataset_type, upload.name,
                            upload.getvalue(), cleaned, quality, user_guide,
                        )
                        finish_action(f"Saved version {saved['version']} for review.")
                        st.rerun()

    versions = [row for row in list_system_datasets() if row["dataset_type"] == dataset_type and row["version"] is not None]
    st.subheader(f"Saved {label} versions", anchor=False)
    if not versions:
        st.info(f"No {label} dataset has been saved yet.")
        return
    st.dataframe(pd.DataFrame(versions)[["name", "version", "lifecycle", "source_name", "version_created_at"]],
                 hide_index=True, width="stretch")
    choices = {f"{row['name']} · v{row['version']} · {row['lifecycle']}": row for row in versions}
    selected = choices[st.selectbox("Version to review", list(choices), key=f"{key}_version")]
    validation = json.loads(selected["validation_json"])
    st.caption(f"Quality score: {validation.get('quality_score', 0):.1f}/100 · "
               f"Rows retained: {validation.get('retained_rows', 0):,}")
    with st.expander("Validation details"):
        st.json(validation)
    note = st.text_input("Review note", value=selected["review_note"] or "", key=f"{key}_note")
    approve, activate_button = st.columns(2)
    suffix = f"{key}_{selected['id']}_{selected['version']}"
    with approve:
        confirm_approve = st.checkbox("Confirm approval", key=f"{suffix}_confirm_approve")
        if st.button("Approve", disabled=selected["lifecycle"] != "Needs Review" or not confirm_approve,
                     key=f"{key}_approve"):
            update_system_version_lifecycle(actor, selected["id"], selected["version"], "Ready for Approval", note)
            finish_action("Dataset version approved. Activate it below.")
            st.rerun()
    with activate_button:
        confirm_activate = st.checkbox("Confirm activation", key=f"{suffix}_confirm_activate")
        if st.button("Activate", disabled=selected["lifecycle"] != "Ready for Approval" or not confirm_activate,
                     key=f"{key}_activate"):
            cleaned_path = Path(selected["cleaned_path"])
            if not cleaned_path.is_file():
                st.error("The cleaned dataset file is missing.")
                return
            cleaned = pd.read_csv(cleaned_path)
            if dataset_type == "SALES":
                cleaned["sales_date"] = pd.to_datetime(cleaned["sales_date"], errors="coerce")
                cleaned["quantity"] = pd.to_numeric(cleaned["quantity"], errors="coerce")
                cleaned["unit_price"] = pd.to_numeric(cleaned["unit_price"], errors="coerce")
                if "revenue" not in cleaned:
                    cleaned["revenue"] = cleaned["quantity"] * cleaned["unit_price"]
                activate(cleaned, f"System: {selected['name']} v{selected['version']}")
            else:
                activate_inventory(cleaned, f"System: {selected['name']} v{selected['version']}")
            update_system_version_lifecycle(actor, selected["id"], selected["version"], "Active", note)
            finish_action("Dataset version activated for the Admin workspace.")
            st.rerun()
