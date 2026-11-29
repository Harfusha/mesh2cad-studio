"""FreeCAD Live Synchronization Addon Macro for Scan2Cad Studio.

Usage inside FreeCAD:
1. Open FreeCAD.
2. Macro -> Macros... -> Execute `freecad_bridge_addon.py`.
3. The macro polls or hooks to the local Scan2Cad Studio server (http://127.0.0.1:8765)
   and updates the 3D model in real time whenever reverse engineering parameters change!
"""
from __future__ import annotations

import json
import urllib.request
import urllib.error
import urllib.parse
import time


SERVER_URL = "http://127.0.0.1:8765"


def sync_from_scan2cad(project_id: str, candidate_id: str, auth_token: str | None = None) -> bool:
    """Fetch a selected candidate's FreeCAD script and execute it inside FreeCAD."""
    query = urllib.parse.urlencode({"candidate_id": candidate_id})
    url = f"{SERVER_URL}/api/v1/projects/{project_id}/cad/freecad-script?{query}"
    req = urllib.request.Request(url)
    if auth_token:
        req.add_header("Authorization", f"Bearer {auth_token}")

    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            script_code = data.get("script_code", "")
            if not script_code:
                print(f"[Scan2Cad Bridge] No script received for project {project_id}")
                return False

            print(f"[Scan2Cad Bridge] Executing live reconstruction for project {project_id}...")
            exec(script_code, globals())
            return True
    except urllib.error.URLError as err:
        print(f"[Scan2Cad Bridge] Connection to Scan2Cad Studio server failed: {err}")
        return False
    except Exception as exc:
        print(f"[Scan2Cad Bridge] Failed to execute reconstruction script: {exc}")
        return False


if __name__ == "__main__":
    print("Scan2Cad Studio FreeCAD Bridge initialized.")
    # Example execution: sync_from_scan2cad("sample-project-id")
