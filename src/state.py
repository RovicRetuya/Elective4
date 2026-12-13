"""Session helpers for the dataset shared by every screen."""
import streamlit as st
import pandas as pd
import time

from src.sample_data import load_olist_sales, load_sales
from src.repository import authenticate_account, log_activity

SAMPLE_NAME = "Built-in sample"
DEFAULT_NAME = "Olist Brazilian e-commerce dataset"
EMPTY_NAME = "No sales data uploaded"
ROLE_USER = "User"
ROLE_ADMIN = "Admin"
DEMO_USERS = {
    "user@baisket.local": ("User123!", ROLE_USER),
    "admin@baisket.local": ("Admin123!", ROLE_ADMIN),
}
SESSION_TTL_SECONDS = 60 * 60


def current_role() -> str:
    """Current workspace role. This is a local demo role until auth is connected."""
    return st.session_state.get("workspace_role", ROLE_USER)


def set_role(role: str) -> None:
    if role not in (ROLE_USER, ROLE_ADMIN):
        raise ValueError("Unknown workspace role.")
    st.session_state["workspace_role"] = role


def is_authenticated() -> bool:
    return bool(st.session_state.get("authenticated"))


def authenticate(username: str, password: str) -> bool:
    record = authenticate_account(username, password)
    if record is None:
        return False
    st.session_state["authenticated"] = True
    st.session_state["signed_in_user"] = record["email"]
    st.session_state["display_name"] = record["display_name"]
    st.session_state["workspace_role"] = record["role"]
    now = time.time()
    st.session_state["session_started_at"] = now
    st.session_state["last_activity_at"] = now
    log_activity(record["email"], "login", "account", {"role": record["role"]})
    return True


def signed_in_user() -> str:
    return st.session_state.get("signed_in_user", "")


def display_name() -> str:
    return st.session_state.get("display_name", signed_in_user() or "My store")


def sign_out() -> None:
    for key in ("authenticated", "signed_in_user", "display_name", "workspace_role", "session_started_at", "last_activity_at", "basket_result", "focused_rule", "active_sales", "active_dataset_name", "active_inventory", "active_inventory_name"):
        st.session_state.pop(key, None)


def touch_session() -> bool:
    """Refresh activity and expire inactive sessions after the configured TTL."""
    if not is_authenticated():
        return True
    now = time.time()
    last = float(st.session_state.get("last_activity_at", now))
    if now - last > SESSION_TTL_SECONDS:
        sign_out()
        st.session_state["session_expired_notice"] = "Your session expired after inactivity. Please sign in again."
        return False
    st.session_state["last_activity_at"] = now
    return True


def active_sales():
    """Return the active dataset; users start empty until they upload sales."""
    if "active_sales" not in st.session_state:
        use_default() if current_role() == ROLE_ADMIN else activate(empty_sales(), EMPTY_NAME)
    return st.session_state["active_sales"].copy()


def empty_sales():
    return pd.DataFrame(columns=[
        "transaction_id", "product_id", "product_name", "category", "quantity",
        "unit_price", "sales_date", "revenue",
    ])


def active_inventory():
    """Return the active catalog for this authenticated workspace session."""
    return st.session_state.get("active_inventory", _empty_inventory()).copy()


def _empty_inventory():
    return pd.DataFrame(columns=[
        "product_id", "product_name", "category", "brand", "selling_price", "cost_price",
        "stock_quantity", "supplier", "description", "device_type", "connector_type",
        "compatibility_model", "voltage", "operating_system",
    ])


def active_name() -> str:
    return st.session_state.get("active_dataset_name", SAMPLE_NAME)


def activate(sales, name: str) -> None:
    st.session_state.pop("basket_result", None)
    st.session_state.pop("focused_rule", None)
    # A new dataset must not inherit dates, products, or categories from the old one.
    for key in list(st.session_state):
        if key.startswith("saved_sales_") or key.startswith("saved_products_"):
            st.session_state.pop(key)
    for key in ("sales_dates", "products_dates", "sales_category", "products_category",
                "product_detail", "last_selected_product_row", "product_table_scope"):
        st.session_state.pop(key, None)
    st.session_state["active_sales"] = sales.copy()
    st.session_state["active_dataset_name"] = name


def activate_inventory(inventory, name: str) -> None:
    st.session_state["active_inventory"] = inventory.copy()
    st.session_state["active_inventory_name"] = name


def use_sample() -> None:
    activate(load_sales(), SAMPLE_NAME)


def use_default() -> None:
    try:
        activate(load_olist_sales(), DEFAULT_NAME)
    except FileNotFoundError:
        # Keep fresh clones usable without publishing the user-provided Olist data.
        use_sample()


def remember(key: str, value):
    """Keep a setting across screens (widget state is cleared when a page is left)."""
    st.session_state[f"saved_{key}"] = value
    return value


def recall(key: str, default):
    return st.session_state.get(f"saved_{key}", default)
