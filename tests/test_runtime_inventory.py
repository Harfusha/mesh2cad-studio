from pathlib import Path

import pytest

import scripts.build_runtime_inventory as runtime_inventory

pytestmark = pytest.mark.unit


def test_csharp_inventory_tracks_enclosing_class_after_nested_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "Nested.cs"
    source.write_text('''
public class Outer
{
    private class Inner
    {
        private void Nested() { string s = "}"; }
    }
    // class Phantom { }
    private void Update() { }
}
''', encoding="utf-8")
    monkeypatch.setattr(runtime_inventory, "ROOT", tmp_path)
    methods = runtime_inventory.csharp_inventory([source])
    assert {(item["symbol"], item["line"]) for item in methods} == {
        ("Inner.Nested", 6), ("Outer.Update", 9),
    }


def test_inventory_includes_tauri_runtime_rust(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tauri_main = tmp_path / "src-tauri" / "src" / "main.rs"
    tauri_main.parent.mkdir(parents=True)
    tauri_main.write_text("fn main() {}\n", encoding="utf-8")

    (tmp_path / "scan2cad_recovery").mkdir()
    (tmp_path / "scan2cad_recovery" / "module.py").write_text(
        "def sample():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_sample.py").write_text(
        "def test_sample():\n    pass\n", encoding="utf-8"
    )
    cs_root = tmp_path / "pcvr" / "Assets" / "Scan2CAD"
    cs_root.mkdir(parents=True)
    (cs_root / "Overlay.cs").write_text(
        "class Overlay {\n    public void Update() {}\n}\n", encoding="utf-8"
    )
    web_root = tmp_path / "web"
    web_root.mkdir()
    app_bundle = web_root / "dist" / "app.js"
    app_bundle.parent.mkdir()
    app_bundle.write_text("function render() {}\n", encoding="utf-8")
    shader_root = cs_root
    (shader_root / "scan.compute").write_text(
        "#pragma kernel Scan\n", encoding="utf-8"
    )

    monkeypatch.setattr(runtime_inventory, "ROOT", tmp_path)
    monkeypatch.setattr(runtime_inventory, "git_head", lambda: "0" * 40)
    result = runtime_inventory.build(tmp_path / "inventory.json")

    assert {
        (item["path"], item["symbol"]) for item in result["rust_functions"]
    } == {("src-tauri/src/main.rs", "main")}
