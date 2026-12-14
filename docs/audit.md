# Revue des dépendances · 14 décembre 2026

Périmètre limité aux dépôts indiqués, à leurs interfaces et aux composants retenus. Les licences des modèles, les dépendances transitives et les conditions commerciales des services doivent être revues séparément avant distribution.

| Source | Licence repérée | Usage et compatibilité |
|---|---|---|
| [awesome-freellm-apis](https://github.com/open-free-llm-api/awesome-freellm-apis) | MIT | Le README fournit des domaines candidats. Aucun endpoint, prix, modèle ni droit de redistribution déduit de la liste. |
| [OpenHands](https://github.com/OpenHands/OpenHands/blob/main/LICENSE) | MIT à la racine | Référence d’architecture. Pas d’import du serveur ou des extensions commerciales. |
| [software-agent-sdk](https://github.com/OpenHands/software-agent-sdk) | MIT | Paquet openhands-sdk 1.70.0 sous Python 3.12. Utilisation de LLM.completion, Message et TextContent avec une API de chat compatible OpenAI. Pas de terminal livré au modèle. |
| [opencode](https://github.com/anomalyco/opencode) | MIT | CLI alternative, non embarquée pour éviter deux orchestrateurs. |
| [LiteLLM](https://github.com/BerriAI/litellm/blob/main/LICENSE) | MIT hors périmètre Enterprise | Client du SDK et passerelle OpenAI /v1 configurable. Déployer séparément le proxy communautaire. Ne pas charger de composant Enterprise sans contrat. |
| [Lapwing](https://github.com/open-free-llm-api/openlapwing) | MIT | Le lien initial redirige vers OpenLapwing. Passerelle alternative non embarquée. |
| [Ollama](https://github.com/ollama/ollama) | MIT pour le moteur | Chat /v1 et classement /api/embed. Exiger un modèle installé localement et sans relais cloud pour les données sensibles. |
| [Playwright](https://github.com/microsoft/playwright) | Apache-2.0 | @playwright/test dans le frontend. Chromium lancé séparément pour les tests. |

## Interfaces et limites

- [GitHub App](https://docs.github.com/en/rest/apps/apps#create-an-installation-access-token-for-an-app) avec JWT RSA, jeton temporaire limité au dépôt, permissions Contents et Pull requests. Les appels à GitHub ne sont jamais proposés comme outils au modèle.
- [LiteLLM Proxy](https://docs.litellm.ai/docs/proxy/quick_start) doit maintenir une séparation stricte des alias gratuits et payants. Une erreur de classement ou un fallback interne au proxy pourrait entraîner des frais. Employer une clé sans facturation et des limites chez le fournisseur.
- Le test de compatibilité du SDK valide le protocole avec une réponse HTTP contrôlée. La qualité de génération et le fonctionnement d’un fournisseur externe restent à mesurer.
