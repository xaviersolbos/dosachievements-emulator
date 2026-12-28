"""Dibuixa la targeta d'un logro. L'emulador nomes l'ha de copiar a la pantalla."""
import os
import struct

from PIL import Image, ImageDraw, ImageFont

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


def targeta(logro, ample, alt, marge, linies):
    """«linies» es una llista de (text, estil, mida, color)."""
    im = Image.new("RGB", (ample, alt), BLAU)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, ample - 1, alt - 1), outline=BLANC)
    if marge > 4:
        d.rectangle((2, 2, ample - 3, alt - 3), outline=BLANC)
    costat = alt - 2 * marge
    im.paste(imatge(logro, costat), (marge, marge))
    x, espai = marge + costat + marge + 2, ample - costat - 4 * marge
    altures = [mida * 1.25 for _, _, mida, _ in linies]
    y = (alt - sum(altures)) / 2
    for (text, estil, mida, color), a in zip(linies, altures):
        f = lletra(estil, mida)
        d.text((x, y + a / 2), retalla(text, f, espai), font=f, fill=color, anchor="lm")
        y += a
    return im


def avis_truc(fitxa):
    return {"truc": True, "titol": "Logros desactivados", "descripcio":
            "Vuelve al menú para activarlos" if fitxa.get("partida")
            else "Reabre el juego para activarlos"}


def targetes(logro):
    if logro.get("truc"):
        punts = curt = "Has usado un truco"
    else:
        curt, punts = "Logro desbloqueado", f"Logro desbloqueado · {logro['punts']} puntos"
    return [targeta(logro, 340, 76, 8, [(punts, "normal", 13, CIAN),
                                        (logro["titol"], "negreta", 18, GROC),
                                        (logro["descripcio"], "normal", 13, BLANC)]),
            targeta(logro, 200, 36, 4, [(curt, "normal", 10, CIAN),
                                        (logro["titol"], "negreta", 12, GROC)])]


def escriu(logro, cami):
    """Deixa l'avis a l'emulador. S'escriu a part i es reanomena perque no el llegeixi a mitges."""
    tmp = cami + ".tmp"
    with open(tmp, "wb") as f:
        for im in targetes(logro):
            f.write(struct.pack("<HH", *im.size) + im.tobytes("raw", "BGRX"))
    os.replace(tmp, cami)
