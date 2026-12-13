"""BAISKET application shell."""
import html
import streamlit as st
from src.repository import create_user_account, list_user_businesses
from src.state import authenticate, current_business_id, current_business_permissions, current_role, display_name, is_authenticated, sign_out, signed_in_user, switch_business, touch_session, ROLE_ADMIN, ROLE_USER
from src.theme import apply_style
from src.ui import brand

st.set_page_config(page_title="BAISKET · Market basket analytics", page_icon="🛍️", layout="wide")
apply_style()

if is_authenticated() and not touch_session():
    st.rerun()

if not is_authenticated():
    with st.container(key="login_shell"):
        st.html('<div class="bk-login-brand"><span class="bk-logo" aria-hidden="true"><i></i><i></i><i></i></span><div class="bk-word">BAIS<span>KET</span></div></div>')
        st.title("Your sales workspace", anchor=False)
        st.caption("Sign in to understand what sells and what customers buy together.")
        if notice := st.session_state.pop("session_expired_notice", None):
            st.warning(notice)
        if notice := st.session_state.pop("role_transfer_notice", None):
            st.info(notice)
        sign_in, sign_up = st.tabs(["Sign in", "Create account"])
        with sign_in:
            with st.form("login_form"):
                username = st.text_input("Email", placeholder="you@business.com", autocomplete="username")
                password = st.text_input("Password", type="password", autocomplete="current-password")
                submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
                if submitted:
                    if authenticate(username, password):
                        st.rerun()
                    st.error("Email, password, or account status is incorrect.")
            st.caption("New here? Create a User account in the next tab. The Admin account is managed separately.")
            with st.expander("Local demo administrator access"):
                st.caption("Email: admin@baisket.local · Password: Admin123!")
        with sign_up:
            with st.form("signup_form"):
                new_email = st.text_input("Email", placeholder="owner@yourbusiness.com", autocomplete="email")
                new_password = st.text_input("Password", type="password", help="Use at least 8 characters.")
                confirm_password = st.text_input("Confirm password", type="password")
                created = st.form_submit_button("Create User account", type="primary", width="stretch")
                if created:
                    if new_password != confirm_password:
                        st.error("Passwords do not match.")
                    else:
                        try:
                            create_user_account(new_email, new_password)
                            st.success("Account created. Sign in using the Sign in tab.")
                        except ValueError as error:
                            st.error(str(error))
            st.caption("New accounts are created as User accounts. Only the existing Admin account can manage accounts.")
    st.stop()

if current_role() == ROLE_ADMIN:
    pages = [
        st.Page("src/views/admin.py", title="Admin Overview", icon=":material/admin_panel_settings:", default=True),
        st.Page("src/views/upload.py", title="Sales Data", icon=":material/database:"),
        st.Page("src/views/catalog.py", title="Inventory", icon=":material/warehouse:"),
        st.Page("src/views/settings.py", title="Settings", icon=":material/settings:"),
        st.Page("src/views/sales.py", title="Sales Overview", icon=":material/dashboard:"),
        st.Page("src/views/products.py", title="Product Analysis", icon=":material/analytics:"),
        st.Page("src/views/clustering.py", title="Clustering", icon=":material/scatter_plot:"),
        st.Page("src/views/basket.py", title="Basket Analysis", icon=":material/hub:"),
        st.Page("src/views/reports.py", title="Reports", icon=":material/description:"),
        st.Page("src/views/guide.py", title="Guide", icon=":material/menu_book:"),
    ]
else:
    has_active_business = bool(list_user_businesses(signed_in_user()))
    businesses_page = st.Page("src/views/businesses.py", title="Businesses", icon=":material/groups:", default=not has_active_business)
    pages = [
        st.Page("src/views/sales.py", title="Sales Overview", icon=":material/dashboard:", default=has_active_business),
        st.Page("src/views/products.py", title="Product Analysis", icon=":material/analytics:"),
        st.Page("src/views/basket.py", title="Basket Analysis", icon=":material/hub:"),
        st.Page("src/views/reports.py", title="Reports", icon=":material/description:"),
        st.Page("src/views/guide.py", title="Guide", icon=":material/menu_book:"),
        businesses_page,
        st.Page("src/views/upload.py", title="Sales Data", icon=":material/database:"),
        st.Page("src/views/catalog.py", title="Inventory", icon=":material/warehouse:"),
        st.Page("src/views/settings.py", title="Settings", icon=":material/settings:"),
    ]
page = st.navigation(pages, position="hidden")
if current_role() == ROLE_USER and page.title not in {"Businesses", "Settings", "Guide"} and not current_business_permissions().get("view"):
    st.error("You do not have permission to view this business workspace. Choose another business or contact its owner.")
    st.stop()


def _switch_business_from_nav() -> None:
    switch_business(int(st.session_state["business_selector"]))


with st.sidebar:
    brand()
    st.html('<div class="bk-sidebar-workspace"><small>WORKSPACE</small><strong>' + html.escape(display_name()) + '</strong></div>')
    if current_role() == ROLE_ADMIN:
        groups = [
            ("ADMINISTRATION", ["Admin Overview"]),
            ("WORKSPACE DATA", ["Sales Data", "Inventory"]),
            ("ANALYTICS", ["Sales Overview", "Product Analysis", "Basket Analysis", "Clustering", "Reports", "Guide"]),
        ]
    else:
        groups = [
            ("ANALYTICS", ["Sales Overview", "Product Analysis", "Basket Analysis", "Reports"]),
            ("WORKSPACE", ["Guide", "Businesses", "Sales Data", "Inventory"]),
        ]
    for group_index, (label, titles) in enumerate(groups):
        st.html(f'<div class="bk-sidebar-label">{html.escape(label)}</div>')
        for title in titles:
            entry = next(item for item in pages if item.title == title)
            with st.container(key=f"nav_{'active' if entry.title == page.title else 'idle'}_{group_index}_{title.replace(' ', '_')}"):
                st.page_link(entry, label=entry.title, icon=entry.icon, width="stretch")
    st.html('<div class="bk-sidebar-label">ACCOUNT</div>')
    settings_page = next(item for item in pages if item.title == "Settings")
    st.page_link(settings_page, label="Settings", icon=settings_page.icon, width="stretch")
    if current_role() == ROLE_USER:
        businesses = list_user_businesses(signed_in_user())
        if businesses:
            business_labels = {int(item["id"]): item["name"] for item in businesses}
            active_id = current_business_id()
            if st.session_state.get("business_selector") not in business_labels or st.session_state.get("business_selector") != active_id:
                st.session_state["business_selector"] = active_id
            st.selectbox("Current business", list(business_labels), format_func=business_labels.get, key="business_selector", on_change=_switch_business_from_nav)
    if st.button("Sign out", key="sign_out", width="stretch", icon=":material/logout:"):
        sign_out()
        st.rerun()

with st.container(key="workspace_bar"):
    if current_role() == ROLE_ADMIN:
        workspace_name = "System workspace"
    else:
        active_id = current_business_id()
        active_business = next((item for item in list_user_businesses(signed_in_user()) if int(item["id"]) == active_id), None)
        workspace_name = active_business["name"] if active_business else "No active business"
    st.html(f'<div class="bk-workspace-bar"><span>ACTIVE WORKSPACE</span><strong>{html.escape(workspace_name)}</strong><i></i><small>{html.escape(display_name())}</small></div>')
page.run()

