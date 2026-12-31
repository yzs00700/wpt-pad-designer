"""Generate brand/splash.png from the real WebView page before packaging.

Run on the Windows build host with Playwright Chromium and Pillow installed.
No launcher, server, or solver is started.
"""
from io import BytesIO
from pathlib import Path
import sys

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wpt_launcher as launcher


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(device_scale_factor=2, reduced_motion="reduce", offline=True)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda request: errors.append(request.url[:50]))
        page.set_content(launcher._desktop_loading_html())
        page.locator("img.logo").evaluate("img => img.decode()")
        page.evaluate("document.fonts.ready")
        for w, h in [(640, 360), (1366, 768), (610, 360), (490, 360), (375, 480), (320, 320)]:
            page.set_viewport_size({"width": w, "height": h})
            page.evaluate("""() => {
                const get = s => document.querySelector(s).getBoundingClientRect();
                const bar = get('.b');
                if (document.documentElement.scrollWidth > innerWidth ||
                    document.documentElement.scrollHeight > innerHeight)
                    throw Error('overflow');
                for (const sel of ['header','.meta','.rule','.row']) {
                    const r = get(sel);
                    if (r.x !== bar.x || r.right !== bar.right) throw Error(sel);
                }
                if (innerWidth >= 610 && (get('.r').right !== bar.right ||
                    get('.ver').right !== bar.right)) throw Error('right edge');
                if (get('.l').left !== bar.left || get('.support').left !== bar.left)
                    throw Error('left edge');
                if (getComputedStyle(document.querySelector('.b i')).animationName !== 'none')
                    throw Error('animation must be paused for the static image');
            }""")
            print(f"{w}x{h} aligned, no overflow")
            if (w, h) == (640, 360):
                shot = page.screenshot()
        browser.close()
    if errors:
        raise RuntimeError(errors)
    with Image.open(BytesIO(shot)) as image:
        image.convert("RGB").resize((640, 360), Image.Resampling.LANCZOS).save(
            ROOT / "brand" / "splash.png")
    print("Rendered", launcher.DISPLAY_VERSION)


if __name__ == "__main__":
    main()
