"""Accès à Internet, y compris sur un réseau d'entreprise (magasin).

Le navigateur et les logiciels « Windows » traversent le filtre de l'entreprise grâce aux réglages
Internet de Windows : passage obligé (proxy, souvent automatique), mot de passe Windows du proxy,
certificats de l'entreprise. Python ne les utilise pas tout seul.

Ici, chaque requête :
1. part avec « requests », en faisant confiance aux certificats de Windows (en plus des habituels) ;
2. si ça échoue sur Windows (pas de connexion, certificat refusé, proxy), elle repart par WinINet,
   la brique Internet de Windows : exactement les mêmes réglages que le navigateur.
Dès que WinINet a servi, on le garde (aussi au prochain lancement).
"""
from __future__ import annotations

import ssl
import sys
import threading
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
_verrou = threading.Lock()
_mode: str | None = None              # "python" | "windows" (None : pas encore décidé)


def _fichier_mode() -> Path | None:
    try:
        from . import paths
        return paths.data_dir() / "reseau.txt"
    except Exception:
        return None


def mode() -> str:
    global _mode
    if _mode is None:
        _mode = "python"
        f = _fichier_mode()
        try:
            if sys.platform == "win32" and f and f.read_text(encoding="utf-8").strip() == "windows":
                _mode = "windows"
        except OSError:
            pass
    return _mode


def _retenir(m: str) -> None:
    global _mode
    _mode = m
    f = _fichier_mode()
    try:
        if f:
            f.write_text(m, encoding="utf-8")
    except OSError:
        pass


# --------------------------------------------------------------------------- requests + certificats
def contexte_ssl() -> ssl.SSLContext:
    """Certificats de Windows (dont ceux de l'entreprise) + ceux livrés avec Python."""
    ctx = ssl.create_default_context()            # sur Windows : magasins « ROOT » et « CA » du système
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


class _Adaptateur(HTTPAdapter):
    def __init__(self, *a, **k):
        self._ctx = contexte_ssl()
        super().__init__(*a, **k)

    def init_poolmanager(self, *a, **k):
        k["ssl_context"] = self._ctx
        return super().init_poolmanager(*a, **k)

    def proxy_manager_for(self, *a, **k):
        k["ssl_context"] = self._ctx
        return super().proxy_manager_for(*a, **k)


def session() -> requests.Session:
    s = requests.Session()
    s.mount("https://", _Adaptateur())
    return s


_session_commune: requests.Session | None = None


def _commune() -> requests.Session:
    global _session_commune
    if _session_commune is None:
        _session_commune = session()
    return _session_commune


# --------------------------------------------------------------------------- WinINet (Windows)
class Reponse:
    """Ce dont le logiciel se sert d'une réponse « requests »."""

    def __init__(self, url: str, status: int, contenu: bytes, entetes: dict):
        self.url = url
        self.status_code = status
        self.content = contenu
        self.headers = entetes
        self.encoding = "utf-8"

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding or "utf-8", "replace")

    def json(self):
        import json
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} pour {self.url}")

    def iter_content(self, taille: int = 65536):
        for i in range(0, len(self.content), taille):
            yield self.content[i:i + taille]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def get_windows(url: str, entetes: dict | None = None, timeout=(8, 20)) -> Reponse:
    """GET par WinINet : proxy automatique, mot de passe Windows du proxy et certificats de Windows."""
    if sys.platform != "win32":
        raise OSError("WinINet n'existe que sur Windows")
    import ctypes
    from ctypes import wintypes

    wi = ctypes.WinDLL("wininet", use_last_error=True)
    H = ctypes.c_void_p
    wi.InternetOpenW.restype = H
    wi.InternetOpenW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    wi.InternetOpenUrlW.restype = H
    wi.InternetOpenUrlW.argtypes = [H, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    wi.InternetReadFile.restype = wintypes.BOOL
    wi.InternetReadFile.argtypes = [H, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    wi.HttpQueryInfoW.restype = wintypes.BOOL
    wi.HttpQueryInfoW.argtypes = [H, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD),
                                  ctypes.POINTER(wintypes.DWORD)]
    wi.InternetQueryOptionW.restype = wintypes.BOOL
    wi.InternetQueryOptionW.argtypes = [H, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    wi.InternetSetOptionW.restype = wintypes.BOOL
    wi.InternetSetOptionW.argtypes = [H, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    wi.InternetCloseHandle.restype = wintypes.BOOL
    wi.InternetCloseHandle.argtypes = [H]

    PRECONFIG = 0
    FLAGS = 0x80000000 | 0x04000000 | 0x00000200 | 0x00000100   # RELOAD | NO_CACHE_WRITE | NO_UI | PRAGMA_NOCACHE
    co, lu = (timeout if isinstance(timeout, tuple) else (timeout, timeout))

    h = wi.InternetOpenW(UA, PRECONFIG, None, None, 0)
    if not h:
        raise OSError(f"WinINet indisponible (erreur {ctypes.get_last_error()})")
    u = None
    try:
        for opt, val in ((2, co), (6, lu), (5, lu)):        # CONNECT, RECEIVE, SEND timeouts (ms)
            d = wintypes.DWORD(int(val * 1000))
            wi.InternetSetOptionW(h, opt, ctypes.byref(d), ctypes.sizeof(d))
        lignes = "".join(f"{k}: {v}\r\n" for k, v in (entetes or {}).items())
        u = wi.InternetOpenUrlW(h, url, lignes or None, 0xFFFFFFFF if lignes else 0, FLAGS, None)
        if not u:
            raise requests.ConnectionError(f"WinINet : connexion impossible (erreur {ctypes.get_last_error()})")
        statut = wintypes.DWORD(0)
        t = wintypes.DWORD(ctypes.sizeof(statut))
        wi.HttpQueryInfoW(u, 19 | 0x20000000, ctypes.byref(statut), ctypes.byref(t), None)   # STATUS_CODE | NUMBER
        tampon = ctypes.create_unicode_buffer(4096)
        t = wintypes.DWORD(ctypes.sizeof(tampon))
        url_finale = tampon.value if wi.InternetQueryOptionW(u, 34, tampon, ctypes.byref(t)) else url  # OPTION_URL
        ct = ctypes.create_unicode_buffer(512)
        t = wintypes.DWORD(ctypes.sizeof(ct))
        type_ = ct.value if wi.HttpQueryInfoW(u, 1, ct, ctypes.byref(t), None) else ""          # CONTENT_TYPE
        morceaux = []
        bloc = ctypes.create_string_buffer(65536)
        n = wintypes.DWORD(0)
        while True:
            if not wi.InternetReadFile(u, bloc, len(bloc), ctypes.byref(n)):
                raise requests.ConnectionError(f"WinINet : lecture interrompue (erreur {ctypes.get_last_error()})")
            if n.value == 0:
                break
            morceaux.append(bloc.raw[:n.value])
        contenu = b"".join(morceaux)
        return Reponse(url_finale or url, int(statut.value or 0), contenu,
                       {"Content-Type": type_, "Content-Length": str(len(contenu))})
    finally:
        if u:
            wi.InternetCloseHandle(u)
        wi.InternetCloseHandle(h)


# --------------------------------------------------------------------------- une requête
ERREURS_RESEAU = (requests.ConnectionError, requests.Timeout, requests.exceptions.SSLError,
                  requests.exceptions.ProxyError, OSError)


def get(url: str, sess: requests.Session | None = None, timeout=(8, 20), headers: dict | None = None, **k):
    """GET qui passe aussi sur le réseau du magasin. Réponse au format « requests »."""
    params = k.pop("params", None)
    if params:
        from urllib.parse import urlencode
        url = url + ("&" if "?" in url else "?") + urlencode(params, doseq=True)
    k.pop("stream", None)
    entetes = dict((sess.headers if sess is not None else {}) or {})
    entetes.update(headers or {})
    if mode() == "windows":
        try:
            return get_windows(url, entetes, timeout)
        except Exception:
            if sys.platform != "win32":
                raise
            # WinINet a échoué cette fois : on retente par Python juste en dessous
    try:
        return (sess or _commune()).get(url, timeout=timeout, headers=headers, **k)
    except ERREURS_RESEAU as e:
        if sys.platform != "win32":
            raise
        try:
            r = get_windows(url, entetes, timeout)
        except Exception:
            raise e
        _retenir("windows")
        return r


# --------------------------------------------------------------------------- diagnostic
def proxy_windows() -> str:
    """Réglage du proxy de Windows, en clair (pour le test)."""
    if sys.platform != "win32":
        return "pas sur Windows"
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        def val(n):
            try:
                return winreg.QueryValueEx(k, n)[0]
            except OSError:
                return None
        if val("AutoConfigURL"):
            return "automatique (script de configuration)"
        if val("ProxyEnable") and val("ProxyServer"):
            return f"fixe : {val('ProxyServer')}"
        return "aucun (connexion directe)"
    except Exception:
        return "inconnu"


TESTS = (("Site Electro Dépôt", "https://www.electrodepot.fr/"),
         ("Mises à jour de Dépôt Print", "https://raw.githubusercontent.com/flowraison6621/DepotPrint-mises-a-jour/main/derniere.json"))


def _essai(f) -> tuple[bool, str]:
    try:
        r = f()
        if r.status_code < 400:
            return True, f"OK ({r.status_code})"
        return False, f"le site répond « code {r.status_code} » (bloqué ou refusé)"
    except requests.exceptions.SSLError:
        return False, "certificat refusé (filtre de l'entreprise)"
    except requests.exceptions.ProxyError:
        return False, "le proxy de l'entreprise refuse"
    except requests.Timeout:
        return False, "pas de réponse (délai dépassé)"
    except requests.ConnectionError:
        return False, "pas de connexion"
    except Exception as e:
        return False, str(e) or e.__class__.__name__


def diagnostic() -> list[tuple[str, str, bool | None, str]]:
    """[(quoi, méthode, réussi, détail)] ; réussi = None pour une simple information."""
    out = [("Proxy de Windows", "", None, proxy_windows())]
    for nom, url in TESTS:
        ok, d = _essai(lambda: _commune().get(url, timeout=(6, 12), headers={"User-Agent": UA}))
        out.append((nom, "Python", ok, d))
        if sys.platform == "win32":
            ok2, d2 = _essai(lambda: get_windows(url, {"User-Agent": UA}, (6, 12)))
            out.append((nom, "Windows", ok2, d2))
            if ok2 and not ok:
                _retenir("windows")
    return out
