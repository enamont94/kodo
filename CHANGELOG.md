# Journal des versions

## Non publié (candidate 1.0.0)

### Ajouté
- Boucle agentique réelle : Gemini reçoit des outils (lister, chercher, lire, éditer, créer, supprimer, exécuter) au lieu d’un appel unique.
- Exécution dans l’API Vercel par tranches enchaînées, avec bail, point de reprise après chaque outil et réveil planifié. Fermer l’application n’arrête plus la mission.
- Conteneur Docker par mission : installation des dépendances, puis commandes et tests réels hors réseau, correction en trois essais.
- Publication par l’API GitHub, rejouable après interruption, avec détection de conflit, suivi de la CI, mise à jour de la branche et retour arrière.
- Accord par dépôt avant tout envoi de code à Gemini. Plafond quotidien et pause sur quota épuisé.
- Explorateur de branches et de fichiers, page Intégrations avec états vérifiés, notifications sans configuration.
- Intégration continue.

### Modifié
- Interface découpée en composants et revue pour le mobile.
- `/api/status` ne consomme plus d’inférence à chaque visite.
- GitHub Actions n’est utilisé que si `KODO_ALLOW_ACTIONS=1`.

### Corrigé
- Le code du dépôt n’était jamais transmis au modèle, et aucune publication n’était possible depuis la production.
- L’API pouvait écraser les données écrites par le worker.
- Le filtre de secrets bloquait du code ordinaire ; il cible maintenant des formats précis.

### Sécurité
- RLS activé et droits retirés à `anon` et `authenticated` sur les tables de Kodo.
- Conteneurs sans privilèges, en lecture seule. Contrôle des chemins et des archives.
- En-têtes de sécurité HTTP, dépendance `dompurify` corrigée.

### Retiré
- OpenHands, LiteLLM, OpenRouter et l’ancien pilote à remplacement structuré.
