import type en from "./locales/en.json";

// Keys are derived from en.json: an unknown key is a TypeScript error.
declare module "i18next" {
  interface CustomTypeOptions {
    defaultNS: "translation";
    resources: { translation: typeof en };
  }
}
