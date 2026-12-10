"""Exercise viewer heatmap upload in Chromium with a CPU-only mock WebGL context."""

from __future__ import annotations

from pathlib import Path
import os

import pytest
from playwright.sync_api import sync_playwright

pytestmark = pytest.mark.browser
ROOT = Path(__file__).resolve().parents[1]


def test_heatmap_buffer_parity_and_redraw_in_chromium():
    with sync_playwright() as playwright:
        executable = os.environ.get("SCAN2CAD_TEST_BROWSER", playwright.chromium.executable_path)
        if not Path(executable).is_file():
            pytest.skip("Playwright Chromium unavailable")
        browser = playwright.chromium.launch(headless=True, executable_path=executable, args=["--disable-gpu"])
        try:
            page = browser.new_page()
            page.set_content('''<canvas id="scan-viewport"></canvas><div id="scan-viewport-status"></div>
                <svg id="scan-axis-segments"></svg><svg id="scan-protected-regions"></svg>
                <select id="viewer-heatmap-mode"><option value="scan">scan</option>
                <option value="deviation">deviation</option><option value="symmetry">symmetry</option></select>''')
            page.evaluate('''() => {
              window.heatmapUploads = [];
              const noop = () => {}; let nextBuffer=0, boundBuffer=null;
              const gl = {
                COMPILE_STATUS: 1, LINK_STATUS: 2, VERTEX_SHADER: 3, FRAGMENT_SHADER: 4,
                ARRAY_BUFFER: 5, ELEMENT_ARRAY_BUFFER: 6, STATIC_DRAW: 7, FLOAT: 8,
                DEPTH_TEST: 9, LESS: 10, COLOR_BUFFER_BIT: 11, DEPTH_BUFFER_BIT: 12,
                POINTS: 13, TRIANGLES: 14, UNSIGNED_INT: 15,
                createShader: () => ({}), shaderSource: noop, compileShader: noop,
                getShaderParameter: () => true, createProgram: () => ({}), attachShader: noop,
                linkProgram: noop, getProgramParameter: () => true, createBuffer: () => ({id:++nextBuffer}),
                getUniformLocation: () => ({}), viewport: noop, clearColor: noop, enable: noop,
                depthFunc: noop, clearDepth: noop, clear: noop, useProgram: noop, uniform3fv: noop,
                uniform1f: noop, uniform1i: noop, uniform3f: noop, getAttribLocation: () => 0,
                enableVertexAttribArray: noop, bindBuffer: (_target, buffer) => {boundBuffer=buffer},
                bufferData: (_target, data) => window.heatmapUploads.push({id:boundBuffer.id,values:Array.from(data)}),
                vertexAttribPointer: noop, drawArrays: noop, drawElements: noop,
              };
              document.getElementById('scan-viewport').getContext = kind => kind === 'webgl2' ? gl : null;
            }''')
            for name in ("dist/app/locales/messages.js", "dist/app/i18n-core.js", "dist/symmetry-gizmo.js",
                         "dist/viewer-picking.js", "dist/viewer-scan-preview.js", "dist/viewer-cad-preview.js", "dist/viewer-feature-selection.js", "dist/viewer-lifecycle.js", "dist/unknown-region-geometry.js",
                         "dist/camera-projection.js", "dist/symmetry-heatmap.js", "dist/deviation-heatmap.js",
                         "dist/audio-inspection.js", "dist/viewer-layers.js", "dist/viewer-evidence.js",
                         "dist/viewer-fit.js", "dist/viewer-symmetry-controller.js",
                         "dist/viewer-deviation-controller.js",
                         "dist/ghost-wireframe.js", "dist/viewer-fixture-comparison.js", "dist/viewer-axis-gizmo.js",
                         "dist/viewer-caliper-overlay.js", "dist/viewer-triad-overlay.js",
                         "dist/viewer-protected-regions.js", "dist/viewer-unknown-regions.js", "dist/viewer.js"):
                page.add_script_tag(path=str(ROOT / "web" / name))
            result = page.evaluate('''async () => {
              const viewer = window.scan2cadViewer;
              viewer.setPreview({status:'PREVIEW_ONLY', display_points:[[0,0,0]], units:'mm',
                bounds:{min:[0,0,0], max:[1,1,1], extents:[1,1,1]}});
              const group = Array.from({length:5000}, (_, i) => [i / 10, -i, Math.sin(i)]);
              viewer.setDeviationHeatmap({points:group, groups:[group,[],[],[],[]], totalCount:5000, maxDeviationMm:1});
              const before = window.heatmapUploads.at(-1).values;
              const expected = Array.from(new Float32Array(group.flat()));
              const equal = before.length === expected.length && before.every((v,i) => Object.is(v, expected[i]));
              group[0][0] = 9.5;
              viewer.setView('front');
              await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
              const updated = window.heatmapUploads.at(-1).values[0];
              viewer.clearDeviationHeatmap();
              viewer.setPreview({status:'PREVIEW_ONLY', display_points:[[0.2,0.2,0],[0.4,0.4,0]],
                units:'mm',frame_id:'PART_LOCAL',sampling_resolution_mm:1,
                bounds:{min:[0,0,0],max:[1,1,1],extents:[1,1,1]}});
              const originalPick=window.Scan2CADViewerPicking.pickProjectedFeaturePoints;
              let pickingParity=false;
              window.Scan2CADViewerPicking.pickProjectedFeaturePoints=(...args)=>{
                const baseline=originalPick(...args.slice(0,6));
                const fast=originalPick(...args);
                pickingParity=args[6]===true&&JSON.stringify(fast)===JSON.stringify(baseline);
                return fast;
              };
              viewer.setCadPreview({status:'PREVIEW_ONLY',units:'mm',frame_id:'PART_LOCAL',sampling_resolution_mm:1,
                display_vertices:[[0,0,0],[1,0,0],[0,1,0],[1,1,0]], display_faces:[[0,1,2],[1,3,2]],
                display_face_bindings:[{feature_id:'A',parameter_key:'a'},{feature_id:'B',parameter_key:'b'}]});
              viewer.selectCadFeature('A');
              const firstUpload = window.heatmapUploads.findLast(item => item.values.length===9);
              const first = firstUpload.values, id = firstUpload.id;
              const uploads = window.heatmapUploads.filter(item=>item.id===id).length;
              viewer.setView('front');
              await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
              const reused = window.heatmapUploads.filter(item=>item.id===id).length === uploads;
              viewer.selectCadFeature('B');
              const second=window.heatmapUploads.findLast(item=>item.id===id).values;
              return {equal, updated, length:before.length, reused, first, second,pickingParity};
            }''')
            assert result == {"equal": True, "updated": 9.5, "length": 15_000, "reused": True, "pickingParity": True,
                              "first": [0, 0, 0, 1, 0, 0, 0, 1, 0], "second": [1, 0, 0, 1, 1, 0, 0, 1, 0]}
            page.evaluate('''() => {
              const viewer=window.scan2cadViewer;
              viewer.setPreview({status:'PREVIEW_ONLY',display_points:[[0,0,0],[0.2,0.2,0],[-0.2,-0.2,0]],
                units:'mm',bounds:{min:[-1,-1,-1],max:[1,1,1],extents:[2,2,2]}});
              viewer.setView('front');
              const original=window.Scan2CADViewerPicking.pickProjectedPointsInPolygon;
              window.Scan2CADViewerPicking.pickProjectedPointsInPolygon=(...args)=>{
                const baseline=original(...args.slice(0,5)),fast=original(...args);
                window.areaParity=args[5]===true&&JSON.stringify(fast)===JSON.stringify(baseline);
                window.areaVertices=args[2].length;
                return fast;
              };
              window.areaResult=null;
              if(!viewer.startAreaSelection('rectangle', points=>window.areaResult=points))throw Error('selection failed');
            }''')
            box = page.locator("#scan-viewport").bounding_box()
            assert box is not None
            page.mouse.move(box["x"] + 1, box["y"] + 1)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] - 1, box["y"] + box["height"] - 1)
            page.mouse.up()
            selection = page.evaluate("({parity:window.areaParity, points:window.areaResult})")
            assert selection["parity"] is True
            assert len(selection["points"]) > 0
            page.evaluate('''() => {
              window.areaResult=null; window.areaParity=false; window.areaVertices=0;
              if(!window.scan2cadViewer.startAreaSelection('lasso', points=>window.areaResult=points))throw Error('selection failed');
            }''')
            left, top = box["x"] + 2, box["y"] + 2
            width, height = int(box["width"] - 4), int(box["height"] - 4)
            page.mouse.move(left, top)
            page.mouse.down()
            for x in range(6, width, 6):
                page.mouse.move(left + x, top)
            for y in range(6, height, 6):
                page.mouse.move(left + width, top + y)
            for x in range(width, 0, -6):
                page.mouse.move(left + x, top + height)
            for y in range(height, 0, -6):
                page.mouse.move(left, top + y)
            page.mouse.up()
            selection = page.evaluate("({parity:window.areaParity, points:window.areaResult, vertices:window.areaVertices})")
            assert selection["parity"] is True
            assert len(selection["points"]) > 0
            assert selection["vertices"] >= 128
            page.evaluate('''() => {
              window.areaResult=null; window.areaParity=false;
              if(!window.scan2cadViewer.startAreaSelection('lasso', points=>window.areaResult=points))throw Error('selection failed');
            }''')
            page.mouse.move(box["x"] + 1, box["y"] + 1)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] - 1, box["y"] + 1)
            page.mouse.move(box["x"] + box["width"] - 1, box["y"] + box["height"] - 1)
            page.mouse.move(box["x"] + 1, box["y"] + box["height"] - 1)
            page.mouse.up()
            selection = page.evaluate("({parity:window.areaParity, points:window.areaResult})")
            assert selection["parity"] is True
            assert len(selection["points"]) > 0
            camera_input = page.evaluate('''async () => {
              await new Promise(resolve => setTimeout(resolve, 200));
              const cancelled=[];
              const cancel=window.cancelAnimationFrame.bind(window);
              window.cancelAnimationFrame=id=>{cancelled.push(id);cancel(id)};
              window.scan2cadViewer.setView('front');
              const event=new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true});
              document.getElementById('scan-viewport').dispatchEvent(event);
              await new Promise(resolve => setTimeout(resolve, 200));
              return {cancelled:cancelled.length, prevented:event.defaultPrevented};
            }''')
            assert camera_input == {"cancelled": 1, "prevented": True}
            modifier_input = page.evaluate('''async () => {
              await new Promise(resolve => setTimeout(resolve, 200));
              const cancelled=[];
              const cancel=window.cancelAnimationFrame.bind(window);
              window.cancelAnimationFrame=id=>{cancelled.push(id);cancel(id)};
              const canvas=document.getElementById('scan-viewport');
              const viewer=window.scan2cadViewer;
              const check=(event)=>{
                viewer.setView('front');
                const before=cancelled.length;
                canvas.dispatchEvent(event);
                return {prevented:event.defaultPrevented,cancelled:cancelled.length-before};
              };
              const gestures=[
                check(new WheelEvent('wheel',{deltaY:10,ctrlKey:true,bubbles:true,cancelable:true})),
                check(new WheelEvent('wheel',{deltaY:10,metaKey:true,bubbles:true,cancelable:true})),
                check(new WheelEvent('wheel',{deltaY:10,altKey:true,bubbles:true,cancelable:true})),
                check(new KeyboardEvent('keydown',{key:'+',ctrlKey:true,bubbles:true,cancelable:true})),
                check(new KeyboardEvent('keydown',{key:'-',metaKey:true,bubbles:true,cancelable:true})),
                check(new KeyboardEvent('keydown',{key:'+',altKey:true,bubbles:true,cancelable:true})),
              ];
              const plainWheel=check(new WheelEvent('wheel',{deltaY:10,bubbles:true,cancelable:true}));
              const plainKey=check(new KeyboardEvent('keydown',{key:'+',bubbles:true,cancelable:true}));
              return {gestures,plainWheel,plainKey};
            }''')
            assert modifier_input == {
                "gestures": [{"prevented": False, "cancelled": 0}] * 6,
                "plainWheel": {"prevented": True, "cancelled": 1},
                "plainKey": {"prevented": True, "cancelled": 1},
            }
            protected_overlay = page.evaluate('''() => {
              const viewer=window.scan2cadViewer,canvas=document.getElementById('scan-viewport');
              const previewPoints=Array.from({length:5000},(_,i)=>[i%100,(i%71)-35,(i%43)-21]);
              viewer.setPreview({status:'PREVIEW_ONLY',display_points:previewPoints,
                units:'mm',bounds:{min:[-100,-100,-100],max:[100,100,100],extents:[200,200,200]}});
              const regions=Array.from({length:32},(_,i)=>({center:[i-16,0,0],radius:10}));
              viewer.setProtectedRegions(regions);
              const width=canvas.clientWidth||960,height=canvas.clientHeight||330;
              const camera=window.Scan2CADCameraProjection.createCamera({center:[0,0,0],extent:200,yaw:.65,pitch:.38,zoom:1});
              camera.zoom=window.Scan2CADCameraProjection.fitZoomForPointSets([previewPoints],camera,width,height);
              const expected=Array.from({length:49},(_,i)=>{
                const angle=i*2*Math.PI/48,point=[-16,0,0];
                point[0]+=10*Math.cos(angle);point[1]+=10*Math.sin(angle);
                return window.Scan2CADCameraProjection.projectPointToScreen(point,camera,width,height).slice(0,2).join(',');
              }).join(' ');
              const points=document.querySelector('#scan-protected-regions polyline')?.getAttribute('points')||'';
              const coordinatePairs=points.split(' ').every(value=>value.split(',').length===2);
              const parity=points===expected&&coordinatePairs;
              let sinCalls=0,cosCalls=0;
              const sin=Math.sin,cos=Math.cos;
              Math.sin=value=>{sinCalls++;return sin(value)};
              Math.cos=value=>{cosCalls++;return cos(value)};
              canvas.dispatchEvent(new PointerEvent('pointerdown',{pointerId:1,clientX:10,clientY:10}));
              canvas.dispatchEvent(new PointerEvent('pointermove',{pointerId:1,clientX:11,clientY:10}));
              canvas.dispatchEvent(new PointerEvent('pointerup',{pointerId:1}));
              Math.sin=sin;Math.cos=cos;
              return {parity,pointPairs:points.split(' ').length,paths:document.querySelectorAll('#scan-protected-regions polyline').length,sinCalls,cosCalls};
            }''')
            assert protected_overlay == {"parity": True, "pointPairs": 49, "paths": 96, "sinCalls": 2, "cosCalls": 2}
        finally:
            browser.close()
