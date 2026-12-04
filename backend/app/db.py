"""Configuration SQLite / SQLModel et création des tables au démarrage."""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime, timezone
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app import models  # noqa: F401  (enregistre les tables dans SQLModel.metadata)
from app.config import load_settings

logger = logging.getLogger(__name__)

# Emplacement stable, déduit de l'emplacement du paquet `app` (jamais du répertoire courant) :
# <repo>/backend/data/rh_du_futur.sqlite. Lancer uvicorn ou le seed depuis la racine du dépôt
# ou depuis backend/ utilise donc le même fichier.
BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "rh_du_futur.sqlite"
# Ancien emplacement par défaut (relatif au répertoire courant, lancé depuis backend/)
LEGACY_DB_PATH = BACKEND_DIR / "rh_du_futur.sqlite"

DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

_engine: Engine | None = None


def resolve_default_database_url() -> str:
    """URL SQLite par défaut (aucun DATABASE_URL explicite).

    Règle : fichier stable ``backend/data/rh_du_futur.sqlite`` ; si l'ancien fichier
    ``backend/rh_du_futur.sqlite`` existe et que le nouveau n'existe pas, il est déplacé
    (données conservées). En cas d'échec du déplacement, l'ancien fichier reste utilisé.
    Ne supprime jamais de données.
    """
    if not DEFAULT_DB_PATH.exists() and LEGACY_DB_PATH.is_file():
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            shutil.move(str(LEGACY_DB_PATH), str(DEFAULT_DB_PATH))
            logger.info("Base existante déplacée vers %s", DEFAULT_DB_PATH)
        except OSError:
            logger.warning("Déplacement impossible, utilisation de %s", LEGACY_DB_PATH)
            return f"sqlite:///{LEGACY_DB_PATH.as_posix()}"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_DATABASE_URL


def make_engine(database_url: str | None = None) -> Engine:
    url = database_url or load_settings().database_url or resolve_default_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


def describe_database(engine: Engine) -> dict[str, object]:
    """Description sans fuite de chemin complet : nom du fichier seulement."""
    url = engine.url
    backend = url.get_backend_name()
    path = url.database if backend == "sqlite" else None
    persistent = bool(path) and path != ":memory:"
    info: dict[str, object] = {"backend": backend, "persistent": persistent}
    if persistent and path:
        info["path_basename"] = Path(path).name
    return info

def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine()
    return _engine


def set_engine(engine: Engine | None) -> None:
    global _engine
    _engine = engine


def create_db_and_tables(engine: Engine | None = None) -> None:
    """Crée les tables manquantes et ajoute les colonnes manquantes. Ne supprime rien."""
    eng = engine or get_engine()
    info = describe_database(eng)
    logger.info(
        "Base de données : %s, fichier %s (persistante : %s)",
        info["backend"],
        eng.url.database if info["persistent"] else "mémoire",
        info["persistent"],
    )
    SQLModel.metadata.create_all(eng)
    ajoutees = _ajouter_colonnes_manquantes(eng)
    try:
        _deduire_dates_kanban(eng, ajoutees)
    except Exception:  # noqa: BLE001 - ne doit jamais empêcher le démarrage
        logger.warning("Déduction des dates Kanban impossible.", exc_info=True)
    try:
        renseigner_titres_manquants(eng)
    except Exception:  # noqa: BLE001 - ne doit jamais empêcher le démarrage
        logger.warning("Renseignement des titres d'offres impossible.", exc_info=True)
    try:
        renseigner_noms_manquants(eng)
    except Exception:  # noqa: BLE001 - ne doit jamais empêcher le démarrage
        logger.warning("Renseignement des noms de candidats impossible.", exc_info=True)
    try:
        normaliser_statuts_evaluation(eng)
    except Exception:  # noqa: BLE001 - ne doit jamais empêcher le démarrage
        logger.warning("Normalisation des statuts d'évaluation impossible.", exc_info=True)
    try:
        from app.services.evaluation_finale import marquer_interrompues

        marquer_interrompues(eng)
    except Exception:  # noqa: BLE001 - ne doit jamais empêcher le démarrage
        logger.warning("Marquage des évaluations interrompues impossible.", exc_info=True)


STATUTS_EVALUATION_ANCIENS = {"terminé": "termine", "échec": "echec"}


def normaliser_statut_evaluation(valeur: str | None) -> str | None:
    """Lecture tolérante : convertit un ancien statut accentué en valeur ASCII."""
    return STATUTS_EVALUATION_ANCIENS.get(valeur, valeur) if valeur else valeur


def normaliser_statuts_evaluation(engine: Engine) -> int:
    """Réécrit en ASCII les statuts d'évaluation accentués hérités. Idempotent."""
    from sqlalchemy import inspect, text

    if not inspect(engine).has_table("evaluation"):
        return 0
    n = 0
    with engine.begin() as conn:
        for ancien, nouveau in STATUTS_EVALUATION_ANCIENS.items():
            n += conn.execute(
                text("UPDATE evaluation SET statut = :n WHERE statut = :a"), {"n": nouveau, "a": ancien}
            ).rowcount
    return n


def renseigner_noms_manquants(engine: Engine) -> int:
    """Remplit ``Candidat.nom_affiche`` (NULL) depuis ``texte_original``. Idempotent.

    Un nom déjà renseigné n'est jamais modifié ; sans nom détecté, la valeur reste NULL.
    """
    from sqlmodel import select

    from app.models.tables import Candidat
    from app.services.anonymiseur import extraire_nom

    n = 0
    with Session(engine) as s:
        for c in s.exec(select(Candidat).where(Candidat.nom_affiche.is_(None))).all():  # type: ignore[union-attr]
            nom = extraire_nom(c.texte_original)
            if nom:
                c.nom_affiche = nom
                s.add(c)
                n += 1
        if n:
            s.commit()
            logger.info("Nom renseigné pour %d candidat(s).", n)
    return n


def renseigner_titres_manquants(engine: Engine) -> int:
    """Remplit ``Offre.titre`` (et ``reference`` si libre) des offres au titre vide.

    Dérivation déterministe depuis ``texte_annonce`` ; un titre non vide n'est jamais modifié.
    Retourne le nombre d'offres mises à jour. Idempotent.
    """
    from sqlmodel import select

    from app.models.tables import Offre
    from app.services.extracteur_offre import deriver_reference, deriver_titre

    n = 0
    with Session(engine) as s:
        offres = s.exec(select(Offre)).all()
        prises = {o.reference for o in offres if o.reference}
        for o in offres:
            if (o.titre or "").strip():
                continue
            titre = deriver_titre(o.texte_annonce)
            if not titre:
                continue
            o.titre = titre
            ref = deriver_reference(o.texte_annonce)
            if not o.reference and ref and ref not in prises:
                o.reference = ref
                prises.add(ref)
            s.add(o)
            n += 1
        if n:
            s.commit()
            logger.info("Titre d'offre renseigné pour %d offre(s).", n)
    return n


def _valeur_par_defaut(colonne: Any) -> Any:
    """Valeur de remplissage d'une colonne NOT NULL ajoutée sur des lignes existantes."""
    defaut = getattr(colonne.default, "arg", None)
    if defaut is not None and not callable(defaut):
        return defaut
    try:
        python_type = getattr(colonne.type, "impl", colonne.type).python_type
    except (NotImplementedError, AttributeError):
        python_type = None
    if python_type is bool:
        return False
    if python_type is datetime:
        return datetime.now(timezone.utc)
    if python_type in (int, float):
        return 0
    if python_type is str:
        return ""
    return []  # colonnes JSON typées « liste »


def _ajouter_colonnes_manquantes(engine: Engine) -> set[tuple[str, str]]:
    """Migration additive et idempotente : ajoute toute colonne du modèle absente de la table.

    Les colonnes NOT NULL sont ajoutées nullable puis remplies avec une valeur par défaut,
    car SQLite refuse ``ADD COLUMN ... NOT NULL`` sans valeur par défaut. Les index du modèle
    portant sur une colonne ajoutée sont créés. Aucune donnée n'est modifiée ni supprimée.
    """
    from sqlalchemy import inspect, update

    insp = inspect(engine)
    ajoutees: set[tuple[str, str]] = set()
    with engine.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existantes = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existantes:
                    continue
                type_sql = col.type.compile(dialect=engine.dialect)
                conn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {type_sql}'
                )
                ajoutees.add((table.name, col.name))
                logger.info("Colonne ajoutée : %s.%s", table.name, col.name)
                if not col.nullable and not col.primary_key:
                    conn.execute(update(table).where(col.is_(None)).values({col.name: _valeur_par_defaut(col)}))
                for index in table.indexes:
                    if col.name in {c.name for c in index.columns}:
                        index.create(conn, checkfirst=True)
    return ajoutees


def _horodatage(valeur: Any) -> datetime | None:
    """Convertit une valeur lue en SQL brut (texte ISO ou datetime) en datetime."""
    if valeur is None or isinstance(valeur, datetime):
        return valeur
    try:
        return datetime.fromisoformat(str(valeur))
    except ValueError:
        return None


def _deduire_dates_kanban(engine: Engine, ajoutees: set[tuple[str, str]] | None = None) -> None:
    """Renseigne les dates Kanban des lignes existantes. Idempotent, additif, ne supprime rien.

    N'écrit que là où la valeur est NULL.

    - ``entretien_termine_le`` : si ``etat_entretien.clos`` est vrai, date du dernier échange
      enregistré, sinon date de traitement ou de dépôt (un entretien clos est terminé).
    - ``selection_entretien_le`` : déduite de la dernière action ``inviter`` ; à défaut, un
      jeton d'entretien existant prouve une invitation (date : traitement ou dépôt du CV).
      Les Candidats ayant déjà une action Kanban (``selection_entretien`` ou
      ``retrait_selection``) sont ignorés : leur sélection est gérée par le Recruteur et un
      retrait ne doit pas être annulé.
    """
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    if not insp.has_table("candidat"):
        return
    cols = {c["name"] for c in insp.get_columns("candidat")}
    if not {"selection_entretien_le", "entretien_termine_le"} <= cols:
        return
    avec_actions = insp.has_table("actionrecruteur")
    avec_echanges = insp.has_table("echangeentretien")
    with engine.begin() as conn:
        lignes = conn.execute(
            text(
                "SELECT id, token_entretien, etat_entretien, traite_le, depose_le, "
                "selection_entretien_le, entretien_termine_le FROM candidat "
                "WHERE selection_entretien_le IS NULL OR entretien_termine_le IS NULL"
            )
        ).all()
        for cid, token, etat, traite_le, depose_le, sel, fin in lignes:
            repli = _horodatage(traite_le) or _horodatage(depose_le)
            if sel is None:
                derniere = None
                gere = False
                if avec_actions:
                    derniere = conn.execute(
                        text(
                            "SELECT MAX(date) FROM actionrecruteur "
                            "WHERE candidat_id = :c AND type = 'inviter'"
                        ),
                        {"c": cid},
                    ).scalar()
                    gere = bool(
                        conn.execute(
                            text(
                                "SELECT COUNT(*) FROM actionrecruteur WHERE candidat_id = :c "
                                "AND type IN ('selection_entretien', 'retrait_selection')"
                            ),
                            {"c": cid},
                        ).scalar()
                    )
                date_sel = _horodatage(derniere) or (repli if token else None)
                if date_sel is not None and not gere:
                    conn.execute(
                        text("UPDATE candidat SET selection_entretien_le = :d WHERE id = :c"),
                        {"d": date_sel.isoformat(sep=" "), "c": cid},
                    )
            if fin is None:
                if isinstance(etat, str):
                    try:
                        etat = json.loads(etat)
                    except ValueError:
                        etat = None
                if isinstance(etat, dict) and etat.get("clos") is True:
                    dernier = None
                    if avec_echanges:
                        dernier = conn.execute(
                            text(
                                "SELECT MAX(horodatage) FROM echangeentretien WHERE candidat_id = :c"
                            ),
                            {"c": cid},
                        ).scalar()
                    date_fin = _horodatage(dernier) or repli
                    if date_fin is not None:
                        conn.execute(
                            text("UPDATE candidat SET entretien_termine_le = :d WHERE id = :c"),
                            {"d": date_fin.isoformat(sep=" "), "c": cid},
                        )

def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
