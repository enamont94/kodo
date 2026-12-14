import "@fontsource-variable/inter/index.css";
import "@xyflow/react/dist/style.css";
import "@xterm/xterm/css/xterm.css";
import "./style.css";
export const viewport = {
  themeColor: "#101010",
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
};
export const metadata = {
  title: "Kodo — Studio",
  description: "Pilotez vos projets Git en langage naturel.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body>{children}</body>
    </html>
  );
}
