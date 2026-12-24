import type { Question } from "./sheet";
import { autoResumes, type Job, type Project } from "./types";

export type Action = {
  id: string;
  label: string;
  variant: "primary" | "outline" | "ghost";
};
/** Actions the server accepts in this state. */
export function actionsFor(job: Job, project?: Project): Action[] {
  const primary = (id: string, label: string): Action => ({
    id,
    label,
    variant: "primary",
  });
  const outline = (id: string, label: string): Action => ({
    id,
    label,
    variant: "outline",
  });
  // The server can only revert a mission that recorded its files.
  const revert = (label: string) =>
    job.files?.length ? [outline("rollback", label)] : [];
  switch (job.state) {
    case "queued":
    case "running":
      return [outline("pause", "Mettre en pause"), outline("stop", "Arrêter")];
    case "analyzing":
    case "resuming":
    case "pausing":
      return [outline("stop", "Arrêter")];
    case "paused":
      return [
        // After a quota pause the server resumes by itself.
        (autoResumes(job) ? outline : primary)("resume", "Reprendre"),
        outline("stop", "Arrêter"),
      ];
    case "review":
      if (job.conflict)
        return [
          primary("rebase", "Mettre à jour"),
          outline("stop", "Rejeter"),
        ];
      return [
        primary("approve", "Approuver et ouvrir une PR"),
        ...(project?.auto
          ? [outline("approve_auto", "Approuver et fusionner")]
          : []),
        outline("stop", "Rejeter"),
      ];
    case "pr_open":
      return [
        ...(project?.merge ? [primary("merge", "Fusionner")] : []),
        outline("refresh", "Actualiser"),
        outline("close", "Fermer la PR"),
      ];
    case "merged":
      return [
        outline("refresh", "Actualiser"),
        ...revert("Préparer un revert"),
      ];
    case "pushed":
      return revert("Annuler par revert");
    case "closed":
      return [outline("retry", "Relancer la mission")];
    case "failed":
    case "stopped":
    case "interrupted":
      return [primary("retry", "Réessayer")];
    default:
      return [];
  }
}
/** What to confirm before an action that changes a repository. */
export function questionFor(
  action: string,
  job: Job,
  demo?: boolean,
): Question | null {
  const branch = job.branch;
  const warning =
    job.tests?.status === "failed"
      ? "Les tests ont échoué sur ces modifications."
      : job.tests?.status === "not_run"
        ? "Les tests n’ont pas été exécutés sur ces modifications."
        : undefined;
  switch (action) {
    case "approve":
      return {
        title: demo ? "Publier en local ?" : "Ouvrir une pull request ?",
        body: demo
          ? "Kodo crée un commit sur une branche du dépôt local de démonstration. Rien n’est envoyé vers GitHub."
          : `Kodo publie ce diff sur une branche dédiée et ouvre une PR vers ${branch}. Rien n’est fusionné.`,
        action: demo ? "Publier" : "Ouvrir la PR",
        warning,
      };
    case "approve_auto":
      return {
        title: "Publier et fusionner ?",
        body: `Kodo ouvre une PR vers ${branch} puis tente la fusion si les protections de la branche l’autorisent.`,
        action: "Publier et fusionner",
        warning,
      };
    case "merge":
      return {
        title: "Fusionner la PR ?",
        body: `Les modifications seront intégrées à ${branch} sur GitHub.`,
        action: "Fusionner",
        warning,
      };
    case "rollback":
      return {
        title: "Préparer un revert ?",
        body: "Kodo prépare un commit inverse sur une branche dédiée. L’historique existant n’est pas réécrit.",
        action: "Préparer le revert",
      };
    case "close":
      return {
        title: "Fermer la PR ?",
        body: "La PR est fermée sans être fusionnée et sa branche kodo/ est supprimée de GitHub.",
        action: "Fermer et supprimer",
        danger: true,
      };
    default:
      return null;
  }
}
