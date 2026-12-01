"""Screen a short-label fast path with the production C# implementation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--unity", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source_path = root / "pcvr/Assets/Scan2CAD/QuestHudText.cs"
    source = source_path.read_text(encoding="utf-8")
    marker = "            var elements = new StringInfo(line);"
    if source.count(marker) != 1:
        raise RuntimeError("Unexpected ShortLabel source")
    guard = "            if (line.Length <= maxElements) return line;\n"
    if source.count(guard) != 1:
        raise RuntimeError("ShortLabel fast path missing")
    baseline = source.replace(guard, "")
    candidate = source
    program = r'''
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Text;
using System.Text.Json;
using Scan2CAD.PCVR;
class Program {
 static (string,string) Outcome(Func<string,int,string> fn,string text,int max) {
  try { return ("ok",fn(text,max)); } catch(Exception e) { return (e.GetType().FullName,e.Message); }
 }
 static void Main() {
  string[] cases={null,"", "  abc\nfinal  ","český projekt", "e\u0301e\u0301", "🧩🧩🧩🧩🧩", "\ud800x", "  \r\n ", new string('A',100)};
  int checkedCases=0;
  foreach(var s in cases) foreach(var n in new[]{-1,0,1,2,4,8,24,48,100}) {
   if(Outcome(QuestHudTextOriginal.ShortLabel,s,n)!=Outcome(QuestHudText.ShortLabel,s,n)) throw new Exception("parity mismatch"); checkedCases++;
  }
  var rng=new Random(20261203); string[] alphabet={"A","é","e\u0301","🧩","\ud800","\udc00","\n","\r","\u200d","\ufe0f","🇨🇿"};
  for(int i=0;i<10000;i++) {
   var builder=new StringBuilder(); int length=rng.Next(0,16);
   for(int j=0;j<length;j++) builder.Append(alphabet[rng.Next(alphabet.Length)]);
   string s=builder.ToString(); int n=rng.Next(-1,21);
   if(Outcome(QuestHudTextOriginal.ShortLabel,s,n)!=Outcome(QuestHudText.ShortLabel,s,n)) throw new Exception("fuzz mismatch "+i); checkedCases++;
  }
  var sample=new[]{"My project", "Scan 2", "fixture model", "český projekt", "e\u0301", "long scan object number 123456789012345678901234567890"};
  var samples=new List<double[]>(); var allocations=new List<long[]>();
  for(int iteration=0;iteration<7;iteration++) {
   double[] times=new double[2]; long[] bytes=new long[2];
   for(int step=0;step<2;step++) {
    int mode=(iteration+step)%2; Func<string,int,string> fn=mode==0?QuestHudTextOriginal.ShortLabel:QuestHudText.ShortLabel;
    var before=GC.GetAllocatedBytesForCurrentThread(); var watch=Stopwatch.StartNew(); int hash=0;
    for(int i=0;i<100000;i++) hash+=fn(sample[i%sample.Length],24).Length;
    watch.Stop(); times[mode]=watch.Elapsed.TotalMilliseconds; bytes[mode]=GC.GetAllocatedBytesForCurrentThread()-before;
    if(hash==0) throw new Exception("empty result");
   }
   samples.Add(times); allocations.Add(bytes);
  }
  Console.WriteLine(JsonSerializer.Serialize(new {cases=checkedCases, samples_ms=samples, allocated_bytes=allocations}));
 }
}
'''
    with tempfile.TemporaryDirectory(prefix="scan2cad-shortlabel-", ignore_cleanup_errors=True) as temp:
        workspace = Path(temp)
        if args.unity:
            target = workspace / "Assets/Editor"
            target.mkdir(parents=True)
            program = program.replace("using System.Text.Json;", "using UnityEditor;\nusing System.Globalization;")
            program = program.replace("class Program {", "public class Program {\n public static void Run() { try { Main(); EditorApplication.Exit(0); } catch(Exception e) { UnityEngine.Debug.LogException(e); EditorApplication.Exit(1); } }")
            program = program.replace('Console.WriteLine(JsonSerializer.Serialize(new {cases=checkedCases, samples_ms=samples, allocated_bytes=allocations}));', 'UnityEngine.Debug.Log("S2C_RESULT:"+checkedCases+"|"+string.Join(";",samples.Select(a=>string.Join(",",a.Select(v=>v.ToString("R",CultureInfo.InvariantCulture)))))+"|"+string.Join(";",allocations.Select(a=>string.Join(",",a))));')
        else:
            target = workspace
            (workspace / "Probe.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework></PropertyGroup></Project>', encoding="utf-8")
        (target / "Original.cs").write_text(baseline.replace("QuestHudText", "QuestHudTextOriginal"), encoding="utf-8")
        (target / "Candidate.cs").write_text(candidate, encoding="utf-8")
        (target / "Program.cs").write_text(program, encoding="utf-8")
        if args.unity:
            log = workspace / "unity.log"
            run = subprocess.run([str(args.unity.resolve(strict=True)), "-batchmode", "-nographics", "-projectPath", str(workspace), "-executeMethod", "Program.Run", "-logFile", str(log)], capture_output=True, text=True, timeout=600)
            contents = log.read_text(encoding="utf-8", errors="replace") if log.exists() else run.stderr
            if "S2C_RESULT:" not in contents:
                raise RuntimeError(f"Unity exit {run.returncode}: {contents[-5000:]}")
            pieces = contents.split("S2C_RESULT:", 1)[1].splitlines()[0].split("|")
            result = {"cases": int(pieces[0]), "samples_ms": [[float(v) for v in x.split(",")] for x in pieces[1].split(";")], "allocated_bytes": [[int(v) for v in x.split(",")] for x in pieces[2].split(";")]}
            result["unity_exit_code"] = run.returncode
        else:
            run = subprocess.run(["dotnet", "run", "--project", str(workspace / "Probe.csproj"), "--configuration", "Release"], cwd=workspace, env={**os.environ, "DOTNET_NOLOGO": "1"}, capture_output=True, text=True, check=True)
            result = json.loads(run.stdout.splitlines()[-1])
    result["source_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
    result["retained_temp"] = str(workspace) if workspace.exists() else None
    runtime = "unity" if args.unity else "dotnet"
    output = root / f"docs/superpowers/evidence/quest-shortlabel-{runtime}-fuzz-2026-12-01.json"
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"cases": result["cases"], "samples_ms": result["samples_ms"], "allocated_bytes": result["allocated_bytes"]}))


if __name__ == "__main__":
    main()
