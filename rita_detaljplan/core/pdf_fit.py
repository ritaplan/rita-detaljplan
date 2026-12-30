"""Inpassningen av en plankarta: från läget på pdf-sidan till koordinater i planens koordinatsystem.

AI:n anger några passpunkter. Här räknas inpassningen ut ur dem, och felet i varje punkt. Därefter finjusteras den mot linjer som
finns både på kartan och i ett lager, oftast fastighetsgränserna: där linjerna ska gå letar programmet efter mörka streck i bilden
och flyttar kartan tills de ligger på varandra. Det ger ett medelvärde över hundratals ställen i stället för några få punkter.

Läget på sidan räknas i centimeter från det övre vänstra hörnet, med y nedåt. Ingen QGIS behövs här, bara numpy, som följer med QGIS."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

DOT = 0.015  # cm per bildpunkt när kartan jämförs med linjerna, ungefär 170 punkter per tum
STEP = 0.1  # cm på kartan mellan ställena som jämförs
MAX_SAMPLES = 6000
SEARCH = 0.6  # cm: så fel får passpunkterna vara när finjusteringen börjar
CLOSE = 0.05  # cm: så nära ska strecket ligga för att räknas som samma linje
MIN_SHARE = 0.1  # andel av linjerna som måste återfinnas på kartan: dagens gränser kan vara till stor del nya
MIN_GAIN = 0.03  # hur mycket fler linjer som ska stämma än i det näst bästa läget
MIN_TIMES = 1.4  # och hur många gånger fler
MOST = 0.5  # så stor andel av ställena har ett streck när gränserna är nästan oförändrade
MOST_GAIN = 0.08  # då räcker det att så många fler stämmer än i det näst bästa läget
MAX_LOST = 0.2  # och så stor andel av linjerna får ligga i trakter där kartan inte passar
OVER_CHANCE = 2.0  # så många gånger fler linjer ska återfinnas än när kartan läggs på måfå
MIN_SAMPLES = 60  # ställen, alltså minst 6 cm linje på kartan
MAX_SHIFTED = 0.1  # andel av linjerna som får ligga i trakter där de passar bättre i ett annat läge
WHOLE = 0.7  # så stor del av en linje ska ha ett streck för att linjen ska räknas som återfunnen
AREAS = 6  # rutor åt varje håll
LOCAL = 0.3  # så stor del av linjerna i en ruta ska återfinnas för att gränserna där ska räknas som oförändrade
SHORT = 4  # ställen: kortare linjer hittar streck av en slump
CLEAR = 0.9  # så stor andel är säkert rätt
SEEN = 0.35  # så mörkt ska strecket vara, 0 till 1
ALONG = (-7.0, -3.5, 0.0, 3.5, 7.0)  # bildpunkter längs linjen
MAX_SCALE = 0.05  # så mycket får skalan ändras av finjusteringen
NEAR = 0.15  # så långt utanför passpunkterna jämförs gränserna, som andel av deras utbredning
NEAR_SHARE = 0.5  # så stor andel av linjerna där ska återfinnas, för linjerna är få
NEAR_SAMPLES = 300  # och så många ställen behövs, annars kan läget bli fel längre bort
MAX_PAPER = 100.0  # cm: längre sidor än så kan ha sparats med fel upplösning
KEPT = 6  # lägen som jämförs
SHRINK = 0.003  # papper och kopior krymper olika mycket åt olika håll, oftast mindre än så
MIN_AFFINE = 5  # så många passpunkter behövs innan papperets krympning räknas med


class FitError(Exception):
    """Inpassningen gick inte att göra. Texten visas för AI:n."""


@dataclass
class Fit:
    """x = a·u + b·v + c och y = d·u + e·v + f, där u och v är centimeter på sidan."""
    matrix: np.ndarray  # 2 x 3
    affine: bool = False
    errors: list[float] = field(default_factory=list)  # meter, per passpunkt
    typical: float = 0.0  # meter: väntat fel för en punkt som inte är passpunkt
    sheet: Optional[np.ndarray] = None  # passpunkterna, i centimeter
    ground: Optional[np.ndarray] = None  # och i meter
    share: float = 0.0  # andel av linjerna som återfanns vid finjusteringen, 0 utan finjustering
    partly: bool = False  # en del av gränserna har ändrats sedan kartan ritades

    def to_map(self, points) -> np.ndarray:
        points = np.asarray(points, float).reshape(-1, 2)
        return points @ self.matrix[:, :2].T + self.matrix[:, 2]

    def to_sheet(self, points) -> np.ndarray:
        points = np.asarray(points, float).reshape(-1, 2)
        return (points - self.matrix[:, 2]) @ np.linalg.inv(self.matrix[:, :2]).T

    @property
    def scale(self) -> float:
        """Skalans nämnare, 1000 för 1:1000."""
        return float(np.sqrt(abs(np.linalg.det(self.matrix[:, :2]))) * 100)

    @property
    def turned(self) -> float:
        """Grader medurs som kartans norr är vriden från sidans överkant."""
        north = np.linalg.inv(self.matrix[:, :2]) @ np.array([0.0, 1.0])
        return float(np.degrees(np.arctan2(north[0], -north[1])))


def _solve(sheet: np.ndarray, ground: np.ndarray, affine: bool, weights: Optional[np.ndarray] = None) -> np.ndarray:
    weights = np.ones(len(sheet)) if weights is None else weights
    middle, centre = np.average(sheet, axis=0, weights=weights), np.average(ground, axis=0, weights=weights)
    s, g = sheet - middle, ground - centre
    root = np.sqrt(weights)[:, None]
    if affine:
        linear = np.linalg.lstsq(s * root, g * root, rcond=None)[0].T
    else:  # lika skala åt båda hållen, vridning och spegling: y går nedåt på sidan
        rows = np.concatenate([np.column_stack([s[:, 0], s[:, 1]]), np.column_stack([-s[:, 1], s[:, 0]])])
        a, b = np.linalg.lstsq(rows * np.concatenate([root, root]), np.concatenate([g[:, 0], g[:, 1]]) * np.concatenate([root, root])[:, 0], rcond=None)[0]
        linear = np.array([[a, b], [b, -a]])
    return np.column_stack([linear, centre - linear @ middle])


def _left_out(sheet: np.ndarray, ground: np.ndarray, affine: bool) -> np.ndarray:
    """Felet i varje punkt när inpassningen görs utan den."""
    errors = []
    for n in range(len(sheet)):
        keep = np.arange(len(sheet)) != n
        matrix = _solve(sheet[keep], ground[keep], affine)
        errors.append(np.hypot(*(matrix[:, :2] @ sheet[n] + matrix[:, 2] - ground[n])))
    return np.array(errors)


def from_points(sheet, ground) -> Fit:
    """Inpassningen ur passpunkter. ``sheet`` i centimeter på sidan, ``ground`` i meter."""
    sheet, ground = np.asarray(sheet, float).reshape(-1, 2), np.asarray(ground, float).reshape(-1, 2)
    if len(sheet) < 2 or len(sheet) != len(ground):
        raise FitError("Det behövs minst två passpunkter.")
    if np.ptp(sheet, axis=0).max() < 1 or np.ptp(ground, axis=0).max() < 1:
        raise FitError("Passpunkterna ligger för nära varandra. Välj punkter långt isär, helst runt hela planområdet.")
    affine = False
    if len(sheet) >= 3:
        typical = float(np.sqrt(np.mean(_left_out(sheet, ground, False) ** 2)))
        spread = np.linalg.svd(sheet - sheet.mean(axis=0), compute_uv=False)
        if len(sheet) >= MIN_AFFINE and spread[1] > 0.25 * spread[0]:
            other = float(np.sqrt(np.mean(_left_out(sheet, ground, True) ** 2)))
            if other < 0.7 * typical:
                affine, typical = True, other
    else:
        typical = float("nan")
    fit = Fit(_solve(sheet, ground, affine), affine, typical=typical, sheet=sheet, ground=ground)
    fit.errors = [float(e) for e in np.hypot(*(fit.to_map(sheet) - ground).T)]
    return fit


def suspect(sheet, ground) -> Optional[int]:
    """Passpunkten som inte stämmer med de andra, om det är tydligt vilken det är."""
    sheet, ground = np.asarray(sheet, float).reshape(-1, 2), np.asarray(ground, float).reshape(-1, 2)
    if len(sheet) < 4:
        return None
    metres = np.sqrt(abs(np.linalg.det(_solve(sheet, ground, False)[:, :2])))  # per cm på kartan
    left = []
    for n in range(len(sheet)):
        keep = np.arange(len(sheet)) != n
        matrix = _solve(sheet[keep], ground[keep], False)
        miss = np.hypot(*(sheet[keep] @ matrix[:, :2].T + matrix[:, 2] - ground[keep]).T)
        left.append(np.sqrt(np.mean(miss ** 2)))
    order = np.argsort(left)
    best, second = left[order[0]], left[order[1]]
    return int(order[0]) if second > 0.1 * metres and best < 0.4 * second else None


# -- finjusteringen ------------------------------------------------------------------------------
def enlargement(scale: float, longest: float) -> float:
    """Hur många gånger för stor sidan är. Skannade kartor sparas ibland med fel upplösning: en karta på 60 cm blir då 170 cm.
    Det syns på att skalan enligt passpunkterna är udda men blir vanlig med den rätta upplösningen. ``longest`` är sidans längd i cm."""
    if longest <= MAX_PAPER or _common(scale):
        return 1.0
    return next((dots / 72 for dots in (200, 300, 400, 150) if _common(scale * dots / 72)), 1.0)


def _common(scale: float) -> bool:
    return any(abs(scale / usual - 1) < 0.03 for usual in (400, 500, 1000, 2000, 4000, 5000))


def _blur(image: np.ndarray, radius: int) -> np.ndarray:
    """Medelvärdet i en ruta runt varje bildpunkt."""
    if radius < 1:
        return image
    size = 2 * radius + 1
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius + 1, radius)
        total = np.cumsum(np.pad(image, pad, mode="edge"), axis=axis, dtype=np.float64)
        total = np.moveaxis(total, axis, 0)
        image = np.moveaxis((total[size:] - total[:-size]) / size, 0, axis).astype(np.float32)
    return image


def ink(grey: np.ndarray) -> np.ndarray:
    """0 till 1: hur mycket mörkare än papperet runt omkring. Färgade ytor och gulnat papper försvinner, strecken blir kvar."""
    grey = grey.astype(np.float32)
    return np.clip((_blur(grey, 12) - grey - 8) / 60, 0, 1)


def _samples(lines, step: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ställen längs linjerna, linjens riktning där och linjens nummer, i meter."""
    lines = [np.asarray(line, float).reshape(-1, 2) for line in lines]
    starts, ends = np.concatenate([line[:-1] for line in lines]), np.concatenate([line[1:] for line in lines])
    lengths = np.hypot(*(ends - starts).T)
    starts, ends, lengths = starts[lengths > 0.05], ends[lengths > 0.05], lengths[lengths > 0.05]
    if not len(lengths):
        raise FitError("Lagret har inga linjer vid kartan.")
    counts = np.maximum(1, np.round(lengths / step).astype(int))
    which = np.repeat(np.arange(len(lengths)), counts)
    along = (np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts) + 0.5) / counts[which]
    way = (ends - starts) / lengths[:, None]
    return starts[which] + along[:, None] * (ends - starts)[which], way[which], which


def _look(image: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Bildens värde i punkterna (bildpunkter, x och y), 0 utanför."""
    x, y = points[..., 0] - 0.5, points[..., 1] - 0.5
    left, top = np.floor(x).astype(int), np.floor(y).astype(int)
    inside = (left >= 0) & (top >= 0) & (left < image.shape[1] - 1) & (top < image.shape[0] - 1)
    left, top = np.where(inside, left, 0), np.where(inside, top, 0)
    fx, fy = x - left, y - top
    value = ((image[top, left] * (1 - fx) + image[top, left + 1] * fx) * (1 - fy)
             + (image[top + 1, left] * (1 - fx) + image[top + 1, left + 1] * fx) * fy)
    return np.where(inside, value, 0)


def _strokes(marks: np.ndarray, places: np.ndarray, along: np.ndarray, offsets: np.ndarray) -> np.ndarray:
    """Hur tydligt det går ett streck åt samma håll som linjen, för varje ställe och varje avstånd tvärs över den. Ett streck som
    bara korsar linjen, eller en siffra, ger lite."""
    across = np.column_stack([-along[:, 1], along[:, 0]])
    total = np.zeros((len(places), len(offsets)))
    for way in ALONG:
        total += _look(marks, places[:, None] + way * along[:, None] + offsets[None, :, None] * across[:, None])
    return total / len(ALONG)


def _seen(marks: np.ndarray, places: np.ndarray, along: np.ndarray, reach: float) -> np.ndarray:
    """Ställena som har ett streck åt rätt håll inom ``reach`` bildpunkter."""
    return _strokes(marks, places, along, np.arange(-reach, reach + 0.5, 1.0)).max(axis=1) > SEEN


def _found(seen: np.ndarray, line: np.ndarray) -> np.ndarray:
    """Ställena på linjer som syns nästan hela vägen. En ny gräns korsar strecken på en gammal karta här och där, men följer inget."""
    total = np.bincount(line)
    return ((np.bincount(line, weights=seen) >= WHOLE * total) & (total >= SHORT))[line]


def _areas(unit: np.ndarray, parts: int = AREAS) -> np.ndarray:
    """Numret på den ruta som varje ställe ligger i."""
    low, high = unit.min(axis=0), unit.max(axis=0)
    return np.minimum(((unit - low) / np.maximum(high - low, 1e-9) * parts).astype(int), parts - 1) @ np.array([parts, 1])


def _kept(seen: np.ndarray, line: np.ndarray, area: np.ndarray) -> np.ndarray:
    """Återfunna linjer i trakter där en god del av linjerna återfanns. En ensam linje mitt bland nya gränser är en slump."""
    whole = _found(seen, line)
    total = np.bincount(area)
    return whole & ((np.bincount(area, weights=whole) >= LOCAL * total) & (total >= 20))[area]


def refine(fit: Fit, grey: np.ndarray, dot: float, lines, search: float = SEARCH) -> Fit:
    """Flyttar inpassningen så att ``lines`` (meter) hamnar på strecken i bilden. ``grey`` är sidan i gråskala, ``dot`` cm per
    bildpunkt. Ett fel om linjerna inte känns igen: då är det passpunkterna eller lagret som är fel."""
    result = failed = None
    try:
        result = _refine(fit, grey, dot, lines, search)
        if not result.partly:
            return result
    except FitError as exc:
        failed = exc
    # Kartan täcker ofta bara en del av arket. Runt om finns lagrets gränser men inga streck, och då ser gränserna ändrade ut
    try:
        near = _refine(fit, grey, dot, lines, search, near=True)
        if near.share >= NEAR_SHARE and (result is None or _apart(result.to_sheet(fit.ground), near.to_sheet(fit.ground)) < 2 * CLOSE):
            return near
    except FitError:
        pass
    if result is None:
        raise failed
    return result


def _refine(fit: Fit, grey: np.ndarray, dot: float, lines, search: float, near: bool = False) -> Fit:
    metres = fit.scale / 100  # per cm på kartan
    points, way, line = _samples(lines, STEP * metres)
    here = fit.to_sheet(points) / dot
    inside = (here > 0).all(axis=1) & (here[:, 0] < grey.shape[1]) & (here[:, 1] < grey.shape[0])
    if near:
        # Runt om planen finns ofta teckenförklaring och tomt papper, där inga gränser syns
        if fit.sheet is None or len(fit.sheet) < 4:
            raise FitError("För få passpunkter.")
        low, high = fit.sheet.min(axis=0) / dot, fit.sheet.max(axis=0) / dot
        margin = NEAR * (high - low).max()
        inside &= (here > low - margin).all(axis=1) & (here < high + margin).all(axis=1)
    points, way, here, line = points[inside], way[inside], here[inside], line[inside]
    if len(points) < (NEAR_SAMPLES if near else MIN_SAMPLES):
        raise FitError("För lite av lagrets linjer ligger på kartan. Kontrollera passpunkterna och lagret.")
    if len(points) > MAX_SAMPLES:
        chosen = np.linspace(0, len(points) - 1, MAX_SAMPLES).astype(int)
        points, way, here, line = points[chosen], way[chosen], here[chosen], line[chosen]
    reach = search / dot
    corner = np.maximum(here.min(axis=0) - 2 * reach, 0).astype(int)  # bara den delen av sidan behövs
    far = (here.max(axis=0) + 2 * reach).astype(int)
    marks = ink(grey[corner[1]:far[1], corner[0]:far[0]])

    centre = points.mean(axis=0)
    span = max(float(np.sqrt(np.mean(np.sum((points - centre) ** 2, axis=1)))), 1.0)
    unit = (points - centre) / span
    design = np.column_stack([unit, np.ones(len(unit))])
    area = _areas(unit)
    inverse = np.linalg.inv(fit.matrix[:, :2]) / dot
    start = np.column_stack([inverse * span, inverse @ (centre - fit.matrix[:, 2]) - corner])  # enheter -> bildpunkter

    soft = {blur: _blur(_blur(marks, blur), blur) for blur in (4, 2, 1)}
    held = None
    if np.isfinite(_doubt(fit)):  # passpunkterna håller kartan på plats där gränserna har ändrats
        held = np.column_stack([(fit.ground - centre) / span, np.ones(len(fit.ground))]), fit.sheet / dot - corner, _doubt(fit) / dot
    sheet = _Sheet(marks, soft, design, way, line, area, here - corner, reach, CLOSE / dot, held)
    partly = False
    try:
        matrix, affine, share, right = _unchanged(sheet, start)
    except FitError:
        matrix, affine, share, right = _partly_changed(sheet, start)
        partly = True

    size = np.sqrt(abs(np.linalg.det(matrix[:, :2])) / abs(np.linalg.det(start[:, :2])))
    if abs(size - 1) > MAX_SCALE:  # alla linjer får plats på ett enda streck om kartan krymps nog
        raise FitError("Kartan fick en helt annan skala än med passpunkterna. Kontrollera dem.")
    back = np.linalg.inv(matrix[:, :2]) * span  # bildpunkter -> meter
    result = Fit(np.column_stack([back / dot, centre - back @ (matrix[:, 2] + corner)]), affine, share=share, partly=partly)
    offsets = np.arange(-1.5 * CLOSE / dot, 1.5 * CLOSE / dot + 0.25, 0.5)
    profile = _strokes(marks, design @ matrix.T, _along(way, matrix), offsets)
    seen = right & (profile.max(axis=1) > SEEN)
    result.typical = float(np.sqrt(np.mean(_middle(profile[seen], offsets) ** 2)) * dot * metres)
    return result


@dataclass
class _Sheet:
    """Kartan och linjerna, i bildpunkter."""
    marks: np.ndarray
    soft: dict[int, np.ndarray]
    design: np.ndarray
    way: np.ndarray
    line: np.ndarray
    area: np.ndarray
    first: np.ndarray  # där linjerna ligger enligt passpunkterna
    reach: float
    close: float
    held: Optional[tuple]


def _candidates(sheet: _Sheet, start: np.ndarray, partly: bool) -> list[tuple]:
    """Tänkbara lägen med andelen linjer som stämmer, det bästa först."""
    found: list[tuple] = []
    area, held = (sheet.area, sheet.held) if partly else (None, None)
    for _ in range(3):  # låg passpunkterna långt fel räcker det inte att leta en gång
        before = found[0][0] if found else 0.0
        changes = _rough(sheet.soft, sheet.design, start, sheet.reach)
        for change in [np.zeros(4), *changes] if partly else changes:
            matrix, affine = _exact(sheet.marks, sheet.design, sheet.way, sheet.line, area, _changed(start, change), sheet.close, held)
            place, along = sheet.design @ matrix.T, _along(sheet.way, matrix)
            seen = _seen(sheet.marks, place, along, sheet.close)
            if partly:
                seen = _kept(seen, sheet.line, area)
            found.append((float(seen.mean()), affine, matrix, place, seen))
        found.sort(key=lambda item: -item[0])
        start = found[0][2]
        if not partly and found[0][0] < 0.7 * MOST or found[0][0] > CLEAR or found[0][0] < before + 0.02:
            break
    return found


def _unchanged(sheet: _Sheet, start: np.ndarray) -> tuple[np.ndarray, bool, float, np.ndarray]:
    """Inpassningen när de flesta gränserna ser ut som på kartan."""
    found = _candidates(sheet, start, False)
    share, affine, matrix, place, seen = found[0]
    rival = max((item[0] for item in found[1:] if _apart(item[3], place) > 2 * sheet.close), default=0.0)
    if share < MOST or share - rival < MOST_GAIN or _lost(sheet.design[:, :2], seen) > MAX_LOST:
        raise FitError("Gränserna har ändrats.")  # då provas _partly_changed
    return matrix, affine, share, seen


def _partly_changed(sheet: _Sheet, start: np.ndarray) -> tuple[np.ndarray, bool, float, np.ndarray]:
    """Inpassningen när en del av gränserna har ändrats sedan kartan ritades. Bara trakter där hela linjer följer strecken räknas."""
    found = _candidates(sheet, start, True)
    share, affine, matrix, place, right = found[0]
    along = _along(sheet.way, matrix)
    others = [item for item in found[1:] if _apart(item[3], place) > 2 * sheet.close]
    rival = max((item[0] for item in others), default=0.0)
    chance = np.mean([_kept(_seen(sheet.marks, place + np.array(shift) * sheet.reach, along, sheet.close), sheet.line, sheet.area).mean()
                      for shift in ([0.5, 0.3], [-0.4, 0.6], [0.3, -0.7], [-0.6, -0.35], [0.9, 0.1], [-0.1, 0.95], [-0.85, 0.2], [0.15, -0.45])])
    if share < max(MIN_SHARE, OVER_CHANCE * chance) or right.sum() < MIN_SAMPLES:
        raise FitError(f"Linjerna i lagret känns inte igen på kartan: bara {share:.0%} av dem finns där.")
    if not _clear(share, rival):
        # Flera bra passpunkter säger ungefär var kartan ligger. Ett läge som inte stämmer med dem är då ingen verklig rival.
        doubt = sheet.held[2] if sheet.held else np.inf

        def trust(where: np.ndarray) -> float:
            return float(np.exp(-0.5 * (_apart(where, sheet.first) / (2 * doubt)) ** 2))
        weighed = max((item[0] * trust(item[3]) for item in others), default=0.0)
        if doubt == np.inf or _apart(place, sheet.first) > 2.5 * doubt or not _clear(share * trust(place), weighed):
            raise FitError(f"Det går inte att avgöra vilka streck på kartan som är lagrets linjer: {share:.0%} stämmer i ett läge och {rival:.0%} i ett annat.")
    shifted = _shifted(sheet.marks, sheet.design[:, :2], place, along, sheet.line, right, sheet.close, sheet.reach)
    if shifted > MAX_SHIFTED:
        raise FitError(f"Kartan passar bara på en del av området: på {shifted:.0%} av det passar linjerna bättre i ett annat läge.")
    return matrix, affine, share, right


def _doubt(fit: Fit) -> float:
    """Hur fel passpunkterna väntas vara, i centimeter på kartan. Oändligt om de är för få för att det ska gå att veta."""
    if fit.ground is None or len(fit.ground) < 4:
        return float("inf")
    return max(fit.typical * (1 + 2 / (len(fit.ground) - 2)) / (fit.scale / 100), 0.06)


def _apart(one: np.ndarray, other: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.sum((one - other) ** 2, axis=1))))


def _clear(share: float, rival: float) -> bool:
    return share - rival >= MIN_GAIN and share >= MIN_TIMES * rival


def _lost(unit: np.ndarray, seen: np.ndarray) -> float:
    """Hur stor del av linjerna som ligger i trakter där de flesta inte återfanns. Då är kartan sned eller fel skalad."""
    low, high = unit.min(axis=0), unit.max(axis=0)
    cell = np.minimum(((unit - low) / np.maximum(high - low, 1e-9) * 4).astype(int), 3) @ np.array([4, 1])
    total, good = np.bincount(cell, minlength=16), np.bincount(cell, weights=seen, minlength=16)
    return float(total[(total >= 25) & (good < 0.5 * total)].sum() / total.sum())


def _shifted(marks: np.ndarray, unit: np.ndarray, place: np.ndarray, along: np.ndarray, line: np.ndarray, right: np.ndarray, close: float,
             reach: float) -> float:
    """Hur stor del av linjerna som ligger i trakter där de inte återfanns, men gör det om just den trakten flyttas. Då är kartan sned
    eller fel skalad. Återfinns de inte alls har gränserna bara ändrats."""
    cell = _areas(unit, 4)
    lost = 0
    steps = np.arange(-reach, reach + 0.1, 2 * close)
    for number in np.unique(cell):
        mine = np.flatnonzero(cell == number)
        if len(mine) < 40 or right[mine].mean() > 0.4:
            continue
        lines = np.unique(line[mine])
        if len(mine) > 400:  # det räcker med ett urval av linjerna
            mine = mine[np.isin(line[mine], lines[::int(np.ceil(len(mine) / 400))])]
        numbers = np.unique(line[mine], return_inverse=True)[1]
        best = max(_found(_seen(marks, place[mine] + np.array([x, y]), along[mine], close), numbers).mean() for x in steps for y in steps)
        if best > 0.5 and best > right[mine].mean() + 0.3:
            lost += len(mine)
    return lost / len(unit)


def _along(way: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    turned = way @ matrix[:, :2].T
    return turned / np.hypot(*turned.T)[:, None]


def _changed(start: np.ndarray, change: np.ndarray) -> np.ndarray:
    """change: flytt i x och y, skala och vridning, alla i bildpunkter i kanten av området."""
    size = np.sqrt(abs(np.linalg.det(start[:, :2])))
    linear = np.array([[1 + change[2] / size, -change[3] / size], [change[3] / size, 1 + change[2] / size]]) @ start[:, :2]
    return np.column_stack([linear, start[:, 2] + change[:2]])


def _rough(soft: dict[int, np.ndarray], design: np.ndarray, start: np.ndarray, reach: float) -> list[np.ndarray]:
    """De bästa lägena när hela kartan flyttas, vrids och skalas. Bilden är först suddig, sedan allt skarpare. Flera lägen
    lämnas, så att det märks om grannlinjerna passar nästan lika bra."""
    few = design[np.linspace(0, len(design) - 1, min(len(design), 2500)).astype(int)]

    def value(image: np.ndarray, change: np.ndarray, which: np.ndarray = few) -> float:
        return float(_look(image, which @ _changed(start, change).T).mean())

    tries, step = np.arange(-reach, reach + 1, 8.0), 8.0
    grid = [(value(soft[4], np.array([right, down, 0, turn]), few[::6]), right, down, turn)
            for turn in np.arange(-reach / 2, reach / 2 + 1, 10.0) for right in tries for down in tries]
    grid.sort(reverse=True)
    starts: list[np.ndarray] = [np.zeros(4)]
    for _, right, down, turn in grid:
        if all(np.hypot(right - s[0], down - s[1]) + abs(turn - s[3]) > 1.5 * step for s in starts[1:]):
            starts.append(np.array([right, down, 0, turn]))
        if len(starts) > KEPT:
            break
    for blur in (4, 2, 1):
        better = []
        for change in starts:
            best, step = value(soft[blur], change), blur * 1.5
            while step > 0.25 * blur:
                moved = False
                for axis in range(4):
                    for sign in (-1, 1):
                        attempt = change.copy()
                        attempt[axis] += sign * step
                        this = value(soft[blur], attempt)
                        if this > best:
                            best, change, moved = this, attempt, True
                if not moved:
                    step /= 2
            better.append((best, tuple(change)))
        better.sort(reverse=True)
        starts = []
        for _, change in better:
            if all(np.abs(np.array(change) - s).max() > 2 for s in starts):
                starts.append(np.array(change))
    return starts


def _exact(marks: np.ndarray, design: np.ndarray, way: np.ndarray, line: np.ndarray, area: Optional[np.ndarray], matrix: np.ndarray,
           close: float, held: Optional[tuple] = None) -> tuple[np.ndarray, bool]:
    """Mäter avståndet till strecket tvärs över varje linje och räknar ut läget som minskar dem, några gånger."""
    affine = False
    for turn in range(8):
        along = _along(way, matrix)
        width = max(1.2 * close, 2 * close * (1 - turn / 5))
        offsets = np.arange(-width, width + 0.25, 0.5)
        profile = _strokes(marks, design @ matrix.T, along, offsets) * np.exp(-0.5 * (offsets / width) ** 2)
        seen = profile.max(axis=1) > SEEN / 2
        if seen.sum() < MIN_SAMPLES / 2:
            break
        miss = _middle(profile[seen], offsets)
        normal = np.column_stack([-along[seen, 1], along[seen, 0]])
        spread = max(1.4826 * float(np.median(np.abs(miss - np.median(miss)))), 0.5)
        root = np.sqrt(1 / (1 + (miss / (2 * spread)) ** 2))
        sure = seen
        if area is not None and turn >= 2:  # linjer som bara korsar strecken, och nya gränser, ska inte dra i kartan
            kept = _kept(profile.max(axis=1) > SEEN / 2, line, area)
            if kept.sum() >= MIN_SAMPLES:
                sure = seen & kept
                root = np.where(kept[seen], root, 0.0)
        full = np.column_stack([design[seen] * normal[:, :1], design[seen] * normal[:, 1:]])
        size, linear = np.sqrt(abs(np.linalg.det(matrix[:, :2]))), matrix[:, :2]
        moves = np.zeros((6, 6))  # flytt, skala, vridning, och papperets krympning åt två håll
        moves[0, 2] = moves[1, 5] = 1
        for n, shape in enumerate(([[1, 0], [0, 1]], [[0, -1], [1, 0]], [[1, 0], [0, -1]], [[0, 1], [1, 0]]), 2):
            moves[n] = np.column_stack([np.array(shape) @ linear / size, [0, 0]]).ravel()
        affine = turn >= 3 and _all_ways(normal[sure[seen]], design[sure, :2], design[:, :2])
        moves = moves if affine else moves[:4]
        system, target = full @ moves.T * root[:, None], miss * root
        if held is not None:
            pull = spread / held[2]
            left = held[1] - held[0] @ matrix.T
            zero = np.zeros_like(held[0])
            system = np.vstack([system, pull * np.vstack([np.column_stack([held[0], zero]), np.column_stack([zero, held[0]])]) @ moves.T])
            target = np.concatenate([target, pull * left[:, 0], pull * left[:, 1]])
        if affine:  # papper krymper någon promille: mer än så ska linjerna visa tydligt
            now = _shrink(matrix) * size
            hold = np.zeros((2, 6))
            hold[0, 4] = hold[1, 5] = np.sqrt(sure.sum()) * spread / (SHRINK * size) / 10
            system, target = np.vstack([system, hold]), np.concatenate([target, -hold[[0, 1], [4, 5]] * now])
        matrix = matrix + (np.linalg.lstsq(system, target, rcond=1e-8)[0] @ moves).reshape(2, 3)
    return matrix, affine


def _middle(profile: np.ndarray, offsets: np.ndarray) -> np.ndarray:
    """Avståndet till mitten av strecket."""
    sharp = np.where(profile > 0.6 * profile.max(axis=1, keepdims=True), profile, 0)
    return sharp @ offsets / sharp.sum(axis=1)


def _shrink(matrix: np.ndarray) -> np.ndarray:
    """Hur olika skalan är åt olika håll, sett på papperet."""
    square = matrix[:, :2] @ matrix[:, :2].T
    return np.array([square[0, 0] - square[1, 1], 2 * square[0, 1]]) / (2 * np.trace(square) / 2)


def _all_ways(normal: np.ndarray, unit: np.ndarray, whole: np.ndarray) -> bool:
    """Finns det linjer åt flera håll i hela området? Annars går papperets krympning inte att skilja från en flytt."""
    ways = np.linalg.eigvalsh(normal.T @ normal / len(normal))
    spread = np.linalg.svd(unit - unit.mean(axis=0), compute_uv=False)
    if (np.ptp(unit, axis=0) < 0.4 * np.ptp(whole, axis=0)).any():
        return False
    return ways[0] > 0.12 and spread[1] > 0.25 * spread[0] and len(unit) > 200
