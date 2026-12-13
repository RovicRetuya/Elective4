from datetime import date

import pandas as pd
import pytest

from src.analytics import (
    association_rules, cluster_products, detect_columns, elbow_table, filter_sales,
    flag_slow_movers, prepare_sales, product_table, revenue_trend, sales_summary,
)
from src.sample_data import load_sales

PRICES = {"Tea": 10, "Cup": 5, "Cookie": 3, "Spoon": 2}


def raw_orders(baskets=None):
    baskets = baskets or [["Tea", "Cup"], ["Tea", "Cup"], ["Tea", "Cookie"], ["Cup", "Cookie"],
                          ["Tea", "Cup"], ["Cookie"], ["Spoon"], ["Tea", "Cup", "Spoon"]]
    rows = []
    for i, basket in enumerate(baskets):
        for product in basket:
            rows.append({"Order ID": f"O{i}", "Product": product, "Qty": 1,
                         "Price": PRICES[product], "Date": f"2026-01-{i + 1:02d}"})
    return pd.DataFrame(rows)


# ---------- preparation ----------
def test_column_detection_maps_common_headers():
    mapping = detect_columns(["Order ID", "Product", "Qty", "Unit_Price", "Order-Date"])
    assert mapping == {"transaction_id": "Order ID", "product_name": "Product", "quantity": "Qty",
                       "unit_price": "Unit_Price", "sales_date": "Order-Date"}


def test_prepare_sales_keeps_input_unchanged_and_adds_revenue():
    raw = raw_orders()
    original = raw.copy(deep=True)
    cleaned, summary = prepare_sales(raw)
    pd.testing.assert_frame_equal(raw, original)
    assert summary["retained_rows"] == len(raw)
    assert (cleaned["revenue"] == cleaned["quantity"] * cleaned["unit_price"]).all()
    assert set(cleaned["category"]) == {"Uncategorized"}


def test_prepare_sales_removes_invalid_and_duplicate_rows():
    raw = pd.DataFrame({
        "order": ["A", "A", "B", "C", "D", None],
        "item": ["Mug ", "Mug", "Pen", "  ", "Pen", "Pen"],
        "qty": [1, 1, 0, 2, "x", 1],
        "price": ["₱1,200.00", "1200", "10", "10", "10", "10"],
        "date": ["2026-01-01"] * 6,
    })
    cleaned, summary = prepare_sales(raw, {"transaction_id": "order", "product_name": "item",
                                            "quantity": "qty", "unit_price": "price", "sales_date": "date"})
    assert summary == {"input_rows": 6, "invalid_rows_removed": 4, "duplicates_removed": 1,
                       "retained_rows": 1, "rows_without_date": 0}
    assert cleaned.loc[0, "product_name"] == "Mug"
    assert cleaned.loc[0, "unit_price"] == 1200


def test_missing_dates_are_kept_as_missing_not_placeholder():
    raw = raw_orders()
    raw.loc[0, "Date"] = "not a date"
    cleaned, summary = prepare_sales(raw)
    assert summary["rows_without_date"] == 1
    assert cleaned["sales_date"].isna().sum() == 1
    assert cleaned["sales_date"].min() >= pd.Timestamp("2026-01-01")


def test_prepare_sales_rejects_missing_required_columns():
    with pytest.raises(ValueError, match="required fields"):
        prepare_sales(pd.DataFrame({"hello": [1]}))


# ---------- sales and products ----------
def test_summary_counts_distinct_orders():
    cleaned, _ = prepare_sales(raw_orders())
    summary = sales_summary(cleaned)
    assert summary["orders"] == 8
    assert summary["revenue"] == pytest.approx(cleaned["revenue"].sum())
    assert summary["average_order_value"] == pytest.approx(summary["revenue"] / 8)


def test_filter_is_inclusive_and_trend_fills_empty_days():
    sales = load_sales()
    july = filter_sales(sales, date(2026, 7, 1), date(2026, 7, 31))
    assert july["sales_date"].dt.month.eq(7).all()
    trend = revenue_trend(july)
    assert len(trend) == 31
    assert trend["revenue"].sum() == pytest.approx(july["revenue"].sum())


def test_product_recency_uses_reference_date_and_slow_mover_rule():
    sales = load_sales()
    table = product_table(sales, as_of=pd.Timestamp("2026-10-31"))
    assert (table["days_since_sale"] >= 31).all()
    assert flag_slow_movers(table).all()
    latest = product_table(sales)
    assert latest["days_since_sale"].min() == 0


# ---------- clustering ----------
def test_kmeans_and_dbscan_run_on_product_features():
    sales = load_sales()
    members, profiles, scores = cluster_products(sales, "K-means", n_clusters=3)
    assert len(members) == 8 and members["cluster_id"].nunique() == 3
    assert profiles["products"].sum() == 8
    assert -1 <= scores["silhouette"] <= 1 and scores["davies_bouldin"] >= 0
    db_members, _, _ = cluster_products(sales, "DBSCAN", eps=1.5, min_samples=2)
    assert len(db_members) == 8


def test_kmeans_rejects_invalid_cluster_count():
    with pytest.raises(ValueError, match="cluster count"):
        cluster_products(load_sales(), "K-means", n_clusters=8)


def test_clustering_without_dates_drops_recency():
    raw = raw_orders().drop(columns="Date")
    cleaned, _ = prepare_sales(raw)
    _, _, scores = cluster_products(cleaned, "K-means", n_clusters=2)
    assert "days_since_sale" not in scores["features"]


def test_elbow_table_covers_valid_k_values():
    elbow = elbow_table(load_sales())
    assert elbow["k"].tolist() == list(range(2, 8))
    assert elbow["inertia"].is_monotonic_decreasing


# ---------- association rules ----------
def test_rule_measures_match_hand_calculation():
    cleaned, _ = prepare_sales(raw_orders())
    rules = association_rules(cleaned, min_support=0.2, min_confidence=0.2)
    rule = rules[(rules["antecedent"] == ("Cup",)) & (rules["consequent"] == ("Tea",))].iloc[0]
    # 8 orders: Tea in 5, Cup in 5, both in 4.
    assert rule["support"] == pytest.approx(4 / 8)
    assert rule["confidence"] == pytest.approx(4 / 5)
    assert rule["lift"] == pytest.approx((4 / 5) / (5 / 8))
    assert rule["transactions"] == 4
    assert rule["type"] == "Cross-sell"
    assert (rules["lift"] > 1).all()


def test_rules_respect_thresholds_and_label_bundles():
    rules = association_rules(load_sales(), min_support=0.05, min_confidence=0.3, min_lift=1.0)
    assert not rules.empty
    assert (rules["support"] >= 0.05).all() and (rules["confidence"] >= 0.3).all()
    sizes = rules["antecedent"].map(len) + rules["consequent"].map(len)
    assert (rules.loc[sizes > 2, "type"] == "Bundle").all()
    assert set(rules["type"]) == {"Bundle", "Cross-sell"}


def test_cluster_scoped_rules_only_use_member_products():
    sales = load_sales()
    members, _, _ = cluster_products(sales, "K-means", n_clusters=3)
    for cluster in members["cluster"].unique():
        allowed = set(members.loc[members["cluster"].eq(cluster), "product_name"])
        rules = association_rules(sales, 0.01, 0.1, 1.0, members, cluster)
        for _, rule in rules.iterrows():
            assert set(rule["antecedent"]) | set(rule["consequent"]) <= allowed
            assert rule["scope"] == cluster


def test_no_rules_returns_empty_frame_with_columns():
    cleaned, _ = prepare_sales(raw_orders([["Tea"], ["Cup"], ["Cookie"]]))
    rules = association_rules(cleaned)
    assert rules.empty and "lift" in rules.columns


def test_explicit_empty_mapping_does_not_silently_auto_map():
    with pytest.raises(ValueError, match="required fields"):
        prepare_sales(raw_orders(), {})


def test_one_column_cannot_be_used_for_two_fields():
    mapping = detect_columns(raw_orders().columns)
    mapping["unit_price"] = mapping["quantity"]
    with pytest.raises(ValueError, match="only once"):
        prepare_sales(raw_orders(), mapping)


def test_nonfinite_prices_are_excluded_from_revenue():
    raw = raw_orders()
    raw["Price"] = raw["Price"].astype(str)
    raw.loc[0, "Price"] = "inf"
    cleaned, summary = prepare_sales(raw)
    assert summary["invalid_rows_removed"] == 1
    assert cleaned.revenue.sum() < float("inf")


def test_same_named_skus_are_separate_basket_products():
    from src.analytics import baskets
    sales = pd.DataFrame({"transaction_id":["A","A","B"], "product_id":["001","002","001"], "product_name":["Tea","Tea","Tea"]})
    assert baskets(sales) == [["Tea [001]", "Tea [002]"], ["Tea [001]"]]
