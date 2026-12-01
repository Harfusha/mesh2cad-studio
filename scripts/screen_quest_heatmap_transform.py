"""Screen caching the Transform component in Unity heatmap picking."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path


def main() -> None:
    unity = Path(r"C:\Program Files\Unity\Hub\Editor\6000.5.4f1\Editor\Unity.exe")
    root = Path(__file__).resolve().parents[1]
    source_path = root / "pcvr/Assets/Scan2CAD/QuestVrModelViewport.cs"
    source = source_path.read_text(encoding="utf-8")
    start = source.index("        public bool TryPickHeatmapSample(")
    opening = source.index("{", start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    current = source[start:end]
    guard = "            Transform heatmapTransform = heatmapNode.transform;\n"
    if current.count(guard) != 1 or current.count("heatmapTransform.TransformPoint") != 1:
        raise RuntimeError("Unexpected production picker")
    baseline = current.replace(guard, "").replace("heatmapTransform.TransformPoint", "heatmapNode.transform.TransformPoint")
    baseline = baseline.replace("TryPickHeatmapSample", "Original", 1)
    current = current.replace("TryPickHeatmapSample", "Candidate", 1)
    program = r'''
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using UnityEditor;
using UnityEngine;
class Picker {
 public GameObject heatmapNode;
 public Vector3[] heatmapVertices;
 public Color[] heatmapColors;
 // METHODS
}
public static class Probe {
 static Picker picker=new Picker();
 static Color[] largeColors, smallColors, oneColor;
 static int Pick(GameObject node,Vector3[] points,Ray ray,float max,bool cached) {
  picker.heatmapNode=node; picker.heatmapVertices=points;
  picker.heatmapColors=points.Length==500000?largeColors:points.Length==20000?smallColors:oneColor;
  Color color; bool found=cached?picker.Candidate(ray,max,out color):picker.Original(ray,max,out color);
  return found?(int)color.r-1:-1;
 }
 public static void Run() { try { Main(); EditorApplication.Exit(0); } catch(Exception e) { UnityEngine.Debug.LogException(e); EditorApplication.Exit(1); } }
 static void Main() {
  var rng=new System.Random(20261203); var node=new GameObject("probe"); var t=node.transform;
  Vector3[] points=new Vector3[500000];
  for(int i=0;i<points.Length;i++) points[i]=new Vector3((float)(rng.NextDouble()*2-1),(float)(rng.NextDouble()*2-1),(float)(rng.NextDouble()*2-1));
  Vector3[] smaller=new Vector3[20000]; Array.Copy(points,smaller,smaller.Length);
  largeColors=new Color[points.Length]; smallColors=new Color[smaller.Length]; oneColor=new Color[]{new Color(1,0,0)};
  for(int i=0;i<largeColors.Length;i++) largeColors[i]=new Color(i+1,0,0);
  Array.Copy(largeColors,smallColors,smallColors.Length);
  int differentPoints=0, mismatch=0, checks=0, boundaryMismatch=0;
  for(int n=0;n<12;n++) {
   t.position=new Vector3((float)rng.NextDouble()*10,(float)rng.NextDouble()*10,(float)rng.NextDouble()*10);
   t.rotation=Quaternion.Euler((float)rng.NextDouble()*360,(float)rng.NextDouble()*360,(float)rng.NextDouble()*360);
   t.localScale=new Vector3(.1f+(float)rng.NextDouble()*3,.1f+(float)rng.NextDouble()*3,.1f+(float)rng.NextDouble()*3);
   for(int i=0;i<1000;i++) {
    var a=node.transform.TransformPoint(points[i]); var b=t.TransformPoint(points[i]);
    if(a.x!=b.x||a.y!=b.y||a.z!=b.z) differentPoints++;
    var boundary=new Ray(a+new Vector3(.02f,0f,-1f),Vector3.forward);
    Vector3[] one={points[i]};
    if(Pick(node,one,boundary,.02f,false)!=Pick(node,one,boundary,.02f,true)) boundaryMismatch++;
   }
   for(int i=0;i<30;i++) {
    var ray=new Ray(t.position+new Vector3(0,0,-4),new Vector3((float)rng.NextDouble()-.5f,(float)rng.NextDouble()-.5f,1));
    if(Pick(node,smaller,ray,.05f,false)!=Pick(node,smaller,ray,.05f,true)) mismatch++; checks++;
   }
  }
  var samples=new List<double[]>(); var testRay=new Ray(t.position+new Vector3(0,0,-4),Vector3.forward);
  for(int n=0;n<5;n++) {double[] times=new double[2]; for(int s=0;s<2;s++) {int mode=(n+s)%2; var watch=Stopwatch.StartNew(); int value=Pick(node,points,testRay,.05f,mode==1); watch.Stop(); times[mode]=watch.Elapsed.TotalMilliseconds; if(value < -1) throw new Exception();} samples.Add(times);}
  UnityEngine.Object.DestroyImmediate(node);
  UnityEngine.Debug.Log("S2C_PICK:"+checks+"|"+mismatch+"|"+differentPoints+"|"+boundaryMismatch+"|"+string.Join(";",samples.Select(a=>string.Join(",",a.Select(v=>v.ToString("R",CultureInfo.InvariantCulture))))));
 }
}
'''
    program = program.replace(" // METHODS", baseline + "\n" + current)
    with tempfile.TemporaryDirectory(prefix="scan2cad-pick-", ignore_cleanup_errors=True) as temp:
        workspace = Path(temp)
        editor = workspace / "Assets/Editor"
        editor.mkdir(parents=True)
        (editor / "Probe.cs").write_text(program, encoding="utf-8")
        log = workspace / "unity.log"
        run = subprocess.run([str(unity), "-batchmode", "-nographics", "-projectPath", str(workspace), "-executeMethod", "Probe.Run", "-logFile", str(log)], capture_output=True, text=True, timeout=600)
        contents = log.read_text(encoding="utf-8", errors="replace") if log.exists() else run.stderr
        if "S2C_PICK:" not in contents:
            raise RuntimeError(f"Unity exit {run.returncode}: {contents[-5000:]}")
        pieces = contents.split("S2C_PICK:", 1)[1].splitlines()[0].split("|")
        result = {"checks": int(pieces[0]), "pick_mismatches": int(pieces[1]), "different_transform_points": int(pieces[2]), "boundary_mismatches": int(pieces[3]), "samples_ms": [[float(v) for v in x.split(",")] for x in pieces[4].split(";")], "unity_exit_code": run.returncode}
    result["retained_temp"] = str(workspace) if workspace.exists() else None
    result["source_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    (root / "docs/superpowers/evidence/quest-heatmap-pick-transform-production-2026-12-01.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    if result["unity_exit_code"] != 0 or result["pick_mismatches"] or result["boundary_mismatches"] or result["different_transform_points"]:
        raise RuntimeError("Unity production picker parity or execution failed")


if __name__ == "__main__":
    main()
