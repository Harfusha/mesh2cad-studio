"""Benchmark 16 GB VRAM Models on NVIDIA GeForce RTX 5070 Ti (§32.3)."""
from __future__ import annotations
import json, time
from pathlib import Path
from scan2cad_recovery.model_manager import ModelRegistry, VramBudget


def run_benchmark() -> None:
    budget = VramBudget.query_hardware()
    print("=" * 60)
    print(f"GPU Hardware: {budget.device_name}")
    print(f"Total VRAM:   {budget.total_vram_mb} MiB")
    print(f"GUI Reserve:  {budget.gui_reserve_mb} MiB")
    print(f"Model Budget: {budget.usable_budget_mb} MiB")
    print("=" * 60)

    reg = ModelRegistry()
    installed = reg.list_installed_ollama_models()
    print(f"Installed Ollama Models: {installed}\n")

    test_models = [
        "qwen3.5-9b-nvfp4-local",
        "qwen3.5-9b-smart-local",
        "qwen2.5-coder-7b-local",
        "qwen2.5-coder-14b-local",
    ]

    results = []
    prompt = "Reconstruct mounting plate 80x40x5mm with four 5mm holes. Output JSON."

    for mid in test_models:
        if mid not in reg.models:
            continue
        entry = reg.models[mid]
        tag = entry.model_path if ":" in entry.model_path else f"{entry.model_path}:latest"
        is_installed = any(tag in m or entry.model_path in m for m in installed)
        if not is_installed:
            print(f"[-] {mid} ({entry.model_path}) is NOT yet installed/pulled.")
            continue

        print(f"[*] Testing {mid} (required VRAM: {entry.vram_mb} MiB)...")
        # Sequential switch with unload
        reg.switch_active_model(mid, unload_previous=True)
        time.sleep(1.0)

        t0 = time.perf_counter()
        resp = reg.query_llm(prompt, model_id=entry.model_path, timeout=15.0)
        dur = round((time.perf_counter() - t0) * 1000.0, 2)

        res_item = {
            "model_id": mid,
            "model_path": entry.model_path,
            "vram_mb": entry.vram_mb,
            "latency_ms": dur,
            "response_preview": (resp[:120] + "...") if len(resp) > 120 else resp,
            "success": bool(resp)
        }
        results.append(res_item)
        print(f"    Success: {res_item['success']}, Latency: {dur} ms")
        print(f"    Preview: {res_item['response_preview']}\n")

    # Clean up GPU VRAM
    reg.unload_active_model()
    print("[+] All models unloaded from VRAM.")

    report_path = Path("reports/benchmark_16gb_models.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps({"gpu": budget.device_name, "results": results}, indent=2), encoding="utf-8")
    print(f"[+] Benchmark report saved to {report_path}")


if __name__ == "__main__":
    run_benchmark()
