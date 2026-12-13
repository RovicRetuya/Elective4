from io import BytesIO

import pandas as pd
import streamlit as st

from src.repository import list_user_dataset_guides
from src.ui import page_header


page_header("BAISKET Guide", "CSV examples, upload tips, and a plain-language tour of what the system does.")

sales_tab, inventory_tab, how_it_works_tab = st.tabs(["Sales CSV examples", "Inventory CSV examples", "How BAISKET works"])
examples = list_user_dataset_guides()


def show_examples(dataset_type: str) -> None:
    matching = [item for item in examples if item["dataset_type"] == dataset_type]
    if not matching:
        st.info("No approved example is published yet. An Admin can publish one from Admin Overview → System datasets.")
        return
    for index, example in enumerate(matching):
        st.subheader(example["name"], anchor=False)
        st.caption(f"Admin-provided {dataset_type.lower()} CSV example · {example['source_name']}")
        try:
            sample = pd.read_csv(BytesIO(example["content"]))
            st.dataframe(sample.head(8), hide_index=True, width="stretch")
        except (ValueError, UnicodeDecodeError) as error:
            st.warning(f"Preview unavailable: {error}")
        st.download_button(
            "Download example CSV",
            data=example["content"],
            file_name=f"baisket_{dataset_type.lower()}_example_{index + 1}.csv",
            mime="text/csv",
            key=f"guide_download_{dataset_type}_{index}",
            type="primary",
        )
        st.divider()


with sales_tab:
    st.markdown("### Prepare sales history")
    st.write("Use **one row per product in an order**. Rows that share an order ID become one customer basket.")
    st.dataframe(pd.DataFrame([
        {"Order ID": "A-100", "Product name": "Coffee", "Quantity": 1, "Unit price": 80, "Date": "2026-10-12"},
        {"Order ID": "A-100", "Product name": "Milk", "Quantity": 2, "Unit price": 50, "Date": "2026-10-12"},
        {"Order ID": "A-101", "Product name": "Coffee", "Quantity": 1, "Unit price": 80, "Date": "2026-10-13"},
    ]), hide_index=True, width="stretch")
    st.markdown("**Required columns:** order or transaction ID, product name, quantity, and unit price. **Optional:** product ID/SKU, category, sales date, line discount, and line shipping. BAISKET can suggest column matches and lets you correct them before saving.")
    st.info("Keep the same order ID on every product bought together. Do not include customer names, addresses, phone numbers, or payment details. A separate ID on every row prevents BAISKET from seeing baskets.")
    st.markdown("#### Admin CSV examples")
    show_examples("SALES")

with inventory_tab:
    st.markdown("### Prepare a product catalog")
    st.write("Use one row per product. At least a **product ID/SKU or product name** is required. Prices, stock, category, and technical attributes are optional.")
    st.dataframe(pd.DataFrame([
        {"SKU": "CAB-01", "Product name": "USB-C Cable", "Category": "Accessories", "Selling price": 250, "Stock quantity": 34, "Connector type": "USB-C"},
        {"SKU": "HUB-02", "Product name": "USB-C Hub", "Category": "Accessories", "Selling price": 1250, "Stock quantity": 8, "Connector type": "USB-C"},
    ]), hide_index=True, width="stretch")
    st.info("Inventory describes products and their attributes. It does not show which items were bought together; upload sales history for basket recommendations.")
    st.markdown("#### Admin CSV examples")
    show_examples("INVENTORY")

with how_it_works_tab:
    st.markdown("### What each part does")
    with st.expander("Sales Overview and Product Analysis", expanded=True):
        st.write("Summarize the active sales CSV: revenue, order counts, product performance, trends, and sales periods. Your sales data appears after you or a permitted business member uploads and activates it.")
    with st.expander("Basket Analysis and bundle ideas"):
        st.write("Apriori checks which products repeatedly occur in the same order IDs. It uses past baskets to suggest associations; it does not prove that products are compatible or guarantee future sales.")
    with st.expander("Product clustering"):
        st.write("K-means or DBSCAN groups products by sales behavior, such as units sold, revenue, order frequency, price, and recency when dates are available. Groups need interpretation; cluster numbers are not product rankings.")
    with st.expander("Inventory and compatibility"):
        st.write("Inventory holds catalog details and optional technical attributes. Compatibility suggestions use the available product attributes and sales evidence. A user-created compatibility rule records the user's own rationale; it is not an automatic certification.")
    with st.expander("Reports and privacy"):
        st.write("Reports export results from the currently active business dataset. Business workspaces keep their uploaded datasets and compatibility rules separate. Members can only use the permissions granted by the business owner.")
    st.caption("Admin-provided CSV examples are for download and formatting reference. Downloading an example does not add it to your business or run an analysis.")
