import tomllib
import unittest
from urllib.parse import unquote
from pathlib import Path
import pytest
pytestmark = pytest.mark.gpu

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
LOCK = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))


class TorchCudaReleaseProfileTests(unittest.TestCase):
    def test_windows_release_pins_official_cuda_torch_wheel(self) -> None:
        torch_requirement = next(
            item for item in PYPROJECT["project"]["optional-dependencies"]["gpu"]
            if item.lower().startswith("torch")
        )
        self.assertEqual(torch_requirement, "torch==2.13.0+cu130")

        source = PYPROJECT["tool"]["uv"]["sources"]["torch"]
        self.assertEqual(source, {"index": "pytorch-cu130"})
        index = next(
            item for item in PYPROJECT["tool"]["uv"]["index"]
            if item["name"] == "pytorch-cu130"
        )
        self.assertEqual(index["url"], "https://download.pytorch.org/whl/cu130")
        self.assertTrue(index["explicit"])

        package = next(item for item in LOCK["package"] if item["name"] == "torch")
        self.assertEqual(package["version"], "2.13.0+cu130")
        self.assertEqual(package["source"]["registry"], index["url"])
        self.assertTrue(any(
            "torch-2.13.0+cu130-cp311-cp311-win_amd64.whl" in unquote(wheel["url"])
            for wheel in package["wheels"]
        ))

        build_script = (ROOT / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")
        self.assertIn("torch.version.cuda", build_script)
        self.assertIn('$torchCudaVersion -ne "13.0"', build_script)


if __name__ == "__main__":
    unittest.main()
