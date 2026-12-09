"""Arrivages : les produits marqués « Arrivage » sur electrodepot.fr (tout le magasin), et leurs
affiches « ARRIVAGE » ou « ON A DE LA RÉSERVE ! » (bandeau noir, texte jaune, rayures jaunes et noires).

Les produits sont lus sur la page publique /arrivages.html, page par page, comme un rayon du
catalogue. La liste est gardée sur l'ordinateur (arrivages.json) : elle reste utilisable sans Internet
et permet de repérer les produits apparus depuis la mise à jour précédente (« NOUVEAU »).
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Callable

import pymupdf
from PIL import Image

from . import paths

CHEMIN = "/arrivages.html"
FICHIER = "arrivages.json"

BANDEAUX = {"arrivage": "ARRIVAGE", "reserve": "ON A DE LA RÉSERVE !"}
FORMATS = ("un", "haut_bas", "gauche_droite")       # 1 par feuille · 2 l'un au-dessus de l'autre · 2 côte à côte

JAUNE = (1.0, 185 / 255, 0.0)                         # #FFB900, relevé sur le modèle du magasin
NOIR = (0.0, 0.0, 0.0)

# Rayons pour les filtres de l'écran : d'après le nom du produit (le site ne donne pas le rayon ici).
# (clé, libellé, motif) — le premier motif qui correspond l'emporte ; le reste va dans « Maison et autres ».
CATEGORIES = [
    ("telephonie", "📱 Téléphonie", r"\b(smartphone|t[ée]l[ée]phone|iphone|galaxy [asz]\d|montre|bracelet connect|smartwatch|"
                                   r"chargeur|c[âa]ble|coque|film|protection [ée]cran|batterie externe|powerbank|"
                                   r"air ?tag|airpods|kit pi[ée]ton|support t[ée]l[ée]phone|carte sim)"),
    ("informatique", "💻 Informatique", r"\b(ordinateur|unit[ée] centrale|pc\b|pc portable|portable gaming|gamer|gaming|"
                                       r"tablette|ipad|souris|clavier|[ée]cran pc|moniteur|imprimante|cl[ée] usb|disque|ssd|"
                                       r"carte m[ée]moire|console|manette|routeur|wifi|r[ée]p[ée]teur|webcam|stylet|"
                                       r"casque gaming|chromebook|macbook)"),
    ("tv", "📺 TV et image", r"\b(tv|t[ée]l[ée]viseur|qled|oled|miniled|led\s*\d|vid[ée]oprojecteur|projecteur|"
                            r"passerelle|fire\s*tv|chromecast|google tv|d[ée]codeur|support tv|antenne|cam[ée]ra|appareil photo|drone)"),
    ("son", "🔊 Son", r"\b(barre de son|enceinte|casque|[ée]couteur|autoradio|radio|boombox|ampli|platine|karaok|"
                     r"home cin|micro\b|hifi|hi-fi|caisson)"),
    ("gros_electro", "🧊 Gros électroménager", r"\b(r[ée]frig[ée]rateur|frigo|cong[ée]lateur|lave[- ]linge|s[èe]che[- ]linge|"
                                                r"lave[- ]vaisselle|cuisini[èe]re|four\b|plaque|table de cuisson|hotte|cave [àa] vin)"),
    ("cuisine", "🍳 Cuisine", r"\b(expresso|caf[ée]|cafeti[èe]re|bouilloire|grille[- ]pain|robot|blender|mixeur|"
                             r"friteuse|air fryer|micro[- ]ondes|cr[êe]pi[èe]re|gaufrier|raclette|fondue|"
                             r"po[êe]le|sauteuse|casserole|assiette|verre|mug|tasse|gobelet|saladier|trancheuse|"
                             r"cuiseur|plancha|barbecue|extracteur|centrifugeuse|yaourti|machine [àa])"),
]
AUTRES = ("maison", "🏠 Maison et autres")
URL_ARRIVAGES = "https://www.electrodepot.fr/arrivages.html"


def categorie(nom: str) -> str:
    for cle, _, motif in CATEGORIES:
        if re.search(motif, nom, re.I):
            return cle
    return AUTRES[0]


def libelles_categories() -> list[tuple[str, str]]:
    return [(c, l) for c, l, _ in CATEGORIES] + [AUTRES]


# ------------------------------------------------------------------------------------------- données
def fichier(dossier: Path | None = None) -> Path:
    return (dossier or paths.data_dir()) / FICHIER


def charger(dossier: Path | None = None) -> dict:
    """{"date": "08/12/2026 à 14:20", "produits": [...], "vus": {code: "2026-12-08"}} ; vide si jamais lu."""
    try:
        d = json.loads(fichier(dossier).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("produits"), list):
            d.setdefault("vus", {})
            for p in d["produits"]:                     # rayons recalculés (la liste des rayons peut changer)
                p["categorie"] = categorie(p.get("nom", ""))
            return d
    except (OSError, ValueError):
        pass
    return {"date": "", "produits": [], "vus": {}}


def enregistrer(donnees: dict, dossier: Path | None = None) -> None:
    f = fichier(dossier)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def fusionner(avant: dict, lus: list[dict], aujourdhui: str) -> dict:
    """Nouvelle liste : « nouveau » = absent de la liste précédente (jamais à la toute première lecture)."""
    premiere = not avant.get("produits")
    anciens = {p["code"] for p in avant.get("produits", [])}
    vus = dict(avant.get("vus", {}))
    produits = []
    for p in lus:
        q = dict(p)
        vus.setdefault(q["code"], aujourdhui)
        q["nouveau"] = (not premiere) and q["code"] not in anciens
        q["categorie"] = categorie(q["nom"])
        produits.append(q)
    return {"date": datetime.now().strftime("%d/%m/%Y à %H:%M"), "produits": produits, "vus": vus}


def mettre_a_jour(client, dossier_donnees: Path,
                  progres: Callable[[int, int, str], None] = lambda *a: None,
                  arret: Callable[[], bool] = lambda: False) -> dict:
    """Lit la page Arrivages du site (toutes ses pages), télécharge les photos qui manquent, enregistre."""
    from . import images
    from .electrodepot import BASE, Resultat, lire_prix
    from .hors_ligne import dossier_photos, lire_rayon
    from .models import ErreurRecherche

    progres(0, 1, "Lecture de la page Arrivages du site…")
    lus = []
    for p in lire_rayon(client, CHEMIN, arret):
        code = (p.get("refCode") or p.get("sku") or "").strip()
        nom = " ".join((p.get("name") or "").split())
        if not code or not nom:
            continue
        item = p.get("itemUrl", "")
        lus.append({
            "code": code, "nom": nom, "marque": str(p.get("brand") or p.get("marque") or "").strip(),
            "prix": lire_prix(p.get("price", "")),
            "url_fiche": (BASE + "/" + item + ("" if item.endswith(".html") else ".html"))
            if item and not item.startswith("http") else item,
            "url_image": p.get("imageUrl", ""), "photo": "",
            "ean": str(p.get("ean") or p.get("gtin") or p.get("ean13") or "").strip(),
        })
    if not lus:
        raise ErreurRecherche("La page Arrivages du site n'a renvoyé aucun produit.\nRéessaie dans un moment.")

    photos = dossier_photos(dossier_donnees)
    for i, a in enumerate(lus):
        if arret():
            break
        dest = photos / f"{a['code']}.png"
        progres(i, len(lus), f"Photos : {a['nom']}")
        if not dest.is_file():
            try:
                data = client.telecharger_photo(Resultat(code=a["code"], nom=a["nom"], url_fiche=a["url_fiche"],
                                                          url_image=a["url_image"]))
                images.preparer(data, dest)
            except (ErreurRecherche, images.ImageInvalide, OSError):
                continue
        a["photo"] = str(dest)

    d = fusionner(charger(dossier_donnees), lus, datetime.now().strftime("%Y-%m-%d"))
    enregistrer(d, dossier_donnees)
    progres(len(lus), len(lus), "Terminé")
    return d


# ------------------------------------------------------------------------------- produits à la main
MES_PRODUITS = "mes_produits.json"


def mes_produits(dossier: Path | None = None) -> list[dict]:
    """Produits créés à la main (absents du site) : [{code, nom, photo}]."""
    try:
        d = json.loads(((dossier or paths.data_dir()) / MES_PRODUITS).read_text(encoding="utf-8"))
        return [p for p in d if isinstance(p, dict) and p.get("nom")] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def enregistrer_mes_produits(liste: list[dict], dossier: Path | None = None) -> None:
    f = (dossier or paths.data_dir()) / MES_PRODUITS
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def ajouter_mon_produit(nom: str, code: str, photo_source: str = "", dossier: Path | None = None) -> dict:
    """Crée (ou remplace, même code) un produit à la main ; la photo est copiée dans les données."""
    from . import images
    dossier = dossier or paths.data_dir()
    nom = " ".join(nom.split())
    code = "".join(code.split())
    cle = code or re.sub(r"[^A-Za-z0-9]+", "_", nom)[:40]
    photo = ""
    if photo_source:
        dest = dossier / "photos" / "mes_produits" / f"{cle}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        images.preparer_fichier(Path(photo_source), dest)
        photo = str(dest)
    p = {"code": code, "nom": nom, "photo": photo, "cle": "main:" + cle}
    liste = [q for q in mes_produits(dossier) if q.get("cle") != p["cle"]]
    liste.insert(0, p)
    enregistrer_mes_produits(liste, dossier)
    return p


# ---------------------------------------------------------------------------------------------- PDF
A4_P = (595.28, 841.89)
_POLICES: dict = {}


def _police(nom: str) -> pymupdf.Font:
    if nom not in _POLICES:
        f = {"titre": "BigShouldersDisplay-ExtraBold.ttf", "nom": "Barlow-Bold.ttf"}[nom]
        _POLICES[nom] = pymupdf.Font(fontfile=str(paths._base_dir() / "assets" / "fonts" / f))
    return _POLICES[nom]


def _decouper(poly, x0, y0, x1, y1):
    """Polygone coupé au rectangle (Sutherland-Hodgman)."""
    def couper(pts, dedans, inter):
        res = []
        for i, p in enumerate(pts):
            q = pts[i - 1]
            if dedans(p):
                if not dedans(q):
                    res.append(inter(q, p))
                res.append(p)
            elif dedans(q):
                res.append(inter(q, p))
        return res

    def ix(x):
        return lambda a, b: (x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]))

    def iy(y):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]), y)

    pts = poly
    for dedans, inter in ((lambda p: p[0] >= x0, ix(x0)), (lambda p: p[0] <= x1, ix(x1)),
                          (lambda p: p[1] >= y0, iy(y0)), (lambda p: p[1] <= y1, iy(y1))):
        pts = couper(pts, dedans, inter)
        if not pts:
            break
    return pts


def _rayures(page: pymupdf.Page, r: pymupdf.Rect, epaisseur: float) -> None:
    """Contour à rayures jaunes et noires (45°), vectoriel, de la largeur `epaisseur`."""
    sh = page.new_shape()
    sh.draw_rect(r)
    sh.finish(color=None, fill=JAUNE)
    pas = epaisseur * 0.9                        # largeur d'une bande
    h = r.height
    x = r.x0 - h
    bandes = []
    while x < r.x1:
        bandes.append([(x, r.y1), (x + pas, r.y1), (x + pas + h, r.y0), (x + h, r.y0)])
        x += 2 * pas
    for b in bandes:
        # seulement dans l'anneau : les 4 côtés séparément (l'intérieur reste blanc)
        for (a0, b0, a1, b1) in ((r.x0, r.y0, r.x1, r.y0 + epaisseur), (r.x0, r.y1 - epaisseur, r.x1, r.y1),
                                 (r.x0, r.y0 + epaisseur, r.x0 + epaisseur, r.y1 - epaisseur),
                                 (r.x1 - epaisseur, r.y0 + epaisseur, r.x1, r.y1 - epaisseur)):
            pts = _decouper(b, a0, b0, a1, b1)
            if len(pts) >= 3:
                sh.draw_polyline([pymupdf.Point(*p) for p in pts] + [pymupdf.Point(*pts[0])])
                sh.finish(color=None, fill=NOIR, closePath=True)
    sh.draw_rect(pymupdf.Rect(r.x0 + epaisseur, r.y0 + epaisseur, r.x1 - epaisseur, r.y1 - epaisseur))
    sh.finish(color=None, fill=(1, 1, 1))
    sh.commit()


def _taille_qui_tient(f: pymupdf.Font, texte: str, taille: float, largeur: float, mini: float = 6) -> float:
    while f.text_length(texte, taille) > largeur and taille > mini:
        taille -= 0.5
    return taille


def _lignes_nom(nom: str, f: pymupdf.Font, taille: float, largeur: float) -> tuple[list[str], float]:
    """Le nom en 1 ou 2 lignes (coupure la plus équilibrée), à la plus grande taille qui tient."""
    nom = " ".join(nom.upper().split())
    mots = nom.split()
    t = taille
    while t >= 7:
        if f.text_length(nom, t) <= largeur:
            return [nom], t
        meilleur = None
        for i in range(1, len(mots)):
            a, b = " ".join(mots[:i]), " ".join(mots[i:])
            la, lb = f.text_length(a, t), f.text_length(b, t)
            if la <= largeur and lb <= largeur and (meilleur is None or max(la, lb) < meilleur[0]):
                meilleur = (max(la, lb), [a, b])
        if meilleur:
            return meilleur[1], t
        t -= 0.5
    return [nom], 7


def _ecrire(page, x, base, texte, f, taille, couleur):
    tw = pymupdf.TextWriter(page.rect, color=couleur)
    tw.append((x, base), texte, font=f, fontsize=taille)
    tw.write_text(page)


def dessiner_affiche(page: pymupdf.Page, zone: pymupdf.Rect, produit: dict, bandeau: str) -> None:
    """Une affiche dans `zone` : rayures, bandeau noir au texte jaune centré, photo, nom, référence."""
    k = min(zone.width, zone.height) / 560            # 1 = affiche pleine page
    marge = 14 * k + 6
    cadre = pymupdf.Rect(zone.x0 + marge, zone.y0 + marge, zone.x1 - marge, zone.y1 - marge)
    ep = max(12.0, 22 * k)
    _rayures(page, cadre, ep)
    inter = pymupdf.Rect(cadre.x0 + ep, cadre.y0 + ep, cadre.x1 - ep, cadre.y1 - ep)

    # bandeau noir, texte jaune centré
    ft = _police("titre")
    texte = BANDEAUX.get(bandeau, BANDEAUX["arrivage"])
    h_band = inter.height * (0.15 if zone.height > zone.width else 0.17)
    band = pymupdf.Rect(cadre.x0, cadre.y0, cadre.x1, cadre.y0 + ep + h_band)   # posé sur le haut du cadre : pas de rayures au-dessus
    page.draw_rect(band, color=None, fill=NOIR)
    t = _taille_qui_tient(ft, texte, band.height * 0.78, band.width - 2 * ep - 24 * k - 12)
    asc = ft.ascender
    haut_lettres = t * 0.72                         # capitales de Big Shoulders
    _ecrire(page, band.x0 + (band.width - ft.text_length(texte, t)) / 2,
            band.y0 + (band.height + haut_lettres) / 2, texte, ft, t, JAUNE)
    del asc

    # nom (bas), référence
    fn = _police("nom")
    largeur_nom = inter.width - 30 * k - 16
    lignes, tn = _lignes_nom(produit.get("nom", ""), fn, 30 * k + 4, largeur_nom)
    # code-barres (à scanner pour voir le stock), sous le nom
    from .releve import code128_barres, dessiner_code128
    valeur = str(produit.get("ean") or produit.get("code") or "")
    t_ref = max(8.5, 10 * k)
    h_cb = 34 * k + 6
    y_txt = inter.y1 - 8 * k - 4
    y_cb = y_txt - t_ref - 2 - h_cb
    if valeur:
        module = min(1.6 * k + 0.4, (inter.width * 0.6) / (sum(code128_barres(valeur)) + 20))
        larg = sum(code128_barres(valeur)) * module
        dessiner_code128(page, inter.x0 + (inter.width - larg) / 2, y_cb, h_cb, valeur, module)
        _ecrire(page, inter.x0 + (inter.width - fn.text_length(valeur, t_ref)) / 2, y_txt, valeur, fn, t_ref, (0.3, 0.3, 0.3))
    y_nom = y_cb - 10 * k - 4 - (len(lignes) - 1) * tn * 1.15
    for i, l in enumerate(lignes):
        _ecrire(page, inter.x0 + (inter.width - fn.text_length(l, tn)) / 2, y_nom + i * tn * 1.15, l, fn, tn, NOIR)

    # photo entre le bandeau et le nom
    zp = pymupdf.Rect(inter.x0 + 30 * k + 8, band.y1 + 18 * k + 6, inter.x1 - 30 * k - 8, y_nom - tn - 14 * k - 4)
    photo = produit.get("photo") or ""
    if photo and Path(photo).is_file() and zp.width > 10 and zp.height > 10:
        page.insert_image(zp, stream=_photo(photo), keep_proportion=True)


_PHOTOS: dict = {}


def _photo(chemin: str) -> bytes:
    """Photo sans bord blanc inutile, en JPEG (fond blanc) : le PDF reste léger."""
    import io
    import os
    cle = (chemin, os.path.getmtime(chemin))
    if cle not in _PHOTOS:
        with Image.open(chemin) as im:
            im = im.convert("RGBA")
            fond = Image.new("RGBA", im.size, (255, 255, 255, 255))
            fond.alpha_composite(im)
            im = fond.convert("RGB")
            from PIL import ImageChops
            bbox = ImageChops.difference(im, Image.new("RGB", im.size, (255, 255, 255))).getbbox()
            if bbox:
                im = im.crop(bbox)
            im.thumbnail((1600, 1600))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=90)
            _PHOTOS[cle] = b.getvalue()
    return _PHOTOS[cle]


def _pointilles(page, a, b):
    page.draw_line(a, b, color=(0.6, 0.6, 0.6), width=0.7, dashes="[4 3] 0")


def creer_pdf(produits: list[dict], bandeau: str = "arrivage", format_: str = "un") -> pymupdf.Document:
    """Une affiche par produit : 1 par feuille A4 (portrait), ou 2 par feuille (haut/bas ou gauche/droite)."""
    doc = pymupdf.open()
    if format_ not in FORMATS:
        format_ = "un"
    W, H = A4_P if format_ != "gauche_droite" else (A4_P[1], A4_P[0])
    par_page = 1 if format_ == "un" else 2
    for i in range(0, len(produits), par_page):
        page = doc.new_page(width=W, height=H)
        lot = produits[i:i + par_page]
        if format_ == "un":
            zones = [pymupdf.Rect(0, 0, W, H)]
        elif format_ == "haut_bas":
            zones = [pymupdf.Rect(0, 0, W, H / 2), pymupdf.Rect(0, H / 2, W, H)]
        else:
            zones = [pymupdf.Rect(0, 0, W / 2, H), pymupdf.Rect(W / 2, 0, W, H)]
        for z, p in zip(zones, lot):
            dessiner_affiche(page, z, p, p.get("bandeau") or bandeau)
        if par_page == 2:
            if format_ == "haut_bas":
                _pointilles(page, (0, H / 2), (W, H / 2))
            else:
                _pointilles(page, (W / 2, 0), (W / 2, H))
    return doc
