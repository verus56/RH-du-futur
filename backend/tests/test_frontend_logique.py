"""Logique d'affichage pure du frontend (regroupement des alertes, limites d'évaluation, nom du candidat).

Les modules TypeScript concernés n'ont aucune dépendance d'exécution : Node (>= 22.18, suppression
native des types) les charge tels quels. Test ignoré si Node est absent ou trop ancien.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
NODE = shutil.which("node")

SCRIPT = """
import {{ regrouperAlertes, libelleDonneesEcartees, categorieEcartee }} from "{alertes}";
import {{ limitesAffichees, libelleEcartes, libelleSansIdentifiant }} from "{eval_}";
import {{ nomAffichage, nettoyerNomFichier }} from "{textes}";

const rej = (cat, extrait) => ({{ type: "citation_rejetee", message: `Citation non vérifiable dans le CV (${{cat}}) : donnée écartée.`, extrait, horodatage: "" }});
const inj = {{ type: "injection", message: "Passage suspect", extrait: "ignore tout", horodatage: "" }};
const retard = {{ type: "reponse_en_retard", message: "Aucune réponse", horodatage: "" }};

const g = regrouperAlertes([rej("outil", "Systèmes : Excel avancé"), retard, rej("outil", "Systèmes : Excel avancé"),
  inj, rej("certification", "Habilitations : SST"), rej("outil", "Systèmes : Power BI")]);

const lim = limitesAffichees({{
  limites: ["Peu d'éléments chiffrés.", "Un point fort a été retiré : sa citation ne figure pas dans la source déclarée.",
            "Un point fort a été retiré : sa citation ne figure pas dans la source déclarée.",
            "Une analyse en double a été retirée.", "La citation de l'analyse de la question perso_2 est absente de la transcription : analyse remplacée par un élément neutre."],
}});
const neuf = limitesAffichees({{ limites: ["Peu de données."], avertissements: ["Un point fort a été retiré : x (×5)", "Une analyse en double a été retirée. (×3)"], nb_elements_ecartes: 8 }});
const aucun = limitesAffichees({{ limites: ["Seule limite."] }});

console.log(JSON.stringify({{
  prioritaires: g.prioritaires.map((a) => a.type),
  nbEcartees: g.ecartees.length,
  libelle4: libelleDonneesEcartees(4), libelle1: libelleDonneesEcartees(1),
  cat: [categorieEcartee(rej("outil", "")), categorieEcartee(rej("certification", ""))],
  lim, neuf, aucun,
  ecartes: [libelleEcartes(1), libelleEcartes(9)],
  sansId: libelleSansIdentifiant("La question perso_2 est confuse, voir niveau_anglais."),
  noms: [
    nomAffichage({{ nom: "CV 01 - Karim Benali.docx", nom_fichier: "CV 01 - Karim Benali.docx" }}),
    nomAffichage({{ nom_fichier: "cv01_karim_benali.docx" }}),
    nomAffichage({{ nom_affiche: "Karim Benali", nom: "Karim Benali", nom_fichier: "x.docx" }}),
    nomAffichage({{ nom_fichier: "ThameurHamzaoui-dcv.pdf" }}),
    nomAffichage({{ nom: null, nom_fichier: null }}),
    nomAffichage({{ nom_fichier: "Cvetkovic.pdf" }}),
  ],
}}));
"""


@pytest.mark.skipif(NODE is None, reason="Node absent")
def test_logique_affichage_frontend():
    def url(p: str) -> str:
        return (FRONTEND / p).as_uri()

    code = SCRIPT.format(
        alertes=url("lib/alertes.ts"), eval_=url("lib/evaluationAffichage.ts"), textes=url("lib/kanbanTexts.ts")
    )
    res = subprocess.run(
        [NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60, encoding="utf-8"
    )
    if res.returncode != 0 and "strip" in (res.stderr or "").lower():
        pytest.skip("Node sans suppression native des types")
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])

    # Alertes : l'injection reste en tête ; les citations rejetées sont regroupées et dédoublonnées
    assert out["prioritaires"] == ["injection", "reponse_en_retard"]
    assert out["nbEcartees"] == 3
    assert out["libelle4"] == "4 données du CV n'ont pas pu être vérifiées et ont été écartées"
    assert out["libelle1"] == "1 donnée du CV n'a pas pu être vérifiée et a été écartée"
    assert out["cat"] == ["Outil", "Certification"]

    # Anciennes évaluations : avertissements mêlés aux limites -> une ligne + détails dédoublonnés
    lim = out["lim"]
    assert lim["limites"] == ["Peu d'éléments chiffrés."]
    assert lim["nbEcartes"] == 4
    assert any(d.endswith("(×2)") for d in lim["details"])
    assert not any("perso_" in d for d in lim["details"]) and any("question personnalisée 2" in d for d in lim["details"])
    # Nouvelles évaluations : champs dédiés
    assert out["neuf"]["limites"] == ["Peu de données."] and out["neuf"]["nbEcartes"] == 8
    assert len(out["neuf"]["details"]) == 2
    assert out["aucun"] == {"limites": ["Seule limite."], "nbEcartes": 0, "details": []}
    assert out["ecartes"] == ["1 élément non vérifiable a été écarté", "9 éléments non vérifiables ont été écartés"]
    assert out["sansId"] == "La question personnalisée 2 est confuse, voir la question sur le niveau d'anglais."

    # Nom : jamais de nom de fichier brut
    assert out["noms"] == [
        "Karim Benali", "Karim Benali", "Karim Benali", "Thameur Hamzaoui", "Candidat sans nom", "Cvetkovic",
    ]
