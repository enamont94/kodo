import type { MetadataRoute } from "next";
export const dynamic = "force-static";
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Kodo — You ask. It codes.",
    short_name: "Kodo",
    start_url: "/",
    display: "standalone",
    theme_color: "#101010",
    background_color: "#101010",
    icons: [{ src: "/kodo.webp", type: "image/webp", sizes: "1254x1254" }],
  };
}
