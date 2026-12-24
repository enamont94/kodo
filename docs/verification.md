# Preuves et limites · 24 décembre 2026

Trois niveaux à ne pas confondre : **réel** (service tiers contacté), **intégration** (PostgreSQL, Redis et Docker réels ; GitHub, Gemini et Supabase simulés par HTTP), **simulé** (API remplacée dans le navigateur).

| Contrôle | Niveau | Résultat |
|---|---|---|
| Lecture d’un dépôt : branches, arbre, fichiers, archive | réel | réussi sur `enamont94/kodo` |
| Prévisualisation Vercel : build, santé, PostgreSQL, Redis, GitHub App, catalogue Gemini | réel | réussi |
| Production : réveil planifié authentifié, écran de connexion au format iPhone (Chromium) | réel | réussi |
| Moteur, reprise, quota, publication, conflits, retour arrière, isolation des comptes | intégration | 231 tests réussis, dont les régressions des deux audits |
| Conteneur : tests réels, correction, réseau coupé, arrêt, nettoyage | intégration | réussi |
| Interface mobile et ordinateur, Chromium, Firefox et WebKit | simulé | 75 tests réussis dans la CI |
| Worker GitHub Actions : identité signée, PostgreSQL et Redis de production | réel | run 51649810314 réussi, sans mission à traiter |
| Démo locale complète, Chromium | intégration | 2 tests réussis |

## Non vérifié

- Génération par le vrai Gemini avec la nouvelle boucle d’outils.
- Commit et pull request sur le vrai GitHub par la GitHub App.
- Connexion Supabase d’un utilisateur dans la nouvelle interface.
- Installation de dépendances npm et PyPI dans le conteneur (réseau absent de l’environnement de test).
- Mission complète sur le worker GitHub Actions ; worker sur un serveur dédié.
- Un véritable iPhone.

## Audits indépendants

| Version | Note | Suite |
|---|---|---|
| `fb6682c` | 44/85 (backend seul) | constats P0 et P1 corrigés, [tests/test_audit.py](../tests/test_audit.py) |
| `1d1614a` | 61/100 | [tests/test_audit2.py](../tests/test_audit2.py) |
| `a9745aa` | 68/100 | P1 et P2 corrigés ensuite, mêmes tests ; pas encore renoté |

La version 1.0.0 exige 95/100 et des preuves réelles pour chaque ligne de « Non vérifié ». Elle n’est pas publiée.
