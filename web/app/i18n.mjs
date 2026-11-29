import './locales/messages.js';
import './i18n-core.js';
import { messages as layoutMessages } from './locales/layout.mjs';
import { messages as workflowMessages } from './locales/workflow.mjs';
import { messages as backendMessages } from './locales/backend.mjs';
import { messages as toolSearchMessages } from './locales/tool-search.mjs';

const i18n = globalThis.Scan2CADI18n;
i18n.addMessages(layoutMessages);
i18n.addMessages(workflowMessages);
i18n.addMessages(backendMessages);
i18n.addMessages(toolSearchMessages);
export const { t, localizedError, getLocale, getIntlLocale, setLocale, onLocaleChange, addMessages,
  bindText, appendText, bindAttribute, bindMarkup, translatedOption, applyTranslations,
  setupLocalization, number, date } = i18n;
export default i18n;
