import assert from "node:assert/strict";
import test from "node:test";
import { extractCopilotCadQuery } from "../web/dist/app/copilot-message.mjs";

test("extracts fenced CadQuery code without surrounding explanation", () => {
  assert.equal(extractCopilotCadQuery("Use this:\n```python\nimport cadquery as cq\nresult = cq.Workplane()\n```\nDone."),
    "import cadquery as cq\nresult = cq.Workplane()");
});

test("extracts inline CadQuery replies and ignores unrelated prose", () => {
  assert.equal(extractCopilotCadQuery("  import cq\nmodel = cq.Workplane()  "),
    "import cq\nmodel = cq.Workplane()");
  assert.equal(extractCopilotCadQuery("The wall should be thicker."), null);
});
