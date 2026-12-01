# Scan2CAD Studio — local AI runtimes and model profiles

This page documents the model integration in the repository. It is **not an inventory of models installed on the reader's computer**. A profile, a model name in source code, or an old benchmark does not prove that a runtime is available or that inference succeeds.

Source of truth: [`ModelRegistry`](../scan2cad_recovery/model_manager.py), the [AI routes](../scan2cad_recovery/routes/ai.py), the [adaptive model client](../scan2cad_recovery/adaptive/decision/local_model_client.py), and [`network_policy.py`](../scan2cad_recovery/network_policy.py). Source reviewed on 2026-12-01 against `9dcfd89e9aaa433d65576adea5b6d0635c099592`.

## Runtime choices

| Runtime | Connection / input | What must be present |
|---|---|---|
| Ollama | Default `http://127.0.0.1:11434`; model identity is checked against the local runtime | A running local Ollama instance and the exact requested model tag. A reachable server alone is insufficient. |
| llama.cpp | Default `http://127.0.0.1:8080`; `LlamaServerLifecycle` can manage a local `llama-server` process | A compatible local executable and model file. The loaded model identity must match the requested registered model; a healthy endpoint running another model is rejected. |
| Built-in rule engine | `local://rule-engine`; no model weights | Always available for the rule-based tasks it implements. It is not LLM inference, vision, or a substitute for every model-backed operation. |

The runtime manager can register an existing local GGUF file with its SHA-256 and can load a model-digest manifest. It does not turn a model listed below into a bundled asset. Provision model weights and runtimes explicitly before expecting an offline AI workflow to work.

## Profiles registered by default

These are configuration entries in `ModelRegistry._register_defaults`, not installation or benchmark results. Context limits, capability tags and VRAM estimates in the registry guide routing; they do not certify the model's quality or its actual memory use on a particular machine.

| Registry ID | Runtime | Configured tag or file |
|---|---|---|
| `qwen2.5-coder-14b-local` | Ollama | `qwen2.5-coder:14b` |
| `qwen3.5-9b-smart-local` | Ollama | `qwen3.5:9b` |
| `minicpm-v-8b-vision-local` | Ollama | `minicpm-v:8b` |
| `qwen3.5-9b-nvfp4-local` | Ollama | `qwen3.5:9b-nvfp4` |
| `qwen3.5-4b-nvfp4-local` | Ollama | `qwen3.5:4b-nvfp4` |
| `qwen2.5-coder-7b-gguf-cuda` | llama.cpp | `models/qwen2.5-coder-7b-instruct-q4_k_m.gguf` |
| `qwen2.5-coder-7b-local` | Ollama | `qwen2.5-coder:7b` |
| `planner-gguf-local` | llama.cpp | `models/planner-q4_k_m.gguf` |
| `deterministic-rule-engine` | Built-in rules | `builtin` |

The adaptive model client also contains task-specific requested names, including `qwen3-vl:4b` for vision and `qwen2.5-coder:3b-instruct-q4_K_M` for reasoning. A requested name is not proof of a registered vision profile or an installed model. `query_vision_with_metadata` requires a registered, vision-capable Ollama model; its absence must be surfaced as unavailable. Text/reasoning requests use `allow_fallback=False` and return no model result when the runtime or identity check fails.

## Availability, identity and fallback

1. Inspect local runtime connectivity and its installed tags / loaded model before selecting a profile.
2. Check the response's provider, model ID, digest, health and error fields. When an expected digest is supplied, a mismatch is an error, not permission to use another model.
3. Distinguish a model-backed result from a rule fallback. `query_llm_with_metadata` disables fallback by default; callers that explicitly enable it must preserve the fallback metadata.
4. Measure inference on the actual machine. Historical RTX 5070 Ti or Ollama results in [release evidence](RELEASE_EVIDENCE.md) describe those runs only.
5. Use full SHA-256 values in a machine-readable manifest or receipt. The abbreviated digest strings in older versions of this document were not usable integrity checks.

`VramBudget` measures available resources and reserves space for other work. The GPU scheduler and reconstruction backend registry decide whether an operation can use CUDA, use its implemented CPU path, or report that the capability is unavailable. There is no guarantee that every GPU operation has a CPU equivalent or that every profile fits a 16 GB device under all workloads.

## Adaptive decision model and geometric backends

[`TabularLossPredictor`](../scan2cad_recovery/adaptive/decision/tabular_predictor.py) is an offline regularized Ridge predictor with a versioned feature schema. It begins with `cold_start_priors_v2`; it becomes trained only when fitted from reconstruction-step records. It is not a LightGBM backend or a fallback from an installed LightGBM model.

Surface reconstruction, CAD and cleaning implementations are registered separately through [`BackendRegistry`](../scan2cad_recovery/adaptive/backends/registry.py). Use each backend's capability report and `reason_unavailable`; model names in a plan do not make their code, extensions or weights available. An alternative geometric backend is a different algorithm and must retain its own identity and limitations.

## Offline and network boundary

Model requests use the local HTTP policy helpers in `network_policy.py`, including redirect checks. That module also provides an offline-environment helper and a scoped socket guard; their presence is not a process-wide network sandbox. The default URL policy allows loopback; explicit `allow_lan=True` is a separate local-network path used only where a caller permits it. This is application behavior, not an operating-system firewall or a privacy certification of third-party executables.

Install-time dependency downloads, optional model provisioning and separate runtimes have their own network behavior. A deployment requiring a system-wide egress ban must enforce and verify it at the operating-system/network boundary. Record that verification for the exact installed artifacts rather than treating the word “offline” or a policy constant as an acceptance receipt.
