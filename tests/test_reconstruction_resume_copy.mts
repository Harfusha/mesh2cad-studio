import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import test from "node:test";

const require = createRequire(import.meta.url);
const app = readFileSync(new URL("../web/app.ts", import.meta.url), "utf8");
const studio = readFileSync(new URL("../web/index.html", import.meta.url), "utf8");
const messages = require("../web/dist/app/locales/messages.js") as {
  en: Record<string, string | undefined>;
  cs: Record<string, string | undefined>;
};

test('resume button and status describe continuing saved work in EN and CS', () => {
  const buttonKey = 'ui.wizard-reconstruction-resume.restart.from.source.data';
  const statusKey = 'app.module.processing.restarted.from.the.source.data.previous.checkpoints';
  const helperKey = 'ui.p.pausing.waits.for.the.current.stage.to';

  assert.match(studio, new RegExp(`id="wizard-reconstruction-resume"[^>]*data-i18n="${buttonKey}"`));
  assert.equal(messages.en[buttonKey], 'Resume job');
  assert.equal(messages.cs[buttonKey], 'Pokračovat v úloze');

  for (const locale of ["en", "cs"] as const) {
    assert.ok(typeof messages[locale][statusKey] === "string");
    assert.ok(typeof messages[locale][helperKey] === "string");
  }
  assert.match(messages.en[statusKey] ?? "", /resum|continu/i);
  assert.doesNotMatch(messages.en[statusKey] ?? "", /restart|original scans|not resumed/i);
  assert.match(messages.cs[statusKey] ?? "", /pokrač|naváz/i);
  assert.doesNotMatch(messages.cs[statusKey] ?? "", /znovu|původních skenů|nenavazuje/i);
  assert.match(messages.en[helperKey] ?? "", /resume.*saved progress|saved progress.*resume/i);
  assert.match(messages.cs[helperKey] ?? "", /obnovení.*uložen|uložen.*obnovení/i);
});

test('resume button posts to the workflow resume operation', () => {
  assert.match(app, /for\(const action of \['pause','resume','cancel'\]\)/);
  assert.match(app, /const button=\$\(`wizard-reconstruction-\$\{action\}`\)/);
  assert.match(app, /await api\(`\/workflows\/\$\{id\}\/\$\{action\}`,'POST'\)/);
  assert.match(app, /report\(\(\)=>t\("app\.module\.processing\.restarted\.from\.the\.source\.data\.previous\.checkpoints"\)\)/);
});
