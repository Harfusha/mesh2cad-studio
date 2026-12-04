import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

interface I18nApi {
  t(key: string): string;
  setLocale(locale: string): string;
}
interface BrowserGlobal {
  Scan2CADMessages: { en: Record<string, string>; cs: Record<string, string> };
  Scan2CADI18n?: I18nApi;
}

test("reloading the shared script keeps the same live translator singleton", () => {
  const context = {
    Scan2CADMessages: { en: { label: "English" }, cs: { label: "Česky" } },
  } as vm.Context & BrowserGlobal;
  context["globalThis"] = context;
  const source = readFileSync("web/dist/app/i18n-core.js", "utf8");
  vm.runInNewContext(source, context);
  const first = context["Scan2CADI18n"];
  assert.ok(first);
  const retainedTranslator = first.t;
  vm.runInNewContext(source, context);
  assert.strictEqual(context["Scan2CADI18n"], first);
  first.setLocale("cs");
  assert.equal(retainedTranslator("label"), "Česky");
});
