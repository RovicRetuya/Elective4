import streamlit as st

from src.repository import account_profile, change_password, delete_dataset_version, list_dataset_versions, update_account_picture, update_display_name
from src.state import ROLE_USER, active_name, current_business_id, current_business_permissions, current_role, display_name, signed_in_user
from src.ui import page_header

page_header("Account Settings", "Manage your profile, password, and uploaded data.")
email = signed_in_user()

profile_tab, security_tab, data_tab = st.tabs(["Profile", "Security", "Uploaded data"])
with profile_tab:
    profile = account_profile(email)
    if profile.get("picture_path"):
        st.image(profile["picture_path"], width=112, caption="Your account picture")
    with st.form("profile_form"):
        name = st.text_input("Display name", value=profile["display_name"] or display_name(), max_chars=80)
        save_profile = st.form_submit_button("Save name", type="primary")
    if save_profile:
        try:
            update_display_name(email, name)
            st.session_state["display_name"] = " ".join(name.strip().split())
            st.success("Display name updated.")
        except ValueError as error:
            st.error(str(error))
    with st.form("account_picture_form"):
        picture = st.file_uploader("Account picture", type=["jpg", "jpeg", "png", "webp"], max_upload_size=5, key="account_picture_upload", help="JPG, PNG, or WebP; maximum 5 MB.")
        save_picture = st.form_submit_button("Save account picture")
    if save_picture:
        try:
            if picture is None:
                st.error("Choose an image first.")
            else:
                update_account_picture(email, picture.getvalue())
                st.success("Account picture updated.")
                st.rerun()
        except ValueError as error:
            st.error(str(error))
    if profile.get("picture_path") and st.button("Remove account picture", key="remove_account_picture"):
        update_account_picture(email, None)
        st.success("Account picture removed.")
        st.rerun()
    st.caption(f"Account email: {email} · Role: {profile['role']}")

with security_tab:
    with st.form("password_form"):
        current = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password", help="Use at least 8 characters.")
        confirm = st.text_input("Confirm new password", type="password")
        change = st.form_submit_button("Change password", type="primary")
    if change:
        if new != confirm:
            st.error("New passwords do not match.")
        else:
            try:
                change_password(email, current, new)
                st.success("Password changed. Your current session remains signed in.")
            except ValueError as error:
                st.error(str(error))

with data_tab:
    st.warning("Deleting an uploaded dataset version permanently removes its stored source and cleaned files. This cannot be undone.")
    business_id = current_business_id() if current_role() == ROLE_USER else None
    permissions = current_business_permissions() if current_role() == ROLE_USER else {"modify": False, "view": True}
    if not permissions.get("view"):
        st.info("You do not have permission to view this business's uploaded datasets.")
    versions = list_dataset_versions(email, business_id) if permissions.get("view") and business_id is not None else (list_dataset_versions(email) if permissions.get("view") else [])
    if not permissions.get("view"):
        pass
    elif not versions:
        st.info("You have no uploaded dataset versions.")
    else:
        choices = {
            f"{row['dataset_type']} · {row['source_name']} · version {row['version']} · {row['created_at']}": row
            for row in versions
        }
        selected_label = st.selectbox("Dataset version", list(choices), key="settings_dataset_version")
        selected = choices[selected_label]
        st.caption(f"SHA-256: {selected['checksum']}")
        confirm_delete = st.checkbox("I understand this permanently deletes the selected uploaded data.", key="settings_confirm_delete") if permissions.get("modify") else False
        if permissions.get("modify") and st.button("Delete selected dataset version", type="primary", disabled=not confirm_delete, key="settings_delete_dataset"):
            delete_dataset_version(email, selected["id"], selected["version"], business_id)
            if selected.get("is_active"):
                st.session_state.pop("active_sales", None)
                st.session_state.pop("active_dataset_name", None)
                st.session_state.pop("active_inventory", None)
                st.session_state.pop("active_inventory_name", None)
            st.success("Uploaded dataset version deleted.")
            st.rerun()
        elif not permissions.get("modify"):
            st.caption("You need modify permission in this business to delete its dataset versions.")
