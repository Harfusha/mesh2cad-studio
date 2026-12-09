# Studio interface copy

Studio opens in English. Czech is a complete interface language, selected explicitly and remembered on this computer. Translate interface text, not project names, filenames, scripts, measurements or stored protocol values.

## Voice

Write like a useful desktop application: name the task, state what happened, and give the next available action. Keep buttons short and start them with a verb. Use sentence case. Avoid slogans, emoji in labels, repeated first-person narration, and implementation details in ordinary instructions.

In Czech, use natural, direct wording: “Vyberte sken”, “Měřítko potvrzeno”, “Načítání modelu…”. Use “fotografie” consistently. Technical terms belong where they help a person operate a technical tool, not in every status message.

| Meaning | English | Czech |
| --- | --- | --- |
| Imported observations | Scan / original scan | Sken / původní sken |
| Built result, awaiting review if applicable | Model | Model |
| A saved result after an edit | Model version | Verze modelu |
| Reconstruction waiting for a worker | Build queued | Model čeká na zpracování |
| Reconstruction failed | Build failed | Model se nepodařilo vytvořit |
| A change that has not been applied | Proposed change | Navržená změna |
| Conversion to physical dimensions | Scale / confirmed scale | Měřítko / potvrzené měřítko |
| Calibration supported by reference measurements | Calibration | Kalibrace |
| Surface with gaps or missing sides | Open surface | Otevřený povrch |
| Validated closed geometry | Closed solid | Uzavřené těleso |
| Rules relating dimensions | Dimension rules | Pravidla pro rozměry |
| Areas excluded from an edit | Protected regions | Chráněné oblasti |
| Adaptive workflow identity | Adaptive reconstruction · {scan} · {status} · ID {id} | Adaptivní rekonstrukce · {scan} · {status} · ID {id} |
| Adaptive workflow actions | Pause / Resume / Cancel | Pozastavit / Pokračovat / Zrušit |
| Adaptive workflow pending action | {action}… | {action}… |

Internal identifiers may still use `candidate`, `asset`, `BREP` or `PART_LOCAL`. Ordinary labels use the terms above. Do not rename stored identifiers to match a translation.

## Instructions and feedback

- Put prerequisites next to the action they enable. “Confirm the scan’s scale in Prepare” is more useful than “Operation unavailable”.
- A tool finder selection opens controls. It must not imply that a build, edit, export or terminal command has already run.
- Distinguish saving scale or alignment from building a model. Confirmation in Prepare does not promise an automatic build.
- Keep an error specific to the failure. Explain how to recover and mention saved work only when preservation is known.
- Describe a resumed build as continuing saved progress when available; do not call it a restart from the original scans.
- Do not call a model finished, certified or ready for production because a geometry check passed. “Approve model” records the user’s approval of that saved version; it is not measurement certification.
- Preserve the difference between measured, sampled, estimated, unknown and unverified. An open surface remains an open surface after export. A protected or hidden region does not become measured through review.
- Use correct action names in follow-up instructions, such as “Run CAD script”. Do not leave labels from a retired workflow in status text.

## Examples

| Before | After |
| --- | --- |
| Bring your object into focus. | Projects |
| Confirm and create a new candidate | Confirm & create version |
| Návrh k revizi: REVIEW_REQUIRED. | Návrh tvaru je připraven ke kontrole. |
| Projekt založen a uložen do SQLite. | Projekt vytvořen. Začněte přidáním skenu. |
| Přemýšlím a analyzuji CAD geometrii na RTX 5070 Ti… | Příprava odpovědi pomocí místního AI modelu… |
| DFM: NEVYHODNOCENO | Vyrobitelnost: nevyhodnocena |

All visible strings belong in the EN/CS catalogs. Preserve translation keys and interpolation parameters when editing existing copy. Copy checks should protect meaning—especially prerequisites and uncertainty—without requiring a particular slogan or sentence structure.
