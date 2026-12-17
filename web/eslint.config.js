import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig(
  // visual-checks/ holds playwright-cli snippets (a bare async function each), not modules.
  { ignores: ["dist", "src/api/schema.d.ts", "visual-checks", ".visual-checks"] },
  js.configs.recommended,
  tseslint.configs.recommended,
  reactHooks.configs.flat.recommended,
  { languageOptions: { globals: globals.browser } },
);
