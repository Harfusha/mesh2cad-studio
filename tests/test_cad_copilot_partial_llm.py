from types import SimpleNamespace

from scan2cad_recovery import cad_copilot
import pytest
pytestmark = pytest.mark.unit


def test_partial_llm_parameter_update_falls_back_to_complete_rule(monkeypatch):
    class Registry:
        def get_verified_model(self):
            return SimpleNamespace(runtime="ollama", model_path="test-model", model_id="test-model")

        def query_llm(self, **kwargs):
            return (
                "```json\n"
                '{"action":"UPDATE_PARAMETERS","parameters":{"thickness":7.0}}\n'
                "```"
            )

    monkeypatch.setattr(cad_copilot, "ModelRegistry", Registry)
    current = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 5.0,
        "pitch_x": 50.0,
        "pitch_y": 24.0,
    }

    result = cad_copilot.CadCopilot.tune_or_consult(
        user_message="Zvětši tloušťku tělesa o 2 mm",
        family="PLATE_FOUR_HOLES",
        current_parameters=current,
    )

    assert result["action"] == "UPDATE_PARAMETERS"
    assert result["parameters"] == {**current, "thickness": 7.0}
    assert "Návrh" in result["reply"]
    assert "model zatím zůstává beze změny" in result["reply"].lower()
