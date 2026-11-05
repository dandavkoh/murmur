import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "../locales/en.json";

export const LANG_KEY = "murmur.lang";
export const LANGUAGES = ["en", "de"] as const;
export type Language = (typeof LANGUAGES)[number];
/** What the user picked in the settings; "auto" follows the browser. */
export type LanguageChoice = Language | "auto";

// en is the source and fallback and ships in the main bundle; every other catalog is its own chunk.
const catalogs = import.meta.glob<object>(["../locales/*.json", "!../locales/en.json"], {
  import: "default",
});

function isLanguage(value: unknown): value is Language {
  return LANGUAGES.includes(value as Language);
}

export function getLanguageChoice(): LanguageChoice {
  try {
    const stored = localStorage.getItem(LANG_KEY);
    if (isLanguage(stored)) return stored;
  } catch {
    // storage unavailable (private mode): automatic
  }
  return "auto";
}

const browserLanguage = (): Language =>
  navigator.language.toLowerCase().startsWith("de") ? "de" : "en";

/** Stored choice, else navigator.language (`de*` → de), else en. */
export function detectLanguage(): Language {
  const choice = getLanguageChoice();
  return choice === "auto" ? browserLanguage() : choice;
}

async function applyLanguage(lang: Language): Promise<void> {
  if (!i18n.hasResourceBundle(lang, "translation")) {
    const load = catalogs[`../locales/${lang}.json`];
    // A failed chunk load (offline before the SW cached it) keeps the en fallback and is retried next time.
    const bundle = load ? await load().catch(() => null) : null;
    if (bundle) i18n.addResourceBundle(lang, "translation", bundle);
  }
  await i18n.changeLanguage(lang);
}

export function setLanguage(choice: LanguageChoice): Promise<void> {
  try {
    if (choice === "auto") localStorage.removeItem(LANG_KEY);
    else localStorage.setItem(LANG_KEY, choice);
  } catch {
    // choice just won't persist
  }
  return applyLanguage(choice === "auto" ? browserLanguage() : choice);
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en } },
  lng: "en",
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

const syncHtmlLang = (lng: string) => {
  document.documentElement.lang = lng;
};
syncHtmlLang(i18n.language);
i18n.on("languageChanged", syncHtmlLang);

/** Resolves once the detected language's catalog is loaded; render after it to avoid an en flash. */
export const i18nReady = applyLanguage(detectLanguage());

export default i18n;
