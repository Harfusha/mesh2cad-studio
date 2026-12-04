import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { runInThisContext } from "node:vm";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const helperDirectory = path.dirname(fileURLToPath(import.meta.url));
const browserAssetsDirectory = path.resolve(helperDirectory, "../../web/dist");
const scriptGlobals = globalThis as typeof globalThis & Record<string, unknown>;

export function loadClassicScript<Api>(filename: string, globalName = "Scan2CADCleaningUnits"): Api {
  scriptGlobals["Scan2CADI18n"] = require("../../web/dist/app/i18n-core.js");
  runInThisContext(readFileSync(path.resolve(browserAssetsDirectory, filename), "utf8"), { filename });
  const api = scriptGlobals[globalName];
  delete scriptGlobals[globalName];
  if (api === undefined) throw new Error(`Classic script did not expose ${globalName}: ${filename}`);
  return api as Api;
}
