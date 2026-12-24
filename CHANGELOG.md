# Journal des versions

## Non publié (candidate 1.0.0)

### Ajouté
- Worker GitHub Actions sans secret stocké : identité signée par GitHub, clé de la GitHub App conservée sur le serveur, journaux publics sans donnée privée.
- Analyse CodeQL, mises à jour Dependabot, actions et dépendances du worker épinglées par empreinte.
- Écrire à Kodo pendant qu’il travaille : le message est lu avant l’étape suivante.
- Fil de travail : explications de l’agent, outils regroupés et diff de chaque modification dans la conversation.
- Boucle agentique réelle : Gemini reçoit des outils (lister, chercher, lire, éditer, créer, supprimer, exécuter) au lieu d’un appel unique.
- Exécution dans l’API Vercel par tranches enchaînées, avec bail, point de reprise après chaque outil et réveil planifié. Fermer l’application n’arrête plus la mission.
- Conteneur Docker par mission : installation des dépendances, puis commandes et tests réels hors réseau, correction en trois essais.
- Publication par l’API GitHub, rejouable après interruption, avec détection de conflit, suivi de la CI, mise à jour de la branche et retour arrière.
- Accord par dépôt avant tout envoi de code à Gemini. Plafond quotidien et pause sur quota épuisé.
- Explorateur de branches et de fichiers, page Intégrations avec états vérifiés, notifications sans configuration.
- Intégration continue.

### Modifié
- Interface découpée en composants et revue pour le mobile. L’écran de connexion présente le formulaire en premier, le diagnostic replié.
- `/api/status` ne consomme plus d’inférence à chaque visite.
- GitHub Actions n’est utilisé que si `KODO_ALLOW_ACTIONS=1`.

### Corrigé
- Une question démarre aussitôt sur Vercel, au lieu d’attendre un worker. Kodo joint les fichiers principaux à la demande, pour réduire les allers-retours avec Gemini.
- Ouvrir le studio ne fait plus passer une modification sur Vercel, sans tests, pendant que le worker GitHub Actions démarre.
- Reprendre ou relancer une ancienne mission demande l’autorisation Gemini manquante au lieu d’échouer.
- Le code du dépôt n’était jamais transmis au modèle, et aucune publication n’était possible depuis la production.
- L’API pouvait écraser les données écrites par le worker.
- Le filtre de secrets bloquait du code ordinaire ; il cible maintenant des formats précis.
- Une question ou un échec dans la discussion ne fait plus perdre la pull request ni le brouillon en cours.
- En cas de conflit, « Mettre à jour » rejoue le changement sur la dernière version au lieu de laisser la mission bloquée.
- Une dépendance absente n’est plus présentée comme un test en échec. Chaque échec est comparé à la version d’avant le changement.
- Un brouillon rejeté ne revient plus dans la suite de la discussion.
- Les missions de plusieurs comptes passent à tour de rôle.
- Un brouillon n’est plus perdu quand le quota s’épuise, qu’une mission échoue ou qu’elle est relancée.
- Un worker remplacé ne peut plus modifier la mission de son successeur.
- Une réponse tronquée de Gemini n’est plus livrée comme terminée ; un appel d’outil mal formé n’arrête plus la mission.
- Une coupure brève de Redis ou de PostgreSQL met la mission en attente au lieu de la faire échouer.
- « Tests réussis » porte uniquement sur le diff, dans un environnement nettoyé.

### Sécurité
- Les fichiers laissés par l’installation ne permettent plus de fausser le résultat des tests. Les tests modifiés par la mission sont signalés.
- Aucun code du dépôt n’est exécuté pendant que le réseau est ouvert.
- Le diff à approuver montre toujours toutes les lignes ajoutées, sans défilement horizontal sur mobile.
- Filtre de secrets en temps linéaire, avec plus de formats.
- RLS activé et droits retirés à `anon` et `authenticated` sur les tables de Kodo.
- Conteneurs sans privilèges, en lecture seule. Contrôle des chemins et des archives.
- En-têtes de sécurité HTTP, dépendance `dompurify` corrigée.

### Retiré
- OpenHands, LiteLLM, OpenRouter et l’ancien pilote à remplacement structuré.
