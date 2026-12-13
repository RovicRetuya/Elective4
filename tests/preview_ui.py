"""Optional visual smoke check: python tests/preview_ui.py (requires Playwright)."""
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright

output = Path(tempfile.gettempdir()) / "baisket-preview"
output.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
    page.goto("http://127.0.0.1:8501")
    page.locator(".st-key-panel_recent").wait_for()
    page.locator(".js-plotly-plot .main-svg").first.wait_for(timeout=60000)
    for label, title, name in [("Sales Overview", "Sales Overview", "sales"), ("Product Analysis", "Product Analysis", "products"), ("Basket Analysis", "Market Basket Analysis", "basket"), ("Recommendations", "Recommendations", "recommendations"), ("Data Upload", "Data Upload", "upload")]:
        page.locator('.st-key-topbar a').filter(has_text=label).click()
        page.get_by_role("heading", name=title, exact=True).wait_for()
        page.mouse.move(0, 0)
        if name == "products":
            page.get_by_placeholder("Search product or SKU…").wait_for()
        page.wait_for_timeout(2500)
        assert page.locator('[data-testid="stException"]').count() == 0
        page.screenshot(path=str(output / f"{name}.png"), full_page=True)
    page.set_viewport_size({"width":390,"height":844})
    page.locator('.st-key-topbar a').filter(has_text="Sales Overview").click()
    page.get_by_role("heading", name="Sales Overview", exact=True).wait_for()
    page.wait_for_timeout(1500)
    page.mouse.move(0, 0)
    page.screenshot(path=str(output / "mobile.png"), full_page=True)
    print("Screenshots:", output)
    browser.close()
