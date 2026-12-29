"""Dibuixa la targeta d'un logro. L'emulador nomes l'ha de copiar a la pantalla."""
import os
import struct

from PIL import Image, ImageDraw, ImageFont

import logros_dos as nucli
from logros_dos import cami_imatge

BLAU, BLANC, GROC, CIAN = (0, 0, 170), (255, 255, 255), (255, 255, 85), (85, 255, 255)
FONTS = {"normal": ("segoeui.ttf", "DejaVuSans.ttf"),
         "negreta": ("segoeuib.ttf", "DejaVuSans-Bold.ttf")}


def lletra(estil, mida):
    for nom in FONTS[estil]:
        try:
            return ImageFont.truetype(nom, mida)
        except OSError:
            pass
    return ImageFont.load_default(mida)


def imatge(logro, mida):
    """La del logro o, si no en te, una medalla."""
    if logro.get("truc"):
        im = Image.new("RGB", (mida, mida), (85, 0, 0))
        d, a = ImageDraw.Draw(im), mida // 4
        for x in ((a, a, mida - a, mida - a), (a, mida - a, mida - a, a)):
            d.line(x, fill=(255, 85, 85), width=max(mida // 8, 2))
        return im
    cami = cami_imatge(logro)
    if cami:
        try:
            with Image.open(cami, formats=["PNG"]) as im:
                return im.convert("RGB").resize((mida, mida), Image.LANCZOS)
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    g = mida * 4  # es dibuixa gran i es redueix, per suavitzar les vores
    im = Image.new("RGB", (g, g), (0, 0, 85))
    d = ImageDraw.Draw(im)
    d.polygon([(g * .28, 0), (g * .45, 0), (g * .55, g * .5), (g * .4, g * .5)], fill=(170, 0, 0))
    d.polygon([(g * .72, 0), (g * .55, 0), (g * .45, g * .5), (g * .6, g * .5)], fill=(255, 85, 85))
    d.ellipse((g * .22, g * .36, g * .78, g * .92), fill=(170, 85, 0))
    d.ellipse((g * .28, g * .42, g * .72, g * .86), fill=GROC)
    return im.resize((mida, mida), Image.LANCZOS)


def retalla(text, font, ample):
    if font.getlength(text) <= ample:
        return text
    while text and font.getlength(text + "...") > ample:
        text = text[:-1]
    return text.rstrip() + "..."


MARGE, AMPLE_MAX = 7, 360  # pixels de la finestra, a mida normal


def targeta(logro, linies, escala):
    """«linies» es una llista de (text, estil, mida, color). L'amplada s'ajusta al text."""
    fonts = [lletra(estil, mida * escala) for _, estil, mida, _ in linies]
    altures = [round(mida * 1.3 * escala) for _, _, mida, _ in linies]
    marge = MARGE * escala
    costat = sum(altures)
    alt, x = costat + 2 * marge, costat + 2 * marge + 2 * escala
    espai = AMPLE_MAX * escala - x - marge
    textos = [retalla(text, f, espai) for (text, *_), f in zip(linies, fonts)]
    ample = x + round(max(f.getlength(text) for text, f in zip(textos, fonts))) + marge + 2 * escala

    im = Image.new("RGB", (ample, alt), BLAU)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, ample - 1, alt - 1), outline=BLANC, width=escala)
    im.paste(imatge(logro, costat), (marge, marge))
    y = marge
    for text, f, a, (_, _, _, color) in zip(textos, fonts, altures, linies):
        d.text((x, y + a / 2), text, font=f, fill=color, anchor="lm")
        y += a
    return im


AVIS_TRUC = {"truc": True}


def targetes(logro):
    """La mateixa targeta a dues mides: la gran es per a pantalles de molta resolucio."""
    en = nucli.IDIOMA == "en"
    if logro.get("truc"):
        textos = (("DosAchievements", "Cheat blocked", "Not available while achievements are on") if en else
                  ("DosAchievements", "Truco bloqueado", "Con los logros activados no se pueden usar"))
    else:
        punts = f"{logro['punts']} " + ("point" if en else "punto") + ("" if logro["punts"] == 1 else "s")
        textos = (("Achievement unlocked" if en else "Logro desbloqueado") + " · " + punts,
                  logro["titol"], logro["descripcio"])
    linies = [(textos[0], "normal", 11, CIAN), (textos[1], "negreta", 14, GROC), (textos[2], "normal", 11, BLANC)]
    return [targeta(logro, linies, escala) for escala in (2, 1)]


def escriu(logro, cami):
    """Deixa l'avis a l'emulador. S'escriu a part i es reanomena perque no el llegeixi a mitges."""
    tmp = cami + ".tmp"
    with open(tmp, "wb") as f:
        for im in targetes(logro):
            f.write(struct.pack("<HH", *im.size) + im.tobytes("raw", "BGRX"))
    os.replace(tmp, cami)
