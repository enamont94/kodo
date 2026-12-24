import { createRequire } from "node:module";
const native = process.env.KODO_NATIVE === "1";
const dev = process.env.NODE_ENV !== "production";

const supabase = [
  "https://*.supabase.co",
  "wss://*.supabase.co",
  // Self-hosted or custom-domain Supabase, when configured at build time.
  ...(process.env.NEXT_PUBLIC_SUPABASE_URL
    ? [new URL(process.env.NEXT_PUBLIC_SUPABASE_URL).origin]
    : []),
].join(" ");
const csp = [
  "default-src 'self'",
  // The page is static: Next.js inlines its bootstrap scripts without a nonce.
  "script-src 'self' 'unsafe-inline'" + (dev ? " 'unsafe-eval'" : ""),
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self' " + supabase + (dev ? " ws:" : ""),
  "worker-src 'self' blob:",
  "frame-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

export default {
  devIndicators: false,
  poweredByHeader: false,
  experimental: { cpus: 2 },
  webpack(config, { webpack }) {
    // Monaco ships its own copy of DOMPurify, which npm overrides cannot reach.
    // Bundle the patched package from package.json "overrides" instead.
    config.plugins.push(
      new webpack.NormalModuleReplacementPlugin(
        /[\\/]dompurify[\\/]dompurify\.js$/,
        createRequire(import.meta.url)
          .resolve("dompurify")
          .replace(/purify\.cjs\.js$/, "purify.es.mjs"),
      ),
    );
    return config;
  },
  // Custom headers do not exist in the static export used by the native app.
  ...(native
    ? { output: "export" }
    : {
        async headers() {
          return [
            {
              source: "/(.*)",
              headers: [
                { key: "Content-Security-Policy", value: csp },
                { key: "X-Frame-Options", value: "DENY" },
                { key: "X-Content-Type-Options", value: "nosniff" },
                {
                  key: "Referrer-Policy",
                  value: "strict-origin-when-cross-origin",
                },
                {
                  key: "Permissions-Policy",
                  value:
                    "microphone=(self), camera=(), geolocation=(), payment=(), usb=()",
                },
              ],
            },
          ];
        },
      }),
};
