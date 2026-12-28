// Serve Monaco from our own origin. By default @monaco-editor/react loads it from a public CDN.
import { cp, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";

const source = join(dirname(createRequire(import.meta.url).resolve("monaco-editor/package.json")), "min", "vs");
const target = new URL("../public/monaco/vs", import.meta.url);
await rm(target, { recursive: true, force: true });
await cp(source, target, { recursive: true });
