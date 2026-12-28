"""Exemple « Ventes », fondé sur les sources de démonstration. Il montre ce que l'interface permet de faire."""

from .EDA import Recette
from .selections import TableChoisie

SELECTION = {
    "boutique": [
        TableChoisie(nom="clients", colonnes=["id", "email", "ville", "modifie_le"], masquer=["email"], curseur="modifie_le"),
        TableChoisie(nom="produits", colonnes=["id", "sku", "nom", "categorie", "prix", "modifie_le"], curseur="modifie_le"),
        TableChoisie(nom="commandes", colonnes=["id", "client_id", "statut", "creee_le", "modifie_le"], curseur="modifie_le"),
        TableChoisie(nom="lignes_commande", colonnes=["id", "commande_id", "produit_id", "quantite", "prix_unitaire"], curseur="id"),
    ],
    "magasin": [
        TableChoisie(nom="porteurs_carte", colonnes=["num_carte", "mail", "localite"], masquer=["mail"]),
        TableChoisie(nom="articles", colonnes=["code", "designation"]),
        TableChoisie(nom="tickets", colonnes=["id", "date_vente", "num_carte", "code_article", "qte", "total_centimes"], curseur="id"),
    ],
    "objectifs": [TableChoisie(nom="objectifs", colonnes=["mois", "objectif"])],
}

RECETTES = [
    Recette(
        nom="clients",
        colonnes=[{"nom": "client", "type": "texte"}, {"nom": "ville", "type": "texte"}],
        cle=["client"],
        origines=[
            {"table": "boutique/clients", "valeurs": [{"colonne": "boutique/clients/email"}, {"colonne": "boutique/clients/ville"}]},
            {"table": "magasin/porteurs_carte", "valeurs": [{"colonne": "magasin/porteurs_carte/mail"}, {"colonne": "magasin/porteurs_carte/localite"}]},
        ],
    ),
    Recette(
        nom="produits",
        colonnes=[{"nom": "reference", "type": "texte"}, {"nom": "nom", "type": "texte"}, {"nom": "categorie", "type": "texte"}],
        cle=["reference"],
        origines=[
            {
                "table": "boutique/produits",
                "valeurs": [{"colonne": "boutique/produits/sku", "traitement": "code"}, {"colonne": "boutique/produits/nom"}, {"colonne": "boutique/produits/categorie"}],
            },
            {"table": "magasin/articles", "valeurs": [{"colonne": "magasin/articles/code", "traitement": "code"}, {"colonne": "magasin/articles/designation"}, {}]},
        ],
    ),
    Recette(
        nom="ventes",
        colonnes=[
            {"nom": "jour", "type": "date"}, {"nom": "canal", "type": "texte"}, {"nom": "client", "type": "texte"},
            {"nom": "reference", "type": "texte"}, {"nom": "quantite", "type": "nombre"}, {"nom": "montant", "type": "nombre"},
        ],
        origines=[
            {
                "table": "boutique/lignes_commande",
                "jointures": [
                    {"table": "boutique/commandes", "gauche": "boutique/lignes_commande/commande_id", "droite": "id"},
                    {"table": "boutique/produits", "gauche": "boutique/lignes_commande/produit_id", "droite": "id"},
                    {"table": "boutique/clients", "gauche": "boutique/commandes/client_id", "droite": "id"},
                ],
                "filtres": [{"colonne": "boutique/commandes/statut", "operateur": "different", "valeur": "annulee"}],
                "valeurs": [
                    {"colonne": "boutique/commandes/creee_le"}, {"constante": "Boutique en ligne"}, {"colonne": "boutique/clients/email"},
                    {"colonne": "boutique/produits/sku", "traitement": "code"}, {"colonne": "boutique/lignes_commande/quantite"},
                    {"colonne": "boutique/lignes_commande/quantite", "calcul": "*", "par": "boutique/lignes_commande/prix_unitaire"},
                ],
            },
            {
                "table": "magasin/tickets",
                "jointures": [{"table": "magasin/porteurs_carte", "gauche": "magasin/tickets/num_carte", "droite": "num_carte"}],
                "valeurs": [
                    {"colonne": "magasin/tickets/date_vente"}, {"constante": "Magasins"}, {"colonne": "magasin/porteurs_carte/mail"},
                    {"colonne": "magasin/tickets/code_article", "traitement": "code"}, {"colonne": "magasin/tickets/qte"},
                    {"colonne": "magasin/tickets/total_centimes", "calcul": "/", "par_nombre": 100},
                ],
            },
        ],
    ),
    Recette(
        nom="ventes_par_mois",
        niveau="gold",
        colonnes=[
            {"nom": "mois", "type": "date", "periode": "mois"}, {"nom": "canal", "type": "texte"}, {"nom": "ventes", "type": "nombre", "agregat": "nombre"},
            {"nom": "clients", "type": "nombre", "agregat": "distinct"}, {"nom": "montant", "type": "nombre", "agregat": "somme"},
        ],
        origines=[{
            "table": "silver/ventes",
            "valeurs": [{"colonne": "silver/ventes/jour"}, {"colonne": "silver/ventes/canal"}, {}, {"colonne": "silver/ventes/client"}, {"colonne": "silver/ventes/montant"}],
        }],
    ),
    Recette(
        nom="ventes_par_produit",
        niveau="gold",
        colonnes=[
            {"nom": "categorie", "type": "texte"}, {"nom": "produit", "type": "texte"},
            {"nom": "quantite", "type": "nombre", "agregat": "somme"}, {"nom": "montant", "type": "nombre", "agregat": "somme"},
        ],
        origines=[{
            "table": "silver/ventes",
            "jointures": [{"table": "silver/produits", "gauche": "silver/ventes/reference", "droite": "reference"}],
            "valeurs": [
                {"colonne": "silver/produits/categorie"}, {"colonne": "silver/produits/nom"},
                {"colonne": "silver/ventes/quantite"}, {"colonne": "silver/ventes/montant"},
            ],
        }],
    ),
]
