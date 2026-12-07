import './locales/messages.js';
import './i18n-core.js';
import { messages as layoutMessages } from './locales/layout.mjs';
import { messages as workflowMessages } from './locales/workflow.mjs';
import { messages as backendMessages } from './locales/backend.mjs';
import { messages as toolSearchMessages } from './locales/tool-search.mjs';

const root = globalThis as typeof globalThis & { Scan2CADI18n?: Window['Scan2CADI18n'] };
const i18n = root.Scan2CADI18n;
if (!i18n) throw new Error('The Studio localization runtime did not initialize.');

type TranslationParams = Record<string, string | number | null | undefined>;
// i18n-core accepts nullish replacements; the external window declaration is narrower.
const runtime = i18n as typeof i18n & { t(key: string, values?: TranslationParams): string };

runtime.addMessages(layoutMessages);
runtime.addMessages(workflowMessages);
runtime.addMessages(backendMessages);
runtime.addMessages(toolSearchMessages);

export const {
  t, localizedError, getLocale, getIntlLocale, setLocale, onLocaleChange, addMessages,
  bindText, appendText, bindAttribute, bindMarkup, translatedOption, applyTranslations,
  setupLocalization, number, date,
} = runtime;
export default i18n;
