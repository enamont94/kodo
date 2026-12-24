# Architecture

```
Navigateur / PWA ──> web (Next.js, public) ──> app (FastAPI, interne)
                                                 │
                         PostgreSQL ── missions, points de reprise, traces
                         Redis ─────── réveil, quota, cache
                                                 │
                         agent ──> Gemini · GitHub App · Docker (si présent)
```

| Fichier | Rôle |
|---|---|
| `server/api.py` | Authentification, missions, SSE, actions, lancement de l’agent |
| `server/agent.py` | Boucle : contexte, plan, outils, vérification, correction, livraison |
| `server/gateway.py` | Gemini : flux, appels d’outils, quotas, reprises, masquage des secrets |
| `server/workspace.py` | Copie du dépôt, contrôle des chemins, recherche, édition, diff |
| `server/sandbox.py` | Conteneur jetable par mission |
| `server/scm.py` | GitHub App : lecture, branche, commit, PR, CI, fusion, retour arrière |
| `server/store.py` | Schéma, baux, points de reprise, traces, réglages |
| `server/worker.py` | Boucle d’exécution, commune à l’API et au worker |
| `server/status.py` | États vérifiés des services et intégrations |
| `server/hub.py`, `server/mobile.py` | Connexions MCP/REST/OpenAPI, webhooks, notifications, OCR |
| `server/demo.py`, `server/checks.py` | Démo locale uniquement |

## Cycle d’une mission

État enregistré : `queued → running → review → approved → publishing → pushed → merged`. Pendant `running`, la phase précise `planning`, `running`, `testing` ou `fixing`.

| Demandé | Dans Kodo |
|---|---|
| QUEUED | `queued`, `resuming` |
| PLANNING, RUNNING, TESTING, FIXING | `running` et sa phase |
| WAITING_APPROVAL | `review` |
| COMPLETED | `answered` (question), `pushed`, `merged` |
| FAILED | `failed` |
| CANCELLED | `stopped`, `closed` |

`paused` attend le quota Gemini ou l’utilisateur.

- **Bail** : un seul exécuteur tient une mission. Le bail expire s’il disparaît, et un autre reprend.
- **Point de reprise** : conversation et modifications sont enregistrées après chaque outil.
- **Publication rejouable** : la branche porte l’identifiant de la mission ; une reprise retrouve la branche et la PR existantes au lieu d’en créer d’autres.
- **Bornes** : nombre d’appels, durée, trois corrections, détection des appels répétés.

## Graphe

Chaque nœud est une ligne de trace écrite par le serveur au moment de l’opération, avec début, fin, durée, dépendances, entrées et sorties masquées. Le client n’en invente aucun.
