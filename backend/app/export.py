"""Rapports pour d'autres logiciels : présentation PowerPoint, classeur Excel, fichier CSV et liens pour Power BI.

Les graphiques de PowerPoint et d'Excel sont de vrais graphiques, modifiables, et non des images.
"""

import base64
import io
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.chart import AreaChart, BarChart, DoughnutChart, LineChart, RadarChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.series import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from sqlalchemy import Connection, select

from . import exploration, metiers
from .config import ConfigError, ouvrir_espace

ENCRE = ["24508f", "c89a3a", "7f9fc9", "a4683c", "a3aebb", "4d7a74", "14243a"]  # six séries, puis le fond du titre
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
MAX_EXCEL = 200_000  # lignes d'une table exportée vers Excel


@dataclass
class Rapport:
    titre: str
    fiche: str
    mesure: str
    total: float | None  # vide quand additionner n'a pas de sens
    forme: str
    libelles: list[str]
    series: list[tuple[str, list[float]]]


def lire_couleurs(texte: str) -> list[str]:
    couleurs = texte.lower().split(",") if texte else ENCRE
    if len(couleurs) != 7 or not all(re.fullmatch(r"[0-9a-f]{6}", c) for c in couleurs):
        raise ConfigError("Couleurs invalides.")
    return couleurs


def _mois(libelle: str) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{2})", libelle)
    return f"{MOIS[int(m[2]) - 1]} {m[1]}" if m else libelle


def rassembler(formes: dict[str, str], dwh: Connection) -> list[Rapport]:
    """Les rapports de la structure, avec la forme affichée à l'écran (choisie par l'interface d'après les données)."""
    resultat = []
    for r in metiers.lister_rapports(dwh):
        g = exploration.graphique(r["nom"], r["axe"], r["mesure"], r["serie"], dwh)
        mesure = r["mesure"].replace("_", " ")
        forme = formes.get(r["nom"])
        resultat.append(Rapport(
            r["titre"], r["fiche"], mesure, g["total"] if r["total"] else None, forme if forme in exploration.FORMES else "barres",
            [_mois(l) if g["par_mois"] else l for l in g["libelles"]], [(s["nom"] or mesure, s["valeurs"]) for s in g["series"]],
        ))
    if not resultat:
        raise ConfigError("Aucun rapport n'est encore construit. Préparez-les dans « Mes rapports ».")
    return resultat


def _nombre(valeur: float) -> str:
    texte = f"{valeur:,.2f}".rstrip("0").rstrip(".") if valeur % 1 else f"{valeur:,.0f}"
    return texte.replace(",", "\u202f").replace(".", ",")


def _positif(r: Rapport) -> bool:
    return all(v >= 0 for _, valeurs in r.series for v in valeurs)


# --- PowerPoint -----------------------------------------------------------------------------------

FORMES_PPT = {
    "barres": XL_CHART_TYPE.COLUMN_CLUSTERED, "barres_horizontales": XL_CHART_TYPE.BAR_CLUSTERED, "barres_empilees": XL_CHART_TYPE.COLUMN_STACKED,
    "barres_groupees": XL_CHART_TYPE.COLUMN_CLUSTERED, "courbe": XL_CHART_TYPE.LINE_MARKERS, "aires": XL_CHART_TYPE.AREA_STACKED,
    "secteurs": XL_CHART_TYPE.DOUGHNUT, "radar": XL_CHART_TYPE.RADAR_FILLED,
}
SOMBRE, GRIS, FILET = RGBColor(0x26, 0x26, 0x2B), RGBColor(0x66, 0x66, 0x70), RGBColor(0xDD, 0xDD, 0xE2)


def _texte(diapo, x, y, l, h, texte, taille, couleur=SOMBRE, gras=False, aligne=PP_ALIGN.LEFT, ancre=MSO_ANCHOR.TOP):
    cadre = diapo.shapes.add_textbox(Inches(x), Inches(y), Inches(l), Inches(h)).text_frame
    cadre.word_wrap, cadre.vertical_anchor = True, ancre
    cadre.margin_left = cadre.margin_right = 0
    p = cadre.paragraphs[0]
    p.alignment = aligne
    r = p.add_run()
    r.text, r.font.size, r.font.bold, r.font.name = texte, Pt(taille), gras, "Calibri"
    r.font.color.rgb = couleur


def _graphique_ppt(diapo, r: Rapport, couleurs: list[RGBColor]) -> None:
    donnees = CategoryChartData()
    donnees.categories = r.libelles
    for nom, valeurs in r.series:
        donnees.add_series(nom, valeurs)
    g = diapo.shapes.add_chart(FORMES_PPT[r.forme], Inches(0.7), Inches(1.75), Inches(11.93), Inches(5.0), donnees).chart
    g.font.size, g.font.name, g.font.color.rgb = Pt(13), "Calibri", GRIS
    g.has_title = False
    plusieurs = len(r.series) > 1
    g.has_legend = plusieurs or r.forme == "secteurs"
    if g.has_legend:
        g.legend.position = XL_LEGEND_POSITION.RIGHT if r.forme == "secteurs" else XL_LEGEND_POSITION.BOTTOM
        g.legend.include_in_layout = False
    trace = g.plots[0]
    if r.forme == "secteurs":
        for i in range(len(r.libelles)):
            point = trace.series[0].points[i].format.fill
            point.solid()
            point.fore_color.rgb = couleurs[i % 6]
        trace.has_data_labels = True
        e = trace.data_labels
        e.show_percentage, e.show_value, e.number_format, e.number_format_is_linked = True, False, "0%", False
        e.font.size, e.font.bold, e.font.color.rgb = Pt(13), True, RGBColor(0xFF, 0xFF, 0xFF)
        return
    for i, serie in enumerate(trace.series):
        if r.forme == "courbe":
            serie.smooth = False
            serie.format.line.color.rgb, serie.format.line.width = couleurs[i % 6], Pt(2.5)
            serie.marker.format.fill.solid()
            serie.marker.format.fill.fore_color.rgb = couleurs[i % 6]
            serie.marker.format.line.color.rgb = couleurs[i % 6]
        else:
            serie.format.fill.solid()
            serie.format.fill.fore_color.rgb = couleurs[i % 6]
    if r.forme.startswith("barres"):
        trace.gap_width = 60
        trace.vary_by_categories = False
        # Peu de barres : la valeur est écrite dessus, l'axe devient inutile.
        if not plusieurs and len(r.libelles) <= 12:
            trace.has_data_labels = True
            trace.data_labels.number_format, trace.data_labels.number_format_is_linked = "#,##0.##" if any(v % 1 for v in r.series[0][1]) else "#,##0", False
            trace.data_labels.font.size = Pt(12)
    if _positif(r):
        g.value_axis.minimum_scale = 0  # un axe coupé exagère les écarts
    if r.forme != "radar":
        g.value_axis.major_gridlines.format.line.color.rgb = FILET
        g.value_axis.format.line.fill.background()
        g.category_axis.format.line.color.rgb = FILET
        g.category_axis.has_major_gridlines = False
        if r.forme == "barres_horizontales":
            g.category_axis.reverse_order = True
        if trace.has_data_labels or r.forme == "barres_horizontales":
            g.value_axis.visible = g.value_axis.has_major_gridlines = False
    g.value_axis.tick_labels.number_format, g.value_axis.tick_labels.number_format_is_linked = "#,##0", False


def _tableau_ppt(diapo, r: Rapport, couleur: RGBColor) -> None:
    lignes = list(zip(r.libelles, *(v for _, v in r.series)))[:14]
    t = diapo.shapes.add_table(len(lignes) + 1, 1 + len(r.series), Inches(0.7), Inches(1.8), Inches(11.93), Inches(0.34 * (len(lignes) + 1))).table
    for i, ligne in enumerate([("", *(n for n, _ in r.series)), *lignes]):
        for j, valeur in enumerate(ligne):
            case = t.cell(i, j)
            case.text = valeur if isinstance(valeur, str) else _nombre(valeur)
            case.fill.solid()
            case.fill.fore_color.rgb = couleur if i == 0 else RGBColor(0xFF, 0xFF, 0xFF) if i % 2 else RGBColor(0xF5, 0xF5, 0xF7)
            p = case.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if j else PP_ALIGN.LEFT
            p.font.size, p.font.name, p.font.bold = Pt(14), "Calibri", i == 0
            p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if i == 0 else SOMBRE


def powerpoint(structure: dict, sous_titre: str, rapports: list[Rapport], couleurs: list[str]) -> bytes:
    rvb = [RGBColor.from_string(c.upper()) for c in couleurs]
    fond, blanc = rvb[6], RGBColor(0xFF, 0xFF, 0xFF)
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.core_properties.author, p.core_properties.title = structure["nom"], f"Rapports, {structure['nom']}"
    titre_seul = p.slide_layouts[5]

    def diapo(titre: str, y: float, taille: int, couleur, hauteur: float):
        d = p.slides.add_slide(titre_seul)
        t = d.shapes.title  # vrai titre : il sert au plan et aux lecteurs d'écran
        t.left, t.top, t.width, t.height = Inches(0.7), Inches(y), Inches(11.93), Inches(hauteur)
        cadre = t.text_frame
        cadre.text, cadre.word_wrap, cadre.vertical_anchor = titre, True, MSO_ANCHOR.BOTTOM
        cadre.margin_left = 0
        ligne = cadre.paragraphs[0]
        ligne.alignment = PP_ALIGN.LEFT
        ligne.font.size, ligne.font.bold, ligne.font.name, ligne.font.color.rgb = Pt(taille), True, "Calibri", couleur
        return d

    d = diapo(structure["nom"], 2.5, 44, blanc, 1.5)
    d.background.fill.solid()
    d.background.fill.fore_color.rgb = fond
    if structure.get("logo"):
        image = base64.b64decode(structure["logo"].partition(",")[2])
        if not image.startswith(b"RIFF"):  # PowerPoint n'accepte pas le WebP
            socle = d.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.7), Inches(0.7), Inches(1.3), Inches(1.3))
            socle.fill.solid()
            socle.fill.fore_color.rgb = blanc
            socle.line.fill.background()
            photo = d.shapes.add_picture(io.BytesIO(image), 0, 0)
            echelle = Inches(1.1) / max(photo.width, photo.height)
            photo.width, photo.height = int(photo.width * echelle), int(photo.height * echelle)
            photo.left, photo.top = Inches(1.35) - photo.width // 2, Inches(1.35) - photo.height // 2
    _texte(d, 0.7, 4.15, 11.9, 1.2, sous_titre, 20, RGBColor(0xDD, 0xDD, 0xE4))

    for n, r in enumerate(rapports, 2):
        d = diapo(r.titre, 0.35, 30, SOMBRE, 0.75)
        if r.total is not None and r.forme != "chiffre":
            _texte(d, 0.7, 1.1, 11.9, 0.5, f"Total {r.mesure} : {_nombre(r.total)}", 16, GRIS)
        if not r.libelles:
            _texte(d, 0.7, 3, 11.9, 1, "Aucune ligne ne correspond à ce rapport.", 18, GRIS)
        elif r.forme == "chiffre":
            _texte(d, 0.7, 2.3, 11.93, 2, _nombre(r.total if r.total is not None else r.series[0][1][0]), 88, rvb[0], True, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
            _texte(d, 0.7, 4.4, 11.93, 0.6, r.libelles[0] if len(r.libelles) == 1 else r.mesure, 20, GRIS, aligne=PP_ALIGN.CENTER)
        elif r.forme == "tableau":
            _tableau_ppt(d, r, rvb[0])
        else:
            _graphique_ppt(d, r, rvb)
        _texte(d, 0.7, 6.95, 9, 0.35, structure["nom"], 11, GRIS)
        _texte(d, 11.6, 6.95, 1.03, 0.35, str(n), 11, GRIS, aligne=PP_ALIGN.RIGHT)
    sortie = io.BytesIO()
    p.save(sortie)
    return sortie.getvalue()


# --- Excel ----------------------------------------------------------------------------------------


def _ecrire(cellule, valeur) -> None:
    cellule.value = valeur
    if isinstance(valeur, str):
        cellule.data_type = "s"  # un texte qui commence par « = » ne doit jamais devenir une formule


def _graphique_excel(r: Rapport, feuille, debut: int, couleurs: list[str]):
    genres = {"courbe": LineChart, "aires": AreaChart, "secteurs": DoughnutChart, "radar": RadarChart}
    if r.forme in ("chiffre", "tableau") or not r.libelles:
        return None
    g = genres.get(r.forme, BarChart)()
    fin, colonnes = debut + len(r.libelles), len(r.series)
    g.add_data(Reference(feuille, min_col=2, max_col=1 + colonnes, min_row=debut, max_row=fin), titles_from_data=True)
    g.set_categories(Reference(feuille, min_col=1, min_row=debut + 1, max_row=fin))
    g.width, g.height, g.style = 24, 12, 2
    if r.forme == "secteurs":
        g.holeSize = 55
        for i in range(len(r.libelles)):
            point = DataPoint(idx=i)
            point.graphicalProperties.solidFill = couleurs[i % 6]
            g.series[0].dPt.append(point)
        return g
    if colonnes == 1:
        g.legend = None
    for i, serie in enumerate(g.series):
        if r.forme == "courbe":
            serie.graphicalProperties.line.solidFill, serie.graphicalProperties.line.width, serie.smooth = couleurs[i % 6], 28000, False
        else:
            serie.graphicalProperties.solidFill = couleurs[i % 6]
    if isinstance(g, BarChart):
        g.type, g.gapWidth = "bar" if r.forme == "barres_horizontales" else "col", 60
        if r.forme == "barres_empilees":
            g.grouping, g.overlap = "stacked", 100
        if r.forme == "barres_horizontales":
            g.x_axis.scaling.orientation = "maxMin"
    if r.forme == "aires":
        g.grouping = "stacked"
    # Sans ces lignes, les versions récentes d'Excel cachent les axes.
    g.x_axis.delete = g.y_axis.delete = False
    g.y_axis.number_format = "#,##0"
    if _positif(r):
        g.y_axis.scaling.min = 0  # un axe coupé exagère les écarts
    g.y_axis.majorGridlines = ChartLines(spPr=GraphicalProperties(ln=LineProperties(solidFill="DDDDE2")))
    return g


def excel(structure: dict, sous_titre: str, rapports: list[Rapport], couleurs: list[str]) -> bytes:
    classeur = openpyxl.Workbook()
    sommaire = classeur.active
    sommaire.title = "Sommaire"
    entete, blanc = PatternFill("solid", fgColor=couleurs[0].upper()), Font(name="Calibri", bold=True, color="FFFFFF")
    _ecrire(sommaire["A1"], structure["nom"])
    sommaire["A1"].font = Font(name="Calibri", bold=True, size=18)
    _ecrire(sommaire["A2"], sous_titre)
    for i, titre in enumerate(("Rapport", "Mesure", "Total"), 1):
        c = sommaire.cell(4, i, titre)
        c.fill, c.font = entete, blanc
    noms: set[str] = set()
    for ligne, r in enumerate(rapports, 5):
        nom = base = re.sub(r"[\[\]:*?/\\']", " ", r.titre)[:31].strip()
        n = 2
        while nom.lower() in noms:
            nom, n = f"{base[:27]} {n}", n + 1
        noms.add(nom.lower())
        f = classeur.create_sheet(nom)
        _ecrire(f["A1"], r.titre)
        f["A1"].font = Font(name="Calibri", bold=True, size=16)
        for j, texte in enumerate((r.fiche, *(s for s, _ in r.series)), 1):
            c = f.cell(3, j)
            _ecrire(c, texte)
            c.fill, c.font = entete, blanc
            c.alignment = Alignment(horizontal="right" if j > 1 else "left")
        for i, valeurs in enumerate(zip(r.libelles, *(v for _, v in r.series)), 4):
            for j, valeur in enumerate(valeurs, 1):
                c = f.cell(i, j)
                _ecrire(c, valeur)
                if j > 1:
                    c.number_format = "#,##0.##" if valeur % 1 else "#,##0"
        f.column_dimensions["A"].width = min(45, max([len(r.fiche), *map(len, r.libelles)], default=10) + 3)
        for j in range(2, 2 + len(r.series)):
            f.column_dimensions[get_column_letter(j)].width = 18
        f.freeze_panes = "A4"
        # À l'impression : une page en largeur, en paysage.
        f.page_setup.orientation, f.page_setup.paperSize = "landscape", f.PAPERSIZE_A4
        f.page_setup.fitToWidth, f.page_setup.fitToHeight, f.sheet_properties.pageSetUpPr = 1, 0, PageSetupProperties(fitToPage=True)
        if g := _graphique_excel(r, f, 3, couleurs):
            f.add_chart(g, f"{get_column_letter(3 + len(r.series))}3")
        c = sommaire.cell(ligne, 1)
        _ecrire(c, r.titre)
        c.hyperlink, c.font = f"#'{nom}'!A1", Font(name="Calibri", underline="single", color=couleurs[0].upper())
        _ecrire(sommaire.cell(ligne, 2), r.mesure)
        if r.total is not None:
            sommaire.cell(ligne, 3, r.total).number_format = "#,##0"
    for colonne, largeur in (("A", 42), ("B", 24), ("C", 20)):
        sommaire.column_dimensions[colonne].width = largeur
    sortie = io.BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


# --- Tables entières ------------------------------------------------------------------------------


def _requete(nom: str, dwh: Connection, niveaux: tuple[str, ...]):
    table, recette = exploration._trouver(nom, dwh)
    if recette.niveau not in niveaux:
        raise ConfigError("Ce lien ne donne pas accès à cette table.")
    return table, dwh.execute(select(table).order_by(*table.c), execution_options={"stream_results": True, "yield_per": 2000})


def table_excel(nom: str, dwh: Connection) -> bytes:
    table, lignes = _requete(nom, dwh, ("silver", "gold"))
    classeur = openpyxl.Workbook(write_only=True)
    f = classeur.create_sheet(nom[:31])
    f.freeze_panes = "A2"
    for i in range(1, len(table.c) + 1):
        f.column_dimensions[get_column_letter(i)].width = 20

    def case(valeur, gras=False):
        c = WriteOnlyCell(f, value=None)
        _ecrire(c, float(valeur) if isinstance(valeur, Decimal) else valeur)
        if gras:
            c.font = Font(bold=True)
        if isinstance(valeur, date):
            c.number_format = "dd/mm/yyyy"
        return c

    f.append([case(c.name, True) for c in table.c])
    for n, ligne in enumerate(lignes, 1):
        if n > MAX_EXCEL:
            raise ConfigError(f"Cette table dépasse {MAX_EXCEL:,} lignes. Exportez-la en CSV, ou utilisez un lien Power BI.".replace(",", " ", 1))
        f.append([case(v) for v in ligne])
    sortie = io.BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


def _csv(valeur, separateur: str, decimale: str) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, (int, float, Decimal)):
        return f"{valeur.normalize():f}".replace(".", decimale) if isinstance(valeur, Decimal) else str(valeur).replace(".", decimale)
    texte = valeur.isoformat() if isinstance(valeur, date) else str(valeur)
    if texte[:1] in "=+-@\t\r" and texte[:1]:
        texte = f"'{texte}"  # un tableur ne doit pas l'exécuter comme une formule
    return f'"{texte.replace(chr(34), chr(34) * 2)}"' if any(c in texte for c in (separateur, '"', "\n", "\r")) else texte


def lire_table(espace: str, nom: str, format: str, niveaux: tuple[str, ...] = ("silver", "gold")) -> Iterator[str]:
    """Table entière, envoyée au fur et à mesure. csv : pour un Excel français. flux-csv : format international. json : nombres et dates typés."""
    connexion = ouvrir_espace(espace).connect()
    try:
        table, lignes = _requete(nom, connexion, niveaux)
    except BaseException:
        connexion.close()
        raise

    def produire() -> Iterator[str]:
        with connexion:
            noms = [c.name for c in table.c]
            if format == "json":
                yield "["
                for i, ligne in enumerate(lignes):
                    yield ("," if i else "") + json.dumps(dict(zip(noms, map(exploration._simple, ligne))), ensure_ascii=False)
                yield "]"
                return
            sep, dec = (";", ",") if format == "csv" else (",", ".")
            yield ("\ufeff" if format == "csv" else "") + sep.join(_csv(n, sep, dec) for n in noms) + "\r\n"
            for ligne in lignes:
                yield sep.join(_csv(v, sep, dec) for v in ligne) + "\r\n"

    return produire()
