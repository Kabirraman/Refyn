import { cpSync, mkdirSync } from "node:fs";
const output = new URL("../public/monaco/", import.meta.url);
mkdirSync(output, { recursive: true });
cpSync(new URL("../node_modules/monaco-editor/min/vs/", import.meta.url), output, { recursive: true });
