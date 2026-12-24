# Preuves et limites · 24 décembre 2026

Trois niveaux à ne pas confondre : **réel** (service tiers contacté), **intégration** (PostgreSQL, Redis et Docker réels ; GitHub, Gemini et Supabase simulés par HTTP), **simulé** (API remplacée dans le navigateur).

| Contrôle | Niveau | Résultat |
|---|---|---|
| Lecture d’un dépôt : branches, arbre, fichiers, archive | réel | réussi sur `enamont94/kodo` |
| Prévisualisation Vercel : build, santé, PostgreSQL, Redis, GitHub App, catalogue Gemini | réel | réussi |
| Moteur, reprise, quota, publication, conflits, retour arrière, isolation des comptes | intégration | 176 tests réussis, dont les régressions des deux audits |
| Conteneur : tests réels, correction, réseau coupé, arrêt, nettoyage | intégration | réussi |
| Interface mobile et ordinateur, Chromium | simulé | 22 tests réussis |
| Démo locale complète, Chromium | intégration | 2 tests réussis |

## Non vérifié

- Génération par le vrai Gemini avec la nouvelle boucle d’outils.
- Commit et pull request sur le vrai GitHub par la GitHub App.
- Connexion Supabase d’un utilisateur dans la nouvelle interface.
- Installation de dépendances npm et PyPI dans le conteneur (réseau absent de l’environnement de test).
- Worker sur GitHub Actions et sur un serveur dédié.
- Firefox, WebKit et un véritable iPhone.

Un audit indépendant a noté la première version 44/85 sur le backend. Ses constats P0 et P1 sont corrigés et couverts par [tests/test_audit.py](../tests/test_audit.py) ; ce fichier ne remplace pas un nouvel audit.
