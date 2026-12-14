export default {
  devIndicators: false,
  experimental: { cpus: 2 },
  ...(process.env.KODO_NATIVE === "1" ? { output: "export" } : {}),
};
