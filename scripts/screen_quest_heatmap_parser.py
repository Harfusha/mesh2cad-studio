"""Screen a span-based Quest heatmap parser in .NET, without changing Unity code."""

from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--unity", type=Path)
    parser.add_argument("--fixture", action="store_true", help="Generate a heatmap from bunny scan points")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = (root / "pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs").read_text(encoding="utf-8")
    original = source.split("        private static void ParsePly(", 1)[1].split("        private static bool Finite", 1)[0]
    original = "private static void ParsePly(" + original
    begin = '                    string row = reader.ReadLine() ?? "";'
    end = '                    int b = int.Parse(row.AsSpan(positions[10], positions[11]), NumberStyles.Integer, CultureInfo.InvariantCulture);'
    assert original.count(begin) == original.count(end) == 1
    prefix, tail = original.split(begin, 1)
    _, suffix = tail.split(end, 1)
    replacement = '''                    string[] values = (reader.ReadLine() ?? "").Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
                    if (values.Length != 6) throw new FormatException("Invalid heatmap PLY vertex");
                    float x = float.Parse(values[0], CultureInfo.InvariantCulture);
                    float y = float.Parse(values[1], CultureInfo.InvariantCulture);
                    float z = float.Parse(values[2], CultureInfo.InvariantCulture);
                    int r = int.Parse(values[3], CultureInfo.InvariantCulture);
                    int g = int.Parse(values[4], CultureInfo.InvariantCulture);
                    int b = int.Parse(values[5], CultureInfo.InvariantCulture);'''
    candidate = original.replace("void ParsePly(", "void ParseCandidate(", 1)
    original = (prefix + replacement + suffix).replace("                Span<int> positions = stackalloc int[12];\n", "", 1)
    program = '''using System; using System.IO; using System.Globalization; using System.Diagnostics; using System.Linq; using System.Text.Json;
struct Vector3 { public float x,y,z; public Vector3(float a,float b,float c){x=a;y=b;z=c;} }
struct Color { public float r,g,b,a; public Color(float x,float y,float z,float w){r=x;g=y;b=z;a=w;} }
static class Mathf { public static float Abs(float x)=>Math.Abs(x); }
class Program {
''' + original + candidate + '''
static bool Finite(float v)=>!float.IsNaN(v)&&!float.IsInfinity(v);
static string Outcome(string text, bool candidate) {
    try {
        Vector3[] p; Color[] c;
        if(candidate) ParseCandidate(text,1,out p,out c); else ParsePly(text,1,out p,out c);
        return $"{BitConverter.SingleToInt32Bits(p[0].x)}:{BitConverter.SingleToInt32Bits(p[0].y)}:{BitConverter.SingleToInt32Bits(p[0].z)}:{c[0].r}:{c[0].g}:{c[0].b}";
    } catch(Exception e) { return e.GetType().FullName+":"+e.Message; }
}
static void Main() {
    const int n=50000;
    string header="ply\\nformat ascii 1.0\\nelement vertex "+n+"\\nproperty float x\\nproperty float y\\nproperty float z\\nproperty uchar red\\nproperty uchar green\\nproperty uchar blue\\nend_header\\n";
    string text=header+string.Concat(Enumerable.Repeat(" -1.25\\t2.5 3.125 4 128 255\\n",n));
    string single=header.Replace("element vertex "+n,"element vertex 1");
    foreach(string row in new[]{"-0 +0 1e-5 0 128 255", "1 2 3 0 1", "1 2 3 0 1 2 3", "NaN 2 3 0 1 2", "1 2 3 -1 1 2", "1 2 3 256 1 2", "oops 2 3 0 1 2", "1 2 3 0 1 oops", "1\\u00a02 3 0 1 2", ""})
        if(Outcome(single+row,false)!=Outcome(single+row,true)) throw new Exception("invalid parity: "+row);
    var random=new System.Random(42); var words=new[]{"0","-0","1e-5","0.1","255","256","-1","NaN","Infinity","1,234","++1","x","1e9999"};
    var spaces=new[]{" ","\\t","\\u00a0","  "};
    for(int test=0;test<3000;test++) { int count=random.Next(0,9); var pieces=new string[count];
        for(int i=0;i<count;i++) pieces[i]=words[random.Next(words.Length)];
        string row=string.Join(spaces[random.Next(spaces.Length)],pieces);
        if(Outcome(single+row,false)!=Outcome(single+row,true)) throw new Exception("random parity: "+row);
    }
    ParsePly(text,n,out var p0,out var c0); ParseCandidate(text,n,out var p1,out var c1);
    for(int i=0;i<n;i++) if(BitConverter.SingleToInt32Bits(p0[i].x)!=BitConverter.SingleToInt32Bits(p1[i].x)||BitConverter.SingleToInt32Bits(p0[i].y)!=BitConverter.SingleToInt32Bits(p1[i].y)||BitConverter.SingleToInt32Bits(p0[i].z)!=BitConverter.SingleToInt32Bits(p1[i].z)||c0[i].r!=c1[i].r||c0[i].g!=c1[i].g||c0[i].b!=c1[i].b) throw new Exception("parity");
    double[][] samples={new double[7],new double[7]}; long[][] alloc={new long[7],new long[7]};
    for(int k=0;k<7;k++) for(int j=0;j<2;j++) { int m=k%2==0?j:1-j; long a=GC.GetAllocatedBytesForCurrentThread(); var watch=Stopwatch.StartNew();
        if(m==0) ParsePly(text,n,out _,out _); else ParseCandidate(text,n,out _,out _);
        samples[m][k]=watch.Elapsed.TotalMilliseconds; alloc[m][k]=GC.GetAllocatedBytesForCurrentThread()-a;
    }
    Console.WriteLine(JsonSerializer.Serialize(new {points=n,exact_parity=true,edge_cases=10,samples_ms=samples,allocated_bytes=alloc}));
}}
'''
    with tempfile.TemporaryDirectory(prefix="scan2cad-quest-heatmap-", ignore_cleanup_errors=True) as temp:
        workspace = Path(temp)
        atexit.register(lambda: print(f"Temporary directory remains: {workspace}", file=sys.stderr) if workspace.exists() else None)
        points_count = 50000
        fixture_hash = None
        if args.fixture:
            from scan2cad_recovery.heatmap_generator import HeatmapGenerator
            from scan2cad_recovery.importers import load_scan

            points = load_scan(root / "fixtures/real_scans/bunny.ply", "ply")
            ply = workspace / "heatmap.ply"
            HeatmapGenerator().generate_heatmap(points, points[::20], ply)
            points_count = len(points)
            fixture_hash = hashlib.sha256(ply.read_bytes()).hexdigest()
            count_source = 'const int n=50000;'
            data_source = 'string text=header+string.Concat(Enumerable.Repeat(" -1.25\\t2.5 3.125 4 128 255\\n",n));'
            assert program.count(count_source) == program.count(data_source) == 1
            program = program.replace(count_source, f'const int n={points_count};')
            program = program.replace(data_source, f'string text=File.ReadAllText({json.dumps(str(ply))});')
        if args.unity:
            unity = args.unity.resolve(strict=True)
            (workspace / "Assets/Editor").mkdir(parents=True)
            (workspace / "Packages").mkdir()
            (workspace / "ProjectSettings").mkdir()
            (workspace / "Packages/manifest.json").write_text('{"dependencies":{}}', encoding="utf-8")
            (workspace / "ProjectSettings/ProjectVersion.txt").write_text('m_EditorVersion: 6000.5.4f1\n', encoding="utf-8")
            program = program.replace(' using System.Text.Json;', ' using UnityEngine; using UnityEditor;')
            program = program.replace('struct Vector3 { public float x,y,z; public Vector3(float a,float b,float c){x=a;y=b;z=c;} }\nstruct Color { public float r,g,b,a; public Color(float x,float y,float z,float w){r=x;g=y;b=z;a=w;} }\nstatic class Mathf { public static float Abs(float x)=>Math.Abs(x); }\n', '')
            program = program.replace('class Program {', 'public class Program {\npublic static void Run() { try { Main(); EditorApplication.Exit(0); } catch(Exception e) { UnityEngine.Debug.LogException(e); EditorApplication.Exit(1); } }')
            program = program.replace('Console.WriteLine(JsonSerializer.Serialize(new {points=n,exact_parity=true,edge_cases=10,samples_ms=samples,allocated_bytes=alloc}));', 'UnityEngine.Debug.Log("S2C_RESULT:"+string.Join(";", samples.Select(a=>string.Join(",", a.Select(v=>v.ToString("R",CultureInfo.InvariantCulture)))))+"|"+string.Join(";", alloc.Select(a=>string.Join(",",a))));')
            (workspace / "Assets/Editor/Probe.cs").write_text(program, encoding="utf-8")
            logfile = workspace / "unity.log"
            run = subprocess.run([str(unity), '-batchmode', '-nographics', '-projectPath', str(workspace), '-executeMethod', 'Program.Run', '-logFile', str(logfile)], capture_output=True, text=True, timeout=600)
            log = logfile.read_text(encoding="utf-8", errors="replace") if logfile.exists() else run.stderr
            if run.returncode != 0 or 'S2C_RESULT:' not in log:
                raise RuntimeError(f'Unity failed ({run.returncode}): {log[-5000:]}')
            raw = log.split('S2C_RESULT:', 1)[1].splitlines()[0]
            times, allocations = raw.split('|')
            print(json.dumps({'runtime': 'Unity editor Mono', 'points': points_count, 'fixture_sha256': fixture_hash, 'edge_cases': 10,
                              'random_cases': 3000, 'exact_parity': True, 'samples_ms': [[float(v) for v in group.split(',')] for group in times.split(';')],
                              'allocated_bytes': [[int(v) for v in group.split(',')] for group in allocations.split(';')]}, indent=2))
            return
        (workspace / "Probe.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework></PropertyGroup></Project>', encoding="utf-8")
        (workspace / "NuGet.Config").write_text('<configuration><packageSources><clear /></packageSources></configuration>', encoding="utf-8")
        (workspace / "Program.cs").write_text(program, encoding="utf-8")
        env = {**os.environ, "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"}
        run = subprocess.run(["dotnet", "run", "--project", str(workspace / "Probe.csproj"), "-c", "Release"], cwd=workspace, env=env, text=True, capture_output=True, check=True)
        print(json.dumps(json.loads(run.stdout.splitlines()[-1]), indent=2))


if __name__ == "__main__":
    main()
