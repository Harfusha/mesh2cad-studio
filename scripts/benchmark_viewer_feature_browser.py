"""Compare CAD selection redraws in Chromium using a mocked WebGL context."""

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
    start = source.index("         if(cachedFeatureId!==selectedCadFeatureId")
    end = source.index("       }else if(selectedCadFaceIndex", start)
    previous = '''         const featureTriangles=cadMeshFaces.filter((_,index)=>cadFaceBindings[index]?.feature_id===selectedCadFeatureId);
         if(featureTriangles.length){
           gl.uniform3f(u.color,1.0,0.55,0.12);gl.uniform1i(u.surfaceMode,1);
           gl.bindBuffer(gl.ARRAY_BUFFER,cadFeatureSelectionBuffer);
           gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(featureTriangles.flatMap(face=>face.flatMap(i=>cadMeshVertices[i]))),gl.DYNAMIC_DRAW);
           gl.vertexAttribPointer(a,3,gl.FLOAT,false,0,0);gl.drawArrays(gl.TRIANGLES,0,featureTriangles.length*3);gl.uniform1i(u.surfaceMode,0);
         }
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
                  window.requestAnimationFrame=undefined;
                  window.uploadCount=0;window.lastUpload=null; const noop=()=>{};
                  const gl={COMPILE_STATUS:1,LINK_STATUS:2,VERTEX_SHADER:3,FRAGMENT_SHADER:4,
                    ARRAY_BUFFER:5,ELEMENT_ARRAY_BUFFER:6,STATIC_DRAW:7,FLOAT:8,DEPTH_TEST:9,
                    LESS:10,COLOR_BUFFER_BIT:11,DEPTH_BUFFER_BIT:12,POINTS:13,TRIANGLES:14,UNSIGNED_INT:15,
                    createShader:()=>({}),shaderSource:noop,compileShader:noop,getShaderParameter:()=>true,
                    createProgram:()=>({}),attachShader:noop,linkProgram:noop,getProgramParameter:()=>true,
                    createBuffer:()=>({}),getUniformLocation:()=>({}),viewport:noop,clearColor:noop,enable:noop,
                    depthFunc:noop,clearDepth:noop,clear:noop,useProgram:noop,uniform3fv:noop,uniform1f:noop,
                    uniform1i:noop,uniform3f:noop,getAttribLocation:()=>0,enableVertexAttribArray:noop,bindBuffer:noop,
                    bufferData:(_target,data)=>{window.uploadCount++;window.lastUpload=data},
                    vertexAttribPointer:noop,drawArrays:noop,drawElements:noop};
                  document.getElementById('scan-viewport').getContext=kind=>kind==='webgl2'?gl:null;
                }''')
                for name_path in ("dist/app/locales/messages.js", "dist/app/i18n-core.js", "viewer-lifecycle.js", "dist/viewer-fit.js"):
                    page.add_script_tag(path=str(Path("web") / name_path))
                page.add_script_tag(content=code)
                page.evaluate('''() => {
                  const faces=Array.from({length:20000},()=>[0,1,2]);
                  const bindings=faces.map(()=>({feature_id:'A',parameter_key:'a'}));
                  const viewer=window.scan2cadViewer;
                  viewer.setCadPreview({status:'PREVIEW_ONLY',units:'source_units',
                    bounds:{min:[0,0,0],max:[1,1,1]},display_vertices:[[0,0,0],[1,0,0],[0,1,0]],
                    display_faces:faces,display_face_bindings:bindings});
                  if(!viewer.selectCadFeature('A') || window.lastUpload.length!==180000) throw Error('selection');
                  const pattern=[0,0,0,1,0,0,0,1,0];
                  if(!window.lastUpload.every((value,index)=>value===pattern[index%9])) throw Error('geometry');
                }''')
                pages[name] = page
            samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
            uploads = {"baseline": 0, "candidate": 0}
            for iteration in range(7):
                for name in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
                    result = pages[name].evaluate('''() => {
                      const before=window.uploadCount,start=performance.now();
                      for(let i=0;i<20;i++) window.scan2cadViewer.setView(i%2?'front':'right');
                      return {ms:(performance.now()-start)/20,uploads:window.uploadCount-before};
                    }''')
                    samples[name].append(result["ms"])
                    uploads[name] += result["uploads"]
            assert uploads == {"baseline": 140, "candidate": 0}
            print(json.dumps({"browser_version": browser.version, "faces": 20_000,
                              "webgl": "mock", "uploads": uploads, "samples_ms": samples,
                              "median_ms": {name: statistics.median(values) for name, values in samples.items()}}, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
