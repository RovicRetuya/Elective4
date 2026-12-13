from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
PAGES = {
    "sales": "Sales Overview",
    "products": "Product Analysis",
    "basket": "Market Basket Analysis",
    "recommendations": "Recommendations",
    "upload": "Data Upload",
    "admin": "Admin workspace",
}
CSV = (
    "Order ID,Product,Qty,Price,Date\n"
    "A,Tea,1,10,2026-01-01\nA,Cup,1,5,2026-01-01\n"
    "B,Tea,2,10,2026-01-02\nB,Cup,1,5,2026-01-02\n"
    "C,Cookie,1,3,2026-01-03\nC,Tea,1,10,2026-01-03\n"
    "D,Cup,1,5,2026-01-04\nD,Spoon,1,2,2026-01-04\n"
    "E,Tea,1,10,2026-01-05\nE,Cup,1,5,2026-01-05\n"
    "E,Tea,1,10,2026-01-05\nF,Tea,0,10,2026-01-06\n"
).encode()


def open_page(page):
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    admin_page = page in {"upload", "admin"}
    app.text_input[0].set_value("admin@baisket.local" if admin_page else "user@baisket.local")
    app.text_input[1].set_value("Admin123!" if admin_page else "User123!")
    app.button(key="FormSubmitter:login_form-Sign in").click().run()
    if page != "sales":
        app.switch_page(f"src/views/{page}.py").run()
    return app


@pytest.mark.parametrize("page,title", PAGES.items())
def test_every_screen_opens_without_errors(page, title):
    app = open_page(page)
    assert not app.exception
    assert app.title[0].value == title


def test_sales_metrics_compare_with_previous_period():
    app = open_page("sales")
    app.date_input(key="sales_dates").set_value((date(2026, 8, 1), date(2026, 8, 31))).run()
    assert not app.exception
    assert app.metric[0].delta is not None


def test_sales_category_filter_changes_revenue():
    app = open_page("sales")
    before = app.metric[0].value
    app.selectbox(key="sales_category").select("Stationery").run()
    assert not app.exception
    assert app.metric[0].value != before


def test_sales_incomplete_period_shows_message():
    app = open_page("sales")
    app.date_input(key="sales_dates").set_value((date(2026, 7, 1),)).run()
    assert not app.exception
    assert any("end date" in info.value for info in app.info)


def test_product_details_follow_selection():
    app = open_page("products")
    app.selectbox(key="product_detail").select("P008").run()
    assert not app.exception
    assert any(h.value == "Desk Organizer" for h in app.subheader)


def test_product_ranking_by_units():
    app = open_page("products")
    app.button_group(key="product_ranking").set_value("Units sold").run()
    assert not app.exception


def test_basket_analysis_marks_results_stale_after_settings_change():
    app = open_page("basket")
    app.button(key="run_basket").click().run()
    assert not app.exception
    assert int(app.metric[0].value) > 0
    app.slider(key="rules_support").set_value(80).run()
    assert not app.exception
    assert any("Previous results" in w.value for w in app.warning)


def test_recommendations_use_completed_basket_analysis():
    app = open_page("basket")
    app.button(key="run_basket").click().run()
    app.switch_page("src/views/recommendations.py").run()
    assert not app.exception
    assert any("last completed analysis" in c.value for c in app.caption)
    assert any("Consider testing" in s.value for s in app.subheader)


def upload(app, data=CSV, name="shop.csv"):
    uploader = app.get("file_uploader")[0]
    uploader.set_value((name, data, "text/csv")).run()
    return app


def test_upload_clean_and_activate_dataset():
    app = upload(open_page("upload"))
    assert not app.exception
    assert app.selectbox(key="map_transaction_id").value == "Order ID"
    next(b for b in app.button if b.label == "Check and clean data").click().run()
    assert not app.exception
    values = {m.label: m.value for m in app.metric}
    assert values["Input rows"] == "12"
    assert values["Invalid rows removed"] == "1"
    assert values["Duplicates removed"] == "1"
    assert values["Rows kept"] == "10"
    next(b for b in app.button if b.label == "Activate this dataset").click().run()
    assert not app.exception
    assert any("Dataset activated" in s.value for s in app.success)
    app.switch_page("src/views/sales.py").run()
    assert not app.exception
    assert app.metric[1].value == "5"  # orders A–E


def test_upload_reports_unmapped_required_field():
    app = upload(open_page("upload"))
    app.selectbox(key="map_quantity").select("— Not mapped —").run()
    next(b for b in app.button if b.label == "Check and clean data").click().run()
    assert not app.exception
    assert any("quantity" in e.value for e in app.error)


def test_unreadable_upload_shows_error():
    app = upload(open_page("upload"), data=b"\n\n", name="empty.csv")
    assert not app.exception
    assert app.error


def test_analysis_settings_survive_navigation():
    app = open_page("basket")
    app.slider(key="rules_support").set_value(12).run()
    app.button(key="run_basket").click().run()
    app.switch_page("src/views/recommendations.py").run()
    app.switch_page("src/views/basket.py").run()
    assert not app.exception
    assert app.slider(key="rules_support").value == 12
    assert not app.warning


def test_sales_filters_survive_navigation():
    app = open_page("sales")
    app.selectbox(key="sales_category").select("Stationery").run()
    app.switch_page("src/views/products.py").run()
    app.switch_page("src/views/sales.py").run()
    assert not app.exception
    assert app.selectbox(key="sales_category").value == "Stationery"


def test_upload_preserves_leading_zero_identifiers():
    app = upload(open_page("upload"), data=b"Order ID,Product,Qty,Price\n001,Tea,1,10\n002,Cup,1,5\n")
    next(b for b in app.button if b.label == "Check and clean data").click().run()
    assert not app.exception
    assert app.session_state["pending_sales"].transaction_id.tolist() == ["001", "002"]


def test_changed_mapping_invalidates_cleaned_preview():
    app = upload(open_page("upload"))
    next(b for b in app.button if b.label == "Check and clean data").click().run()
    assert any(b.label == "Activate this dataset" for b in app.button)
    app.selectbox(key="map_quantity").select("— Not mapped —").run()
    assert not any(b.label == "Activate this dataset" for b in app.button)


def test_every_recommendation_can_be_shown_and_opened():
    app = open_page("basket")
    app.switch_page("src/views/recommendations.py").run()
    app.toggle(key="show_all_suggestions").set_value(True).run()
    assert not app.exception
    assert len([s for s in app.subheader if "Consider testing" in s.value]) == 6
    app.button(key="supporting_rule_0").click().run()
    assert not app.exception
    assert app.title[0].value == "Market Basket Analysis"


def test_admin_workspace_is_protected_by_role():
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    app.text_input[0].set_value("user@baisket.local")
    app.text_input[1].set_value("User123!")
    app.button(key="FormSubmitter:login_form-Sign in").click().run()
    assert not app.exception
    assert not app.exception
    app = open_page("admin")
    assert not app.exception
    assert any(h.value == "Dataset management" for h in app.subheader)


def test_admin_defaults_can_be_saved():
    app = open_page("admin")
    app.slider(key="admin_default_support").set_value(12).run()
    next(button for button in app.button if button.label == "Save analysis defaults").click().run()
    assert not app.exception
    assert app.session_state["saved_rules_support"] == 12
