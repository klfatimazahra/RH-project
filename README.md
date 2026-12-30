# Lumen RH

**Assistant conversationnel et portail de gestion des demandes RH deploye sur [lumen-rh.up.railway.app](https://lumen-rh.up.railway.app/).**

## 1. Objectif

Lumen RH centralise la consultation de la politique interne, le suivi du solde de congés et la gestion des demandes de congés ou de télétravail. Le salarié dispose d’un tableau de bord, d’un assistant et d’un historique. Le responsable RH suit les demandes à traiter, prend une décision et accède à l’évaluation des réponses de l’assistant.

## 2. Architecture

```text
Navigateur (HTML, CSS et JavaScript)
        │ Requêtes JSON et cookie de session
        ▼
Portail HTTP Python (server/web_portal.py)
        ├── Comptes, rôles, demandes et administration ──► SQLite
        ├── Assistant ──► LangGraph ──► Nœuds conversationnels
        │                       ├── Outils RH MCP (transport stdio)
        │                       │   ├── Politique RH et recherche TF-IDF
        │                       │   └── Calendrier, soldes et demandes
        │                       └── API Groq pour la génération
        └── Évaluation ──► Cas de test et résultats locaux
                            └── Publication LangSmith facultative
```

| Couche                  | Modules                                                    | Responsabilité                                                                                     |
| ----------------------- | ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Présentation           | `static/index.html`, `ui.js`, `admin.js`, `ui.css` | Connexion, tableau de bord, assistant, demandes, administration et évaluation                      |
| Portail                 | `server/web_portal.py`, `server/database.py`           | Service HTTP, contrôle des rôles, initialisation et accès à SQLite                              |
| Orchestration           | `graph/hr_workflow.py`, `nodes/`                       | Classification, routage, validation et construction de la réponse                                  |
| Outils RH               | `tools/mcp_client.py`, `tools/mcp_server.py`           | Recherche, calcul des jours ouvrés, vérification des règles et gestion des demandes              |
| Données                | `data/`, base SQLite                                     | Politique de référence, soldes de départ, jours fériés, cas d’évaluation et état du portail |
| Modèles et évaluation | `llm/`, `prompts/`, `evaluation/`                    | Requêtes Groq, comparaison des réponses, jugement et suivi des résultats                         |

## 3. Diagramme UML des cas d’utilisation

```mermaid
flowchart LR
    E["Salarié / Client E01"]
    A["Administrateur / Service RH"]

    subgraph L["Portail Lumen RH"]
        U0(["Se connecter"])
        U1(["Consulter le tableau de bord et la politique RH"])
        U2(["Interroger l’assistant"])
        U3(["Préparer et confirmer une demande"])
        U4(["Suivre ou annuler une demande"])
        U5(["Accepter ou refuser une demande"])
        U6(["Gérer les profils salariés"])
        U7(["Évaluer les réponses de l’assistant"])
    end

    E --- U0
    E --- U1
    E --- U2
    E --- U3
    E --- U4
    A --- U0
    A --- U5
    A --- U6
    A --- U7
```

La référence de demande relie les deux espaces. Le salarié retrouve RH-004 dans son historique et le service RH utilise cette même référence pour traiter le dossier.

## 4. Traitement d’une interaction

1. **Connexion.** Le portail identifie le rôle et ouvre une session. Les opérations d’administration et d’évaluation sont réservées au rôle RH.
2. **Classification.** LangGraph dirige le message vers une réponse RH, une action ou un refus hors périmètre.
3. **Question documentaire.** La recherche TF-IDF classe les sections de la politique. En mode RAG, les passages retenus sont fournis à Groq avec la question. Le mode direct sert de comparaison. La consultation du solde s’appuie sur les données métier.
4. **Demande.** Les outils vérifient les dates et les règles applicables avant de préparer le brouillon. La confirmation enregistre la demande et permet son suivi dans le portail.
5. **Décision RH.** Le responsable traite la demande. Le salarié consulte ensuite le statut dans son espace.
6. **Évaluation.** Les cas de `data/cas.csv` servent à comparer des configurations. La calibration concerne le juge automatique. Les résultats enregistrés peuvent être consultés localement et synchronisés vers LangSmith si ce service est configuré.

## 5. Reproduire la démonstration

Depuis la racine des sources, créez votre propre configuration à partir de `.env.example` si nécessaire. Renseignez `RH_EMPLOYEE` et `RH_ADMIN` pour définir les mots de passe des deux comptes. La clé `GROQ_API_KEY` active les appels au modèle. Les paramètres LangSmith sont facultatifs.

```powershell
docker compose up --build -d
docker compose logs -f portail
```

Ouvrez [le portail Docker](http://127.0.0.1:8082/). Connectez-vous avec `E01` côté salarié et `admin` côté RH. Si les mots de passe n’ont pas été configurés, le portail les génère au démarrage et les affiche dans ses journaux locaux.

Pour un lancement Python, avec Python 3.13 ou une version compatible :

```powershell
python -m pip install -r requirements.txt
$env:PORT = "8082"
python -m server.web_portal
```

Terminez la session Docker avec `docker compose down`, ou le lancement Python avec **Ctrl+C**.

## 6. Captures d’écran commentées

Les sept captures suivent le parcours du salarié, puis celui du responsable RH. Elles proviennent de la version documentée et utilisent les données de démonstration.

### Écran 1 — Connexion au portail

![Formulaire de connexion](docs/captures/01-connexion.jpg)

- **Qui l’utilise** — Le salarié (`E01`) ou le responsable RH (`admin`).
- **Ce qu’on voit** — Les champs d’identifiant et de mot de passe et le bouton **Se connecter**.
- **À quoi il sert** — Le serveur identifie le compte, ouvre une session et affiche les fonctions autorisées pour son rôle.

### Écran 2 — Tableau de bord salarié

![Tableau de bord du salarié E01](docs/captures/02-tableau-salarie.jpg)

- **Qui l’utilise** — Lina, la salariée de démonstration.
- **Ce qu’on voit** — Un solde de 12 jours ouvrés, dont 2 réservés par une demande en attente. Il reste 10 jours disponibles. Les compteurs résument les demandes par statut.
- **À quoi il sert** — Vérifier ses jours disponibles avant de poser des congés. Le salarié peut consulter ses dernières demandes et son calendrier, ouvrir l’assistant ou commencer une nouvelle demande.

### Écran 3 — Assistant RH

![Interface de l’assistant RH](docs/captures/03-assistant.jpg)

- **Qui l’utilise** — Le salarié qui cherche une information RH.
- **Ce qu’on voit** — La zone de conversation contient une question saisie sur le plafond de remboursement des repas professionnels.
- **À quoi il sert** — Poser une question en langage naturel. Selon la demande, le serveur consulte la politique interne ou mobilise un outil RH. La capture illustre la saisie. Le parcours de réponse testé exige une clé Groq.

### Écran 4 — Mes demandes

![Historique et calendrier des demandes](docs/captures/04-demandes.jpg)

- **Qui l’utilise** — Le salarié qui suit ses propres demandes.
- **Ce qu’on voit** — Deux demandes de congés visibles sur quatre demandes au total, avec le filtre Congés payés. La demande de congé `RH-004` est en attente. Le calendrier indique les périodes et la liste propose des filtres.
- **À quoi il sert** — Retrouver une demande, vérifier la décision du service RH ou retirer une demande encore en attente avec **Annuler**.

### Écran 5 — Administration RH

![Administration des demandes et des profils](docs/captures/05-administration.jpg)

- **Qui l’utilise** — Le responsable RH.
- **Ce qu’on voit** — Trois salariés actifs, cinq demandes au total et le dossier RH-004 retrouvé avec la recherche. La section **Collaborateurs** donne accès aux profils.
- **À quoi il sert** — Examiner les demandes de plusieurs salariés et les traiter avec **Accepter** ou **Refuser**. La référence `RH-004` relie le dossier affiché ici à la demande que Lina voit sur l’écran précédent.

### Écran 6 — Évaluation de l’assistant

![Calibration et matrice d’évaluation](docs/captures/06-evaluation.jpg)

- **Qui l’utilise** — L’administrateur qui évalue les réponses de l’assistant.
- **Ce qu’on voit** — Le statut de LangSmith, cinq exemples fixes pour la calibration du juge et une matrice de 25 questions. Le menu permet de sélectionner une version de prompt et un modèle.
- **À quoi il sert** — Comparer les configurations sur les mêmes questions et inspecter les réponses et leurs scores après une exécution. La capture montre la page avant le lancement des mesures.

### Écran 7 — Politique RH

![Consultation de la politique RH](docs/captures/07-politique.jpg)

- **Qui l’utilise** — Le salarié qui consulte les règles internes.
- **Ce qu’on voit** — Le champ de recherche et la section **Congés payés**, avec le droit annuel, le délai de dépôt et les conditions de report. Les rubriques télétravail, frais et suivi sont accessibles sur le même écran.
- **À quoi il sert** — Vérifier une règle avant de poser une question ou de préparer une demande.
