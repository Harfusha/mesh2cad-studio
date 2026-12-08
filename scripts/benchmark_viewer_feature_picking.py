"""CPU-only Chromium comparison of static CAD feature-point projections."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", type=Path, required=True)
    parser.add_argument("--triangles", type=int, default=1200)
    parser.add_argument("--points", type=int, default=200)
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument("--screen-short-circuit", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.triangles <= 20_000 or not 1 <= args.points <= 5_000 or args.samples < 1:
        parser.error("triangle/point counts exceed viewer limits or samples are invalid")
    executable = args.browser.resolve(strict=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable), args=["--disable-gpu"])
        try:
            page = browser.new_page()
            for name in ("camera-projection.js", "viewer-picking.js"):
                page.add_script_tag(path=str(Path("web") / name))
            if args.screen_short_circuit:
                page.evaluate("window.baselinePicking = window.Scan2CADViewerPicking")
                source = Path("web/viewer-picking.js").read_text(encoding="utf-8")
                wa = "      const wb = ((c[1]"
                wb = "      const wc = 1 - wa - wb;"
                assert source.count(wa) == source.count(wb) == 1
                source = source.replace(wa, "      if (prepared && wa < -1e-9) continue;\n" + wa)
                source = source.replace(wb, "      if (prepared && wb < -1e-9) continue;\n" + wb)
                page.add_script_tag(content=source)
            result = page.evaluate('''config => {
              const camera=window.Scan2CADCameraProjection.createCamera({center:[20,15,0],extent:80});
              const triangles=Array.from({length:config.triangles},(_,i)=>{
                const x=i%40,y=Math.floor(i/40),z=(i%3)*.1;
                return [[x,y,z],[x+1,y,z],[x,y+1,z]];
              });
              const bindings=triangles.map((_,i)=>({feature_id:i%3===0?'A':'B'}));
              const points=Array.from({length:config.points},(_,i)=>[i%40+.15,Math.floor(i/40)+.15,0]);
              const times={baseline:[],candidate:[]},calls={baseline:0,candidate:0};
              let expected=null;
              for(let i=0;i<config.samples;i++){
                const variants=i%2?[['candidate',true],['baseline',config.screen]]:[['baseline',config.screen],['candidate',true]];
                for(const [name,cache] of variants){
                  const picker=config.screen && name==='baseline' ? window.baselinePicking : window.Scan2CADViewerPicking;
                  const project=p=>{calls[name]++; return window.Scan2CADCameraProjection.projectPointToScreen(p,camera,960,330)};
                  const start=performance.now();
                  const result=picker.pickProjectedFeaturePoints(points,triangles,bindings,project,2,'A',cache);
                  times[name].push(performance.now()-start);
                  const encoded=JSON.stringify(result);
                  if(expected!==null&&encoded!==expected)throw Error('selection parity');
                  expected=encoded;
                }
              }
              const median=values=>{const sorted=[...values].sort((a,b)=>a-b),mid=Math.floor(sorted.length/2);
                return sorted.length%2?sorted[mid]:(sorted[mid-1]+sorted[mid])/2;};
              return {triangles:triangles.length,points:points.length,selected:JSON.parse(expected).length,
                exact_parity:true,projection_calls:calls,samples_ms:times,
                median_ms:{baseline:median(times.baseline),candidate:median(times.candidate)}};
            }''', {"triangles": args.triangles, "points": args.points, "samples": args.samples,
                   "screen": args.screen_short_circuit})
            assert result["selected"] > 0
            result["browser_version"] = browser.version
            print(json.dumps(result, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
