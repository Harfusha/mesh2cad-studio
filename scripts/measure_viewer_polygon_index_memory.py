"""Measure retained V8 heap of the polygon index using an instrumented copy."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", required=True, type=Path)
    args = parser.parse_args()
    source = Path("web/viewer-picking.js").read_text(encoding="utf-8")
    marker = "    const visible=new Map();"
    assert source.count(marker) == 1
    source = source.replace(marker, "    globalThis.retainedPolygonBins=bins;\n" + marker)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            executable_path=str(args.browser.resolve(strict=True)),
            args=["--disable-gpu", "--js-flags=--expose-gc"],
        )
        try:
            page = browser.new_page()
            page.add_script_tag(content=source)
            cdp = page.context.new_cdp_session(page)
            page.evaluate("window.polygon = Array.from({length:512},(_,i)=>[i-256,i%2?1000:-1000])")
            samples = []
            for _ in range(5):
                page.evaluate("window.retainedPolygonBins=null; gc()")
                before = cdp.send("Runtime.getHeapUsage")["usedSize"]
                size = page.evaluate('''() => {
                  window.Scan2CADViewerPicking.pickProjectedPointsInPolygon([[0,0,1],[1,1,1]],p=>p,window.polygon,128,8,true);
                  gc();
                  return {bins:retainedPolygonBins.size,entries:[...retainedPolygonBins.values()].reduce((n,a)=>n+a.length,0)};
                }''')
                retained = cdp.send("Runtime.getHeapUsage")["usedSize"]
                page.evaluate("window.retainedPolygonBins=null; gc()")
                released = cdp.send("Runtime.getHeapUsage")["usedSize"]
                samples.append({**size, "before_bytes": before, "retained_bytes": retained, "released_bytes": released})
            print(json.dumps({"browser_version": browser.version, "samples": samples}, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
