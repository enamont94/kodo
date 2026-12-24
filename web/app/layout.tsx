import "@fontsource-variable/inter/index.css";
import "@xyflow/react/dist/style.css";
import "@xterm/xterm/css/xterm.css";
import "./style.css";
import type { Metadata, Viewport } from "next";

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#141413" },
  ],
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
};
export const metadata: Metadata = {
  title: "Kodo",
  description:
    "You ask. It codes. Décrivez un changement, Kodo l’écrit et prépare la pull request.",
  applicationName: "Kodo",
  appleWebApp: {
    capable: true,
    title: "Kodo",
    statusBarStyle: "default",
  },
  other: { "apple-mobile-web-app-capable": "yes" },
  formatDetection: { telephone: false },
};
// Apply the theme before the first paint.
const theme = `try{var t=localStorage.theme;document.documentElement.dataset.theme=t==="light"||t==="dark"?t:matchMedia("(prefers-color-scheme: light)").matches?"light":"dark"}catch(e){}`;
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: theme }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
