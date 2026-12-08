"""CPU-only Chromium comparison of CAD feature bounds with picking stubbed."""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", type=Path, required=True)
    executable = parser.parse_args().browser.resolve(strict=True)
    source = Path("web/viewer.ts").read_text(encoding="utf-8")
    start = source.index("     const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];")
    end = source.index("     // Restrict costly visibility picks", start)
    previous = '''     const featureVertices=cadTriangles.flatMap((triangle,index)=>cadFaceBindings[index]?.feature_id===featureId?triangle:[]);
     const min=[0,1,2].map(axis=>Math.min(...featureVertices.map(point=>point[axis])));
     const max=[0,1,2].map(axis=>Math.max(...featureVertices.map(point=>point[axis])));
'''
    variants = {"baseline": source[:start] + previous + source[end:], "candidate": source}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=str(executable), args=["--disable-gpu"])
        try:
            pages = {}
            for name, code in variants.items():
                page = browser.new_page()
                page.set_content('<canvas id="scan-viewport"></canvas><div id="scan-viewport-status"></div>')
                page.evaluate('''() => {
                  window.requestAnimationFrame=undefined;const noop=()=>{};
                  const gl={COMPILE_STATUS:1,LINK_STATUS:2,VERTEX_SHADER:3,FRAGMENT_SHADER:4,
                    ARRAY_BUFFER:5,ELEMENT_ARRAY_BUFFER:6,STATIC_DRAW:7,FLOAT:8,DEPTH_TEST:9,
                    LESS:10,COLOR_BUFFER_BIT:11,DEPTH_BUFFER_BIT:12,POINTS:13,TRIANGLES:14,UNSIGNED_INT:15,
                    createShader:()=>({}),shaderSource:noop,compileShader:noop,getShaderParameter:()=>true,
                    createProgram:()=>({}),attachShader:noop,linkProgram:noop,getProgramParameter:()=>true,
                    createBuffer:()=>({}),getUniformLocation:()=>({}),viewport:noop,clearColor:noop,enable:noop,
                    depthFunc:noop,clearDepth:noop,clear:noop,useProgram:noop,uniform3fv:noop,uniform1f:noop,
                    uniform1i:noop,uniform3f:noop,getAttribLocation:()=>0,enableVertexAttribArray:noop,bindBuffer:noop,
                    bufferData:noop,vertexAttribPointer:noop,drawArrays:noop,drawElements:noop};
                  document.getElementById('scan-viewport').getContext=kind=>kind==='webgl2'?gl:null;
                  window.Scan2CADViewerPicking={pickProjectedFeaturePoints:(points)=>{window.picked=points;return []}};
                }''')
                for name_path in ("dist/app/locales/messages.js", "dist/app/i18n-core.js", "viewer-lifecycle.js", "dist/viewer-fit.js"):
                    page.add_script_tag(path=str(Path("web") / name_path))
                page.add_script_tag(content=code)
                page.evaluate('''() => {
                  const viewer=window.scan2cadViewer;
                  viewer.setPreview({status:'PREVIEW_ONLY',units:'mm',frame_id:'PART_LOCAL',sampling_resolution_mm:0.1,
                    display_points:[[0,0,0],[1.29,0,0],[1.31,0,0],[-0.29,0,0],[-0.31,0,0],[10,0,0]],
                    bounds:{min:[-1,-1,-1],max:[11,1,1],extents:[12,2,2]}});
                  const faces=Array.from({length:20000},(_,i)=>i%2?[3,4,5]:[0,1,2]);
                  const bindings=faces.map((_,i)=>({feature_id:i%2?'B':'A',parameter_key:'a'}));
                  viewer.setCadPreview({status:'PREVIEW_ONLY',units:'mm',frame_id:'PART_LOCAL',sampling_resolution_mm_estimate:0.1,
                    display_vertices:[[0,0,0],[1,0,0],[0,1,0],[10,0,0],[11,0,0],[10,1,0]],
                    display_faces:faces,display_face_bindings:bindings});
                  if(!viewer.selectCadFeature('A'))throw Error('selection');
                  if(JSON.stringify(window.picked)!==JSON.stringify([[0,0,0],[1.29,0,0],[-0.29,0,0]]))throw Error('bounds');
                }''')
                pages[name] = page
            samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
            for iteration in range(7):
                for name in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
                    result = pages[name].evaluate('''() => {
                      const start=performance.now();
                      for(let i=0;i<5;i++) if(!window.scan2cadViewer.selectCadFeature('A'))throw Error('selection');
                      return {ms:(performance.now()-start)/5,picked:window.picked};
                    }''')
                    assert result["picked"] == [[0, 0, 0], [1.29, 0, 0], [-0.29, 0, 0]]
                    samples[name].append(result["ms"])
            print(json.dumps({"browser_version": browser.version, "faces": 20_000,
                              "webgl": "mock", "picker": "stubbed", "exact_parity": True, "samples_ms": samples,
                              "median_ms": {name: statistics.median(values) for name, values in samples.items()}}, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
