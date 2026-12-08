"""Measure CPU-only viewer polygon picking on deterministic synthetic points."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", required=True, type=Path)
    parser.add_argument("--screen-dot", action="store_true")
    parser.add_argument("--screen-edges", action="store_true")
    parser.add_argument("--screen-bounds", action="store_true")
    parser.add_argument("--screen-y", action="store_true")
    parser.add_argument("--screen-bins", action="store_true")
    parser.add_argument("--screen-cap-old", action="store_true")
    parser.add_argument("--radius", type=float, default=45)
    parser.add_argument("--vertices", type=int, nargs="+", default=[4, 64, 512])
    parser.add_argument("--points", type=int, default=100000)
    parser.add_argument("--shape", choices=["circle", "zigzag"], default="circle")
    args = parser.parse_args()
    if sum((args.screen_dot, args.screen_edges, args.screen_bounds, args.screen_y, args.screen_bins, args.screen_cap_old)) > 1:
        parser.error("choose one candidate")
    if not 0 < args.radius <= 1000:
        parser.error("radius must be between 0 and 1000 pixels")
    if any(n < 3 or n > 512 for n in args.vertices):
        parser.error("vertex counts must be between 3 and 512")
    if not 1 <= args.points <= 100000:
        parser.error("points must be between 1 and 100000")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=str(args.browser.resolve(strict=True)), args=["--disable-gpu"]
        )
        try:
            page = browser.new_page()
            for name in ("camera-projection.js", "viewer-picking.js"):
                page.add_script_tag(path=str(Path("web") / name))
            if args.screen_dot or args.screen_edges or args.screen_bounds or args.screen_y or args.screen_bins or args.screen_cap_old:
                page.evaluate("window.baselinePicking = window.Scan2CADViewerPicking")
                source = Path("web/viewer-picking.js").read_text(encoding="utf-8")
                if args.screen_dot:
                    old = "      const dot=(point[0]-xi)*(point[0]-xj)+(point[1]-yi)*(point[1]-yj);\n      if(Math.abs(cross)<=1e-9&&dot<=1e-9)return true;"
                    new = "      if(Math.abs(cross)<=1e-9&&(point[0]-xi)*(point[0]-xj)+(point[1]-yi)*(point[1]-yj)<=1e-9)return true;"
                    assert source.count(old) == 1
                    source = source.replace(old, new)
                elif args.screen_edges:
                    old = "      const [xi,yi]=polygon[i],[xj,yj]=polygon[j];"
                    new = "      const [xi,yi,xj,yj,dx,dy]=polygon[i];"
                    assert source.count(old) == 1
                    source = source.replace(old, new).replace("(yj-yi)", "dy").replace("(xj-xi)", "dx")
                    old = "    const visible=new Map();"
                    new = "    const edges=polygon.map((p,i)=>{const q=polygon[(i+polygon.length-1)%polygon.length];return [p[0],p[1],q[0],q[1],q[0]-p[0],q[1]-p[1]];});\n" + old
                    assert source.count(old) == 1
                    source = source.replace(old, new).replace("pointInPolygon(projected,polygon)", "pointInPolygon(projected,edges)")
                elif args.screen_y:
                    old = "      if(bounded&&(point[1]<Math.min(yi,yj)-1||point[1]>Math.max(yi,yj)+1))continue;\n"
                    assert source.count(old) == 1
                    baseline = source.replace(old, "").replace("function pointInPolygon(point, polygon, bounded)", "function pointInPolygon(point, polygon)")
                    baseline = baseline.replace("pointInPolygon(projected,polygon,bounds&&polygon.length>=128&&Math.abs(projected[0])<=10000&&Math.abs(projected[1])<=10000)", "pointInPolygon(projected,polygon)")
                    page.add_script_tag(content=baseline)
                    page.evaluate("window.baselinePicking = window.Scan2CADViewerPicking")
                elif args.screen_bins:
                    old = "    const edges=bounded&&bins?(bins.get(Math.floor(point[1]/16))||[]):null;\n    for(let k=0;k<(edges?edges.length:polygon.length);k++){\n      const i=edges?edges[k]:k,j=(i+polygon.length-1)%polygon.length;"
                    assert source.count(old) == 1
                    baseline = source.replace(old, "    for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){")
                    baseline = baseline.replace("function pointInPolygon(point, polygon, bounded, bins)", "function pointInPolygon(point, polygon, bounded)")
                    start, end = baseline.index("    let bins=null;"), baseline.index("    const visible=new Map();")
                    baseline = baseline[:start] + baseline[end:]
                    baseline = baseline.replace("Math.abs(projected[1])<=10000,bins)", "Math.abs(projected[1])<=10000)")
                    page.add_script_tag(content=baseline)
                    page.evaluate("window.baselinePicking = window.Scan2CADViewerPicking")
                elif args.screen_cap_old:
                    start, end = source.index("    let bins=null;"), source.index("    const visible=new Map();")
                    old = """    let bins=null;
    if(bounds&&polygon.length>=128){
      bins=new Map();let entries=0;
      for(let i=0;i<polygon.length;i++){
        const j=(i+polygon.length-1)%polygon.length;
        const lo=Math.floor((Math.min(polygon[i][1],polygon[j][1])-1)/16);
        const hi=Math.floor((Math.max(polygon[i][1],polygon[j][1])+1)/16);
        entries+=hi-lo+1;
        if(entries>65536){bins=null;break;}
        for(let b=lo;b<=hi;b++){
          if(!bins.has(b))bins.set(b,[]);
          bins.get(b).push(i);
        }
      }
    }
"""
                    page.add_script_tag(content=source[:start] + old + source[end:])
                    page.evaluate("window.baselinePicking = window.Scan2CADViewerPicking")
                else:
                    # The production implementation exposes this candidate via its final argument.
                    pass
                page.add_script_tag(content=source)
            result = page.evaluate('''config => {
              const screen=config.screen;
              const camera=window.Scan2CADCameraProjection.createCamera({center:[0,0,0],extent:80});
              const points=Array.from({length:config.points},(_,n)=>{const i=Math.floor(n*100000/config.points);return [(i%400)/5-40,Math.floor(i/400)/3.125-40,(i%7)/10]});
              const project=p=>window.Scan2CADCameraProjection.projectPointToScreen(p,camera,960,330);
              const cases=[];
              for (const vertices of config.vertices) {
                const polygon=Array.from({length:vertices},(_,i)=>config.shape==='zigzag'?[480+(i%2?100:-100),i%2?9999:-9999]:[480+config.radius*Math.cos(2*Math.PI*i/vertices),165+config.radius*Math.sin(2*Math.PI*i/vertices)]);
                const times={baseline:[],candidate:[]}; let expected;
                for(let i=0;i<7;i++) for(const name of (screen ? (i%2?['candidate','baseline']:['baseline','candidate']) : ['candidate'])) {
                  const picker=name==='baseline'?window.baselinePicking:window.Scan2CADViewerPicking;
                  const start=performance.now(),selected=picker.pickProjectedPointsInPolygon(points,project,polygon,128,8,screen==='y'||screen==='bins'||screen==='cap'||(screen==='bounds'&&name==='candidate')),elapsed=performance.now()-start;
                  const encoded=JSON.stringify(selected);
                  if(expected!==undefined&&expected!==encoded)throw Error('selection parity');
                  expected=encoded; times[name].push(elapsed);
                }
                const median=values=>values.length?[...values].sort((a,b)=>a-b)[3]:null;
                cases.push({vertices,selected:JSON.parse(expected).length,exact_parity:true,samples_ms:times,
                  median_ms:{baseline:median(times.baseline),candidate:median(times.candidate)}});
              }
              return {points:points.length,radius:config.radius,shape:config.shape,cases};
            }''', {"screen": "bounds" if args.screen_bounds else "y" if args.screen_y else "bins" if args.screen_bins else "cap" if args.screen_cap_old else bool(args.screen_dot or args.screen_edges),
                   "radius": args.radius, "vertices": args.vertices, "points": args.points, "shape": args.shape})
            result["browser_version"] = browser.version
            print(json.dumps(result, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
