import "@fontsource-variable/inter/index.css";
import "./style.css";
export const metadata = {
  title: "Kodo — Studio",
  description: "Pilotez vos projets Git en langage naturel.",
};
export default function Layout({ children }) {
  return (
    <html lang="fr">
      <body>{children}</body>
    </html>
  );
}
