"use client";
import { EyeOff, FileCode2, ShieldCheck, Undo2, Users } from "lucide-react";
import { Button } from "./button";
import { Sheet } from "./sheet";

const terms: [typeof EyeOff, string, string][] = [
  [
    FileCode2,
    "Des extraits du code partent chez Google Gemini",
    "Kodo envoie les fichiers utiles à votre demande, pas le dépôt entier.",
  ],
  [
    Users,
    "Offre gratuite : Google peut réutiliser ces extraits",
    "Ils peuvent servir à améliorer ses produits et être relus par des personnes.",
  ],
  [
    ShieldCheck,
    "Les secrets détectés sont masqués",
    "Les secrets détectés sont masqués. Les fichiers .env et les clés ne sont jamais envoyés.",
  ],
  [
    Undo2,
    "Révocable à tout moment",
    "Dans Paramètres › Confidentialité. Les extraits déjà envoyés ne peuvent pas être rappelés.",
  ],
];
/** Asked once per repository, before Gemini reads anything. */
export function ConsentSheet({
  repo,
  pending,
  settle,
}: {
  repo: string;
  pending: boolean;
  settle: (ok: boolean) => void;
}) {
  return (
    <Sheet
      close={() => settle(false)}
      title="Autoriser Gemini à lire ce dépôt ?"
      description={<span className="mono">{repo}</span>}
    >
      <ul className="terms">
        {terms.map(([Icon, title, text]) => (
          <li key={title}>
            <Icon aria-hidden="true" />
            <div>
              <strong>{title}</strong>
              <p>{text}</p>
            </div>
          </li>
        ))}
      </ul>
      <div className="sheetActions">
        <Button variant="outline" onClick={() => settle(false)}>
          Pas maintenant
        </Button>
        <Button disabled={pending} onClick={() => settle(true)}>
          Autoriser ce dépôt
        </Button>
      </div>
    </Sheet>
  );
}
