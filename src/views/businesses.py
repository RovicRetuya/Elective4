import pandas as pd
import streamlit as st

from src.repository import (
    create_business, delete_business, invite_business_member,
    list_business_members, list_business_requests, list_user_businesses,
    remove_business_member, request_business_action, update_business_member,
    update_business_name, update_business_picture,
)
from src.state import ROLE_ADMIN, current_business_id, current_business_permissions, signed_in_user, switch_business
from src.ui import confirmation_key, finish_action, page_header, reset_confirmation


page_header("Businesses", "Create a shared workspace and choose what each member can do.")
if st.session_state.get("workspace_role") == ROLE_ADMIN:
    st.info("Administrators review business requests from Admin Overview → Businesses & requests.")
    st.stop()

owner = signed_in_user()
businesses = list_user_businesses(owner)
if not businesses:
    st.info("No active business workspace is available. Create a new business to continue.")
    create_action = f"first_business_create_{owner}"
    with st.form("create_first_business_form"):
        first_business_name = st.text_input("Business name", max_chars=100)
        confirm_create = st.checkbox("Are you sure you want to create this business?", key=confirmation_key(create_action))
        create_first = st.form_submit_button("Create business", type="primary")
    if create_first:
        if not confirm_create:
            st.warning("Confirm that you want to create this business, then submit again.")
            st.stop()
        try:
            new_business_id = create_business(owner, first_business_name)
            switch_business(new_business_id)
            reset_confirmation(create_action)
            finish_action("Business created. You are its owner.")
            st.rerun()
        except ValueError as error:
            st.error(str(error))
    st.stop()

current_id = current_business_id()
selected_business = next((row for row in businesses if int(row["id"]) == current_id), businesses[0])
permissions = current_business_permissions()
is_owner = selected_business["owner_email"] == owner
if permissions.get("view"):
    st.info(f"Current business: **{selected_business['name']}** · Created {selected_business['created_at'][:10]} · Joined {selected_business['joined_at'][:10]}")
    if selected_business.get("picture_path"):
        st.image(selected_business["picture_path"], width=112, caption="Business picture")
else:
    st.info("You are a member of this business, but the owner has not granted you access to view its data or member list.")

with st.expander("Create another business"):
    create_action = f"business_create_{owner}"
    with st.form("create_business_form"):
        business_name = st.text_input("Business name", max_chars=100)
        confirm_create_business = st.checkbox("Are you sure you want to create this business?", key=confirmation_key(create_action))
        create_clicked = st.form_submit_button("Create business", type="primary")
    if create_clicked:
        if not confirm_create_business:
            st.warning("Confirm that you want to create this business, then submit again.")
            st.stop()
        try:
            business_id = create_business(owner, business_name)
            switch_business(business_id)
            reset_confirmation(create_action)
            finish_action("Business created. You are its owner.")
            st.rerun()
        except ValueError as error:
            st.error(str(error))

if is_owner:
    with st.expander("Customize business profile"):
        rename_action = f"business_rename_{current_id}"
        with st.form(f"business_profile_form_{current_id}"):
            new_business_name = st.text_input("Business name", value=selected_business["name"], max_chars=100, key=f"business_profile_name_{current_id}")
            confirm_business_name = st.checkbox("Are you sure you want to save this business name?", key=confirmation_key(rename_action))
            save_business_name = st.form_submit_button("Save business name")
        if save_business_name:
            try:
                if not confirm_business_name:
                    st.warning("Confirm the new business name, then submit again.")
                else:
                    update_business_name(owner, current_id, new_business_name)
                    reset_confirmation(rename_action)
                    finish_action("Business name updated.")
                    st.rerun()
            except ValueError as error:
                st.error(str(error))
        picture_action = f"business_picture_{current_id}"
        with st.form(f"business_picture_form_{current_id}"):
            business_picture = st.file_uploader("Business picture", type=["jpg", "jpeg", "png", "webp"], max_upload_size=5, key=f"business_picture_upload_{current_id}", help="JPG, PNG, or WebP; maximum 5 MB.")
            confirm_business_picture = st.checkbox("Are you sure you want to save this business picture?", key=confirmation_key(picture_action))
            save_business_picture = st.form_submit_button("Save business picture")
        if save_business_picture:
            try:
                if business_picture is None:
                    st.error("Choose an image first.")
                elif not confirm_business_picture:
                    st.warning("Confirm that you want to save this business picture, then submit again.")
                else:
                    update_business_picture(owner, current_id, business_picture.getvalue())
                    reset_confirmation(picture_action)
                    finish_action("Business picture updated.")
                    st.rerun()
            except ValueError as error:
                st.error(str(error))
        if selected_business.get("picture_path"):
            remove_picture_action = f"remove_business_picture_{current_id}"
            confirm_remove_picture = st.checkbox("Are you sure you want to remove the business picture?", key=confirmation_key(remove_picture_action))
            if st.button("Remove business picture", disabled=not confirm_remove_picture, key=f"remove_business_picture_{current_id}"):
                update_business_picture(owner, current_id, None)
                reset_confirmation(remove_picture_action)
                finish_action("Business picture removed.")
                st.rerun()

members = []
if permissions.get("view"):
    st.subheader("Members", anchor=False)
    members = list_business_members(current_id, owner)
    member_rows = []
    for member in members:
        member_rows.append({
            "Name": member["display_name"], "Email": member["email"],
            "Access": "Owner" if member["email"] == selected_business["owner_email"] else ", ".join(label for key, label in [("view", "View"), ("upload", "Upload"), ("modify", "Modify"), ("manage_members", "Manage members")] if member["permissions"].get(key)) or "No access",
            "Joined": member["joined_at"], "Active": bool(member["active"]),
        })
    st.dataframe(pd.DataFrame(member_rows), hide_index=True, width="stretch")

if permissions.get("manage_members"):
    st.subheader("Add a member", anchor=False)
    st.caption("The person must already have a BAISKET User account. New members start with view-only access unless you grant more.")
    invite_action = f"business_invite_{current_id}"
    with st.form("invite_business_member"):
        invite_email = st.text_input("Member account email")
        st.markdown("**Choose permissions**")
        can_view = st.checkbox("View this business's data", value=True, key="biz_invite_view")
        can_upload = st.checkbox("Upload sales or inventory files", key="biz_invite_upload")
        can_modify = st.checkbox("Activate, replace, or delete business data", key="biz_invite_modify")
        can_manage = st.checkbox("Invite members and manage their permissions", key="biz_invite_manage")
        confirm_invite = st.checkbox("Are you sure you want to add this member with these permissions?", key=confirmation_key(invite_action))
        invite_clicked = st.form_submit_button("Add member", type="primary")
    if invite_clicked:
        try:
            if not confirm_invite:
                st.warning("Confirm the member and permissions, then submit again.")
            else:
                invite_business_member(owner, current_id, invite_email, {"view": can_view, "upload": can_upload, "modify": can_modify, "manage_members": can_manage})
                reset_confirmation(invite_action)
                finish_action("Member added to this business.")
                st.rerun()
        except ValueError as error:
            st.error(str(error))

    editable_members = [member for member in members if member["email"] != selected_business["owner_email"] and member["active"]]
    if editable_members:
        st.subheader("Change or remove a member", anchor=False)
        member_emails = [member["email"] for member in editable_members]
        chosen_email = st.selectbox("Member account", member_emails, key=f"biz_member_edit_{current_id}")
        chosen = next(member for member in editable_members if member["email"] == chosen_email)
        permission_action = f"business_permissions_{current_id}_{chosen_email}"
        with st.form(f"business_member_permissions_{current_id}_{chosen_email}"):
            view_permission = st.checkbox("View business data", value=bool(chosen["permissions"].get("view")))
            upload_permission = st.checkbox("Upload files", value=bool(chosen["permissions"].get("upload")))
            modify_permission = st.checkbox("Activate, replace, or delete data", value=bool(chosen["permissions"].get("modify")))
            manage_permission = st.checkbox("Manage members", value=bool(chosen["permissions"].get("manage_members")))
            confirm_permissions = st.checkbox("Are you sure you want to change this member's permissions?", key=confirmation_key(permission_action))
            save_permissions = st.form_submit_button("Save permissions")
        if save_permissions:
            try:
                if not confirm_permissions:
                    st.warning("Confirm the member's new permissions, then submit again.")
                else:
                    update_business_member(owner, current_id, chosen_email, {"view": view_permission, "upload": upload_permission, "modify": modify_permission, "manage_members": manage_permission})
                    reset_confirmation(permission_action)
                    finish_action("Member permissions updated.")
                    st.rerun()
            except ValueError as error:
                st.error(str(error))
        if st.button("Remove member…", key=f"biz_remove_{current_id}_{chosen_email}"):
            st.session_state[f"confirm_remove_member_{current_id}"] = chosen_email
        if st.session_state.get(f"confirm_remove_member_{current_id}") == chosen_email:
            st.warning(f"Are you sure you want to remove **{chosen_email}** from this business? They will lose access immediately.")
            remove_member_action = f"remove_member_{current_id}_{chosen_email}"
            confirm_member_removal = st.checkbox("Yes, remove this member's access.", key=confirmation_key(remove_member_action))
            confirm_col, cancel_col = st.columns(2)
            with confirm_col:
                if st.button("Yes, remove member", type="primary", disabled=not confirm_member_removal, key=f"biz_remove_confirm_{current_id}_{chosen_email}"):
                    with st.spinner("Removing the member's access…"):
                        remove_business_member(owner, current_id, chosen_email)
                    st.session_state.pop(f"confirm_remove_member_{current_id}", None)
                    reset_confirmation(remove_member_action)
                    finish_action("Member access removed.")
                    st.rerun()
            with cancel_col:
                if st.button("Cancel", key=f"biz_remove_cancel_{current_id}_{chosen_email}"):
                    st.session_state.pop(f"confirm_remove_member_{current_id}", None)
                    reset_confirmation(remove_member_action)
                    st.rerun()

if is_owner and permissions.get("view"):
    st.divider()
    st.subheader("Requests that need Admin review", anchor=False)
    own_requests = [row for row in list_business_requests(owner) if row["business_id"] == current_id]
    if own_requests:
        st.dataframe(pd.DataFrame(own_requests)[["request_type", "target_email", "request_note", "status", "created_at", "reviewed_by", "reviewed_at", "review_note"]], hide_index=True, width="stretch")
    else:
        st.caption("No admin requests submitted for this business.")
    with st.expander("Delete this business"):
        st.warning("This removes the business from everyone's workspace immediately. You can request Admin recovery for 30 days; after that, its uploaded files and business data are permanently removed. Member accounts are not deleted.")
        delete_action = f"business_delete_{current_id}"
        if st.button("Delete business…", key=f"biz_delete_start_{current_id}"):
            st.session_state["confirm_business_delete_id"] = current_id
        if st.session_state.get("confirm_business_delete_id") == current_id:
            st.error(f"Are you sure you want to delete **{selected_business['name']}**? You can request recovery within 30 days.")
            confirm_delete = st.checkbox("Yes, delete this business and start its 30-day recovery period.", key=confirmation_key(delete_action))
            confirm_col, cancel_col = st.columns(2)
            with confirm_col:
                if st.button("Delete business", type="primary", disabled=not confirm_delete, key=f"biz_delete_confirm_button_{current_id}"):
                    try:
                        with st.spinner("Deleting business from active workspaces…"):
                            delete_business(owner, current_id)
                        st.session_state.pop("confirm_business_delete_id", None)
                        reset_confirmation(delete_action)
                        st.session_state.pop("active_business_id", None)
                        st.session_state.pop("active_sales", None)
                        st.session_state.pop("active_dataset_name", None)
                        st.session_state.pop("active_inventory", None)
                        st.session_state.pop("active_inventory_name", None)
                        finish_action("Business deleted. You can request its recovery from Account Settings for 30 days.")
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))
            with cancel_col:
                if st.button("Keep business", key=f"biz_delete_cancel_{current_id}"):
                    st.session_state.pop("confirm_business_delete_id", None)
                    reset_confirmation(delete_action)
                    st.rerun()
    active_members = [member["email"] for member in members if member["active"] and member["email"] != owner]
    if active_members:
        with st.expander("Request ownership transfer"):
            target = st.selectbox("New owner", active_members, key=f"biz_transfer_target_{current_id}")
            confirm_transfer = st.checkbox("Are you sure? This requests an ownership transfer and requires Admin approval.", key=f"biz_transfer_confirm_{current_id}_{target}")
            if st.button("Submit ownership transfer request", disabled=not confirm_transfer, key=f"biz_transfer_request_{current_id}"):
                try:
                    request_business_action(owner, current_id, "TRANSFER_OWNERSHIP", target)
                    finish_action("Ownership transfer request sent. The Admin must approve it before ownership changes.")
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
