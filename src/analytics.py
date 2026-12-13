"""Data preparation and analytics for BAISKET.

Every function here is pure: it takes a DataFrame and returns new objects
without changing its input. The Streamlit screens in ``src/views`` only call
these functions and render the results.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from mlxtend.frequent_patterns import apriori
from mlxtend.frequent_patterns import association_rules as mine_rules
from mlxtend.preprocessing import TransactionEncoder
from sklearn.cluster import DBSCAN, KMeans
from sklearn.metrics import davies_bouldin_score, silhouette_score
from sklearn.preprocessing import StandardScaler

ALL_CATEGORIES = "All categories"
ALL_ORDERS = "All orders"
NOISE_LABEL = "Noise / outlier"

# Accepted header spellings for each standard field (compared case-insensitively,
# ignoring underscores, hyphens and extra spaces).
ALIASES = {
    "transaction_id": ["transaction id", "order id", "invoice", "invoice no", "basket id", "transaction", "order"],
    "product_name": ["product name", "product", "item", "description", "item name"],
    "product_id": ["product id", "sku", "item id", "stockcode", "stock code"],
    "category": ["category", "product category", "department"],
    "quantity": ["quantity", "qty", "units", "unit count"],
    "unit_price": ["unit price", "price", "selling price", "unitprice"],
    "sales_date": ["sales date", "date", "order date", "invoice date", "invoicedate"],
}
INVENTORY_ALIASES = {
    "product_id": ["product id", "sku", "item id", "stockcode", "stock code"],
    "product_name": ["product name", "product", "item", "description", "item name"],
    "category": ["category", "product category", "department"],
    "brand": ["brand", "manufacturer", "maker"],
    "selling_price": ["selling price", "unit price", "price", "retail price"],
    "cost_price": ["cost price", "purchase price", "unit cost", "cost"],
    "stock_quantity": ["stock quantity", "stock", "inventory", "on hand", "quantity in stock"],
    "supplier": ["supplier", "vendor"],
    "description": ["description", "details", "product description"],
    "device_type": ["device type", "product type"],
    "connector_type": ["connector type", "connector", "port type", "interface"],
    "compatibility_model": ["compatibility model", "compatible model", "device model", "model"],
    "voltage": ["voltage", "voltage v", "power voltage"],
    "operating_system": ["operating system", "os", "platform"],
}
FIELDS = list(ALIASES)
REQUIRED = ["transaction_id", "product_name", "quantity", "unit_price"]

CLUSTER_FEATURES = {
    "units": "Units sold",
    "revenue": "Revenue",
    "orders": "Order frequency",
    "avg_price": "Average selling price",
    "days_since_sale": "Days since last sale",
}

SLOW_MOVER_MAX_UNITS = 5
SLOW_MOVER_MIN_DAYS = 30


# --------------------------------------------------------------------------
# Data preparation
# --------------------------------------------------------------------------
def _normalize_header(name) -> str:
    return " ".join(str(name).strip().lower().replace("_", " ").replace("-", " ").split())


def detect_columns(columns) -> dict[str, str]:
    """Guess which uploaded column holds each standard field."""
    by_normal = {_normalize_header(c): c for c in columns}
    mapping = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            if alias in by_normal:
                mapping[field] = by_normal[alias]
                break
    return mapping


def detect_inventory_columns(columns) -> dict[str, str]:
    """Guess standard inventory fields without requiring optional columns."""
    by_normal = {_normalize_header(c): c for c in columns}
    mapping = {}
    for field, aliases in INVENTORY_ALIASES.items():
        for alias in aliases:
            if alias in by_normal:
                mapping[field] = by_normal[alias]
                break
    return mapping


def _clean_text(series: pd.Series) -> pd.Series:
    text = series.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return text.mask(text.eq(""))


def prepare_sales(raw: pd.DataFrame, mapping: dict | None = None):
    """Map, validate and clean uploaded rows.

    Returns ``(clean_sales, summary)``. Rows without a valid date are kept
    (with ``sales_date`` set to NaT) because they still count toward product,
    clustering and basket analysis; date-based screens exclude them.
    """
    if raw is None or raw.empty:
        raise ValueError("The CSV has no data rows.")
    mapping = {k: v for k, v in (detect_columns(raw.columns) if mapping is None else mapping).items() if v}
    missing = [f for f in REQUIRED if f not in mapping]
    if missing:
        names = ", ".join(f.replace("_", " ") for f in missing)
        raise ValueError(f"Map the required fields before cleaning: {names}.")
    unknown = [c for c in mapping.values() if c not in raw.columns]
    if unknown:
        raise ValueError(f"Mapped column not found in the CSV: {', '.join(map(str, unknown))}.")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Each CSV column can be mapped only once. Check the column mapping.")

    df = pd.DataFrame(index=raw.index)
    for field in FIELDS:
        df[field] = raw[mapping[field]] if field in mapping else pd.NA

    df["transaction_id"] = _clean_text(df["transaction_id"])
    df["product_name"] = _clean_text(df["product_name"])
    df["product_id"] = _clean_text(df["product_id"]).fillna(df["product_name"].str.casefold())
    df["category"] = _clean_text(df["category"]).fillna("Uncategorized")
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    prices = df["unit_price"].astype("string").str.replace(r"[₱$,\s]|PHP", "", regex=True)
    df["unit_price"] = pd.to_numeric(prices, errors="coerce")
    df["sales_date"] = pd.to_datetime(df["sales_date"], errors="coerce", format="mixed").dt.normalize()

    input_rows = len(df)
    invalid = (
        df["transaction_id"].isna()
        | df["product_name"].isna()
        | ~(df["quantity"] > 0)
        | ~(df["unit_price"] > 0)
        | ~np.isfinite(df["quantity"].astype(float))
        | ~np.isfinite(df["unit_price"].astype(float))
        | ~np.isfinite((df["quantity"] * df["unit_price"]).astype(float))
    )
    key = ["transaction_id", "product_id", "quantity", "unit_price", "sales_date"]
    duplicate = df.duplicated(subset=key, keep="first") & ~invalid

    df = df.loc[~invalid & ~duplicate].copy()
    df["quantity"] = df["quantity"].astype(float)
    df["unit_price"] = df["unit_price"].astype(float)
    df["revenue"] = df["quantity"] * df["unit_price"]
    for column in ["transaction_id", "product_name", "product_id", "category"]:
        df[column] = df[column].astype(str)

    summary = {
        "input_rows": input_rows,
        "invalid_rows_removed": int(invalid.sum()),
        "duplicates_removed": int(duplicate.sum()),
        "retained_rows": len(df),
        "rows_without_date": int(df["sales_date"].isna().sum()),
    }
    if df.empty:
        raise ValueError("No valid rows remain after cleaning. Check the column mapping and values.")
    return df.reset_index(drop=True), summary


def prepare_inventory(raw: pd.DataFrame, mapping: dict | None = None):
    """Map and validate a product catalog while preserving optional attributes."""
    if raw is None or raw.empty:
        raise ValueError("The inventory file has no data rows.")
    mapping = {k: v for k, v in (detect_inventory_columns(raw.columns) if mapping is None else mapping).items() if v}
    if not mapping.get("product_id") and not mapping.get("product_name"):
        raise ValueError("Map at least Product ID/SKU or Product name.")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Each inventory column can be mapped only once.")
    df = pd.DataFrame(index=raw.index)
    fields = list(INVENTORY_ALIASES)
    for field in fields:
        df[field] = raw[mapping[field]] if field in mapping else pd.NA
    df["product_id"] = _clean_text(df["product_id"])
    df["product_name"] = _clean_text(df["product_name"])
    df["product_id"] = df["product_id"].fillna(df["product_name"].str.casefold())
    df["product_name"] = df["product_name"].fillna(df["product_id"])
    for field in ["category", "brand", "supplier", "description", "device_type", "connector_type", "compatibility_model", "operating_system"]:
        df[field] = _clean_text(df[field])
    for field in ["selling_price", "cost_price", "stock_quantity", "voltage"]:
        values = df[field].astype("string").str.replace(r"[₱$€,\s]|PHP", "", regex=True)
        df[field] = pd.to_numeric(values, errors="coerce")
    invalid = df["product_id"].isna() | df["product_name"].isna()
    for field in ["selling_price", "cost_price", "stock_quantity", "voltage"]:
        invalid |= df[field].notna() & (~np.isfinite(df[field].astype(float)) | df[field].lt(0))
    duplicate = df.duplicated("product_id", keep="first") & ~invalid
    df = df.loc[~invalid & ~duplicate].copy()
    for field in ["product_id", "product_name"]:
        df[field] = df[field].astype(str)
    summary = {
        "input_rows": len(raw),
        "invalid_rows_removed": int(invalid.sum()),
        "duplicates_removed": int(duplicate.sum()),
        "retained_rows": len(df),
        "missing_specifications": int(df[["device_type", "connector_type", "compatibility_model", "voltage", "operating_system"]].isna().all(axis=1).sum()),
    }
    if df.empty:
        raise ValueError("No valid inventory rows remain after cleaning.")
    return df.reset_index(drop=True), summary


def compatibility_check(inventory: pd.DataFrame, first_id: str, second_id: str) -> dict:
    """Evaluate supplied catalog specifications only; never infer compatibility from sales."""
    rows = inventory[inventory["product_id"].isin([first_id, second_id])]
    if len(rows) != 2 or first_id == second_id:
        raise ValueError("Choose two different products in the catalog.")
    left = rows.loc[rows["product_id"].eq(first_id)].iloc[0]
    right = rows.loc[rows["product_id"].eq(second_id)].iloc[0]
    conflicts = []
    comparisons = [("connector_type", "connector"), ("voltage", "voltage"), ("operating_system", "operating system")]
    for field, label in comparisons:
        a, b = left.get(field), right.get(field)
        if pd.notna(a) and pd.notna(b) and str(a).casefold() != str(b).casefold():
            conflicts.append(f"{label}: {a} vs {b}")
    known = sum(pd.notna(left.get(field)) and pd.notna(right.get(field)) for field, _ in comparisons)
    if conflicts:
        status = "Incompatible"
        explanation = "Conflicting supplied specifications: " + "; ".join(conflicts)
    elif not known:
        status = "Unknown"
        explanation = "Insufficient supplied technical specifications to establish compatibility."
    else:
        status = "No conflict found"
        explanation = "The supplied comparable specifications contain no detected conflict."
    return {"status": status, "explanation": explanation, "first": left["product_name"], "second": right["product_name"]}


# --------------------------------------------------------------------------
# Sales overview
# --------------------------------------------------------------------------
def dated_sales(sales: pd.DataFrame) -> pd.DataFrame:
    """Rows that have a sales date (needed for trends and period filters)."""
    return sales.loc[sales["sales_date"].notna()].copy()


def filter_sales(sales, start_date, end_date, category=ALL_CATEGORIES):
    """Rows between two dates (inclusive), optionally limited to one category."""
    if start_date > end_date:
        raise ValueError("Start date must not be after end date.")
    matches = sales["sales_date"].dt.date.between(start_date, end_date)
    if category != ALL_CATEGORIES:
        matches &= sales["category"].eq(category)
    return sales.loc[matches].copy()


def previous_period(start, end):
    """The period of equal length that ends the day before ``start``."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    length = end - start
    prev_end = start - pd.Timedelta(days=1)
    return prev_end - length, prev_end


def sales_summary(sales: pd.DataFrame) -> dict:
    """Revenue, distinct orders, average order value and units."""
    orders = int(sales["transaction_id"].nunique())
    revenue = float(sales["revenue"].sum())
    return {
        "revenue": revenue,
        "orders": orders,
        "average_order_value": revenue / orders if orders else 0.0,
        "units": float(sales["quantity"].sum()),
    }


def revenue_trend(sales: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
    """Revenue per day (``freq='D'``) or month (``'MS'``), including empty periods."""
    if sales.empty:
        return pd.DataFrame(columns=["sales_date", "revenue"])
    return sales.resample(freq, on="sales_date")["revenue"].sum().reset_index()


def category_revenue(sales: pd.DataFrame) -> pd.DataFrame:
    return (
        sales.groupby("category", as_index=False)["revenue"].sum()
        .sort_values("revenue", ascending=False)
        .reset_index(drop=True)
    )


# --------------------------------------------------------------------------
# Product analysis
# --------------------------------------------------------------------------
def _most_common(series: pd.Series):
    mode = series.mode()
    return mode.iloc[0] if not mode.empty else series.iloc[0]


def product_table(sales: pd.DataFrame, as_of=None) -> pd.DataFrame:
    """One row per product with units, revenue, orders, average price and recency.

    ``days_since_sale`` is measured from ``as_of`` (default: the latest sale in
    ``sales``) and is NaN for products whose rows have no date.
    """
    columns = ["product_id", "product_name", "category", "units", "revenue",
               "orders", "avg_price", "last_sale", "days_since_sale"]
    if sales.empty:
        return pd.DataFrame(columns=columns)
    table = sales.groupby("product_id").agg(
        product_name=("product_name", _most_common),
        category=("category", _most_common),
        units=("quantity", "sum"),
        revenue=("revenue", "sum"),
        orders=("transaction_id", "nunique"),
        avg_price=("unit_price", "mean"),
        last_sale=("sales_date", "max"),
    ).reset_index()
    reference = pd.Timestamp(as_of) if as_of is not None else sales["sales_date"].max()
    table["days_since_sale"] = (reference - table["last_sale"]).dt.days if pd.notna(reference) else np.nan
    return table[columns]


def flag_slow_movers(table: pd.DataFrame, max_units=SLOW_MOVER_MAX_UNITS,
                     min_days=SLOW_MOVER_MIN_DAYS) -> pd.Series:
    """True for products with few units or no recent sale."""
    return table["units"].le(max_units) | table["days_since_sale"].ge(min_days).fillna(False)


def rank_products(table: pd.DataFrame, by: str = "revenue") -> pd.DataFrame:
    return table.sort_values([by, "product_name"], ascending=[False, True]).reset_index(drop=True)


# --------------------------------------------------------------------------
# Clustering
# --------------------------------------------------------------------------
def clustering_features(sales: pd.DataFrame):
    """Product table plus the standardized feature matrix used for clustering.

    Recency is dropped when no row has a date. Products without a date get the
    largest recency in the data (treated as least recent).
    """
    table = product_table(sales)
    if len(table) < 2:
        raise ValueError("At least two distinct products with valid sales are required for clustering.")
    features = list(CLUSTER_FEATURES)
    if table["days_since_sale"].isna().all():
        features.remove("days_since_sale")
    values = table[features].astype(float)
    if "days_since_sale" in features:
        values["days_since_sale"] = values["days_since_sale"].fillna(values["days_since_sale"].max())
    scaled = StandardScaler().fit_transform(values.fillna(0))
    return table, scaled, features


def _validity_scores(scaled, labels) -> dict:
    keep = labels != -1
    groups = len(set(labels[keep]))
    if groups < 2 or keep.sum() <= groups:
        return {}
    return {
        "silhouette": float(silhouette_score(scaled[keep], labels[keep])),
        "davies_bouldin": float(davies_bouldin_score(scaled[keep], labels[keep])),
    }


def max_clusters(n_products: int, cap: int = 8) -> int:
    return min(cap, n_products - 1)


def cluster_products(sales, algorithm="K-means", n_clusters=3, eps=1.0, min_samples=2):
    """Cluster products by sales behavior.

    Returns ``(members, profiles, scores)``: one row per product with its
    cluster, one profile row per cluster, and validity scores (empty when fewer
    than two clusters are found; DBSCAN noise points are excluded).
    """
    table, scaled, features = clustering_features(sales)
    if algorithm == "K-means":
        k = int(n_clusters)
        if not 2 <= k <= len(table) - 1:
            raise ValueError(f"Choose a cluster count from 2 to {len(table) - 1}.")
        labels = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(scaled)
    elif algorithm == "DBSCAN":
        labels = DBSCAN(eps=float(eps), min_samples=int(min_samples)).fit_predict(scaled)
    else:
        raise ValueError(f"Unknown algorithm: {algorithm}")

    members = table.copy()
    members["cluster_id"] = labels
    members["cluster"] = [NOISE_LABEL if x == -1 else f"Cluster {x}" for x in labels]
    profiles = members.groupby(["cluster_id", "cluster"], as_index=False).agg(
        products=("product_id", "count"),
        avg_units=("units", "mean"),
        avg_revenue=("revenue", "mean"),
        avg_orders=("orders", "mean"),
        avg_price=("avg_price", "mean"),
        avg_days_since_sale=("days_since_sale", "mean"),
    )
    scores = _validity_scores(scaled, labels)
    scores["features"] = features
    return members, profiles, scores


def elbow_table(sales: pd.DataFrame, k_values=None) -> pd.DataFrame:
    """Inertia and silhouette score for each K-means cluster count (elbow method)."""
    table, scaled, _ = clustering_features(sales)
    upper = max_clusters(len(table))
    k_values = list(k_values or range(2, upper + 1))
    rows = []
    for k in k_values:
        if not 2 <= k <= len(table) - 1:
            continue
        model = KMeans(n_clusters=k, random_state=42, n_init=10).fit(scaled)
        rows.append({
            "k": k,
            "inertia": float(model.inertia_),
            "silhouette": float(silhouette_score(scaled, model.labels_)),
        })
    return pd.DataFrame(rows, columns=["k", "inertia", "silhouette"])


# --------------------------------------------------------------------------
# Association rules
# --------------------------------------------------------------------------
RULE_COLUMNS = ["antecedent", "consequent", "support", "confidence", "lift",
                "transactions", "type", "scope"]


def baskets(sales: pd.DataFrame, products=None) -> list[list[str]]:
    """Distinct products per order, optionally restricted to a product subset."""
    source = sales.copy()
    if "product_id" in source:
        names = source.groupby("product_id")["product_name"].agg(_most_common)
        duplicates = names.duplicated(keep=False)
        labels = {sku: f"{name} [{sku}]" if duplicates.loc[sku] else name for sku, name in names.items()}
        source["product_name"] = source["product_id"].map(labels)
    items = source[["transaction_id", "product_name"]].dropna().drop_duplicates()
    if products is not None:
        items = items[items["product_name"].isin(set(products))]
    grouped = items.groupby("transaction_id")["product_name"].apply(lambda s: sorted(s))
    return [b for b in grouped.tolist() if b]


def association_rules(sales, min_support=0.05, min_confidence=0.3, min_lift=1.0,
                      cluster_members=None, cluster=None) -> pd.DataFrame:
    """Mine Apriori rules from order baskets.

    When ``cluster`` is given, baskets keep only products in that cluster and
    support is relative to the non-empty baskets in that scope. Only rules with
    lift above 1 are returned. Two-product rules are labeled "Cross-sell";
    rules with three or more products are labeled "Bundle".
    """
    empty = pd.DataFrame(columns=RULE_COLUMNS)
    if not 0 < float(min_support) <= 1 or not 0 <= float(min_confidence) <= 1 or not np.isfinite(float(min_lift)) or float(min_lift) < 0:
        raise ValueError("Support must be above 0 and at most 1, confidence from 0 to 1, and lift a finite nonnegative number.")
    if sales.empty:
        return empty
    products = None
    if cluster_members is not None and cluster is not None:
        products = cluster_members.loc[cluster_members["cluster"].eq(cluster), "product_name"]
    order_baskets = baskets(sales, products)
    n = len(order_baskets)
    if n < 2:
        return empty

    encoder = TransactionEncoder()
    encoded = pd.DataFrame(encoder.fit(order_baskets).transform(order_baskets), columns=encoder.columns_)
    itemsets = apriori(encoded, min_support=max(float(min_support), 1 / n), use_colnames=True, low_memory=True)
    if itemsets.empty or itemsets["itemsets"].map(len).max() < 2:
        return empty
    rules = mine_rules(itemsets, num_itemsets=n, metric="confidence", min_threshold=float(min_confidence))
    rules = rules[(rules["lift"] >= float(min_lift)) & (rules["lift"] > 1)]
    if rules.empty:
        return empty

    out = pd.DataFrame({
        "antecedent": rules["antecedents"].map(lambda x: tuple(sorted(x))),
        "consequent": rules["consequents"].map(lambda x: tuple(sorted(x))),
        "support": rules["support"].astype(float),
        "confidence": rules["confidence"].astype(float),
        "lift": rules["lift"].astype(float),
    })
    out["transactions"] = (out["support"] * n).round().astype(int)
    size = out["antecedent"].map(len) + out["consequent"].map(len)
    out["type"] = np.where(size > 2, "Bundle", "Cross-sell")
    out["scope"] = cluster or ALL_ORDERS
    return out.sort_values(["lift", "confidence", "support"], ascending=False).reset_index(drop=True)[RULE_COLUMNS]
