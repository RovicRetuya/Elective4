"""BAISKET application shell."""
import html
import streamlit as st
from src.repository import create_user_account, list_user_businesses
from src.state import active_name, authenticate, current_business_id, current_business_permissions, current_role, display_name, is_authenticated, sign_out, signed_in_user, switch_business, touch_session, ROLE_ADMIN, ROLE_USER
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
    pages = [
        st.Page("src/views/sales.py", title="Sales Overview", icon=":material/dashboard:", default=True),
        st.Page("src/views/products.py", title="Product Analysis", icon=":material/analytics:"),
        st.Page("src/views/basket.py", title="Basket Analysis", icon=":material/hub:"),
        st.Page("src/views/reports.py", title="Reports", icon=":material/description:"),
        st.Page("src/views/guide.py", title="Guide", icon=":material/menu_book:"),
        st.Page("src/views/businesses.py", title="Businesses", icon=":material/groups:"),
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


with st.container(key="topbar"):
    logo, navigation, dataset = st.columns([2.1, 6.0, 2.5], vertical_alignment="center", gap="small")
    with logo:
        brand()
    with navigation:
        with st.container(horizontal=True, gap="small", key="navlinks"):
            for i, entry in enumerate(pages):
                if entry.title == "Settings":
                    continue
                with st.container(width="content", key=f"nav_{'active' if entry.title == page.title else 'idle'}_{i}"):
                    st.page_link(entry, label=entry.title, icon=entry.icon, width="content")
    with dataset:
        user_label = "Admin" if current_role() == ROLE_ADMIN else "User"
        st.html(f'<div class="bk-dataset"><span class="bk-dot"></span><div><small>{user_label.upper()} WORKSPACE</small><b>{html.escape(display_name())}</b></div></div>')
        if current_role() == ROLE_USER:
            businesses = list_user_businesses(signed_in_user())
            if businesses:
                business_labels = {int(item["id"]): item["name"] for item in businesses}
                active_id = current_business_id()
                if st.session_state.get("business_selector") not in business_labels or st.session_state.get("business_selector") != active_id:
                    st.session_state["business_selector"] = active_id
                st.selectbox("Business", list(business_labels), format_func=business_labels.get, key="business_selector", on_change=_switch_business_from_nav, label_visibility="collapsed")
        if st.button("Sign out", key="sign_out", width="stretch"):
            sign_out()
            st.rerun()
page.run()

