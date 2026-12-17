"""Vyčištění fotky not, aby vypadala jako sken.

1. najde list papíru a srovná perspektivu (fotka focená šikmo),
2. dorovná náklon podle notových osnov (ty jsou vždy vodorovné),
3. odstraní stín a nerovnoměrné osvětlení, papír vybělí.
"""
import logging

import cv2
import numpy as np
from PIL import Image

log = logging.getLogger("notovnik.photo")


def _order(pts):
    pts = pts.reshape(4, 2).astype("float32")
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.array([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]], dtype="float32")


def _find_page(gray):
    """Vrátí 4 rohy listu (v souřadnicích gray), nebo None."""
    h, w = gray.shape
    scale = 1000.0 / max(h, w)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    if scale >= 1:
        scale = 1.0
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    area_img = small.shape[0] * small.shape[1]
    candidates = []
    # a) papír je světlejší než okolí
    _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    candidates.append(th)
    # b) hrany
    edges = cv2.dilate(cv2.Canny(blur, 50, 150), np.ones((5, 5), np.uint8))
    candidates.append(edges)
    for mask in candidates:
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:3]:
            area = cv2.contourArea(c)
            if area < 0.25 * area_img:
                break
            if area > 0.98 * area_img:  # obrys celého obrázku = list zabírá celou fotku
                continue
            hull = cv2.convexHull(c)
            peri = cv2.arcLength(hull, True)
            for eps in (0.02, 0.03, 0.05):
                approx = cv2.approxPolyDP(hull, eps * peri, True)
                if len(approx) == 4:
                    return _order(approx) / scale
    return None


def _warp(img, quad):
    tl, tr, br, bl = quad
    w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype="float32")
    m = cv2.getPerspectiveTransform(quad, dst)
    return cv2.warpPerspective(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _skew_angle(gray):
    """Náklon podle dlouhých vodorovných čar (notové linky)."""
    h, w = gray.shape
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    lines = cv2.HoughLinesP(bw, 1, np.pi / 1800, threshold=200, minLineLength=int(w * 0.35), maxLineGap=int(w * 0.02))
    if lines is None:
        return 0.0
    angles = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 15:
            angles.append(a)
    return float(np.median(angles)) if len(angles) >= 3 else 0.0


def _rotate(gray, angle):
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _flatten_light(gray):
    """Odstraní stíny: vydělí obraz odhadem pozadí (papíru)."""
    h, w = gray.shape
    k = max(15, (min(h, w) // 40) | 1)
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.medianBlur(bg, 21)
    norm = cv2.divide(gray, bg, scale=255)
    # kontrast: papír úplně bílý, inkoust tmavý
    lo = np.percentile(norm, 1)
    hi = min(245.0, float(np.median(norm)) - 12)  # medián = papír → bude čistě bílý
    out = np.clip((norm.astype(np.float32) - lo) * 255.0 / max(hi - lo, 1), 0, 255).astype(np.uint8)
    return out


def looks_like_photo(img: Image.Image) -> bool:
    """Sken / export z PDF má téměř bílé okraje; fotka ne."""
    g = np.asarray(img.convert("L").resize((200, 280)))
    border = np.concatenate([g[:8].ravel(), g[-8:].ravel(), g[:, :8].ravel(), g[:, -8:].ravel()])
    return not (np.median(border) > 235 and np.std(border) < 12)


def clean(img: Image.Image) -> tuple[Image.Image, dict]:
    """Vrátí vyčištěný obrázek (odstíny šedi) a informace, co se s ním dělo."""
    info = {"page_found": False, "skew": 0.0}
    rgb = np.asarray(img.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if max(gray.shape) > 4200:  # zbytečně velké fotky zmenšit
        s = 4200 / max(gray.shape)
        gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    quad = _find_page(gray)
    if quad is not None:
        gray = _warp(gray, quad)
        info["page_found"] = True
    angle = _skew_angle(gray)
    if 0.1 < abs(angle) < 15:
        gray = _rotate(gray, angle)
        info["skew"] = round(angle, 2)
    gray = _flatten_light(gray)
    return Image.fromarray(gray, "L"), info
