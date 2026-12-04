from pathlib import Path
import tomllib
import pytest
pytestmark = pytest.mark.unit


ROOT = Path(__file__).resolve().parents[1]


def test_default_install_includes_primary_reconstruction_runtime():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    deps = project.get("dependencies", []) + project.get("optional-dependencies", {}).get("gpu", [])
    assert any(dependency.lower().startswith("torch") for dependency in deps)


def test_studio_copy_hides_runtime_dependency_details():
    studio = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.ts").read_text(encoding="utf-8")

    assert "vyžaduje PyTorch" not in studio
    assert 'data-i18n="ui.smart-gpu-build.start.automatic.reconstruction"' in studio
    assert "Vytvořit model ze skenu" in messages


def test_studio_advanced_copy_avoids_internal_protocol_names():
    studio = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    app_script = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.ts").read_text(encoding="utf-8")

    for internal_name in ("observability", "VERIFIED", "PART_LOCAL", "B-Rep", "RE-002", "RE-004", "RE-005"):
        assert internal_name not in studio
    assert "B-Rep" not in app_script
    assert 'data-i18n="ui.h2.scan.position.and.orientation"' in studio
    assert "Poloha a orientace skenu" in messages
    assert "Výsledek kontroly se zobrazí po vytvoření modelu." in messages
