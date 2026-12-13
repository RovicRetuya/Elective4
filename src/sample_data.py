"""Built-in sample dataset: a fictional shop with 8 products and 120 orders."""
from datetime import date, timedelta
from pathlib import Path

import pandas as pd


def load_products():
    """Return the catalog of the fictional sample shop (prices in PHP)."""
    return pd.DataFrame(
        [
            ("P001", "Ceramic Mug", "Home & Living", 249),
            ("P002", "Coffee Beans", "Pantry", 349),
            ("P003", "Desk Notebook", "Stationery", 129),
            ("P004", "Gel Pen Set", "Stationery", 89),
            ("P005", "Cotton Tote", "Accessories", 199),
            ("P006", "Scented Candle", "Home & Living", 299),
            ("P007", "Bamboo Coaster", "Home & Living", 79),
            ("P008", "Desk Organizer", "Home & Living", 399),
        ],
        columns=["product_id", "product_name", "category", "unit_price"],
    )


def load_sales():
    """Build the deterministic fictional sample dataset."""
    patterns = [
        ["P001", "P002", "P007"],
        ["P003", "P004"],
        ["P002"],
        ["P001", "P005"],
        ["P003", "P004", "P005"],
        ["P001", "P007"],
        ["P002", "P003"],
        ["P005"],
    ]
    records = []
    for index in range(120):
        basket = list(patterns[index % len(patterns)])
        if index < 20 and index % 6 == 0:
            basket.append("P006")
        if index < 4:
            basket.append("P008")
        for position, product_id in enumerate(basket):
            records.append(
                {
                    "transaction_id": f"DEMO-{index + 1:03d}",
                    "product_id": product_id,
                    "quantity": 1 + (index + position) % 3,
                    "sales_date": date(2026, 7, 1) + timedelta(days=index * 91 // 119),
                }
            )
    sales = pd.DataFrame(records).merge(load_products(), on="product_id", validate="many_to_one")
    sales["sales_date"] = pd.to_datetime(sales["sales_date"])
    sales["quantity"] = sales["quantity"].astype(float)
    sales["revenue"] = sales["quantity"] * sales["unit_price"]
    return sales


def load_olist_sales():
    """Load the prepared Olist Brazilian e-commerce sales dataset."""
    path = Path(__file__).resolve().parent.parent / "data" / "olist_sales.csv"
    sales = pd.read_csv(path, parse_dates=["sales_date"])
    sales["revenue"] = sales["quantity"] * sales["unit_price"]
    return sales
