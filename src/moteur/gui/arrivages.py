"""Onglet « Arrivages et réserve » : affiches « ARRIVAGE » / « ON A DE LA RÉSERVE ! ».

Deux colonnes : à gauche d'où viennent les produits (Arrivages du site, Catalogue, À la main),
à droite la file « À imprimer », la disposition sur la feuille A4 et l'aperçu.
Chaque produit garde sa propre affiche (ARRIVAGE au départ pour un arrivage, RÉSERVE sinon).
"""
from __future__ import annotations

import json

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
                               QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import arrivages, paths
from ..paths import retrouver_photo

TAILLE_PHOTO = 48
MAX_CATALOGUE = 300                 # lignes affichées à la fois dans le catalogue (le reste : chercher un mot)
SOURCES = {"arrivage": "🚚", "catalogue": "📦", "main": "✏️"}
AIDE_SOURCES = {"arrivage": "Vient des Arrivages du site", "catalogue": "Vient du catalogue", "main": "Créé à la main"}
ORDRE_SOURCES = ("arrivage", "catalogue", "main")

# Style propre à cet écran : peu de bordures, des niveaux de gris pour hiérarchiser, l'orange pour l'action.
QSS_ECRAN = """
QWidget#ecranArrivages { background: #F3F4F6; }
QFrame#segment { background: #E6E8EC; border-radius: 10px; }
QPushButton#seg { background: transparent; border: none; border-radius: 8px; padding: 8px 10px;
                  font-size: 11pt; font-weight: 700; color: #5B6270; }
QPushButton#seg:hover { color: #1C1F24; background: rgba(255,255,255,0.5); }
QPushButton#seg:checked { background: white; color: #1C1F24; }
QFrame#bloc { background: white; border: 1px solid #E4E6EA; border-radius: 12px; }
QLabel#resume { color: #5B6270; font-size: 9.5pt; }
QLabel#badgeNouveau { background: #FDE7E7; color: #C62828; border-radius: 9px; padding: 2px 9px;
                      font-size: 9pt; font-weight: 700; }
QLabel#titreBloc { font-size: 11.5pt; font-weight: 800; }
QLabel#compte { background: #EEF0F3; color: #1C1F24; border-radius: 9px; padding: 1px 9px; font-weight: 700; font-size: 9.5pt; }
QLabel#discret { color: #8A909B; font-size: 9pt; }
QLineEdit#recherche { background: white; border: 1px solid #DADDE2; border-radius: 9px; padding: 8px 10px; font-size: 10.5pt; }
QLineEdit#recherche:focus { border-color: #FF9900; }
QPushButton#filtre { background: transparent; border: 1px solid #DADDE2; border-radius: 13px; padding: 3px 11px;
                     font-size: 9.5pt; font-weight: 600; color: #3B4049; }
QPushButton#filtre:hover { border-color: #9AA0AA; background: white; }
QPushButton#filtre:checked { background: #1C1F24; border-color: #1C1F24; color: white; }
QPushButton#secondaire { background: white; border: 1px solid #DADDE2; border-radius: 8px; padding: 6px 12px;
                         font-weight: 600; font-size: 9.5pt; }
QPushButton#secondaire:hover { border-color: #FF9900; background: #FFF8EC; }
QPushButton#icone { background: white; border: 1px solid #DADDE2; border-radius: 8px; padding: 0; font-size: 12pt; }
QPushButton#icone:hover { border-color: #FF9900; background: #FFF8EC; }
QPushButton#lienAction { background: transparent; border: none; color: #1F6FBF; font-weight: 700; padding: 4px 2px; }
QPushButton#lienAction:hover { text-decoration: underline; background: transparent; }
QPushButton#croix { background: transparent; border: none; color: #D32F2F; font-size: 12pt; font-weight: 900; padding: 0; }
QPushButton#croix:hover { background: #FDECEC; border-radius: 6px; }
QPushButton#format { background: white; border: 1px solid #DADDE2; border-radius: 8px; padding: 4px 8px; }
QPushButton#format:hover { border-color: #9AA0AA; }
QPushButton#format:checked { background: #FFF3DF; border: 2px solid #FF9900; }
QPushButton#zoom { background: transparent; border: none; color: #5B6270; font-weight: 700; padding: 4px 8px; border-radius: 6px; }
QPushButton#zoom:checked { background: #1C1F24; color: white; }
QPushButton#nav { background: transparent; border: none; font-size: 13pt; font-weight: 800; color: #3B4049; padding: 0 8px; }
QPushButton#nav:disabled { color: #C9CDD4; background: transparent; }
QTableWidget#liste { background: white; border: none; font-size: 10.5pt; }
QTableWidget#liste::item { padding: 2px 6px; border-bottom: 1px solid #F1F2F4; }
QScrollArea#papier { background: #E3E6EA; border: none; border-radius: 10px; }
QScrollArea#papier > QWidget > QWidget { background: #E3E6EA; }
"""


def _icone_format(cle: str, h: int = 40) -> QIcon:
    """Petit dessin de la feuille : comment les affiches y sont placées."""
    paysage = cle == "gauche_droite"
    w = round(h * 1.41) if paysage else round(h / 1.41)       # proportions d'une feuille A4
    k = 4
    pm = QPixmap(w * k, h * k)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(k, k)
    p.setPen(QPen(QColor("#6B717C"), 1.0))
    p.setBrush(QColor("white"))
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    m = 3
    if cle == "un":
        zones = [QRectF(m, m, w - 2 * m, h - 2 * m)]
    elif cle == "haut_bas":
        zones = [QRectF(m, m, w - 2 * m, h / 2 - m - 1.5), QRectF(m, h / 2 + 1.5, w - 2 * m, h / 2 - m - 1.5)]
    else:
        zones = [QRectF(m, m, w / 2 - m - 1.5, h - 2 * m), QRectF(w / 2 + 1.5, m, w / 2 - m - 1.5, h - 2 * m)]
    p.setPen(Qt.PenStyle.NoPen)
    for z in zones:
        p.setBrush(QColor("#FFB900"))
        p.drawRect(z)
        p.setBrush(QColor("white"))
        p.drawRect(z.adjusted(1.6, 1.6, -1.6, -1.6))
        p.setBrush(QColor("black"))
        p.drawRect(QRectF(z.x(), z.y(), z.width(), max(3, z.height() * 0.2)))
    p.end()
    return QIcon(pm)


def _vignette(photo: str) -> str:
    """Petite copie de la photo (gardée sur le disque) : la liste s'affiche vite, même la 2e fois."""
    import hashlib
    from pathlib import Path
    try:
        src = Path(photo)
        d = paths.data_dir() / "photos" / "vignettes"
        cle = hashlib.md5(f"{src}|{src.stat().st_mtime}".encode()).hexdigest()
        v = d / f"{cle}.png"
        if not v.is_file():
            from PIL import Image
            d.mkdir(parents=True, exist_ok=True)
            with Image.open(src) as im:
                im = im.convert("RGBA")
                im.thumbnail((TAILLE_PHOTO * 2, TAILLE_PHOTO * 2))
                im.save(v)
        return str(v)
    except Exception:
        return photo


def _cle(p: dict) -> str:
    return p.get("cle") or p.get("code") or p.get("nom", "")


def _ligne(*widgets, espace: int = 8, marges=(0, 0, 0, 0)) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setContentsMargins(*marges)
    h.setSpacing(espace)
    for w in widgets:
        if w is None:
            h.addStretch()
        elif isinstance(w, int):
            h.addSpacing(w)
        else:
            h.addWidget(w)
    return h


class _TableProduits(QTableWidget):
    """Une ligne par produit : photo · nom · code (discret) · ＋ / ✔. Un clic sur la ligne ajoute ou enlève."""

    def __init__(self, onglet: "OngletArrivages", source: str):
        super().__init__(0, 4)
        self.o = onglet
        self.source = source
        self.lignes: list[dict] = []
        self._a_charger: list[int] = []
        self.setObjectName("liste")
        self.horizontalHeader().setVisible(False)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(TAILLE_PHOTO + 16)
        self.setIconSize(QSize(TAILLE_PHOTO, TAILLE_PHOTO))
        self.setShowGrid(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = self.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        h.resizeSection(0, TAILLE_PHOTO + 20)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        h.resizeSection(3, 92)
        self.cellClicked.connect(self._clic)

    def _clic(self, r: int, _c: int) -> None:
        if 0 <= r < len(self.lignes):
            self.o.basculer(self.lignes[r], self.source)

    def remplir(self, lignes: list[dict]) -> None:
        self.lignes = lignes
        self.setUpdatesEnabled(False)
        self.setRowCount(len(lignes))
        self._a_charger = []
        for r, p in enumerate(lignes):
            ph = QTableWidgetItem()
            ic = self.o.icone_si_prete(p)
            if ic:
                ph.setIcon(ic)
            elif p.get("photo"):
                self._a_charger.append(r)
            self.setItem(r, 0, ph)
            nom = QTableWidgetItem(p["nom"])
            f = nom.font()
            f.setPointSizeF(10.5)
            if p.get("nouveau"):
                f.setBold(True)
                nom.setForeground(QBrush(QColor("#C62828")))
                nom.setToolTip("Nouveau depuis la dernière mise à jour")
            nom.setFont(f)
            self.setItem(r, 1, nom)
            code = QTableWidgetItem(p.get("code", ""))
            code.setForeground(QBrush(QColor("#8A909B")))
            fc = code.font()
            fc.setPointSizeF(9)
            code.setFont(fc)
            self.setItem(r, 2, code)
            self.marquer(r)
        self.setUpdatesEnabled(True)
        if self._a_charger:
            QTimer.singleShot(0, self._charger_photos)

    def _charger_photos(self) -> None:
        """Les photos arrivent par petits paquets : l'écran reste fluide."""
        lignes = self.lignes
        for _ in range(6):
            if not self._a_charger or lignes is not self.lignes:
                return
            r = self._a_charger.pop(0)
            if r < len(self.lignes):
                ic = self.o.icone(self.lignes[r])
                it = self.item(r, 0)
                if ic and it is not None:
                    it.setIcon(ic)
        if self._a_charger:
            QTimer.singleShot(0, self._charger_photos)

    def marquer(self, r: int) -> None:
        dedans = self.o.contient(self.lignes[r])
        it = QTableWidgetItem("✔  Ajouté" if dedans else "＋  Ajouter")
        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        f = it.font()
        f.setBold(True)
        f.setPointSizeF(9.5)
        it.setFont(f)
        it.setForeground(QBrush(QColor("#1E7B3A" if dedans else "#1F6FBF")))
        self.setItem(r, 3, it)
        fond = QColor("#FFF7E0") if dedans else QBrush()
        for col in range(4):
            x = self.item(r, col)
            if x is not None:
                x.setBackground(fond)

    def rafraichir_marques(self) -> None:
        self.setUpdatesEnabled(False)
        for r in range(len(self.lignes)):
            self.marquer(r)
        self.setUpdatesEnabled(True)


class _Apercu(QWidget):
    """Toutes les feuilles l'une sous l'autre, sur un fond gris avec une ombre : on fait défiler à la molette.
    « Feuille entière » : chaque feuille tient en hauteur ; « Zoom » : à la largeur de la zone."""

    ECART = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.page = 0
        self.mode = "ajuster"
        self.hauts: list[int] = []            # position (en px) du haut de chaque feuille
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.zone = QScrollArea()
        self.zone.setObjectName("papier")
        self.zone.setWidgetResizable(True)
        self.zone.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.image = QLabel("")
        self.image.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.image.setStyleSheet("color: #8A909B; font-size: 11pt;")
        self.zone.setWidget(self.image)
        self.zone.verticalScrollBar().valueChanged.connect(self._suivre)
        v.addWidget(self.zone, 1)
        self.b_prec = QPushButton("‹")
        self.b_prec.setObjectName("nav")
        self.b_prec.clicked.connect(lambda: self.aller(self.page - 1))
        self.l_page = QLabel("")
        self.l_page.setObjectName("discret")
        self.b_suiv = QPushButton("›")
        self.b_suiv.setObjectName("nav")
        self.b_suiv.clicked.connect(lambda: self.aller(self.page + 1))
        self.b_ajuster = QPushButton("Feuille entière")
        self.b_largeur = QPushButton("Zoom")
        for b, m in ((self.b_ajuster, "ajuster"), (self.b_largeur, "largeur")):
            b.setObjectName("zoom")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, m=m: self._mode(m))
        self.b_ajuster.setChecked(True)
        v.addLayout(_ligne(self.b_ajuster, self.b_largeur, None, self.b_prec, self.l_page, self.b_suiv, None, 160))
        self._minuterie = QTimer(self, singleShot=True, interval=80)
        self._minuterie.timeout.connect(self._dessiner)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._minuterie.start()

    def _mode(self, m: str) -> None:
        self.mode = m
        self.b_ajuster.setChecked(m == "ajuster")
        self.b_largeur.setChecked(m == "largeur")
        p = self.page
        self._dessiner()
        self.aller(p)

    def montrer(self, doc, page: int | None = None) -> None:
        """page : la feuille à montrer (celle du produit qu'on vient d'ajouter), sinon on reste où on est."""
        garde = self.page
        self.doc = doc
        self._dessiner()
        cible = garde if page is None else page
        QTimer.singleShot(0, lambda: self.aller(min(max(0, cible), max(0, doc.page_count - 1))))

    def texte(self, t: str) -> None:
        self.doc = None
        self.hauts = []
        self.image.setPixmap(QPixmap())
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setText(t)
        self.image.setMinimumHeight(0)
        self.l_page.setText("")
        self.b_prec.setEnabled(False)
        self.b_suiv.setEnabled(False)

    def aller(self, i: int) -> None:
        if self.doc is None or not self.hauts or not 0 <= i < len(self.hauts):
            return
        self.zone.verticalScrollBar().setValue(max(0, self.hauts[i] - self.ECART // 2))
        self._maj_page(i)

    def _suivre(self, val: int) -> None:
        if not self.hauts:
            return
        repere = val + self.zone.viewport().height() // 3
        i = 0
        for k, y in enumerate(self.hauts):
            if y <= repere:
                i = k
        self._maj_page(i)

    def _maj_page(self, i: int) -> None:
        self.page = i
        n = len(self.hauts)
        self.l_page.setText(f"Feuille {i + 1} sur {n}")
        self.b_prec.setEnabled(i > 0)
        self.b_suiv.setEnabled(i < n - 1)

    def _dessiner(self) -> None:
        if self.doc is None or not self.doc.page_count:
            return
        vp = self.zone.viewport()
        marge = self.ECART
        dispo_l = max(120, vp.width() - 2 * marge)
        dispo_h = max(120, vp.height() - 2 * marge)
        dpr = self.devicePixelRatioF() or 1.0
        images = []
        for k in range(min(self.doc.page_count, 40)):
            pg = self.doc[k]
            r = pg.rect
            echelle = min(dispo_l / r.width, dispo_h / r.height) if self.mode == "ajuster" else dispo_l / r.width
            pix = pg.get_pixmap(dpi=max(20, int(72 * echelle * dpr)))
            img = QPixmap()
            img.loadFromData(pix.tobytes("png"))
            img.setDevicePixelRatio(dpr)
            images.append(img)
        larg = int(vp.width())
        total_h = marge + sum(int(im.height() / dpr) + marge for im in images)
        tout = QPixmap(int(larg * dpr), int(total_h * dpr))
        tout.setDevicePixelRatio(dpr)
        tout.fill(Qt.GlobalColor.transparent)
        p = QPainter(tout)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = marge
        self.hauts = []
        for im in images:
            lw, lh = im.width() / dpr, im.height() / dpr
            x = (larg - lw) / 2
            self.hauts.append(int(y))
            for i, a in enumerate((26, 18, 10)):             # ombre douce sous la feuille
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, a))
                d = 6 - 2 * i
                p.drawRoundedRect(QRectF(x - d + 2, y - d + 4, lw + 2 * d, lh + 2 * d), 4, 4)
            p.drawPixmap(int(x), int(y), im)
            y += lh + marge
        p.end()
        self.image.setText("")
        self.image.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.image.setPixmap(tout)
        self.image.setMinimumHeight(int(total_h))
        self._suivre(self.zone.verticalScrollBar().value())


class OngletArrivages(QWidget):
    def __init__(self, fenetre):
        super().__init__()
        self.setObjectName("ecranArrivages")
        self.setStyleSheet(QSS_ECRAN)
        self.fenetre = fenetre
        self.cat = fenetre.cat
        self.donnees = {"date": "", "produits": [], "vus": {}}
        self.catalogue: list[dict] | None = None
        self.liste: list[dict] = []                 # « À imprimer » : produits + leur affiche
        self.filtre = ""
        self.doc = None
        self._icones: dict = {}
        self._arret = False
        self._dlg = None
        self._photo_choisie = ""
        self.options = {"format": "un", "source": "arrivage"}
        try:
            self.options.update(json.loads(self.cat.base.valeur("arrivages_options", "{}")))
            self.liste = [p for p in json.loads(self.cat.base.valeur("arrivages_liste", "[]"))
                          if isinstance(p, dict) and p.get("cle")]
        except ValueError:
            pass

        racine = QHBoxLayout(self)
        racine.setContentsMargins(18, 16, 18, 16)
        sp = QSplitter(Qt.Orientation.Horizontal)
        sp.setHandleWidth(14)
        sp.setChildrenCollapsible(False)
        racine.addWidget(sp)

        # ================= colonne gauche : d'où viennent les produits
        g = QWidget()
        gv = QVBoxLayout(g)
        gv.setContentsMargins(0, 0, 0, 0)
        gv.setSpacing(12)
        seg = QFrame()
        seg.setObjectName("segment")
        hs = QHBoxLayout(seg)
        hs.setContentsMargins(4, 4, 4, 4)
        hs.setSpacing(4)
        self.b_sources = {}
        for cle, titre, aide in (("arrivage", "🚚  Arrivages", "Les produits de la page Arrivages du site"),
                                 ("catalogue", "📦  Catalogue", "Tout le catalogue hors ligne"),
                                 ("main", "✏️  À la main", "Un produit qui n'est pas sur le site")):
            b = QPushButton(titre)
            b.setObjectName("seg")
            b.setToolTip(aide)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=cle: self.choisir_source(c))
            self.b_sources[cle] = b
            hs.addWidget(b, 1)
        gv.addWidget(seg)
        self.pile = QStackedWidget()
        gv.addWidget(self.pile, 1)
        self.pile.addWidget(self._page_arrivages())
        self.pile.addWidget(self._page_catalogue())
        self.pile.addWidget(self._page_main())
        sp.addWidget(g)

        # ================= colonne droite : à imprimer, disposition, aperçu
        d = QWidget()
        dv = QVBoxLayout(d)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(12)
        bloc = QFrame()
        bloc.setObjectName("bloc")
        cv = QVBoxLayout(bloc)
        cv.setContentsMargins(14, 10, 10, 10)
        cv.setSpacing(6)
        t = QLabel("À imprimer")
        t.setObjectName("titreBloc")
        self.l_compte = QLabel("0")
        self.l_compte.setObjectName("compte")
        self.b_vider = QPushButton("✖")
        self.b_vider.setObjectName("croix")
        self.b_vider.setToolTip("Tout enlever de la liste")
        self.b_vider.setFixedSize(32, 30)
        cv.addLayout(_ligne(t, self.l_compte, None, self.b_vider))
        self.t_liste = QTableWidget(0, 4)
        self.t_liste.setObjectName("liste")
        self.t_liste.horizontalHeader().setVisible(False)
        self.t_liste.verticalHeader().setVisible(False)
        self.t_liste.verticalHeader().setDefaultSectionSize(40)
        self.t_liste.setShowGrid(False)
        self.t_liste.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.t_liste.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.t_liste.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.t_liste.setWordWrap(False)
        self.t_liste.setTextElideMode(Qt.TextElideMode.ElideRight)
        h = self.t_liste.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        h.resizeSection(0, 34)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        h.resizeSection(2, 200)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        h.resizeSection(3, 38)
        self.t_liste.setMinimumHeight(84)
        self.t_liste.setMaximumHeight(170)
        cv.addWidget(self.t_liste)
        self.l_vide = QLabel("Clique sur un produit à gauche pour l'ajouter ici.")
        self.l_vide.setObjectName("discret")
        cv.addWidget(self.l_vide)
        self.b_formats = {}
        colonne = QVBoxLayout()                 # disposition A4 : en colonne, à gauche de l'aperçu
        colonne.setContentsMargins(0, 0, 0, 0)
        colonne.setSpacing(8)
        for cle in arrivages.FORMATS:
            b = QPushButton()
            b.setObjectName("format")
            b.setIcon(_icone_format(cle, 40))
            b.setIconSize(QSize(56 if cle == "gauche_droite" else 28, 40))
            b.setFixedSize(76, 56)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip({"un": "Une affiche sur toute la feuille A4",
                          "haut_bas": "Deux affiches sur la feuille, l'une au-dessus de l'autre",
                          "gauche_droite": "Deux affiches sur la feuille, côte à côte"}[cle])
            b.clicked.connect(lambda _=False, c=cle: self._format(c))
            self.b_formats[cle] = b
            colonne.addWidget(b)
        colonne.addStretch()
        dv.addWidget(bloc)

        self.zone_apercu = _Apercu()
        bas = QHBoxLayout()
        bas.setSpacing(10)
        bas.addLayout(colonne)
        bas.addWidget(self.zone_apercu, 1)
        dv.addLayout(bas, 1)
        self.l_nb = QLabel("")
        self.l_nb.setObjectName("resume")
        b_pdf = QPushButton("📄  PDF")
        b_pdf.setObjectName("secondaire")
        b_pdf.setToolTip("Enregistrer le PDF et l'ouvrir")
        b_pdf.clicked.connect(self.enregistrer_pdf)
        self.b_imprimer = QPushButton("🖨️  Imprimer")
        self.b_imprimer.setObjectName("principal")
        self.b_imprimer.clicked.connect(self.imprimer)
        dv.addLayout(_ligne(self.l_nb, None, b_pdf, self.b_imprimer))
        sp.addWidget(d)
        sp.setStretchFactor(0, 9)
        sp.setStretchFactor(1, 11)
        sp.setSizes([620, 760])

        self.b_vider.clicked.connect(self.vider)
        self._minuterie = QTimer(self, singleShot=True, interval=300)
        self._minuterie.timeout.connect(self._apercu)
        for c, b in self.b_formats.items():
            b.setChecked(c == self.options.get("format"))
        self._remplir_liste()
        self.choisir_source(self.options.get("source", "arrivage"), memoriser=False)

    # ================================================================== pages de gauche
    def _page_arrivages(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.l_resume = QLabel("")
        self.l_resume.setObjectName("resume")
        self.l_resume.setTextFormat(Qt.TextFormat.RichText)
        self.l_badge = QLabel("")
        self.l_badge.setObjectName("badgeNouveau")
        self.b_maj = QPushButton("🔄  Mettre à jour")
        self.b_maj.setObjectName("secondaire")
        self.b_maj.setToolTip("Lit la page Arrivages du site Electro Dépôt")
        self.b_maj.clicked.connect(self.mettre_a_jour)
        b_site = QPushButton("🌐")
        b_site.setObjectName("icone")
        b_site.setFixedSize(34, 32)
        b_site.setToolTip("Voir la page Arrivages sur le site")
        b_site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(arrivages.URL_ARRIVAGES)))
        v.addLayout(_ligne(self.l_resume, self.l_badge, None, self.b_maj, b_site))
        self.champ_a = QLineEdit()
        self.champ_a.setObjectName("recherche")
        self.champ_a.setPlaceholderText("🔎  Chercher : TV, Samsung, cafetière…")
        self.champ_a.setClearButtonEnabled(True)
        self.champ_a.textChanged.connect(lambda _: self._remplir_arrivages())
        v.addWidget(self.champ_a)
        from .flux import Flux
        zc = QWidget()
        fl = Flux(zc, 6)
        self.groupe_cats = QButtonGroup(self)
        for cle, lib in [("", "Tout")] + arrivages.libelles_categories():
            b = QPushButton(lib)
            b.setCheckable(True)
            b.setObjectName("filtre")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setChecked(cle == "")
            b.clicked.connect(lambda _=False, c=cle: self._filtrer(c))
            self.groupe_cats.addButton(b)
            fl.addWidget(b)
        v.addWidget(zc)
        self.b_tout = QPushButton("＋  Tout ajouter")
        self.b_tout.setObjectName("lienAction")
        self.b_tout.clicked.connect(self._tout_arrivages)
        self.b_nouveaux = QPushButton("🆕  Ajouter les nouveaux")
        self.b_nouveaux.setObjectName("lienAction")
        self.b_nouveaux.clicked.connect(self._ajouter_nouveaux)
        self.l_affiches = QLabel("")
        self.l_affiches.setObjectName("discret")
        v.addLayout(_ligne(self.b_tout, 10, self.b_nouveaux, None, self.l_affiches, marges=(2, 0, 4, 0)))
        bloc = QFrame()
        bloc.setObjectName("bloc")
        bv = QVBoxLayout(bloc)
        bv.setContentsMargins(4, 4, 4, 4)
        self.t_arrivages = _TableProduits(self, "arrivage")
        bv.addWidget(self.t_arrivages)
        v.addWidget(bloc, 1)
        return w

    def _page_catalogue(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.l_cat = QLabel("")
        self.l_cat.setObjectName("resume")
        self.l_cat.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.l_cat)
        self.champ_c = QLineEdit()
        self.champ_c.setObjectName("recherche")
        self.champ_c.setPlaceholderText("🔎  Chercher : TV, Samsung, A17, 128…")
        self.champ_c.setClearButtonEnabled(True)
        self._min_c = QTimer(self, singleShot=True, interval=200)
        self._min_c.timeout.connect(self._remplir_catalogue)
        self.champ_c.textChanged.connect(lambda _: self._min_c.start())
        v.addWidget(self.champ_c)
        self.l_cat_info = QLabel("")
        self.l_cat_info.setObjectName("discret")
        v.addWidget(self.l_cat_info)
        bloc = QFrame()
        bloc.setObjectName("bloc")
        bv = QVBoxLayout(bloc)
        bv.setContentsMargins(4, 4, 4, 4)
        self.t_catalogue = _TableProduits(self, "catalogue")
        bv.addWidget(self.t_catalogue)
        v.addWidget(bloc, 1)
        return w

    def _page_main(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        cadre = QFrame()
        cadre.setObjectName("bloc")
        gl = QGridLayout(cadre)
        gl.setContentsMargins(16, 14, 16, 14)
        gl.setHorizontalSpacing(12)
        gl.setVerticalSpacing(10)
        t = QLabel("Nouveau produit")
        t.setObjectName("titreBloc")
        gl.addWidget(t, 0, 0, 1, 2)
        gl.addWidget(QLabel("Nom"), 1, 0)
        self.e_nom = QLineEdit()
        self.e_nom.setObjectName("recherche")
        self.e_nom.setPlaceholderText("Ventilateur colonne 80 cm EDENWOOD")
        gl.addWidget(self.e_nom, 1, 1)
        gl.addWidget(QLabel("Code article"), 2, 0)
        self.e_code = QLineEdit()
        self.e_code.setObjectName("recherche")
        self.e_code.setPlaceholderText("10016655 — pour le code-barres")
        gl.addWidget(self.e_code, 2, 1)
        gl.addWidget(QLabel("Photo"), 3, 0)
        self.b_photo = QPushButton("📷  Choisir une photo")
        self.b_photo.setObjectName("secondaire")
        self.b_photo.clicked.connect(self._choisir_photo)
        self.l_photo = QLabel("facultatif")
        self.l_photo.setObjectName("discret")
        gl.addLayout(_ligne(self.b_photo, self.l_photo, None), 3, 1)
        b_aj = QPushButton("＋  Ajouter à imprimer")
        b_aj.setObjectName("principal")
        b_aj.clicked.connect(self._creer_produit)
        gl.addLayout(_ligne(b_aj, None), 4, 1)
        gl.setColumnStretch(1, 1)
        v.addWidget(cadre)
        t2 = QLabel("Mes produits")
        t2.setObjectName("titreBloc")
        b_sup = QPushButton("🗑️")
        b_sup.setObjectName("icone")
        b_sup.setToolTip("Oublier un produit de « Mes produits »")
        b_sup.setFixedSize(34, 32)
        b_sup.clicked.connect(self._oublier_produit)
        v.addLayout(_ligne(t2, None, b_sup, marges=(2, 4, 0, 0)))
        bloc = QFrame()
        bloc.setObjectName("bloc")
        bv = QVBoxLayout(bloc)
        bv.setContentsMargins(4, 4, 4, 4)
        self.t_mes = _TableProduits(self, "main")
        bv.addWidget(self.t_mes)
        v.addWidget(bloc, 1)
        return w

    def choisir_source(self, cle: str, memoriser: bool = True) -> None:
        if cle not in self.b_sources:
            cle = "arrivage"
        for c, b in self.b_sources.items():
            b.setChecked(c == cle)
        self.pile.setCurrentIndex(ORDRE_SOURCES.index(cle))
        if cle == "arrivage":
            if not self.t_arrivages.lignes:
                self._remplir_arrivages()
        elif cle == "catalogue":
            if self.catalogue is None:
                self._remplir_catalogue()
        else:
            self._remplir_mes()
        if memoriser:
            self.options["source"] = cle
            self._sauver_options()

    # ================================================================== données
    def charger(self) -> None:
        self.donnees = arrivages.charger(self.cat.dossier)
        self.catalogue = None
        self._icones.clear()
        self._remplir_arrivages()
        self.choisir_source(self.options.get("source", "arrivage"), memoriser=False)
        self._minuterie.start()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.donnees["produits"]:
            self.charger()

    def icone_si_prete(self, p: dict):
        return self._icones.get(_cle(p))

    def icone(self, p: dict):
        cle = _cle(p)
        if cle not in self._icones:
            ic = None
            f = retrouver_photo(p.get("photo") or "")
            if f:
                v = _vignette(f)
                img = QPixmap(v) if v else QPixmap()
                if not img.isNull():
                    ic = QIcon(img)
            self._icones[cle] = ic
        return self._icones[cle]

    @staticmethod
    def _cherche(p: dict, mot: str) -> bool:
        t = (p.get("nom", "") + " " + p.get("code", "")).lower()
        return all(m in t for m in mot.split())

    def _remplir_arrivages(self) -> None:
        mot = self.champ_a.text().strip().lower()
        vis = [p for p in self.donnees["produits"]
               if (not self.filtre or p.get("categorie") == self.filtre) and (not mot or self._cherche(p, mot))]
        self.t_arrivages.remplir(vis)
        n = len(self.donnees["produits"])
        nouv = sum(1 for p in self.donnees["produits"] if p.get("nouveau"))
        if not n:
            self.l_resume.setText("Pas encore lus : clique sur <b>Mettre à jour</b>.")
        else:
            date = (self.donnees.get("date") or "?").replace("/2026", "").replace("/2027", "")
            self.l_resume.setText(f"<b style='color:#1C1F24'>{n} produits</b>&nbsp; · &nbsp;mis à jour le {date}")
        self.l_badge.setText(f"{nouv} nouveau{'x' if nouv > 1 else ''}")
        self.l_badge.setVisible(nouv > 0)
        self.b_nouveaux.setText(f"🆕  Ajouter les {nouv} nouveaux" if nouv > 1 else "🆕  Ajouter le nouveau")
        self.b_nouveaux.setVisible(nouv > 0)
        self.l_affiches.setText(f"{len(vis)} affiché{'s' if len(vis) > 1 else ''}" if self.filtre or
                                self.champ_a.text().strip() else "")
        self._texte_tout()

    def _texte_tout(self) -> None:
        vis = self.t_arrivages.lignes
        self.b_tout.setText("✖  Tout enlever" if vis and all(self.contient(p) for p in vis) else "＋  Tout ajouter")

    def _remplir_catalogue(self) -> None:
        if self.catalogue is None:
            try:
                self.catalogue = [p for p in self.cat.base.catalogue_complet() if not p.get("retire")]
            except Exception:
                self.catalogue = []
        mot = self.champ_c.text().strip().lower()
        vis = [p for p in self.catalogue if not mot or self._cherche(p, mot)]
        total = len(vis)
        vis = vis[:MAX_CATALOGUE]
        self.t_catalogue.remplir(vis)
        if not self.catalogue:
            self.l_cat_info.setText("Pas encore de catalogue :\nclique sur « Catalogue hors ligne » en haut.")
        elif total > len(vis):
            self.l_cat_info.setText(f"Les {len(vis)} premiers sur {total} : cherche un mot pour trouver les autres.")
        else:
            self.l_cat_info.setText(f"{total} trouvé{'s' if total > 1 else ''}" if mot else "")
        self.l_cat_info.setVisible(bool(self.l_cat_info.text()))
        self.l_cat.setText(f"<b style='color:#1C1F24'>{len(self.catalogue)} produits</b>&nbsp; · &nbsp;catalogue hors ligne")

    def _remplir_mes(self) -> None:
        self.t_mes.remplir(arrivages.mes_produits(self.cat.dossier))

    def _filtrer(self, cle: str) -> None:
        self.filtre = cle
        self._remplir_arrivages()

    # ================================================================== liste « À imprimer »
    def contient(self, p: dict) -> bool:
        k = _cle(p)
        return any(q["cle"] == k for q in self.liste)

    def basculer(self, p: dict, source: str) -> None:
        k = _cle(p)
        if self.contient(p):
            self.liste = [q for q in self.liste if q["cle"] != k]
        else:
            self._ajouter(p, source)
            self._voir = len(self.liste) - 1          # l'aperçu va sur la feuille de ce produit
        self._liste_changee()

    def _ajouter(self, p: dict, source: str) -> None:
        if self.contient(p):
            return
        self.liste.append({"cle": _cle(p), "code": p.get("code", ""), "nom": p.get("nom", ""),
                           "photo": p.get("photo", ""), "ean": p.get("ean", ""), "source": source,
                           "bandeau": "arrivage" if source == "arrivage" else "reserve"})

    def _tout_arrivages(self) -> None:
        vis = self.t_arrivages.lignes
        if vis and all(self.contient(p) for p in vis):
            cles = {_cle(p) for p in vis}
            self.liste = [q for q in self.liste if q["cle"] not in cles]
        else:
            for p in vis:
                self._ajouter(p, "arrivage")
        self._liste_changee()

    def _ajouter_nouveaux(self) -> None:
        for p in self.donnees["produits"]:
            if p.get("nouveau"):
                self._ajouter(p, "arrivage")
        self._liste_changee()

    def vider(self) -> None:
        self.liste = []
        self._liste_changee()

    def _liste_changee(self) -> None:
        self.cat.base.ecrire_valeur("arrivages_liste", json.dumps(self.liste, ensure_ascii=False))
        self._remplir_liste()
        for t in (self.t_arrivages, self.t_catalogue, self.t_mes):
            t.rafraichir_marques()
        self._texte_tout()
        self._minuterie.start()

    def _remplir_liste(self) -> None:
        t = self.t_liste
        t.setRowCount(len(self.liste))
        for r, p in enumerate(self.liste):
            src = QTableWidgetItem(SOURCES.get(p.get("source"), ""))
            src.setToolTip(AIDE_SOURCES.get(p.get("source"), ""))
            src.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            t.setItem(r, 0, src)
            it = QTableWidgetItem(p["nom"])
            it.setToolTip(p["nom"])
            t.setItem(r, 1, it)
            t.setCellWidget(r, 2, self._choix_bandeau(p))
            b = QPushButton("✖")
            b.setObjectName("croix")
            b.setToolTip("Enlever de la liste")
            b.setFixedSize(30, 28)
            b.clicked.connect(lambda _=False, k=p["cle"]: self._enlever(k))
            t.setCellWidget(r, 3, b)
        n = len(self.liste)
        t.setVisible(n > 0)
        t.setFixedHeight(min(4, max(1, n)) * 40 + 4)
        t.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if n > 4 else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.l_vide.setVisible(n == 0)
        self.l_compte.setText(str(n))
        self.b_vider.setVisible(n > 0)
        par = 1 if self.options.get("format", "un") == "un" else 2
        f = -(-n // par)
        self.l_nb.setText(f"{n} affiche{'s' if n > 1 else ''} · {f} feuille{'s' if f > 1 else ''}" if n else "")

    def _choix_bandeau(self, p: dict) -> QWidget:
        w = QWidget()
        w.setFixedWidth(196)
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 5, 8, 5)
        h.setSpacing(0)
        for i, (cle, lib) in enumerate((("arrivage", "ARRIVAGE"), ("reserve", "RÉSERVE"))):
            b = QPushButton(lib)
            b.setCheckable(True)
            b.setChecked(p.get("bandeau") == cle)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            coin = "border-top-left-radius: 6px; border-bottom-left-radius: 6px;" if i == 0 else \
                "border-top-right-radius: 6px; border-bottom-right-radius: 6px; border-left: none;"
            b.setStyleSheet("QPushButton { font-weight: 800; font-size: 9pt; padding: 3px 10px; border: 1.5px solid #1C1F24;"
                            f" border-radius: 0; {coin} background: white; color: #1C1F24; }}"
                            "QPushButton:checked { background: #1C1F24; color: #FFB900; }")
            b.clicked.connect(lambda _=False, k=p["cle"], c=cle: self._bandeau(k, c))
            h.addWidget(b, 1)
        return w

    def _bandeau(self, cle: str, val: str) -> None:
        for q in self.liste:
            if q["cle"] == cle:
                q["bandeau"] = val
        self._liste_changee()

    def _enlever(self, cle: str) -> None:
        self.liste = [q for q in self.liste if q["cle"] != cle]
        self._liste_changee()

    def _format(self, val: str) -> None:
        self.options["format"] = val
        self._sauver_options()
        for c, b in self.b_formats.items():
            b.setChecked(c == val)
        self._remplir_liste()
        self._minuterie.start()

    def _sauver_options(self) -> None:
        self.cat.base.ecrire_valeur("arrivages_options", json.dumps(self.options))

    # ================================================================== produit à la main
    def _choisir_photo(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Photo du produit", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if f:
            from pathlib import Path
            self._photo_choisie = f
            self.l_photo.setText("✔ " + Path(f).name)

    def _creer_produit(self) -> None:
        nom = self.e_nom.text().strip()
        if not nom:
            QMessageBox.information(self, "Produit à la main", "Écris au moins le nom du produit.")
            return
        try:
            p = arrivages.ajouter_mon_produit(nom, self.e_code.text(), self._photo_choisie, self.cat.dossier)
        except Exception as e:
            QMessageBox.warning(self, "Produit à la main", f"Impossible d'enregistrer ce produit :\n{e}")
            return
        self._icones.pop(_cle(p), None)
        self.liste = [q for q in self.liste if q["cle"] != _cle(p)]
        self._ajouter(p, "main")
        self._voir = len(self.liste) - 1
        self.e_nom.clear()
        self.e_code.clear()
        self._photo_choisie = ""
        self.l_photo.setText("facultatif")
        self._remplir_mes()
        self._liste_changee()

    def _oublier_produit(self) -> None:
        mes = arrivages.mes_produits(self.cat.dossier)
        if not mes:
            return
        from PySide6.QtWidgets import QInputDialog
        noms = [p["nom"] + (f" · {p['code']}" if p.get("code") else "") for p in mes]
        choix, ok = QInputDialog.getItem(self, "Oublier un produit", "Produit à retirer de « Mes produits » :",
                                         noms, 0, False)
        if ok and choix in noms:
            p = mes.pop(noms.index(choix))
            arrivages.enregistrer_mes_produits(mes, self.cat.dossier)
            self.liste = [q for q in self.liste if q["cle"] != _cle(p)]
            self._remplir_mes()
            self._liste_changee()

    # ================================================================== site
    def mettre_a_jour(self) -> None:
        from PySide6.QtCore import QObject, Signal

        from . import taches
        self._arret = False
        dlg = QProgressDialog("Lecture de la page Arrivages du site…", "Arrêter", 0, 0, self)
        dlg.setWindowTitle("Arrivages")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.canceled.connect(lambda: setattr(self, "_arret", True))
        self._dlg = dlg
        self.b_maj.setEnabled(False)

        class _P(QObject):
            pas = Signal(int, int, str)

        self._p = _P()
        self._p.pas.connect(self._progres)
        taches.lancer(arrivages.mettre_a_jour, self.cat.client, self.cat.dossier,
                      lambda i, n, t: self._p.pas.emit(i, n, t), lambda: self._arret,
                      fini=self._fini, erreur=self._erreur)

    def _progres(self, i: int, n: int, t: str) -> None:
        dlg = self._dlg                      # gardé ici : la fenêtre peut se fermer pendant la mise à jour
        if dlg is None:
            return
        dlg.setLabelText(t)
        dlg.setMaximum(max(n, 1))
        dlg.setValue(min(i, n))

    def _fin_dialogue(self) -> None:
        self.b_maj.setEnabled(True)
        dlg, self._dlg = self._dlg, None
        if dlg is not None:
            dlg.close()

    def _fini(self, d) -> None:
        self._fin_dialogue()
        self.donnees = arrivages.charger(self.cat.dossier)
        self._icones.clear()
        self._remplir_arrivages()
        self._liste_changee()

    def _erreur(self, e) -> None:
        self._fin_dialogue()
        QMessageBox.warning(self, "Arrivages", str(e) or "La lecture du site a échoué.")

    # ================================================================== PDF
    def _apercu(self) -> None:
        if not self.liste:
            self.doc = None
            self.zone_apercu.texte("L'aperçu des affiches apparaîtra ici.")
            return
        try:
            self.doc = arrivages.creer_pdf(self.liste, "arrivage", self.options.get("format", "un"))
        except Exception as e:
            self.doc = None
            self.zone_apercu.texte(f"Aperçu impossible :\n{e}")
            return
        voir, self._voir = getattr(self, "_voir", None), None
        par = 1 if self.options.get("format", "un") == "un" else 2
        self.zone_apercu.montrer(self.doc, None if voir is None else voir // par)

    def enregistrer_pdf(self) -> None:
        self._apercu()
        if self.doc is None:
            return
        from datetime import datetime
        dest = paths.output_dir() / ("Arrivages et reserve" + datetime.now().strftime(" %Y-%m-%d %Hh%M") + ".pdf")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            self.doc.save(dest)
        except (PermissionError, OSError) as e:
            QMessageBox.warning(self, "PDF", f"Impossible d'enregistrer le PDF :\n{e}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(dest)))

    def imprimer(self) -> None:
        self._apercu()
        if self.doc is None:
            return
        from . import impression
        try:
            impression.imprimer(self, self.doc, "Arrivages et réserve")
        except Exception as e:
            QMessageBox.critical(self, "Impression impossible", str(e))
