import eslint from "../frontend/node_modules/eslint/lib/api.js";
import tseslint from "../frontend/node_modules/typescript-eslint/dist/index.js";
import { readFile } from "node:fs/promises";

const [, , file, language] = process.argv;
const typescript = language === "typescript";
const linter = new eslint.Linter({ configType: "flat", cwd: process.cwd() });
const results = linter.verify(await readFile(file, "utf8"), [{
  files: ["**/*.{js,jsx,ts,tsx}"],
  languageOptions: typescript ? { parser: tseslint.parser } : { parserOptions: { ecmaFeatures: { jsx: true } } },
  plugins: typescript ? { "@typescript-eslint": tseslint.plugin } : {},
  rules: {
    [typescript ? "@typescript-eslint/no-unused-vars" : "no-unused-vars"]: "warn",
    "no-var": "warn", eqeqeq: "warn", "no-unreachable": "error",
    "no-async-promise-executor": "error", complexity: ["warn", 10],
    "no-implied-eval": "warn", "no-eval": "warn", "max-depth": ["warn", 4],
  },
}], { filename: file });
console.log(JSON.stringify({ version: eslint.Linter.version,
  typescriptVersion: tseslint.plugin.meta.version,
  results: results.map(({ ruleId, severity, message, line, column, fix }) =>
    ({ ruleId, severity, message, line, column, fix: Boolean(fix) })) }));
