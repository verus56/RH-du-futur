# RH du futur : pré-qualification de candidatures

Application de tri de candidatures pour un recruteur. Elle lit une annonce, en extrait des critères, analyse des CV, classe chaque candidat (**A rencontrer**, **A examiner**, **Non retenu**) avec des citations vérifiables, puis, pour les candidats que le recruteur sélectionne, propose un pré-entretien **vocal tour par tour** (mode texte toujours disponible). Une fois l'entretien clos, une **évaluation finale par LLM** (aide à la décision) est générée automatiquement ; le recruteur accepte ou refuse, et le message au candidat n'est envoyé (simulé) qu'après sa confirmation explicite. Le tout se pilote dans un **tableau Kanban à trois colonnes**.


## Accès en ligne

- **Frontend (recruteur et candidat)** : https://frontend-three-alpha-92.vercel.app/
- **Backend (documentation de l'API)** : https://sylvie-f62z.onrender.com/docs#/

## Table des matières

- [RH du futur : pré-qualification de candidatures](#rh-du-futur--pré-qualification-de-candidatures)
  - [Accès en ligne](#accès-en-ligne)
  - [Table des matières](#table-des-matières)
  - [Prérequis](#prérequis)
  - [Installation et démarrage](#installation-et-démarrage)
    - [Sans Docker (développement local)](#sans-docker-développement-local)
  - [Persistance des données](#persistance-des-données)
  - [Variables d'environnement](#variables-denvironnement)
  - [Démo en 5 minutes](#démo-en-5-minutes)
  - [Parcours](#parcours)
    - [Recruteur](#recruteur)
      - [Tableau Kanban](#tableau-kanban)
      - [Évaluation finale (aide à la décision)](#évaluation-finale-aide-à-la-décision)
      - [Accepter et refuser](#accepter-et-refuser)
      - [Endpoints du Kanban](#endpoints-du-kanban)
    - [Candidat](#candidat)
    - [Pré-entretien vocal, tour par tour](#pré-entretien-vocal-tour-par-tour)
  - [Architecture du système](#architecture-du-système)
    - [Vue d'ensemble](#vue-densemble)
      - [Détail des modules du backend](#détail-des-modules-du-backend)
    - [Parcours complet de bout en bout](#parcours-complet-de-bout-en-bout)
    - [Modèle de données](#modèle-de-données)
    - [Vue en couches](#vue-en-couches)
    - [Comment le LLM travaille](#comment-le-llm-travaille)
    - [Code déterministe et LLM : qui décide quoi](#code-déterministe-et-llm--qui-décide-quoi)
    - [Placement Kanban et transitions](#placement-kanban-et-transitions)
    - [Glossaire des statuts et états](#glossaire-des-statuts-et-états)
    - [Sécurité et frontières de confidentialité](#sécurité-et-frontières-de-confidentialité)
    - [Choix de conception](#choix-de-conception)
    - [Pourquoi pas de framework d'agents ni de SDK d'agent vocal](#pourquoi-pas-de-framework-dagents-ni-de-sdk-dagent-vocal)
  - [Structure du dépôt et rôle de chaque fichier](#structure-du-dépôt-et-rôle-de-chaque-fichier)
    - [Arborescence](#arborescence)
    - [Racine du dépôt](#racine-du-dépôt)
    - [`docs/`](#docs)
    - [`backend/` (racine)](#backend-racine)
    - [`backend/app/` : noyau](#backendapp--noyau)
    - [`backend/app/models/`](#backendappmodels)
    - [`backend/app/routes/`](#backendapproutes)
    - [`backend/app/services/`](#backendappservices)
    - [`backend/scripts/`, `backend/seed_data/`](#backendscripts-backendseed_data)
    - [`backend/tests/`](#backendtests)
    - [`frontend/` : configuration](#frontend--configuration)
    - [`frontend/app/` : pages (App Router)](#frontendapp--pages-app-router)
    - [`frontend/lib/`](#frontendlib)
    - [`frontend/components/` : fiche et pages recruteur](#frontendcomponents--fiche-et-pages-recruteur)
    - [`frontend/components/kanban/`](#frontendcomponentskanban)
    - [`frontend/components/entretien/` (espace candidat)](#frontendcomponentsentretien-espace-candidat)
    - [`frontend/components/ui/`](#frontendcomponentsui)
  - [Comment naviguer dans le code](#comment-naviguer-dans-le-code)
  - [Flux de requête typique](#flux-de-requête-typique)
  - [Revue des dépendances](#revue-des-dépendances)
    - [Backend (Python 3.11, versions épinglées avec `==`)](#backend-python-311-versions-épinglées-avec-)
    - [Frontend (versions exactes sans `^` ni `~`, `package-lock.json` commité)](#frontend-versions-exactes-sans--ni--package-lockjson-commité)

## Prérequis

- Docker et Docker Compose (voie recommandée), ou en local sans Docker : Python 3.11, Node.js, `ffmpeg` (normalisation audio).

## Installation et démarrage

```bash
cp .env.example .env
docker compose up --build
```

- Frontend : http://localhost:3000
- Backend (API) : http://localhost:8000 (santé : http://localhost:8000/api/health, qui indique si une clé Mistral est présente)

La base SQLite est stockée dans le volume Docker `sqlite_data` (monté sur `/data`).

### Sans Docker (développement local)

Backend (depuis `backend/`). La configuration vient des variables d'environnement. En exécution locale, `backend/app/config.py` charge aussi un fichier `.env` trouvé dans le répertoire courant ou son parent, sans écraser les variables déjà définies (jamais pendant les tests). À défaut, exportez les variables de `.env.example` (au minimum `DATABASE_URL`, `CORS_ORIGINS` et les noms de modèles) avant de lancer.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
export CORS_ORIGINS=http://localhost:3000   # ne définissez pas DATABASE_URL en local (voir Persistance)
uvicorn app.main:app --reload --port 8000
```

Frontend (depuis `frontend/`) :

```bash
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev   # http://localhost:3000
```

## Persistance des données

- **Local (sans Docker)** : sans `DATABASE_URL`, la base est `backend/data/rh_du_futur.sqlite`, chemin absolu déduit de l'emplacement du code. `uvicorn` et `python -m app.seed` utilisent le même fichier, quel que soit le répertoire de lancement. Un ancien `backend/rh_du_futur.sqlite` est déplacé automatiquement vers ce chemin au premier démarrage si le nouveau n'existe pas. Le dossier `backend/data/` est ignoré par git. Au démarrage, le journal indique le fichier utilisé et `GET /api/health` renvoie `database` (`backend`, `persistent`, `path_basename`).
- **Ne pas** mettre un chemin relatif dans `DATABASE_URL` (`sqlite:///./x.db` dépend du répertoire courant et crée une base vide ailleurs). Utiliser un chemin absolu ou laisser vide.
- **Docker** : la base est `/data/app.db` dans le volume nommé `sqlite_data`. `docker compose down` et `up --build` la conservent. **`docker compose down -v` supprime le volume et toutes les données.**
- **Sauvegarde** : local, copier `backend/data/rh_du_futur.sqlite` (serveur arrêté). Docker : `docker compose cp backend:/data/app.db ./sauvegarde.db`. Restauration : `docker compose cp ./sauvegarde.db backend:/data/app.db` puis `docker compose restart backend`.
- Le démarrage ne supprime jamais de données : il crée les tables et colonnes manquantes (migration additive, idempotente et non destructive). Les bases créées avant le Kanban restent lisibles.
- **Ce qui est stocké en base** : offres, critères, candidats, échanges (texte seulement), messages, actions, décision finale et évaluation finale. Le détail des champs est dans [Modèle de données](#modèle-de-données).
- **Règle de test** : les tests n'utilisent jamais `backend/data`. Ne lancez ni test ni script d'essai contre ce dossier : il contient vos données réelles.

## Variables d'environnement

Toutes sont décrites dans [`.env.example`](.env.example). Les mêmes noms servent en local, dans Docker et en déploiement.

| Variable | Rôle | Valeur par défaut (`.env.example`) |
|---|---|---|
| `MISTRAL_API_KEY` | Clé API Mistral (secret, côté backend uniquement). Vide : mode dégradé. | vide à renseigner |
| `MISTRAL_LLM_MODEL` | Modèle texte (extraction, évaluation, pré-entretien, messages) | `mistral-small-latest` |
| `MISTRAL_EVAL_MODEL` | Modèle de l'Évaluation_Finale (aide à la décision). Vide : repli sur `MISTRAL_LLM_MODEL` | `mistral-small-latest` |
| `MISTRAL_STT_MODEL` | Modèle de transcription (voix vers texte) | `voxtral-mini-transcribe-3-0` |
| `MISTRAL_TTS_MODEL` | Modèle de synthèse vocale (texte vers voix) | `voxtral-mini-tts-3-0` |
| `DATABASE_URL` | Base SQLite | `sqlite:////data/app.db` |
| `CORS_ORIGINS` | Origines autorisées, séparées par des virgules | `http://localhost:3000` |
| `NEXT_PUBLIC_API_URL` | URL publique du backend, lue par le frontend | `http://localhost:8000` |

Les noms de modèles audio évoluent : ils ne sont modifiés que dans `.env`. Documentation : [API Mistral](https://docs.mistral.ai/api) et [Audio Mistral](https://docs.mistral.ai/studio/audio).

`MISTRAL_EVAL_MODEL` ne sert qu'à l'évaluation finale, appelée une fois par candidat après la clôture de l'entretien. `mistral-small-latest` est le réglage testé : `mistral-large-latest` dépasse le délai de 30 secondes et ne renvoie pas toujours une réponse valide. Aucun message n'est envoyé sans confirmation du recruteur.

> Ne commitez jamais `.env`. Ne mettez aucune clé réelle dans `.env.example`.


## Démo en 5 minutes

1. `cp .env.example .env`, renseigner `MISTRAL_API_KEY`, puis `docker compose up --build`.
2. Dans un autre terminal : `docker compose --profile tools run --rm seed`. Noter l'`id` de l'offre affiché.
3. Ouvrir http://localhost:3000/offres/{id} : le tableau Kanban classe les 6 candidats dans la colonne « Tri des CV » (À rencontrer, À examiner, Non retenu) avec motif et alertes.
4. Ouvrir la carte d'un candidat (par exemple Léa Fontaine ou Ana Ribeiro) : fiche de synthèse avec statuts par critère, citations et points de vigilance.
5. Cliquer **« Sélectionner pour entretien »** : le candidat passe dans **« Entretien à réaliser »** et son lien de pré-entretien est créé. Seule la sélection génère ce lien.
6. Ouvrir le lien `/entretien/{token}` et passer le pré-entretien en voix ou en texte. À la clôture, la carte passe dans **« Évaluation et décision finale »** et l'évaluation se génère en arrière-plan.
7. Dans la fiche, relire l'évaluation, puis cliquer **« Accepter »** ou **« Refuser »**. Relire le message proposé et le confirmer : l'envoi est simulé, aucun e-mail n'est émis.

> **Test sur téléphone** : le lien reprend l'adresse de la page recruteur, donc `localhost` ne marche pas depuis un autre appareil. Ouvrez la fiche via l'IP LAN de l'ordinateur (ex. `http://192.168.1.20:3000`), ajoutez cette origine à `CORS_ORIGINS` et définissez `NEXT_PUBLIC_API_URL=http://192.168.1.20:8000` (lue au build du frontend). Le micro exige HTTPS hors `localhost` : sur une IP en `http://`, seul le mode texte fonctionne. Détails : [`docs/checklist-demo-vocale.md`](docs/checklist-demo-vocale.md).

## Parcours

### Recruteur

1. Coller l'annonce sur `/offres` : le LLM propose des critères classés **éliminatoire / important / apprécié**.
2. Relire, corriger et valider les critères.
3. Déposer un ou plusieurs CV (PDF ou DOCX, 5 Mo maximum chacun) : traitement fichier par fichier, un échec n'arrête pas les autres.
4. Consulter le tableau Kanban `/offres/{id}`, ouvrir une fiche `/candidats/{id}`, puis sélectionner le candidat pour un entretien ou le refuser. Le verdict affiché est une suggestion du moteur de règles : le recruteur décide.
5. Après l'entretien, consulter l'évaluation finale (aide à la décision) sur la fiche, puis accepter ou refuser et confirmer le message au candidat. L'envoi est simulé, aucun e-mail réel n'est émis.
6. Supprimer un candidat (RGPD) efface toutes ses données : CV, profil, réponses, journal de l'entretien, évaluation et messages.

#### Tableau Kanban

La page `/offres/{id}` affiche trois colonnes, rafraîchies toutes les 10 s au repos, et toutes les 3 s pendant un traitement. Sous 768 px, une colonne s'affiche à la fois (onglets). Chaque déplacement a un bouton nommé utilisable au clavier et est annoncé aux lecteurs d'écran ; le glisser-déposer n'est pas le seul moyen d'agir.

| Colonne | Contenu | Actions |
|---|---|---|
| **Tri des CV** | Sous-groupes **À rencontrer**, **À examiner**, **Non retenu** (verdict du moteur de règles) | Sélectionner pour entretien, refuser |
| **Entretien à réaliser** | Candidats sélectionnés ; le lien de pré-entretien est créé à la sélection | Copier le lien, ouvrir comme candidat, retirer de la sélection |
| **Évaluation et décision finale** | Candidats dont l'entretien est clos, avec leur évaluation ; sous-groupes **Acceptés** et **Refusés** après décision | Relancer l'évaluation, accepter, refuser, annuler la décision |

Le lien d'entretien n'est généré que par la sélection. Le retrait d'un candidat dont l'entretien est commencé demande une confirmation. La clôture de l'entretien déplace la carte automatiquement.

#### Évaluation finale (aide à la décision)

À la clôture du pré-entretien, le backend lance en tâche de fond une évaluation par LLM (modèle `MISTRAL_EVAL_MODEL`) à partir du CV anonymisé, des réponses confirmées et des critères de l'offre. Elle contient : un **score global (0 à 100)** avec un niveau de confiance, les **points forts**, les **compétences manquantes** (rattachées aux critères de l'offre), l'**analyse des réponses** (un élément par question posée) et une **recommandation argumentée** (accepter, refuser ou approfondir). Les citations sont vérifiées mot pour mot dans la source, les passages à identité ou attribut sensible sont retirés, et le résultat est stocké en base.

- **Distincte du Verdict.** Le score et la recommandation de l'évaluation ne modifient jamais le Verdict du moteur de règles ni le placement dans « Tri des CV ». Ils s'affichent à part et ne remplacent pas la décision du recruteur.
- **Plafonds de code.** Un critère éliminatoire non rempli plafonne le score à 49 et impose la recommandation « refuser ». Une réponse non précisée ou insuffisante plafonne la confiance à « moyen » (à « faible » si elles sont au moins la moitié).
- **Échec et relance.** Si l'appel échoue ou si la sortie est invalide (une relance automatique est tentée), le statut passe à `echec` avec un motif, sans bloquer le candidat ni la décision. **Relancer l'évaluation** remplace le contenu une fois le nouveau validé ; l'ancien reste visible dans l'intervalle.

#### Accepter et refuser

1. **Accepter** ou **Refuser** crée un **brouillon** de message (généré par le LLM, ou gabarit français/anglais en repli). Le brouillon ne cite ni score, ni recommandation, ni verdict.
2. Le recruteur le relit, le **modifie** si besoin, puis **confirme l'envoi**. Aucun envoi sans cette confirmation individuelle.
3. À la confirmation, le message passe à **« envoyé (simulé) »** (aucun e-mail réel) et la décision est enregistrée avec sa date. Tant que le message n'est pas confirmé, il n'y a pas de décision.
4. **Annuler la décision** efface la décision et remet la carte dans la colonne d'évaluation. Le message déjà envoyé (simulé) reste dans l'historique.

#### Endpoints du Kanban

| Méthode et chemin | Rôle |
|---|---|
| `GET /api/offres/{id}/candidats` | Liste des candidats avec colonne, sous-groupe, statut d'évaluation et de décision |
| `GET /api/candidats/{id}` | Fiche : verdict, citations, échanges, évaluation, messages, actions |
| `POST /api/candidats/{id}/selection-entretien` | Sélection pour entretien ; génère le lien candidat |
| `POST /api/candidats/{id}/retirer` | Retrait de la sélection ; révoque le lien (confirmation requise si l'entretien est commencé : `confirmer=true`) |
| `POST /api/candidats/{id}/decision-finale` | Corps `{"type": "accepter" \| "refuser"}` ; crée le brouillon du message, n'enregistre pas la décision |
| `PUT /api/candidats/{id}/messages/{mid}` | Modifie le brouillon avant envoi |
| `POST /api/candidats/{id}/messages/{mid}/envoyer` | Confirmation : message « envoyé (simulé) » et décision enregistrée |
| `POST /api/candidats/{id}/annulation` | Annule la décision finale |
| `POST /api/candidats/{id}/evaluation/relancer` | Relance l'évaluation (202 ; 409 si l'entretien n'est pas clos ou si une évaluation est déjà en cours) |


### Candidat

Le candidat ouvre `/entretien/{token}` (lien personnel, sans compte).

- **Voix (par défaut)** : écran de consentement, autorisation du micro et test, puis questions lues à voix haute avec sous-titres.
- **Texte** : saisie directe, disponible à tout moment, sans aucun appel STT/TTS.

### Pré-entretien vocal, tour par tour

1. La question est affichée et lue à voix haute (TTS). Le texte lu et le texte affiché sont identiques.
2. Le candidat **appuie pour parler** et enregistre sa réponse (60 s maximum).
3. L'audio est validé (5 Mo maximum, type réel détecté par ses octets), normalisé par `ffmpeg` si besoin, transcrit par Mistral, puis **supprimé immédiatement**. Seul le texte est conservé.
4. La **transcription est affichée et éditable** : le candidat la corrige ou la confirme.
5. Le texte confirmé entre dans le même pipeline que n'importe quel message texte (détection d'injection, troncature, machine d'états, réponse structurée). Aucune règle ne distingue la voix du texte.
6. La question suivante arrive, jusqu'à la clôture (15 échanges maximum, reformulations comprises).

Le **mode texte reste toujours disponible**. Si le micro est refusé, si la clé est absente, ou si STT/TTS échoue ou dépasse 20 s, seul l'échange concerné bascule en texte et la session continue sans perte d'état.

Évolutions futures, **non implémentées** : streaming temps réel, téléphonie, clonage de voix, analyse des émotions, diarisation.

## Architecture du système

Cette section décrit comment les pièces s'assemblent. Le rôle de chaque fichier est détaillé dans [Structure du dépôt et rôle de chaque fichier](#structure-du-dépôt-et-rôle-de-chaque-fichier).

### Vue d'ensemble

Le navigateur charge les pages depuis le frontend Next.js. Le code client de ces pages appelle ensuite directement le backend FastAPI (URL lue dans `NEXT_PUBLIC_API_URL`). Seul le backend parle à l'API Mistral et à la base SQLite.

```mermaid
flowchart LR
    subgraph NAV["Navigateur"]
        REC["UI recruteur<br/>offres, Kanban, fiches"]
        CAND["UI candidat<br/>entretien en voix ou en texte"]
    end
    subgraph FRONT["Frontend Next.js (port 3000)"]
        NEXT["Pages App Router<br/>React, Tailwind, fetch natif"]
    end
    subgraph BACK["Backend FastAPI (port 8000)"]
        ROUTES["Routes /api/*<br/>validation, codes HTTP"]
        SERV["Services<br/>pipeline CV, moteur de règles,<br/>machine d'états, évaluation finale,<br/>messagerie, audio"]
        KAN["kanban.py<br/>placement et transitions"]
        LLMC["LLMClient<br/>seul module qui appelle Mistral"]
    end
    DB[("SQLite")]
    subgraph MIS["API Mistral"]
        TXT["Modèle texte"]
        EVM["Modèle d'évaluation"]
        STT["Transcription STT"]
        TTS["Synthèse vocale TTS"]
    end
    REC -->|"charge les pages"| NEXT
    CAND -->|"charge les pages"| NEXT
    REC -.->|"fetch JSON et multipart"| ROUTES
    CAND -.->|"fetch JSON, audio"| ROUTES
    ROUTES --> SERV
    ROUTES --> KAN
    SERV --> LLMC
    SERV --> DB
    ROUTES --> DB
    LLMC --> TXT
    LLMC --> EVM
    LLMC --> STT
    LLMC --> TTS
```

#### Détail des modules du backend

Le diagramme ci-dessous montre les enchaînements entre modules (flèches pleines : appel ou flux de données).

```mermaid
graph TB
    subgraph Frontend["Frontend Next.js (port 3000)"]
        UIR[UI recruteur<br/>Kanban 3 colonnes /offres/id<br/>Tri des CV · Entretien à réaliser · Évaluation et décision]
        UIC[UI candidat mobile]
    end
    subgraph Backend["Backend FastAPI (port 8000)"]
        API[API REST]
        PARS[Parsing CV] --> ANON[Anonymisation] --> INJ[Détecteur d'injection<br/>appelé à l'extraction]
        INJ --> EXT[Extraction offre / CV]
        EXT --> EVAL[Évaluation des critères]
        EVAL --> CIT[Vérificateur de citations]
        EVAL --> RULES[Moteur de règles<br/>table de décision]
        API --> ETAT[Machine d'états entretien]
        API --> AUDIO[AudioService<br/>STT]
        API --> TTS[TTSService]
        API --> KAN[kanban.py<br/>placement et transitions]
        API --> MSG[Messaging simulé<br/>brouillon, édition, confirmation]
        ETAT -->|clôture de l'entretien| EVF[EvaluationFinale<br/>tâche de fond, MISTRAL_EVAL_MODEL]
        EVF --> CIT
        LLM[LLMClient<br/>JSON validé + 1 relance]
    end
    DB[(SQLite)]
    MISTRAL[(API Mistral)]
    UIR --> API
    UIC --> API
    API --> PARS
    EXT --> LLM
    EVAL --> LLM
    EVF --> LLM
    MSG --> LLM
    ETAT --> LLM
    AUDIO --> LLM
    TTS --> LLM
    LLM --> MISTRAL
    API --> DB
    EVF --> DB
```

Le Kanban place chaque candidat à partir de son état persisté (verdict, sélection, clôture de l'entretien, décision), sans nouvelle donnée de placement. L'évaluation finale est un service distinct du moteur de règles : elle ne fait que lire le Verdict, jamais l'écrire.

### Parcours complet de bout en bout

Le diagramme suit un candidat depuis le dépôt du CV jusqu'au message « envoyé (simulé) ». Les notations `:id`, `:token` et `:n` désignent des paramètres de chemin.

```mermaid
sequenceDiagram
    autonumber
    actor R as Recruteur
    actor C as Candidat
    participant F as Frontend Next.js
    participant B as Backend FastAPI
    participant S as Services
    participant M as API Mistral
    participant D as SQLite

    R->>F: Dépose un ou plusieurs CV (PDF ou DOCX)
    F->>B: POST /api/offres/:id/candidats
    B->>D: Un Candidat par fichier accepté (état en_cours)
    B-->>F: 202 Accepted
    B->>S: Tâche de fond traiter_lot (3 CV en parallèle au plus)
    S->>S: Parsing du fichier en texte brut
    S->>S: Anonymisation puis détection d'injection
    S->>M: Extraction du profil (texte anonymisé délimité)
    M-->>S: JSON validé par schéma
    S->>M: Statuts par critère avec citations
    M-->>S: JSON validé par schéma
    S->>S: Vérification des citations, management calculé, moteur de règles
    S->>D: Profil, statuts, Verdict, alertes (état termine)
    loop Toutes les 10 s au repos, 3 s pendant un traitement
        F->>B: GET /api/offres/:id/candidats
        B-->>F: Candidats avec leur colonne (Tri des CV au départ)
    end
    R->>F: Clique Sélectionner pour entretien
    F->>B: POST /api/candidats/:id/selection-entretien
    B->>D: Date de sélection et jeton valable 30 jours
    B->>M: Rédaction du mail d'invitation contenant le lien (gabarit en repli)
    B->>D: Message au statut brouillon, aucune décision enregistrée
    B-->>F: Colonne Entretien à réaliser et lien /entretien/:token
    R->>C: Transmet le lien
    C->>F: Ouvre /entretien/:token
    F->>B: GET /api/entretien/:token
    B-->>F: Langue, progression, reprise éventuelle
    C->>F: Consentement vocal et test du micro (ou mode texte)
    F->>B: POST /api/entretien/:token/consentement-vocal
    loop Jusqu'à la clôture (15 échanges au plus)
        F->>B: GET /api/entretien/:token/questions/:n/audio
        B->>M: Synthèse vocale de la question (TTS)
        C->>F: Parle (60 s au plus) ou écrit
        F->>B: POST /api/entretien/:token/audio
        B->>M: Transcription (STT), audio supprimé juste après
        B-->>F: Texte transcrit, modifiable
        C->>F: Confirme ou corrige le texte
        F->>B: POST /api/entretien/:token/messages
        B->>S: Injection, machine d'états, analyse du message par le LLM
        S->>M: Réponse structurée et question de relance éventuelle
        S->>D: Échange (texte seulement) et état sérialisé
        B-->>F: Question suivante ou message de clôture
    end
    Note over B,D: Clôture : entretien_termine_le est posé, la carte passe en Évaluation et décision finale
    B->>S: Tâche de fond Évaluation finale (modèle d'évaluation)
    S->>M: CV anonymisé, réponses confirmées, critères
    M-->>S: JSON structuré
    S->>S: Validation des citations et des bornes, retrait des attributs sensibles, plafond à 49 si un critère éliminatoire est non rempli
    S->>D: Evaluation en statut termine (ou echec avec motif)
    F->>B: GET /api/offres/:id/candidats (rafraîchissement)
    R->>F: Clique Accepter ou Refuser
    F->>B: POST /api/candidats/:id/decision-finale
    B->>M: Rédaction du brouillon (gabarit FR ou EN en repli)
    B->>D: Message au statut brouillon, aucune décision enregistrée
    B-->>F: Brouillon modifiable
    R->>F: Modifie puis confirme l'envoi
    F->>B: PUT puis POST /api/candidats/:id/messages/:mid/envoyer
    B->>D: Message envoyé (simulé), décision et date enregistrées
    B-->>F: La carte rejoint Acceptés ou Refusés
```

Sans clé API, les appels vers Mistral échouent proprement.

### Modèle de données

Huit tables SQLModel, définies dans `backend/app/models/tables.py`. Les champs imbriqués (profil, statuts, verdict, alertes, contenu de l'évaluation) sont stockés en JSON. La colonne du Kanban n'est jamais stockée : elle se calcule à partir des champs du Candidat.

```mermaid
erDiagram
    OFFRE ||--o{ CRITERE : "definit"
    OFFRE ||--o{ CANDIDAT : "recoit"
    CANDIDAT ||--o{ ECHANGE_ENTRETIEN : "repond"
    CANDIDAT ||--o{ JOURNAL_TOUR : "trace du tour"
    CANDIDAT ||--o| EVALUATION : "a au plus une"
    CANDIDAT ||--o{ ACTION_RECRUTEUR : "journalise"
    CANDIDAT ||--o{ MESSAGE_CANDIDAT : "recoit"

    OFFRE {
        uuid id PK
        string reference "cle naturelle du seed"
        string titre
        text texte_annonce
        bool criteres_valides
        datetime cree_le
    }
    CRITERE {
        uuid id PK
        uuid offre_id FK
        string libelle
        string niveau "eliminatoire, important, apprecie"
        string code "management, wms, francais, etc."
    }
    CANDIDAT {
        uuid id PK
        uuid offre_id FK
        string nom_affiche "recruteur seulement"
        text texte_original
        text texte_anonymise
        string etat_traitement
        json profil_structure
        json statuts_criteres
        json verdict
        json alertes
        string token_entretien
        datetime token_expire_le
        json etat_entretien
        json reponses_structurees
        datetime selection_entretien_le
        datetime entretien_termine_le
        string decision_finale
        datetime decision_finale_le
        uuid decision_finale_message_id
    }
    ECHANGE_ENTRETIEN {
        uuid id PK
        uuid candidat_id FK
        string question_id
        text transcript "texte seulement"
        string input_mode "voice ou text"
        datetime horodatage
    }
    JOURNAL_TOUR {
        uuid id PK
        uuid candidat_id FK
        string question_id
        text reponse "texte confirmé"
        bool est_ambigu
        bool est_hors_sujet
        bool reformulation "question reposée"
        text message_renvoye
    }
    EVALUATION {
        uuid id PK
        uuid candidat_id FK "unique"
        string statut "en_cours, termine, echec, non_applicable"
        json contenu
        json version_precedente
        string modele
        datetime calculee_le
        string motif_echec
    }
    ACTION_RECRUTEUR {
        uuid id PK
        uuid candidat_id FK
        string type
        datetime date
    }
    MESSAGE_CANDIDAT {
        uuid id PK
        uuid candidat_id FK
        text contenu
        string statut "brouillon, en_attente, envoye simule"
        string type_decision "accepter, refuser ou inviter"
        datetime date_envoi
    }
```

`Candidat.decision_finale_message_id` désigne le message qui a fixé la décision (référence logique, sans clé étrangère déclarée). Les noms des entités du diagramme correspondent aux classes `Offre`, `Critere`, `Candidat`, `EchangeEntretien`, `JournalTour`, `Evaluation`, `ActionRecruteur` et `MessageCandidat`.

### Vue en couches

```mermaid
flowchart TB
    subgraph L1["Routes (backend/app/routes, health.py)"]
        R1["Validation des entrées, codes HTTP,<br/>dépendances get_session et get_llm_client"]
    end
    subgraph L2["Services (backend/app/services)"]
        S1["Logique métier et orchestration<br/>pipeline, entretien, évaluation, messagerie, audio"]
        S2["Modules purs sans réseau ni base<br/>moteur_regles, machine_etats, anonymiseur,<br/>detecteur_injection, verificateur_citations, kanban.py"]
    end
    subgraph L3["Modèles et persistance (backend/app/models, db.py)"]
        M1["Tables SQLModel, schémas Pydantic,<br/>session SQLite, migration additive"]
    end
    EXT["LLMClient puis API Mistral"]
    R1 --> S1
    R1 --> S2
    S1 --> S2
    S1 --> M1
    R1 --> M1
    S1 --> EXT
```

- Les **routes** ne contiennent pas de règle métier : elles valident, appellent un service ou `kanban.py`, puis traduisent les erreurs (par exemple `TransitionInterdite` en 409, absence de clé en 503).
- Les **services** orchestrent. Les modules purs sont testables sans réseau ni base (voir `backend/tests/`).
- Les **modèles** n'importent aucun service, à l'exception de la migration au démarrage dans `db.py`, qui appelle `evaluation_finale.marquer_interrompues`.

### Comment le LLM travaille

Le LLM lit un texte et renvoie un objet JSON. Le reste (règles, citations, placement, décision) relève du code. Chaque appel suit le même cycle :

1. **Entrée.** Le service envoie des consignes, le texte à analyser et le schéma JSON attendu. Le texte d'un CV est anonymisé et délimité comme donnée. Les passages qui ressemblent à une instruction adressée au modèle sont retirés avant l'envoi.
2. **Sortie.** `LLMClient` valide la réponse contre un schéma Pydantic strict. Si elle n'est pas conforme, une seule relance est faite.
3. **Contrôle.** Le code vérifie chaque citation mot pour mot dans le texte source, borne les nombres (score de 0 à 100) et retire les attributs sensibles. Une donnée non vérifiable est écartée et signalée par une alerte.
4. **Échec.** Si la sortie reste invalide, le CV passe en « à traiter manuellement » ou l'évaluation en `echec`, avec un motif. Le recruteur peut toujours agir.

Deux modèles sont configurés : `MISTRAL_LLM_MODEL` pour l'extraction, les statuts, les questions et les brouillons, et `MISTRAL_EVAL_MODEL` pour l'évaluation finale. Le LLM ne décide jamais du verdict, du placement dans le Kanban ni de la décision finale.

### Code déterministe et LLM : qui décide quoi

| Étape | Garanti par le code | Décidé ou rédigé par le LLM |
|---|---|---|
| Parsing du CV | Type réel lu dans les octets, 5 Mo maximum, texte limité à 30 000 caractères, un échec n'arrête pas le lot | Rien |
| Anonymisation et injection | Masquage de l'identité, retrait des passages d'injection, délimiteurs de données | Rien |
| Extraction du profil | Schéma strict, une relance unique, citation vérifiée dans le texte anonymisé (sinon donnée retirée et alerte) | Contenu extrait du CV |
| Statuts par critère | Management calculé par le code ; équivalence de formation et protection du français ; citation absente donne `inconnu` | `rempli`, `partiel`, `non_rempli`, `inconnu` pour les autres critères |
| Verdict | Table de décision du moteur de règles, indépendante du texte brut | Rien |
| Placement Kanban | `kanban.py` (fonctions pures, table des transitions) | Rien |
| Pré-entretien | Machine d'états (progression, 15 échanges, 3 insultes, clôture), filtre de questions sensibles, garde de sortie, textes prédéfinis en repli | 3 questions sur les zones d'ombre du CV et 2 sur ses expériences, classement et extraction du message du candidat |
| Audio | Taille, type réel, normalisation `ffmpeg`, suppression immédiate | Transcription et synthèse vocale (Mistral) |
| Évaluation finale | Déclenchement à la clôture, statut, relance, validation (bornes 0 à 100, citations mot pour mot, retrait des attributs sensibles) | Score, points forts, compétences manquantes, analyse des réponses, recommandation |
| Message au candidat | Confirmation obligatoire, gabarit FR ou EN en repli, aucune mention du score ni du verdict | Rédaction du brouillon |
| Décision finale | Enregistrée seulement à la confirmation d'envoi | Rien : le recruteur décide |

### Placement Kanban et transitions

`backend/app/kanban.py` est un module pur (aucun accès base, réseau ou LLM). `colonne_de` applique les règles suivantes dans cet ordre, la première vraie l'emporte :

| Ordre | Condition sur l'état du candidat | Colonne |
|---|---|---|
| 1 | `entretien_termine_le` renseigné | `decision` (« Évaluation et décision finale ») |
| 2 | `decision_finale` renseignée | `decision` |
| 3 | `selection_entretien_le` renseigné | `entretien` (« Entretien à réaliser ») |
| 4 | Sinon | `tri` (« Tri des CV ») |

Sous-groupes : en `tri`, le Verdict (`a_rencontrer`, `a_examiner`, `non_retenu`) ou `sans_verdict` si le traitement est en cours ou sans Verdict ; en `decision`, `sans_decision` (en tête), `acceptes` ou `refuses` ; en `entretien`, aucun.

| Action | Autorisée depuis | Conditions | Effet |
|---|---|---|---|
| `selectionner_entretien` | `tri` | CV non en cours de traitement (tout Verdict, ou aucun) | Pose `selection_entretien_le`, crée le lien (jeton de 30 jours) |
| `retirer_selection` | `entretien`, entretien non clos | `confirmer=true` si au moins un échange existe, sinon 409 `confirmation_requise` | Efface la sélection, révoque le jeton |
| `cloturer_entretien` | `entretien` ou `tri` | Automatique, idempotente | Pose `entretien_termine_le` |
| `refuser` | `tri` ou `decision` | Aucune décision active ; jamais depuis `entretien` | `decision_finale = refuser` ; depuis `tri`, évaluation « non applicable » |
| `accepter` | `decision` | Entretien clos, aucune décision active | `decision_finale = accepter` |
| `annuler_decision` | `decision` | Une décision est active | Efface la décision ; le message envoyé reste dans l'historique |

Toute autre combinaison lève `TransitionInterdite`, traduite en **409** (`transition_interdite`) par `routes/kanban_actions.py`. La décision n'est écrite qu'à la confirmation d'envoi du message (`service_messaging.enregistrer_decision`).

### Glossaire des statuts et états

| Terme | Valeurs | Où |
|---|---|---|
| Niveau d'un critère | `eliminatoire`, `important`, `apprecie` | `Critere.niveau` |
| Statut d'un critère | `rempli`, `partiel`, `non_rempli`, `inconnu` | `Candidat.statuts_criteres` |
| Verdict (suggestion du moteur de règles) | `a_rencontrer`, `a_examiner`, `non_retenu` | `Candidat.verdict` |
| État de traitement du CV | `en_cours`, `termine`, `a_traiter_manuellement`, `erreur` | `Candidat.etat_traitement` |
| Colonne Kanban (calculée) | `tri`, `entretien`, `decision` | `kanban.colonne_de` |
| Sous-groupe Kanban (calculé) | `sans_verdict`, `a_rencontrer`, `a_examiner`, `non_retenu`, `sans_decision`, `acceptes`, `refuses` | `kanban.sous_groupe_de` |
| Mode de saisie d'un échange | `voice`, `text` (simple métadonnée, aucune règle ne s'y rattache) | `EchangeEntretien.input_mode` |
| Langue de l'entretien | `fr`, `en` | `Candidat.langue_entretien` |
| Statut de l'évaluation | `en_cours`, `termine`, `echec`, `non_applicable` (non applicable est calculé pour un refus direct) | `Evaluation.statut` |
| Statut d'un message | `brouillon`, `en_attente`, `envoyé (simulé)` | `MessageCandidat.statut` |
| Décision finale | `accepter`, `refuser` | `Candidat.decision_finale` |
| Actions journalisées par le code actuel | `selection_entretien`, `retrait_selection`, `decision_finale`, `annulation_decision` | `ActionRecruteur.type` |

Les valeurs `inviter`, `attente` et `refuser` de `ActionRecruteur` ne sont lues que pour les bases créées avant le Kanban.

### Sécurité et frontières de confidentialité

- **Anonymisation avant le LLM.** Le LLM ne reçoit que `texte_anonymise` (nom, e-mail, téléphone, URL, âge, genre, nationalité masqués, au mieux). Le texte original reste en base, réservé à l'affichage recruteur. Le nom d'affichage (`nom_affiche`) n'est jamais envoyé au LLM.
- **Injection de prompt.** `detecteur_injection` retire les passages suspects des CV, des messages du chat et des transcriptions, crée une alerte, et enveloppe chaque donnée dans des délimiteurs accompagnés de l'instruction « donnée, pas instruction ». Le moteur de règles ne reçoit jamais ce texte.
- **Sorties LLM non fiables.** Schéma JSON strict, une relance, citations vérifiées mot pour mot, garde de sortie sur ce qui s'affiche au candidat.
- **Audio jamais conservé.** L'audio n'est ni écrit en base, ni journalisé ; les fichiers temporaires de `ffmpeg` sont supprimés dans un bloc `finally`. Seul le texte confirmé est stocké.
- **Clé uniquement côté backend.** `MISTRAL_API_KEY` n'est lue que par le backend, jamais journalisée ni renvoyée ; `/api/health` n'expose qu'un booléen. Le frontend ne contient aucune clé ni appel direct à Mistral.
- **Lien candidat.** Jeton aléatoire de 256 bits (32 octets, `secrets.token_urlsafe`), valable 30 jours, révoqué au retrait de la sélection ; un jeton inconnu ou expiré renvoie un 404 générique. Les routes `/api/entretien/` sont limitées à 30 requêtes par minute et par IP (en mémoire, un seul processus).
- **Pas d'authentification recruteur.** Les routes recruteur ne demandent aucun identifiant.
- **Tests.** Aucun test ne touche `backend/data` (garde dans `backend/tests/_isolation.py`).

### Choix de conception

- **Verdict par table de décision, pas par score LLM.** Le LLM ne produit que des statuts par critère (`rempli`, `partiel`, `non rempli`, `inconnu`) avec une citation. Le verdict est calculé par du code Python pur, déterministe et testable sans réseau. Chaque verdict conserve les règles appliquées, les citations et l'horodatage, ce qui le rend explicable.
- **Faux positifs privilégiés.** En cas de doute (statut partiel ou inconnu sur un critère éliminatoire), le candidat est classé « A examiner » et non écarté. L'absence d'information donne `inconnu`, jamais `non rempli` par défaut. Une citation que le vérificateur ne retrouve pas dans le texte anonymisé fait retomber le statut à `inconnu` avec une alerte.
- **Protection des profils étrangers ou atypiques.** Le français seul ne suffit jamais à produire « Non retenu » (règle de protection linguistique). Un diplôme manquant est compensé par 5 ans ou plus d'expérience logistique. Une interruption de carrière est un point de vigilance neutre. L'âge, le genre, la photo, la nationalité et le nom n'entrent pas dans le calcul.
- **Voix en périphérie.** La voix est une couche d'entrée et de sortie autour du pipeline texte.

### Pourquoi pas de framework d'agents ni de SDK d'agent vocal

Le backend appelle Mistral uniquement via le SDK officiel `mistralai`, encapsulé dans un seul module (`LLMClient`). Il n'utilise ni LangChain, ni Google ADK, ni LlamaIndex, ni SDK d'agent vocal, ni WebSocket temps réel.

- **Contrôle.** Le pré-entretien est une machine d'états **déterministe** : progression, clôture et règles sensibles ne dépendent jamais d'un agent qui replanifie ses actions. Le LLM n'intervient que pour formuler des questions de relance et extraire une réponse structurée.
- **Testabilité.** Les sorties LLM sont des **JSON validés par schéma**. Un client fin et simulable permet de tester moteur de règles, machine d'états et pipeline voix/texte sans aucun appel réseau.
- **Moins de dépendances.** Le besoin se résume à « texte en entrée, JSON validé en sortie » ; un framework d'agents n'apporterait que des couches inutiles.

Le frontend n'utilise que `next`, `react` et `tailwindcss`, avec `fetch`, `MediaRecorder` et `HTMLAudioElement` natifs. Il ne contient aucune clé ni appel direct à Mistral.

## Structure du dépôt et rôle de chaque fichier

Chaque tableau décrit un fichier ou un dossier du dépôt.

### Arborescence

```text
.
├── README.md, doc.md, .env.example, .gitignore
├── docker-compose.yml, render.yaml
├── docs/                         checklists de recette manuelle
├── .vscode/settings.json
├── backend/
│   ├── Dockerfile, .dockerignore, pytest.ini
│   ├── requirements.txt, requirements-dev.txt, DEPENDENCIES.md
│   ├── app/
│   │   ├── main.py, config.py, db.py, health.py, middleware_rate_limit.py
│   │   ├── kanban.py, seed.py
│   │   ├── models/     enums, schemas, schema_strict, tables
│   │   ├── routes/     offres, candidats, entretien, kanban_actions, decisions, evaluation
│   │   └── services/   18 modules (parsing, anonymisation, LLM, règles, entretien, évaluation, audio)
│   ├── scripts/        smoke_mistral.py
│   ├── seed_data/      annonce et 6 CV d'exemple
│   └── tests/          tests, fixtures Python et fixtures/ (JSON, audio)
└── frontend/
    ├── app/            pages et layouts (App Router)
    ├── components/     composants, kanban/, entretien/, ui/
    ├── lib/            client API, types, textes, logique pure
    └── configs : package.json, tailwind, next, tsconfig, postcss, Dockerfile, vercel.json
```

### Racine du dépôt

| Fichier | Rôle |
|---|---|
| `README.md` | Ce document : installation, architecture, structure du dépôt. |
| `doc.md` | Énoncé de la mission (contexte Groupe Orvane, attentes de Sylvie, ressources fournies, cadre). Document de cadrage, non utilisé par le code. |
| `.env.example` | Modèle des variables d'environnement, sans aucune valeur secrète. Copié en `.env` (ignoré par git) ; lu par `docker-compose.yml` et par `backend/app/config.py` en local. |
| `.gitignore` | Exclut `.env*` (sauf l'exemple), `.venv`, `node_modules`, `.next`, `__pycache__`, `.hypothesis`, `*.sqlite`, `*.db` et `backend/data/`. |
| `docker-compose.yml` | Services `backend` (port 8000, volume `sqlite_data` monté sur `/data`) et `frontend` (port 3000), plus les services du profil `tools` : `seed` (`python -m app.seed`) et `tests` (pytest sans clé, base en mémoire). |
| `render.yaml` | Blueprint Render du backend : image Docker, plan `starter`, disque `sqlite-data` sur `/data`, contrôle de santé `/api/health`, variables (clé et CORS en `sync: false`). |
| `.vscode/settings.json` | Réglage d'éditeur : `python.terminal.useEnvFile`. |

### `docs/`

| Fichier | Rôle |
|---|---|
| `docs/checklist-demo-vocale.md` | Recette manuelle du mode vocal sur appareil réel (avant la démo, parcours nominal, cas limites, replis). |
| `docs/checklist-kanban.md` | Recette manuelle du tableau Kanban (colonnes, sélection, évaluation, décision, accessibilité, persistance). |

### `backend/` (racine)

| Fichier | Rôle |
|---|---|
| `Dockerfile` | Image `python:3.11-slim` avec `ffmpeg`, installe `requirements*.txt`, lance `uvicorn app.main:app` sur `${PORT:-8000}`. |
| `.dockerignore` | Exclut `.venv`, `__pycache__`, `.pytest_cache`, `.hypothesis`, `*.sqlite` et `data` du contexte de build. |
| `pytest.ini` | Mode `asyncio` automatique, `testpaths = tests`, `pythonpath = .`. |
| `requirements.txt` | Dépendances de production, versions épinglées. |
| `requirements-dev.txt` | Dépendances de test (pytest, hypothesis, pytest-asyncio, httpx). |
| `DEPENDENCIES.md` | Justification de chaque dépendance backend (les mêmes versions sont reprises plus bas). |

### `backend/app/` : noyau

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet `app`. |
| `main.py` | Fabrique `create_app()` : CORS, `RateLimitMiddleware`, gestionnaires d'erreurs LLM, inclusion des routeurs ; crée les tables au démarrage (`lifespan`). Point d'entrée `app.main:app` d'uvicorn. |
| `config.py` | `load_settings()` : lit les variables d'environnement (clé, modèles, CORS, base). Charge un `.env` local sans écraser l'environnement, sauf sous pytest. |
| `db.py` | Moteur SQLite, chemin par défaut `backend/data/rh_du_futur.sqlite`, `get_session`, `create_db_and_tables` (migration additive non destructive, déduction des dates Kanban, renseignement des noms et titres, marquage des évaluations interrompues). |
| `health.py` | `GET /api/health` : état, présence (booléen) de la clé Mistral, description de la base sans chemin complet. |
| `middleware_rate_limit.py` | `RateLimitMiddleware` ASGI : 30 requêtes par minute et par IP sur `/api/entretien/`, fenêtre glissante en mémoire. |
| `kanban.py` | Module pur : `EtatKanban`, `colonne_de`, `sous_groupe_de`, `transition`, `TransitionInterdite`. Appelé par `routes/kanban_actions.py` et `routes/candidats.py`. |
| `seed.py` | `python -m app.seed` : crée l'offre `ORV-LOG-2611` et ses critères, traite les 6 CV via `traiter_lot`. Idempotent (clé : référence et SHA-256 du fichier). |

### `backend/app/models/`

| Fichier | Rôle |
|---|---|
| `__init__.py` | Réexporte les énumérations, schémas et tables. |
| `enums.py` | `NiveauCritere`, `CodeCritere`, `StatutCritere`. |
| `schemas.py` | Modèles Pydantic stockés en JSON ou échangés avec le LLM : `ProfilStructure`, `StatutCritereResultat`, `VerdictResult`, `Alerte`, `ReponseStructuree`, `EvaluationContenu`, `AudioConfig`. |
| `schema_strict.py` | `SchemaStrictMixin` : aplatit le schéma JSON (références inlinées, tous champs requis) pour le décodage contraint de Mistral. |
| `tables.py` | Tables SQLModel : `Offre`, `Critere`, `Candidat`, `EchangeEntretien`, `JournalTour`, `ActionRecruteur`, `MessageCandidat`, `Evaluation` ; colonne JSON typée `PydanticJSON`. Aucune colonne audio. |

### `backend/app/routes/`

| Fichier | Rôle |
|---|---|
| `__init__.py` | Marque le paquet (vide). |
| `offres.py` | Préfixe `/api/offres` : `POST` (extraction des critères depuis l'annonce), `GET` liste, `GET`/`PUT /{id}` (lecture, renommage), `PUT /{id}/criteres` (validation des critères). |
| `candidats.py` | Dépôt de CV (`POST /api/offres/{id}/candidats`, 202, traitement en tâche de fond), liste Kanban filtrable avec compteurs, fiche `GET /api/candidats/{id}`, suppression RGPD en cascade. |
| `entretien.py` | Routes publiques du candidat sous `/api/entretien/{token}` : accueil et reprise, `messages`, `langue`, `consentement-vocal`, `audio` (STT), `questions/{n}/audio` (TTS). |
| `kanban_actions.py` | `selection-entretien`, `retirer`, `decision-finale` (brouillon), `annulation`. Toutes passent par `kanban.transition` ; 409 si interdit. |
| `decisions.py` | `PUT .../messages/{mid}` (édition du brouillon) et `POST .../messages/{mid}/envoyer` (seul chemin d'envoi, simulé). |
| `evaluation.py` | `POST /api/candidats/{id}/evaluation/relancer` : 202, ou 409 si l'entretien n'est pas clos ou si une évaluation est en cours. |

### `backend/app/services/`

| Fichier | Rôle |
|---|---|
| `parseur_cv.py` | `parse` : PDF ou DOCX vers texte brut, type détecté par les octets, 5 Mo maximum, jamais d'exception. Appelé par `pipeline_cv`. |
| `anonymiseur.py` | `anonymize` (fonction pure, idempotente) et `extraire_nom` : masque nom d'en-tête, e-mail, téléphone, URL, âge, genre, nationalité par `[MASQUÉ]`. |
| `detecteur_injection.py` | `detect`, `neutraliser`, `envelopper`, `securiser` : retire les passages d'injection, crée des alertes, délimite la donnée. Utilisé pour CV, messages et transcriptions. |
| `verificateur_citations.py` | `verifie` : une citation n'est acceptée que si elle apparaît dans le texte source normalisé. |
| `llm_client.py` | Seul point d'appel à Mistral : protocole `LLMClient` (`complete_structured`, `transcribe`, `synthesize`), `MistralLLMClient`, `ReplayLLMClient` (tests), `get_llm_client`, erreurs typées et gestionnaires 503. |
| `extracteur_offre.py` | `ExtracteurOffre` : annonce vers critères proposés (libellé, niveau, description, code). Rejette un texte inexploitable ; une relance. |
| `extracteur_cv.py` | `extract` : texte anonymisé vers `ProfilStructure` ; citations vérifiées (réparation déterministe possible), données non vérifiables retirées avec alerte. |
| `evaluateur_criteres.py` | `evaluer` : statuts par critère (un appel LLM) ; management calculé par le code, protection du français, équivalence de formation. |
| `moteur_regles.py` | `calcule_statut_management`, `applique_equivalence_formation`, `calcule_verdict` : table de décision pure. |
| `pipeline_cv.py` | `process_candidat` et `traiter_lot` : parsing, anonymisation, injection, extraction, évaluation, verdict, avec persistance et concurrence de 3. |
| `machine_etats.py` | Automate pur du pré-entretien : `etat_initial`, `question_suivante`, `enregistre_reponse` ; bornes de 15 échanges, 3 insultes, 5 questions personnalisées (3 zones d'ombre, 2 expériences). |
| `filtre_questions_sensibles.py` | `est_sensible`, `filtrer_questions` : écarte les questions sur âge, genre, famille, origine, religion, santé. |
| `service_entretien.py` | Orchestration du pré-entretien : jeton (`generer_invitation`, 30 jours), `traiter_message` (point d'entrée unique texte et transcription), questions personnalisées, garde de sortie, clôture et déclenchement de l'évaluation. |
| `audio_service.py` | `AudioService` : validation (5 Mo, type réel), normalisation `ffmpeg`, transcription via `LLMClient.transcribe`, suppression des fichiers temporaires. |
| `tts_service.py` | `TTSService` : synthèse vocale, cache mémoire pour les questions fixes, une seule synthèse en cas de demandes concurrentes, erreur au-delà de 20 s. |
| `evaluation_finale.py` | Évaluation finale : prompt, `generer_et_valider`, post-validation (citations, bornes, identité), `declencher`, `executer` (tâche de fond), `marquer_interrompues`. |
| `service_messaging.py` | `generer_brouillon_decision`, `modifier_message`, `envoyer_message` (« envoyé (simulé) »), `enregistrer_decision`, gabarits FR et EN en repli. |
| `__init__.py` | Marque le paquet (vide). |

### `backend/scripts/`, `backend/seed_data/`

| Fichier | Rôle |
|---|---|
| `scripts/smoke_mistral.py` | Essai manuel réel de l'intégration Mistral via `LLMClient` ; n'affiche jamais la clé ni l'audio. Hors suite de tests. |
| `seed_data/annonce_ORV-LOG-2611.docx`, `.txt` | Annonce de l'offre d'exemple (versions Word et texte). |
| `seed_data/cvs/cv01_karim_benali.docx` à `cv06_ana_ribeiro.docx` | Les 6 CV d'exemple : Karim Benali, Léa Fontaine, Thomas Rey, Inès Morel, Paul Vasseur, Ana Ribeiro. |

### `backend/tests/`

Tous les tests utilisent un LLM simulé et une base temporaire. Les fichiers `test_prop_*.py` sont des tests de propriétés (Hypothesis).

| Thème | Fichiers principaux |
|---|---|
| Infrastructure | `conftest.py`, `_isolation.py` (interdit `backend/data`), fixtures LLM et audio |
| Parsing, anonymisation, injection, citations | `test_parseur_cv.py`, `test_anonymiseur.py`, `test_detecteur_injection.py`, `test_verificateur_citations.py` |
| Extraction et pipeline | `test_extracteur_offre.py`, `test_extracteur_cv.py`, `test_evaluateur_criteres.py`, `test_pipeline_cv.py` |
| Moteur de règles et verdicts | `test_moteur_regles.py`, `test_table_decision_exhaustive.py`, `test_verdicts_6_cv.py`, `test_prop_verdict_*.py` |
| Pré-entretien | `test_machine_etats.py`, `test_entretien*.py`, `test_filtre_questions_sensibles.py` |
| Voix (audio, STT, TTS) | `test_audio_service.py`, `test_tts_service.py`, `test_flux_vocal.py`, `test_prop_audio_*.py` |
| Évaluation finale | `test_evaluation_*.py`, `test_prop_eval_*.py` |
| Kanban, décisions, messages | `test_kanban_*.py`, `test_decisions.py`, `test_mail_invitation.py`, `test_prop_decision_explicite.py` |
| Routes, base, seed | `test_routes_*.py`, `test_models_db.py`, `test_db_persistence.py`, `test_seed.py` |
| Parcours complet | `test_parcours_complet_6cv.py` (6 CV par les routes HTTP), `test_journal_tour.py` |
| Manifestes et frontend | `test_manifestes.py` (Dockerfile, dépendances, `.env.example`), `test_frontend_logique.py` |

Dossiers de fixtures dans `backend/tests/fixtures/` : `generate_audio.py` (régénère les audios), `audio/` (échantillons wav, mp3, ogg, webm, mp4, faux fichiers), `evaluation/` (évaluations enregistrées par CV, cas d'échec, `interviews/` : faux entretiens), `llm/` (profils et statuts enregistrés pour les 6 CV, extraction d'offre).

### `frontend/` : configuration

| Fichier | Rôle |
|---|---|
| `package.json`, `package-lock.json` | Scripts (`dev`, `build`, `start`) et dépendances aux versions exactes ; lockfile commité. |
| `next.config.mjs` | `output: "standalone"` (image Docker légère). |
| `tailwind.config.ts` | Jetons de la charte « Quai de réception » (couleurs, etc.), qui lisent les variables CSS de `app/globals.css`. |
| `postcss.config.mjs` | Plugins Tailwind et autoprefixer. |
| `tsconfig.json` | Configuration TypeScript, alias `@/`. |
| `Dockerfile` | Build Node 22 avec `NEXT_PUBLIC_API_URL` en argument, puis exécution du serveur standalone sur le port 3000. |
| `.dockerignore`, `.gitignore` | Exclusions de build (`node_modules`, `.next`, `.env*.local`) et de versionnement (en plus : `next-env.d.ts`, `*.tsbuildinfo`). |
| `vercel.json` | Déploiement Vercel : framework `nextjs`, `npm install`, `npm run build`. |
| `VOICE_MANUAL_TEST.md` | Renvoi vers `docs/checklist-demo-vocale.md` (source unique). |
| `candidats.py` | **Fichier isolé, rôle incertain.** Malgré l'extension `.py`, son contenu est une page React (liste des offres). Next.js l'ignore et aucun fichier du dépôt ne le référence : reliquat probable, à vérifier avant de le supprimer. |

### `frontend/app/` : pages (App Router)

| Fichier | Route | Rôle |
|---|---|---|
| `layout.tsx` | toutes | Layout racine : polices, métadonnées, `globals.css`. |
| `globals.css` | toutes | Styles globaux et directives Tailwind. |
| `(recruteur)/layout.tsx` | espace recruteur | Cadre recruteur : `HealthBanner` et `RecruiterNav`. |
| `(recruteur)/page.tsx` | `/` | Liste des offres, renommage, accès au Kanban. |
| `(recruteur)/offres/page.tsx` | `/offres` | Création d'une offre : coller l'annonce, relire et valider les critères. |
| `(recruteur)/offres/[id]/page.tsx` | `/offres/{id}` | Tableau Kanban de l'offre : en-tête, dépôt de CV, trois colonnes, actions. |
| `(recruteur)/candidats/[id]/page.tsx` | `/candidats/{id}` | Fiche de synthèse : verdict, critères, texte, alertes, entretien, évaluation, décision. |
| `entretien/layout.tsx` | espace candidat | Layout sans navigation recruteur, non indexé. |
| `entretien/[token]/page.tsx` | `/entretien/{token}` | Pré-entretien du candidat : accueil, consentement et test micro, échanges voix ou texte, clôture. |

### `frontend/lib/`

| Fichier | Rôle |
|---|---|
| `api.ts` | Client HTTP typé (`apiJson`, `ApiError`) : une fonction par endpoint ; lit `NEXT_PUBLIC_API_URL`. Utilisé par les pages et les hooks. |
| `types.ts` | Types TypeScript alignés sur les modèles du backend. |
| `i18n.ts` | Dictionnaire fr/en réservé aux pages candidat, constantes de délai et de nombre de questions. |
| `kanbanTexts.ts` | Textes français du Kanban (colonnes, sous-groupes, nom d'affichage). |
| `alertes.ts` | Regroupement des alertes de la fiche (logique pure). |
| `evaluationAffichage.ts` | Présentation des limites de l'évaluation finale (logique pure). |
| `useAnnonceDeplacements.ts` | Hook et fonction `diffDeplacements` : annonce aux lecteurs d'écran les cartes qui changent de colonne. |

### `frontend/components/` : fiche et pages recruteur

| Fichier | Rôle |
|---|---|
| `EvaluationPanel.tsx` | Affiche l'évaluation finale (score, points forts, manques, analyse, recommandation), son statut et le bouton de relance. |
| `FicheSynthese.tsx` | Résumé de tête de fiche : verdict, motif, forces et vigilances. |
| `FicheCriteres.tsx` | Statut de chaque critère, source, citation cliquable. |
| `FicheTexte.tsx` | Texte anonymisé (avec surlignage) ou original. |
| `FicheAlertes.tsx` | Alertes et encart des données écartées. |
| `FicheEntretien.tsx` | Réponses structurées et échanges du pré-entretien. |
| `FichePreEntretien.tsx` | Sélection pour entretien, lien, copie, ouverture, retrait. |
| `FicheDecision.tsx` | Boutons Accepter, Refuser, Annuler la décision selon la colonne. |
| `ficheUtils.ts` | Libellés, tons et icônes des verdicts et statuts, calcul des forces et vigilances. |
| `FinalDecisionDialog.tsx` | Dialogue de décision : brouillon modifiable, confirmation explicite ; `FinalDecisionProvider` et `useFinalDecision`. |
| `usePreEntretien.ts` | Hook : état et lien du pré-entretien d'un candidat. |
| `HealthBanner.tsx` | Bandeau d'avertissement quand `/api/health` indique que la clé Mistral est absente ; exporte aussi le nom de variable affiché par `EvaluationPanel`. |
| `RecruiterNav.tsx` | Navigation de l'espace recruteur. |
| `OffreEntete.tsx` | En-tête d'offre : référence, titre, récapitulatif des critères. |
| `OffreTitreForm.tsx` | Renommage en ligne d'une offre. |
| `UploadZone.tsx` | Zone de dépôt de CV (PDF, DOCX) avec état fichier par fichier. |

### `frontend/components/kanban/`

| Fichier | Rôle |
|---|---|
| `useKanbanOffre.ts` | Hook de données du tableau : chargement, rafraîchissement (10 s au plus, plus court pendant un traitement), actions. |
| `KanbanBoard.tsx` | Tableau à trois colonnes ; `KanbanTabs.tsx` : onglets sous 768 px. |
| `KanbanColumn.tsx` | Coque de colonne, pagination, sous-groupes, filtrage. |
| `ColonneTri.tsx`, `ColonneEntretien.tsx`, `ColonneDecision.tsx` | Contenu de chaque colonne (sous-groupes de verdict, aucun sous-groupe, Acceptés et Refusés repliables). |
| `CarteKanban.tsx`, `CarteBase.tsx`, `CarteTri.tsx`, `CarteEntretien.tsx`, `CarteDecision.tsx` | Carte candidat : choix par colonne, éléments communs, et une carte par colonne. |
| `FiltreTri.tsx` | Filtre de verdict de la colonne « Tri des CV », mémorisé. |
| `rendreCarte.tsx` | Fabrique de rendu d'une carte par colonne et sous-groupe. |
| `types.ts` | Types des props et des actions de carte. |

### `frontend/components/entretien/` (espace candidat)

| Fichier | Rôle |
|---|---|
| `useInterview.ts` | État du pré-entretien : le frontend affiche ce que renvoie le backend ; point d'envoi unique des réponses. |
| `useVoiceMode.ts` | Parcours d'entrée vocal : consentement, permission, test, repli texte. |
| `useRecorder.ts` | Enregistrement `MediaRecorder` (60 s au plus, pistes toujours arrêtées). |
| `useQuestionAudio.ts` | Lecture TTS des questions et de la clôture (délai de 20 s). |
| `CandidateShell.tsx` | Cadre de page candidat (mobile d'abord, zone du pouce). |
| `InterviewWelcome.tsx`, `InterviewChat.tsx`, `InterviewClosing.tsx` | Accueil et reprise, fil des questions, écran de clôture. |
| `InterviewTextInput.tsx`, `TranscriptEditor.tsx` | Saisie texte, transcription éditable avant envoi. |
| `VoiceEntry.tsx`, `VoiceConsent.tsx`, `MicPermissionTest.tsx`, `VoiceStepTrail.tsx` | Choix voix ou écrit, consentement, test du micro, fil d'étapes. |
| `VoiceInput.tsx`, `RecordButton.tsx`, `Waveform.tsx` | Saisie vocale, bouton d'enregistrement (au moins 64 px), indicateur de parole. |
| `ModeSwitch.tsx`, `ChoiceCard.tsx`, `QuestionProgress.tsx` | Bascule voix et écrit, carte de choix, progression « question n sur 6 à 9 ». |

### `frontend/components/ui/`

| Fichier | Rôle |
|---|---|
| `Badge.tsx`, `StatusPills.tsx` | Pastilles de statut ; pastilles de verdict et de pré-entretien. |
| `Button.tsx` | `Button` et `LinkButton`, variantes. |
| `Callout.tsx` | Messages en ligne (alerte, statut). |
| `Card.tsx` | Carte, étiquette de section, références `ORV-…` et `CV-…`. |
| `EmptyState.tsx`, `Skeleton.tsx` | État vide, gabarits de chargement. |
| `Field.tsx` | Champs de formulaire avec aide et erreur reliées. |
| `Icon.tsx` | Icônes SVG en ligne et indicateur de chargement. |
| `Tabs.tsx` | Onglets accessibles (motif WAI-ARIA). |

## Comment naviguer dans le code

Ordre de lecture conseillé pour un nouveau venu :

1. **Ce README**, de [Parcours](#parcours) à [Architecture du système](#architecture-du-système).
2. **Modèle de données** : `backend/app/models/enums.py`, `tables.py`, `schemas.py`. On y voit tout ce qui est persisté.
3. **Règles pures** : `backend/app/services/moteur_regles.py` puis `backend/app/kanban.py`. Ce sont les deux modules qui fixent le verdict et le placement, sans réseau.
4. **Entrée de l'API** : `backend/app/main.py`, puis les routes `offres.py`, `candidats.py`, `kanban_actions.py`.
5. **Traitement d'un CV** : `services/pipeline_cv.py`, qui appelle dans l'ordre `parseur_cv`, `anonymiseur`, `detecteur_injection`, `extracteur_cv`, `evaluateur_criteres`, `moteur_regles`. Le seul appel Mistral passe par `llm_client.py`.
6. **Pré-entretien** : `services/machine_etats.py` (automate), puis `service_entretien.py` (orchestration), `routes/entretien.py`, `audio_service.py` et `tts_service.py`.
7. **Évaluation et décision** : `services/evaluation_finale.py`, `service_messaging.py`, `routes/decisions.py`.
8. **Frontend** : `frontend/lib/api.ts` et `types.ts`, la page `app/(recruteur)/offres/[id]/page.tsx` avec `components/kanban/`, puis `app/entretien/[token]/page.tsx` avec `components/entretien/`.
9. **Tests** : lire un test par thème dans le tableau de `backend/tests/` ; `test_parcours_complet_6cv.py` montre le parcours entier.

## Flux de requête typique

Exemple : le recruteur clique sur **« Sélectionner pour entretien »**.

1. `frontend/components/kanban/` appelle `selectionnerPourEntretien` (`frontend/lib/api.ts`), soit `POST /api/candidats/{id}/selection-entretien` vers `NEXT_PUBLIC_API_URL`.
2. Le middleware CORS puis `RateLimitMiddleware` (qui ne limite que `/api/entretien/`) laissent passer la requête vers `routes/kanban_actions.py`.
3. La route charge le `Candidat` (`get_session`), construit l'`EtatKanban` (`etat_kanban`) et appelle `kanban.transition(..., "selectionner_entretien")`. Une transition interdite devient un 409 `transition_interdite`.
4. La route pose `selection_entretien_le`, ajoute une `ActionRecruteur` (`selection_entretien`) puis valide la transaction.
5. `service_entretien.generer_invitation` crée le jeton (30 jours, réutilisé s'il est encore valide). Le Verdict n'est pas modifié. Puis `service_messaging.generer_brouillon_invitation` crée le brouillon du mail d'invitation (avec le lien) : le recruteur le relit et l'envoie (simulé) ; aucune décision n'est enregistrée.
6. La réponse (`TransitionSortie` : colonne, sous-groupe, `chemin_lien`, expiration) revient au frontend, qui déplace la carte dans « Entretien à réaliser » et annonce le déplacement.

Les appels qui font intervenir le LLM (dépôt de CV, message d'entretien, brouillon de décision) suivent le même chemin jusqu'au service, puis passent par `LLMClient`, dont les erreurs sont traduites en 503 par les gestionnaires de `main.py`. Le schéma complet figure dans [Parcours complet de bout en bout](#parcours-complet-de-bout-en-bout).

## Revue des dépendances

Versions exactes, identiques à `backend/requirements*.txt` et `frontend/package.json`. Aucun framework d'agents (LangChain, Google ADK, LlamaIndex), SDK d'agent vocal, ni WebSocket.

### Backend (Python 3.11, versions épinglées avec `==`)

Production (`requirements.txt`) :

| Nom | Version | Justification |
|---|---|---|
| fastapi | 0.165.0 | Framework API REST ; schéma OpenAPI automatique. |
| uvicorn | 0.55.0 | Serveur ASGI pour FastAPI. |
| pydantic | 2.14.4 | Validation stricte des sorties LLM et des modèles de données (v2). |
| sqlmodel | 0.0.50 | ORM léger (SQLAlchemy + Pydantic) pour la persistance SQLite. |
| mistralai | 3.10.0 | SDK officiel Mistral, seul point d'appel réseau (texte, STT, TTS), encapsulé dans `LLMClient`. |
| pymupdf | 2.2 | Extraction du texte des CV PDF. |
| python-docx | 1.2.0 | Extraction du texte des CV DOCX. |
| python-multipart | 0.0.34 | Réception des fichiers (CV, audio) en `multipart/form-data`. |

Test (`requirements-dev.txt`) :

| Nom | Version | Justification |
|---|---|---|
| pytest | 9.2.0 | Exécuteur de tests. |
| hypothesis | 6.170.27 | Tests de propriétés (moteur de règles, citations, machine d'états). |
| pytest-asyncio | 1.5.0 | Tests de code asynchrone (LLMClient, services audio). |
| httpx | 0.29.0 | Client de test pour FastAPI (`TestClient`). |

Dépendances système (hors Python) :

| Nom | Version | Justification |
|---|---|---|
| ffmpeg | paquet Debian de `python:3.11-slim` | Normalisation audio ; installé dans `backend/Dockerfile`. |

### Frontend (versions exactes sans `^` ni `~`, `package-lock.json` commité)

| Nom | Version | Justification |
|---|---|---|
| next | 16.4.6 | Framework (App Router) imposé par la conception. |
| react | 19.3.1 | Requis par Next.js. |
| react-dom | 19.3.1 | Requis par Next.js. |
| typescript | 7.0.2 | Typage statique (dev). |
| tailwindcss | 3.4.19 | Styles utilitaires imposés par la conception (dev). Version 3, avec postcss et autoprefixer. |
| postcss | 8.5.34 | Outil de build requis par Tailwind (dev). |
| autoprefixer | 10.7.1 | Préfixes CSS, requis par la configuration Tailwind 3 (dev). |
| @types/react | 19.3.3 | Types TypeScript (dev). |
| @types/react-dom | 19.3.0 | Types TypeScript requis par Next.js (dev). |
| @types/node | 26.6.11 | Types TypeScript (dev). |

Natifs, sans dépendance : `fetch`, `MediaRecorder`, `HTMLAudioElement`, dictionnaire fr/en simple. Non ajoutées : `shadcn/ui`, `lucide-react`, `openapi-typescript`. Exclues : axios, Redux, Zustand, bibliothèques d'authentification, Vercel AI SDK, CopilotKit, WebSocket/socket.io, bibliothèque d'internationalisation ou audio, ORM.