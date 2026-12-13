"""Optional browser regression check for header contrast and full-width backgrounds."""
from pathlib import Path
import tempfile
from io import BytesIO

from PIL import Image
from playwright.sync_api import sync_playwright

output = Path(tempfile.gettempdir()) / "baisket-preview"
output.mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    for width in (1920, 1440, 1280, 390):
        page.set_viewport_size({"width": width, "height": 1000})
        page.goto("http://127.0.0.1:8501/upload")
        page.get_by_role("heading", name="Data Upload", exact=True).wait_for()
        page.locator('.st-key-topbar a').filter(has_text="Sales Overview").wait_for()
        page.wait_for_timeout(800)
        assert page.locator('[data-testid="stException"]').count() == 0
        colors = page.locator('.st-key-navlinks a').evaluate_all('''links => links.map(a => ({
            active: !!a.closest('[class*="st-key-nav_active"]'),
            label: getComputedStyle(a.querySelector('p')).color,
            icon: getComputedStyle(a.querySelector('[data-testid="stIconMaterial"]')).color
        }))''')
        for item in colors:
            expected = "rgb(18, 61, 47)" if item["active"] else "rgb(255, 255, 255)"
            assert item["label"] == expected, (width, item)
            assert item["icon"] == expected, (width, item)
        shot = page.screenshot(path=str(output / f"header-{width}.png"))
        image = Image.open(BytesIO(shot)).convert("RGB")
        for x in (1, width - 20):
            assert image.getpixel((x, 10)) == (18, 61, 47), (width, x, image.getpixel((x, 10)))
        header = page.locator('.st-key-page_header').bounding_box()
        for x in (1, width - 20):
            assert image.getpixel((x, int(header["y"] + 10))) == (255, 255, 255), (width, x)
        print(f"{width}px: navigation colors and edge-to-edge header backgrounds passed")
    browser.close()
