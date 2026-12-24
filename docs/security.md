# Sécurité

- **Accès** : chaque requête est authentifiée auprès de Supabase, puis limitée aux projets et missions de l’utilisateur. Sans entrée dans `users`, aucun accès.
- **Contenu non fiable** : fichiers, sorties de commandes et réponses de services sont transmis au modèle comme données. Le modèle ne dispose d’aucun outil pour publier, fusionner ou lire un secret : une injection réussie ne peut produire qu’un diff, soumis à votre relecture.
- **Fichiers** : chemins hors dépôt, `.git`, `.env*` et clés refusés. Les workflows CI sont en lecture seule.
- **Secrets** : les formats connus sont masqués avant le modèle, les traces et l’affichage, et bloqués à la publication. Un filtre par motifs ne détecte pas tout : un secret écrit dans un fichier ordinaire du dépôt, ou transformé par une commande, peut atteindre Gemini. Ne pas en conserver dans un dépôt.
- **Conteneur** : un par mission, sans socket Docker, sans privilège, racine en lecture seule, utilisateur non root, limites CPU/RAM/processus. Les dépendances sont installées en ligne par un utilisateur distinct, depuis les seuls manifestes du commit de base et les registres npm et PyPI ; le réseau est ensuite coupé, et le code n’arrive qu’après. L’agent ne peut pas modifier ces dépendances, ni en ajouter.
- **Tests** : avant chaque vérification, tout ce que les commandes de l’agent ont créé est effacé. Seul le diff est testé, et l’interface signale les tests ou commandes de test que le changement a modifiés.
- **GitHub** : jetons temporaires limités au dépôt et à la permission nécessaire. Aucune écriture sur la branche de base, aucun force-push.
- **Réveil interne** : `/tick` et `/cron` exigent un secret comparé en temps constant.
- **Connexions personnelles** : chiffrées (Fernet) et révocables.

- **Worker GitHub Actions** : aucun secret n’est stocké dans GitHub. Kodo n’accepte qu’un jeton OIDC signé par GitHub, émis pour `kodo-worker.yml` sur `main` de ce dépôt. Il transmet alors, en mémoire, l’accès à PostgreSQL, Redis et Gemini. La clé de la GitHub App reste sur le serveur : le worker reçoit des jetons d’une heure, limités à un dépôt. Conséquence : quiconque peut pousser sur `main` peut obtenir ces accès.
- **Journaux publics** : sur GitHub Actions, une erreur n’affiche que son type et sa ligne, jamais son message.
- **Chaîne d’approvisionnement** : actions épinglées par empreinte, dépendances du worker verrouillées avec leurs empreintes (`infra/worker.lock`), analyse CodeQL et mises à jour Dependabot.

Signaler une faille en privé au propriétaire du dépôt.
