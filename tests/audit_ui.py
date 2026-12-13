"""Optional end-to-end browser audit; run against the local Streamlit server."""
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright, expect

output = Path(tempfile.gettempdir()) / "baisket-audit"
output.mkdir(exist_ok=True)
pages = [("Sales Overview", "Sales Overview", "sales"), ("Product Analysis", "Product Analysis", "products"),
         ("Basket Analysis", "Market Basket Analysis", "basket"), ("Recommendations", "Recommendations", "recommendations"),
         ("Data Upload", "Data Upload", "upload")]

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width":1920,"height":1080})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8501")
    page.get_by_label("Email").fill("user@baisket.local")
    page.get_by_label("Password").fill("User123!")
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.locator(".st-key-panel_recent").wait_for()
    for width in (1920,1280,768,390):
        page.set_viewport_size({"width":width,"height":1000})
        for label,title,name in pages:
            page.locator('.st-key-topbar a').filter(has_text=label).click()
            page.get_by_role("heading",name=title,exact=True).wait_for()
            page.mouse.move(0,0)
            page.wait_for_timeout(700)
            assert page.locator('[data-testid="stException"]').count() == 0, (width,name)
            panels = page.locator('[class*="st-key-panel_"]').evaluate_all('''els => els.map(e => ({
                key:e.className, left:e.getBoundingClientRect().left, right:e.getBoundingClientRect().right
            }))''')
            assert all(item["left"] >= -1 and item["right"] <= width+1 for item in panels), (width,name,panels)
            page.screenshot(path=str(output/f"{width}-{name}-top.png"))
            page.locator('[data-testid="stMain"]').evaluate('(e)=>e.scrollTo(0,e.scrollHeight)')
            page.wait_for_timeout(200)
            page.screenshot(path=str(output/f"{width}-{name}-bottom.png"))
            print(f"Layout checked: {width}px / {name}",flush=True)
    # Exercise the complete upload -> cleaning -> activation -> analysis flow.
    page.set_viewport_size({"width":1440,"height":1000})
    csv = b"Order ID,Product,Qty,Price,Date\n001,Tea,1,10,2026-01-01\n001,Cup,1,5,2026-01-01\n002,Tea,1,10,2026-01-02\n002,Cup,1,5,2026-01-02\n003,Bread,1,4,2026-01-03\n"
    page.locator('.st-key-topbar a').filter(has_text="Data Upload").click()
    page.get_by_role("heading",name="Data Upload",exact=True).wait_for()
    page.wait_for_timeout(1200)
    page.locator('input[type="file"]').set_input_files({"name":"audit-shop.csv","mimeType":"text/csv","buffer":csv})
    page.wait_for_timeout(1200)
    page.locator('button').filter(has_text="Check and clean data").wait_for()
    page.locator('button').filter(has_text="Check and clean data").click()
    page.locator('button').filter(has_text="Activate this dataset").click()
    expect(page.locator('.bk-dataset')).to_contain_text("audit-shop.csv")
    page.locator('.st-key-topbar a').filter(has_text="Basket Analysis").click()
    expect(page.get_by_role("heading",name="Market Basket Analysis",exact=True)).to_be_visible()
    page.locator('.st-key-panel_rules').wait_for()
    assert page.locator('[data-testid="stException"]').count() == 0
    page.get_by_placeholder("Search a product…").fill("does-not-exist")
    page.get_by_placeholder("Search a product…").press("Enter")
    expect(page.get_by_text("No matching rules. Clear your search or adjust your analysis settings.",exact=True)).to_be_visible()
    page.get_by_placeholder("Search a product…").fill("")
    page.get_by_placeholder("Search a product…").press("Enter")
    page.locator('.st-key-topbar a').filter(has_text="Recommendations").click()
    page.get_by_role("button",name="View supporting rule →",exact=True).first.click()
    expect(page.get_by_text("Explain a rule using actual basket counts",exact=True)).to_be_visible()
    assert page.locator('[data-testid="stException"]').count() == 0
    assert not errors, errors
    print("Upload, activation, search, recommendation drill-through: passed",flush=True)
    print("Screenshots:",output,flush=True)
    browser.close()
