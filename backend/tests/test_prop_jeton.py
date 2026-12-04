# Feature: rh-du-futur-recrutement, Property 13: Entropie et unicité du jeton du Lien_Candidat
"""Property 13 : jeton du Lien_Candidat (>= 128 bits, URL-safe, unique, expiration 30 jours,
404 générique identique pour inconnu / expiré / malformé).

**Validates: Requirements 10.1**
"""

import base64
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.db import get_session
from app.main import create_app
from app.models.tables import Candidat, Offre
from app.services import service_entretien as svc
from app.services.llm_client import get_llm_client

URL_SAFE = re.compile(r"^[A-Za-z0-9_-]+$")
SETTINGS = settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
DETAIL_404 = {"detail": "Lien invalide ou expiré."}


def _decode(token: str) -> bytes:
    return base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _candidats(session: Session, n: int) -> list[Candidat]:
    offre = Offre(texte_annonce="x", criteres_valides=True)
    session.add(offre)
    session.commit()
    cs = [Candidat(offre_id=offre.id, texte_anonymise="cv", etat_traitement="termine")
          for _ in range(n)]
    session.add_all(cs)
    session.commit()
    return cs


@given(st.integers(min_value=0, max_value=10**6))
@SETTINGS
def test_jeton_au_moins_128_bits_et_url_safe(_):
    jeton = svc.generer_jeton()
    assert URL_SAFE.match(jeton)
    assert len(_decode(jeton)) >= 16  # >= 128 bits
    assert len(_decode(jeton)) == 32  # ici 256 bits


def test_jetons_uniques_sur_1000_generations():
    assert len({svc.generer_jeton() for _ in range(1000)}) == 1000


def test_jetons_uniques_pour_1000_candidats_differents():
    engine = _engine()
    with Session(engine) as s:
        cs = _candidats(s, 1000)
        jetons = [svc.generer_invitation(s, c).token_entretien for c in cs]
    assert len(set(jetons)) == 1000
    assert all(len(_decode(j)) >= 16 for j in jetons)


@given(
    delta=st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=29, hours=23)),
)
@SETTINGS
def test_jeton_valide_reutilise_et_expiration_exactement_30_jours(delta):
    engine = _engine()
    t0 = datetime(2025, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as s:
        c = _candidats(s, 1)[0]
        premier = svc.generer_invitation(s, c, maintenant=t0).token_entretien
        assert _aware(c.token_expire_le) == t0 + timedelta(days=30)
        # encore valide : même jeton, même expiration
        assert svc.generer_invitation(s, c, maintenant=t0 + delta).token_entretien == premier
        assert _aware(c.token_expire_le) == t0 + timedelta(days=30)
        assert svc.candidat_par_jeton(s, premier, maintenant=t0 + delta) is not None


@given(apres=st.timedeltas(min_value=timedelta(0), max_value=timedelta(days=365)))
@SETTINGS
def test_jeton_expire_est_remplace(apres):
    engine = _engine()
    t0 = datetime(2025, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as s:
        c = _candidats(s, 1)[0]
        ancien = svc.generer_invitation(s, c, maintenant=t0).token_entretien
        t1 = t0 + timedelta(days=30) + apres  # expiré (borne incluse)
        assert svc.candidat_par_jeton(s, ancien, maintenant=t1) is None
        nouveau = svc.generer_invitation(s, c, maintenant=t1).token_entretien
        assert nouveau != ancien
        assert _aware(c.token_expire_le) == t1 + timedelta(days=30)
        assert svc.candidat_par_jeton(s, ancien, maintenant=t1) is None
        assert svc.candidat_par_jeton(s, nouveau, maintenant=t1) is not None


def test_404_identique_inconnu_expire_malforme():
    engine = _engine()
    with Session(engine) as s:
        c = _candidats(s, 1)[0]
        expire = svc.generer_jeton()
        c.token_entretien = expire
        c.token_expire_le = datetime.now(timezone.utc) - timedelta(seconds=1)
        s.add(c)
        s.commit()

    def _session():
        with Session(engine) as s:
            yield s

    def nouveau_client() -> TestClient:
        # Nouvelle app = nouveau compteur de débit (30 req/min/IP, exigence 16.6).
        app = create_app()
        app.dependency_overrides[get_session] = _session
        app.dependency_overrides[get_llm_client] = lambda: None
        return TestClient(app)

    @given(
        st.one_of(
            st.just(expire),
            st.builds(svc.generer_jeton),
            st.text(alphabet="abcdefXYZ0189_-", min_size=1, max_size=300),
            st.just("x" * 201),
            st.just("%20"),
            st.builds(lambda: str(uuid.uuid4())),
        )
    )
    @SETTINGS
    def verifie(token):
        http = nouveau_client()
        r = http.get(f"/api/entretien/{token}")
        r2 = http.post(f"/api/entretien/{token}/messages", json={"message": "a"})
        for rep in (r, r2):
            assert rep.status_code == 404
            assert rep.json() == DETAIL_404

    verifie()
