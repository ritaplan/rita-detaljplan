"""En sida i en pdf som bild, hel eller en förstorad del av den, för AI-assistenten.

En pdf som bifogas i chatten förminskas till ungefär 1 300 bildpunkter på långsidan innan AI:n ser den. På en plankarta i A1 går
små siffror då inte att läsa. Här ritas delen direkt ur filen i den upplösning som behövs. Bilden ritas av GDAL, som följer med
QGIS."""
from __future__ import annotations

import contextlib
import math
from pathlib import Path
from typing import Callable, Optional

from osgeo import gdal
from qgis.PyQt.QtCore import QBuffer, QIODevice, Qt
from qgis.PyQt.QtGui import QImage, QTransform

LONG_SIDE = 1600  # bildpunkter
MAX_BYTES = 700_000  # appen tar emot högst ungefär 1 MB per svar, och bilden växer med en tredjedel när den kodas som text
LARGE_SHEET = 95.0  # cm: större ark än A1 delas i fler delar
HUGE_SHEET = 130.0  # cm
MAX_SHEET = 12000  # bildpunkter: hela arket i större skala än så klarar poppler inte alltid, och bilden blir då vit utan fel
IMAGES = {".tif": "GTiff", ".tiff": "GTiff", ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}  # inskannade kartor är inte alltid pdf:er
SCAN_DPI = 300  # när bilden inte säger det själv
MAX_READ = 6000  # bildpunkter som läses ur en inskannad bild innan den förminskas
MAX_SCALE = 20.0  # bildpunkter per punkt (1/72 tum)
QUALITIES = (88, 78, 66, 54)


class PdfError(Exception):
    """Pdf:en gick inte att läsa. Texten visas för användaren."""


def tiles(width: float, height: float) -> list[tuple[int, int, int, int]]:
    """Delarna en karta behöver läsas i, i procent av sidan. De går omlott, så att en siffra i skarven syns hel i någon av dem."""
    size = max(width, height)
    long, short = (5, 4) if size > HUGE_SHEET else (4, 3) if size > LARGE_SHEET else (3, 2)
    across, down = (long, short) if width >= height else (short, long)

    def cut(count: int) -> list[tuple[int, int]]:
        return [(max(0, round(100 * n / count) - 2), min(100, round(100 * (n + 1) / count) + 2)) for n in range(count)]
    return [(left, top, right, bottom) for top, bottom in cut(down) for left, right in cut(across)]


def around(part: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Delen med lite marginal, och aldrig så liten att man inte ser vad som står bredvid."""
    def widen(low: float, high: float) -> tuple[float, float]:
        extra = max((high - low) * 0.15, (4 - (high - low)) / 2, 0.5)
        return max(0.0, low - extra), min(100.0, high + extra)
    (left, right), (top, bottom) = widen(part[0], part[2]), widen(part[1], part[3])
    return left, top, right, bottom


def _open(path: str, page: int, dpi: float):
    with contextlib.ExitStack() as stack:
        if hasattr(gdal, "ExceptionMgr"):
            stack.enter_context(gdal.ExceptionMgr(useExceptions=True))
        try:
            found = gdal.OpenEx(f"PDF:{page}:{path}", gdal.OF_RASTER, allowed_drivers=["PDF"], open_options=[f"DPI={dpi:.4f}"])
        except RuntimeError as exc:
            raise PdfError(f"Sida {page} i {Path(path).name} gick inte att öppna: {exc}") from exc
    if found is None:
        raise PdfError(f"Sida {page} i {Path(path).name} gick inte att öppna.")
    return found


def readable(path: str) -> bool:
    return Path(path).suffix.lower() in (".pdf", *IMAGES)


def _image(path: str, page: int):
    """En inskannad bild. En tif kan ha flera sidor."""
    driver = IMAGES[Path(path).suffix.lower()]
    with contextlib.ExitStack() as stack:
        if hasattr(gdal, "ExceptionMgr"):
            stack.enter_context(gdal.ExceptionMgr(useExceptions=True))
        try:
            found = gdal.OpenEx(path, gdal.OF_RASTER, allowed_drivers=[driver])
            pages = found.GetSubDatasets() if found is not None and driver == "GTiff" else []
            if found is not None and 1 <= page <= len(pages):
                found = gdal.OpenEx(pages[page - 1][0], gdal.OF_RASTER, allowed_drivers=[driver])
        except RuntimeError as exc:
            raise PdfError(f"{Path(path).name} gick inte att öppna: {exc}") from exc
    if found is None:
        raise PdfError(f"{Path(path).name} gick inte att öppna.")
    return found, max(1, len(pages))


def _as_rgb(sheet) -> dict:
    """Inställningarna som gör en inskannad bild till vanliga färger: palett, gråskala eller svartvitt."""
    band = sheet.GetRasterBand(1)
    if band.GetColorTable() is not None and sheet.RasterCount == 1:
        return {"rgbExpand": "rgb"}
    options = {"bandList": [1, 2, 3] if sheet.RasterCount >= 3 else [1, 1, 1]}
    if band.GetMetadataItem("NBITS", "IMAGE_STRUCTURE") == "1":
        options["scaleParams"] = [[0, 1, 0, 255]]
    return options


def _centimetres(sheet) -> tuple[float, float]:
    """En inskannad bilds storlek på papper."""
    try:
        dots = float(sheet.GetMetadataItem("TIFFTAG_XRESOLUTION") or 0) * (2.54 if sheet.GetMetadataItem("TIFFTAG_RESOLUTIONUNIT", "")
                                                                          in ("3", "3 (pixels/cm)") else 1)
    except ValueError:
        dots = 0
    dots = dots if 72 <= dots <= 2400 else SCAN_DPI
    return sheet.RasterXSize / dots * 2.54, sheet.RasterYSize / dots * 2.54


def _render_image(path: str, page: int, part: tuple[float, float, float, float]) -> tuple[QImage, tuple[float, float]]:
    left, top, right, bottom = (value / 100 for value in part)
    sheet, _ = _image(path, page)
    width, height = sheet.RasterXSize, sheet.RasterYSize
    x, y = min(int(left * width), width - 1), min(int(top * height), height - 1)
    columns = max(1, min(math.ceil((right - left) * width), width - x))
    lines = max(1, min(math.ceil((bottom - top) * height), height - y))
    shrink = min(1.0, MAX_READ / max(columns, lines))
    drawn = gdal.Translate("", sheet, format="MEM", srcWin=[x, y, columns, lines], width=max(1, round(columns * shrink)),
                           height=max(1, round(lines * shrink)), outputType=gdal.GDT_Byte, **_as_rgb(sheet))
    if drawn is None:
        raise PdfError(f"{Path(path).name} gick inte att rita.")
    wide, high = drawn.RasterXSize, drawn.RasterYSize
    raw = bytes(drawn.ReadRaster(band_list=[1, 2, 3], buf_type=gdal.GDT_Byte, buf_pixel_space=3, buf_line_space=3 * wide, buf_band_space=1))
    image = QImage(raw, wide, high, 3 * wide, QImage.Format.Format_RGB888).copy()
    factor = min(LONG_SIDE / max(wide, high), 4)
    image = image.scaled(max(1, round(wide * factor)), max(1, round(high * factor)), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return image, _centimetres(sheet)


def page_count(path: str) -> int:
    if Path(path).suffix.lower() in IMAGES:
        return _image(path, 1)[1]
    with contextlib.ExitStack() as stack:
        if hasattr(gdal, "ExceptionMgr"):
            stack.enter_context(gdal.ExceptionMgr(useExceptions=True))
        try:
            found = gdal.OpenEx(path, gdal.OF_RASTER, allowed_drivers=["PDF"])
        except RuntimeError as exc:
            raise PdfError(f"{Path(path).name} gick inte att öppna: {exc}") from exc
    if found is None:
        raise PdfError(f"{Path(path).name} gick inte att öppna.")
    return max(1, len(found.GetSubDatasets()))


def _jpeg(image: QImage) -> bytes:
    while True:
        for quality in QUALITIES:
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if not image.save(buffer, "JPG", quality):
                raise PdfError("Bilden gick inte att skapa.")
            data = bytes(buffer.data())
            if len(data) <= MAX_BYTES:
                return data
        image = image.scaledToWidth(max(1, int(image.width() * 0.8)))


def render(path: str, page: int = 1, part: tuple[float, float, float, float] = (0, 0, 100, 100), turn: int = 0,
           draw: Optional[Callable[[QImage], None]] = None) -> tuple[bytes, tuple[float, float]]:
    """(delen av sidan som jpeg, hela sidans bredd och höjd i cm). ``part`` är vänster, överkant, höger och nederkant i procent av
    sidan, ``turn`` grader medurs. ``draw`` ritar något ovanpå delen innan den vrids."""
    if Path(path).suffix.lower() in IMAGES:
        image, centimetres = _render_image(path, page, part)
        if draw is not None:
            draw(image)
        return _jpeg(image.transformed(QTransform().rotate(turn)) if turn else image), centimetres
    left, top, right, bottom = (value / 100 for value in part)
    size = _open(path, page, 72)
    longest = max(size.RasterXSize * (right - left), size.RasterYSize * (bottom - top), 1)
    wanted = min(LONG_SIDE / longest, MAX_SCALE)
    scale = min(wanted, MAX_SHEET / max(size.RasterXSize, size.RasterYSize))
    sheet = _open(path, page, 72 * scale)
    width, height = sheet.RasterXSize, sheet.RasterYSize
    x, y = min(int(left * width), width - 1), min(int(top * height), height - 1)
    columns = max(1, min(math.ceil((right - left) * width), width - x))
    lines = max(1, min(math.ceil((bottom - top) * height), height - y))
    bands = [1, 2, 3] if sheet.RasterCount >= 3 else [1, 1, 1]
    raw = sheet.ReadRaster(x, y, columns, lines, band_list=bands, buf_type=gdal.GDT_Byte, buf_pixel_space=3,
                           buf_line_space=3 * columns, buf_band_space=1)
    if not raw:
        raise PdfError(f"Sida {page} i {Path(path).name} gick inte att rita.")
    raw = bytes(raw)  # QImage lånar minnet: det måste finnas kvar tills bilden är kopierad
    image = QImage(raw, columns, lines, 3 * columns, QImage.Format.Format_RGB888).copy()
    if wanted > scale * 1.05:  # resten av förstoringen, så att siffran ändå blir stor nog att läsa
        factor = min(wanted / scale, 4)
        image = image.scaled(round(columns * factor), round(lines * factor), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    if draw is not None:
        draw(image)
    if turn:
        image = image.transformed(QTransform().rotate(turn))
    return _jpeg(image), (size.RasterXSize / 72 * 2.54, size.RasterYSize / 72 * 2.54)


def size(path: str, page: int) -> tuple[float, float]:
    """Sidans bredd och höjd i cm."""
    if Path(path).suffix.lower() in IMAGES:
        return _centimetres(_image(path, page)[0])
    sheet = _open(path, page, 72)
    return sheet.RasterXSize / 72 * 2.54, sheet.RasterYSize / 72 * 2.54


def _whole(path: str, page: int, dot: float):
    """(hela sidan i färg, cm per bildpunkt). Ett mycket stort ark blir grövre än ``dot``."""
    wide, high = size(path, page)
    dot = max(dot, max(wide, high) / MAX_SHEET)
    if Path(path).suffix.lower() not in IMAGES:
        return _open(path, page, 2.54 / dot), dot
    sheet, _ = _image(path, page)
    drawn = gdal.Translate("", sheet, format="MEM", width=max(1, round(wide / dot)), height=max(1, round(high / dot)),
                           outputType=gdal.GDT_Byte, resampleAlg="average", **_as_rgb(sheet))
    if drawn is None:
        raise PdfError(f"{Path(path).name} gick inte att läsa.")
    return drawn, dot


def grey(path: str, page: int, dot: float):
    """(hela sidan i gråskala som numpy-matris, cm per bildpunkt)."""
    import numpy as np  # följer med QGIS, men behövs bara här

    sheet, dot = _whole(path, page, dot)
    total = np.zeros((sheet.RasterYSize, sheet.RasterXSize), np.uint16)
    bands = [1, 2, 3] if sheet.RasterCount >= 3 else [1, 1, 1]
    for band in bands:
        raw = sheet.GetRasterBand(band).ReadRaster(buf_type=gdal.GDT_Byte)
        if not raw:
            raise PdfError(f"Sida {page} i {Path(path).name} gick inte att läsa.")
        total += np.frombuffer(bytes(raw), np.uint8).reshape(total.shape)
    return (total // 3).astype(np.uint8), dot


def save_placed(path: str, page: int, dot: float, matrix, crs: str, target: str) -> None:
    """Sidan som GeoTIFF på sin plats i kartan. ``matrix`` räknar om cm på sidan till koordinater, ``crs`` är koordinatsystemet som WKT."""
    sheet, dot = _whole(path, page, dot)
    drawn = gdal.Translate("", sheet, format="MEM", bandList=[1, 2, 3] if sheet.RasterCount >= 3 else [1, 1, 1])
    (a, b, c), (d, e, f) = ((float(v) for v in row) for row in matrix)
    drawn.SetProjection(crs)
    drawn.SetGeoTransform((c, a * dot, b * dot, f, d * dot, e * dot))
    made = gdal.Translate(target, drawn, format="GTiff", creationOptions=["TILED=YES", "COMPRESS=JPEG", "PHOTOMETRIC=YCBCR", "JPEG_QUALITY=85"])
    if made is None:
        raise PdfError(f"{Path(target).name} gick inte att spara.")
    made.BuildOverviews("AVERAGE", [2, 4, 8, 16])
