// Bundle only client assets. API route handlers stay on the Vercel deployment.
import { cpSync, existsSync, mkdtempSync, renameSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { execFileSync } from "node:child_process";
if (
  !process.env.NEXT_PUBLIC_NATIVE_ORIGIN?.match(
    /^https:\/\/[a-z\d.-]+(:\d+)?$/i,
  )
)
  throw Error("NEXT_PUBLIC_NATIVE_ORIGIN must be the HTTPS origin of web");
const dir = mkdtempSync(".native-");
try {
  for (const name of [
    "app",
    "public",
    "next.config.mjs",
    "postcss.config.cjs",
    "tailwind.config.cjs",
    "tsconfig.json",
    "package.json",
  ])
    cpSync(name, join(dir, name), {
      recursive: true,
      filter: (f) => resolve(f) !== resolve("app/api"),
    });
  execFileSync(
    process.execPath,
    [resolve("node_modules/next/dist/bin/next"), "build", "--webpack"],
    { cwd: dir, env: { ...process.env, KODO_NATIVE: "1" }, stdio: "inherit" },
  );
  if (!existsSync(join(dir, "out/index.html")))
    throw Error("Missing static export");
  rmSync("out", { force: true, recursive: true });
  renameSync(join(dir, "out"), "out");
} finally {
  rmSync(dir, { recursive: true, force: true });
}
