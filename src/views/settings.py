import streamlit as st

from src.repository import account_profile, change_password, delete_dataset_version, list_dataset_versions, list_recoverable_businesses, request_business_recovery, update_account_picture, update_display_name
from src.state import ROLE_USER, active_name, current_business_id, current_business_permissions, current_role, display_name, signed_in_user
from src.ui import confirmation_key, finish_action, page_header, reset_confirmation

page_header("Account Settings", "Manage your profile, password, and uploaded data.")
email = signed_in_user()

profile_tab, security_tab, data_tab, recovery_tab = st.tabs(["Profile", "Security", "Uploaded data", "Business recovery"])
with profile_tab:
    profile = account_profile(email)
    if profile.get("picture_path"):
        st.image(profile["picture_path"], width=112, caption="Your account picture")
    name_action = f"account_name_{email}"
    with st.form("profile_form"):
        name = st.text_input("Display name", value=profile["display_name"] or display_name(), max_chars=80)
        confirm_profile = st.checkbox("Are you sure you want to save this display name?", key=confirmation_key(name_action))
        save_profile = st.form_submit_button("Save name", type="primary")
    if save_profile:
        try:
            if not confirm_profile:
                st.warning("Confirm the new display name, then submit again.")
            else:
                update_display_name(email, name)
                st.session_state["display_name"] = " ".join(name.strip().split())
                reset_confirmation(name_action)
                finish_action("Display name updated.")
                st.rerun()
        except ValueError as error:
            st.error(str(error))
    picture_action = f"account_picture_{email}"
    with st.form("account_picture_form"):
        picture = st.file_uploader("Account picture", type=["jpg", "jpeg", "png", "webp"], max_upload_size=5, key="account_picture_upload", help="JPG, PNG, or WebP; maximum 5 MB.")
        confirm_picture = st.checkbox("Are you sure you want to save this account picture?", key=confirmation_key(picture_action))
        save_picture = st.form_submit_button("Save account picture")
    if save_picture:
        try:
            if picture is None:
                st.error("Choose an image first.")
            elif not confirm_picture:
                st.warning("Confirm that you want to save this account picture, then submit again.")
            else:
                update_account_picture(email, picture.getvalue())
                reset_confirmation(picture_action)
                finish_action("Account picture updated.")
                st.rerun()
        except ValueError as error:
            st.error(str(error))
    if profile.get("picture_path"):
        remove_picture_action = f"remove_account_picture_{email}"
        confirm_remove_picture = st.checkbox("Are you sure you want to remove your account picture?", key=confirmation_key(remove_picture_action))
        if st.button("Remove account picture", disabled=not confirm_remove_picture, key="remove_account_picture"):
            update_account_picture(email, None)
            reset_confirmation(remove_picture_action)
            finish_action("Account picture removed.")
            st.rerun()
    st.caption(f"Account email: {email} · Role: {profile['role']}")

with security_tab:
    password_action = f"account_password_{email}"
    with st.form("password_form"):
        current = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password", help="Use at least 8 characters.")
        confirm = st.text_input("Confirm new password", type="password")
        confirm_change = st.checkbox("Are you sure you want to change your password?", key=confirmation_key(password_action))
        change = st.form_submit_button("Change password", type="primary")
    if change:
        if not confirm_change:
            st.warning("Confirm that you want to change your password, then submit again.")
        elif new != confirm:
            st.error("New passwords do not match.")
        else:
            try:
                change_password(email, current, new)
                reset_confirmation(password_action)
                finish_action("Password changed. Your current session remains signed in.")
                st.rerun()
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
        confirm_delete = st.checkbox("Are you sure you want to permanently delete this uploaded version?", key=f"settings_confirm_delete_{selected['id']}_{selected['version']}") if permissions.get("modify") else False
        if permissions.get("modify") and st.button("Delete selected dataset version", type="primary", disabled=not confirm_delete, key="settings_delete_dataset"):
            with st.spinner("Deleting the saved dataset version…"):
                delete_dataset_version(email, selected["id"], selected["version"], business_id)
            if selected.get("is_active"):
                st.session_state.pop("active_sales", None)
                st.session_state.pop("active_dataset_name", None)
                st.session_state.pop("active_inventory", None)
                st.session_state.pop("active_inventory_name", None)
            finish_action("Uploaded dataset version deleted.")
            st.rerun()
        elif not permissions.get("modify"):
            st.caption("You need modify permission in this business to delete its dataset versions.")

with recovery_tab:
    st.subheader("Deleted businesses", anchor=False)
    st.caption("Deleted businesses can be restored by Admin for 30 days. After the deadline, their uploaded files and business data are permanently removed.")
    deleted_businesses = list_recoverable_businesses(email)
    if not deleted_businesses:
        st.info("You have no businesses waiting within the recovery period.")
    for business in deleted_businesses:
        with st.container(border=True):
            st.markdown(f"### {business['name']}")
            st.write(f"Deleted: {business['deleted_at']}")
            st.write(f"Permanently deleted: {business['purge_at']}")
            st.warning(f"{business['days_remaining']} day(s) remaining to request recovery.")
            if business.get("request_status") == "Pending":
                st.info(f"Recovery request submitted {business.get('request_created_at') or ''}. Waiting for Admin review.")
                if business.get("request_note"):
                    st.caption(f"Your reason: {business['request_note']}")
            else:
                if business.get("request_status") == "Rejected":
                    st.warning("Your previous recovery request was rejected. You may submit another request before the deadline.")
                if business.get("request_status") == "Expired":
                    st.warning("The previous request expired. You may submit another request while time remains.")
                request_action = f"business_recovery_{business['id']}"
                with st.form(f"business_recovery_form_{business['id']}"):
                    reason = st.text_area("Why should Admin restore this business?", max_chars=1000, key=f"business_recovery_reason_{business['id']}")
                    confirm_recovery = st.checkbox("Are you sure you want to send this recovery request to Admin?", key=confirmation_key(request_action))
                    submit_recovery = st.form_submit_button("Request business recovery", type="primary")
                if submit_recovery:
                    if not confirm_recovery:
                        st.warning("Confirm your recovery request, then submit again.")
                    else:
                        try:
                            with st.spinner("Sending recovery request to Admin…"):
                                request_business_recovery(email, business["id"], reason)
                            reset_confirmation(request_action)
                            finish_action("Business recovery request sent to Admin.")
                            st.rerun()
                        except ValueError as error:
                            st.error(str(error))
