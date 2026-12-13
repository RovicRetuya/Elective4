"""Session helpers for the dataset shared by every screen."""
import streamlit as st
import pandas as pd
import time
from pathlib import Path

from src.sample_data import load_olist_sales, load_sales
from src.repository import (
    account_authorization, active_business_dataset, active_system_dataset,
    authenticate_account, business_access, list_user_businesses, log_activity,
)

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
    if record["role"] == ROLE_USER:
        businesses = list_user_businesses(record["email"])
        if businesses:
            st.session_state["active_business_id"] = businesses[0]["id"]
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
    if is_authenticated():
        log_activity(signed_in_user(), "logout", "account")
    for key in ("authenticated", "signed_in_user", "display_name", "workspace_role", "session_started_at", "last_activity_at", "basket_result", "focused_rule", "active_sales", "active_dataset_name", "active_inventory", "active_inventory_name", "active_business_id", "business_selector"):
        st.session_state.pop(key, None)


def touch_session() -> bool:
    """Refresh activity and expire inactive sessions after the configured TTL."""
    if not is_authenticated():
        return True
    authorization = account_authorization(signed_in_user())
    if not authorization or not authorization["active"] or authorization["role"] != current_role():
        sign_out()
        st.session_state["session_expired_notice"] = "Your account access changed. Please sign in again."
        return False
    now = time.time()
    last = float(st.session_state.get("last_activity_at", now))
    if now - last > SESSION_TTL_SECONDS:
        sign_out()
        st.session_state["session_expired_notice"] = "Your session expired after inactivity. Please sign in again."
        return False
    st.session_state["last_activity_at"] = now
    return True


def current_business_id() -> int | None:
    if current_role() != ROLE_USER:
        return None
    businesses = list_user_businesses(signed_in_user())
    valid_ids = {int(row["id"]) for row in businesses}
    selected = st.session_state.get("active_business_id")
    if selected is not None and int(selected) in valid_ids:
        return int(selected)
    if businesses:
        selected = int(businesses[0]["id"])
        switch_business(selected)
        return selected
    return None


def current_business_permissions() -> dict:
    business_id = current_business_id()
    access = business_access(signed_in_user(), business_id) if business_id is not None else None
    return access["permissions"] if access else {"view": False, "upload": False, "modify": False, "manage_members": False}


def switch_business(business_id: int) -> None:
    access = business_access(signed_in_user(), int(business_id))
    if not access:
        raise ValueError("You are not a member of that business.")
    st.session_state["active_business_id"] = int(business_id)
    for key in list(st.session_state):
        if key.startswith(("saved_sales_", "saved_products_", "saved_report_")):
            st.session_state.pop(key, None)
    for key in ("active_sales", "active_dataset_name", "active_inventory", "active_inventory_name", "basket_result", "focused_rule", "pending_sales", "pending_summary", "pending_name"):
        st.session_state.pop(key, None)
    for key in list(st.session_state):
        if key.startswith((
            "confirm_business_delete_id",
            "_confirmation_nonce_business_delete_",
            "_confirmation_nonce_remove_member_",
            "confirm_remove_member_",
            "confirm_remove_member_checkbox_",
        )):
            st.session_state.pop(key, None)


def active_sales():
    """Return the active dataset; users start empty until they upload sales."""
    if "active_sales" not in st.session_state:
        if current_role() == ROLE_ADMIN:
            system_dataset = active_system_dataset("SALES")
            if system_dataset and Path(system_dataset["cleaned_path"]).is_file():
                data = pd.read_csv(system_dataset["cleaned_path"], parse_dates=["sales_date"])
                if "revenue" not in data:
                    data["revenue"] = pd.to_numeric(data["quantity"], errors="coerce") * pd.to_numeric(data["unit_price"], errors="coerce")
                activate(data, f"System: {system_dataset['name']} v{system_dataset['active_version']}")
            else:
                activate(empty_sales(), "No active system dataset")
        else:
            business_id = current_business_id()
            dataset = active_business_dataset(business_id, "SALES") if business_id is not None else None
            if dataset and Path(dataset["cleaned_path"]).is_file():
                data = pd.read_csv(dataset["cleaned_path"], parse_dates=["sales_date"])
                if "revenue" not in data:
                    data["revenue"] = pd.to_numeric(data["quantity"], errors="coerce") * pd.to_numeric(data["unit_price"], errors="coerce")
                activate(data, f"{dataset['name']} v{dataset['version']}")
            else:
                activate(empty_sales(), EMPTY_NAME)
    return st.session_state["active_sales"].copy()


def empty_sales():
    return pd.DataFrame(columns=[
        "transaction_id", "product_id", "product_name", "category", "quantity",
        "unit_price", "sales_date", "revenue",
    ])


def active_inventory():
    """Return the active catalog for this authenticated workspace session."""
    if "active_inventory" not in st.session_state:
        if current_role() == ROLE_ADMIN:
            dataset = active_system_dataset("INVENTORY")
            if dataset and Path(dataset["cleaned_path"]).is_file():
                st.session_state["active_inventory"] = pd.read_csv(dataset["cleaned_path"])
                st.session_state["active_inventory_name"] = f"System: {dataset['name']} v{dataset['active_version']}"
        else:
            business_id = current_business_id()
            dataset = active_business_dataset(business_id, "INVENTORY") if business_id is not None else None
            if dataset and Path(dataset["cleaned_path"]).is_file():
                st.session_state["active_inventory"] = pd.read_csv(dataset["cleaned_path"])
                st.session_state["active_inventory_name"] = f"{dataset['name']} v{dataset['version']}"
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
    activate(load_olist_sales(), DEFAULT_NAME)


def remember(key: str, value):
    """Keep a setting across screens (widget state is cleared when a page is left)."""
    st.session_state[f"saved_{key}"] = value
    return value


def recall(key: str, default):
    return st.session_state.get(f"saved_{key}", default)
