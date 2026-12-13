from pathlib import Path

import pandas as pd


base = Path(r"C:\Users\Helloworld\Downloads")
items = pd.read_csv(base / "olist_order_items_dataset.csv", dtype={"order_id": str, "product_id": str})
orders = pd.read_csv(
    base / "olist_orders_dataset.csv",
    usecols=["order_id", "order_status", "order_purchase_timestamp"],
    dtype={"order_id": str},
)
products = pd.read_csv(base / "olist_products_dataset.csv", dtype={"product_id": str})
translations = pd.read_csv(base / "product_category_name_translation.csv")

products = products.merge(translations, on="product_category_name", how="left")
sales = items.merge(orders, on="order_id", how="inner").merge(
    products[["product_id", "product_category_name_english"]], on="product_id", how="left"
)
sales = sales[sales["order_status"].eq("delivered")].copy()
sales["transaction_id"] = sales["order_id"]
sales["product_name"] = sales["product_id"]
sales["category"] = sales["product_category_name_english"].fillna("Uncategorized")
sales["quantity"] = 1.0
sales["unit_price"] = sales["price"].astype(float)
sales["sales_date"] = pd.to_datetime(sales["order_purchase_timestamp"], errors="coerce")

output = sales[["transaction_id", "product_id", "product_name", "category", "quantity", "unit_price", "sales_date"]]
output.to_csv(Path("data") / "olist_sales.csv", index=False)
print(f"rows={len(output):,} orders={output.transaction_id.nunique():,} products={output.product_id.nunique():,}")
