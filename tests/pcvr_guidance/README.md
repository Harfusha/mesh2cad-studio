# Guided VR behavior checks

Run with the .NET 8 SDK:

```sh
dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release
```

This small executable **compiles the actual production** `QuestGuidedWorkflow.cs`,
`QuestHudText.cs`, `QuestWorkspaceState.cs` and `QuestUiText.cs` files. It checks bounded stage navigation; prerequisites for
source, scale and candidate; in-flight operation/capture/review locks; English
first-run behavior on a Czech OS; explicit Czech switching; persisted and corrupt
preferences; catalog interpolation; locale-aware display formatting; guarded
capture/model mode changes; job controls against the local API's states; and
bounded proposal text pagination that preserves dimensions, identifiers, Czech
characters and surrogate pairs. Workspace checks cover quiet-versus-foreground
activity, deferred catalog application, stale project/revision rejection, stable
selection by ID, recoverable preview loading and request generations, changed
source units, and project-bound stage rollback. The harness enables nullable
analysis, .NET analyzers and warnings-as-errors; the current harness passes 204 assertions.

No external NuGet packages are used. `PlayerPrefsFixture.cs` substitutes only the
local preference read/write calls, making persistence scenarios deterministic.
The harness does not compile or emulate Unity UI, Meta XR, controller input,
headset rendering or backend geometry. A pass is not a Unity or Quest acceptance
result. `tests/test_pcvr_guided_presentation.py` separately checks the real scene
references, translation references, placeholder parity and source-level safety
contracts.
