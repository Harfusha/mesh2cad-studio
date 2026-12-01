"""CPU-only Chromium benchmark of the actual heatmap packing helper."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", type=Path, required=True)
    executable = parser.parse_args().browser.resolve(strict=True)
    source = Path("web/viewer.js").read_text(encoding="utf-8")
    start = source.index(" function packHeatmapPoints(group){")
    end = source.index(" function draw(){", start)
    helper = source[start:end].strip()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable), args=["--disable-gpu"])
        try:
            page = browser.new_page()
            result = page.evaluate('''helper => {
              const candidate = (0,eval)(`(${helper})`);
              const baseline = group => new Float32Array(group.flat());
              const group = Array.from({length:5000}, (_, i) => [i / 10, -i, Math.sin(i)]);
              for (const fixture of [group, [[4,,6]], [[],[1,2,3]], []]) {
                const left=baseline(fixture), right=candidate(fixture);
                if (left.length!==right.length || left.some((value, i) => !Object.is(value,right[i]))) throw Error('parity');
              }
              for(let i=0;i<30;i++){baseline(group); candidate(group);}
              const samples={baseline:[],candidate:[]};
              for(let i=0;i<11;i++) {
                const variants=[['baseline',baseline],['candidate',candidate]];
                for(const [name,fn] of (i%2 ? variants.reverse() : variants)) {
                  const start=performance.now();
                  for(let j=0;j<40;j++) if(fn(group).length!==15000) throw Error('length');
                  samples[name].push((performance.now()-start)/40);
                }
              }
              const median=values=>[...values].sort((a,b)=>a-b)[5];
              return {points:group.length,exact_parity:true,samples_ms:samples,
                median_ms:{baseline:median(samples.baseline),candidate:median(samples.candidate)}};
            }''', helper)
            result["browser_version"] = browser.version
            print(json.dumps(result, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
