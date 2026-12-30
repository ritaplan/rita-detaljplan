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
MIN_SHARE = 0.5  # andel av linjerna som måste återfinnas på kartan
MIN_GAIN = 0.08  # hur mycket fler linjer som ska stämma än i det näst bästa läget
MIN_SAMPLES = 60  # ställen, alltså minst 6 cm linje på kartan
MAX_LOST = 0.2  # andel av linjerna som får ligga i trakter där kartan inte passar
CLEAR = 0.9  # så stor andel är säkert rätt
SEEN = 0.35  # så mörkt ska strecket vara, 0 till 1
ALONG = (-7.0, -3.5, 0.0, 3.5, 7.0)  # bildpunkter längs linjen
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
    share: float = 0.0  # andel av linjerna som återfanns vid finjusteringen, 0 utan finjustering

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
    fit = Fit(_solve(sheet, ground, affine), affine, typical=typical)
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


def _samples(lines, step: float) -> tuple[np.ndarray, np.ndarray]:
    """Ställen längs linjerna och linjens riktning där, i meter."""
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
    return starts[which] + along[:, None] * (ends - starts)[which], way[which]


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


def _shares(marks: np.ndarray, places: np.ndarray, along: np.ndarray, reach: float) -> float:
    """Andelen ställen som har ett streck åt rätt håll inom ``reach`` bildpunkter."""
    return float((_strokes(marks, places, along, np.arange(-reach, reach + 0.5, 1.0)).max(axis=1) > SEEN).mean())


def refine(fit: Fit, grey: np.ndarray, dot: float, lines, search: float = SEARCH) -> Fit:
    """Flyttar inpassningen så att ``lines`` (meter) hamnar på strecken i bilden. ``grey`` är sidan i gråskala, ``dot`` cm per
    bildpunkt. Ett fel om linjerna inte känns igen: då är det passpunkterna eller lagret som är fel."""
    metres = fit.scale / 100  # per cm på kartan
    points, way = _samples(lines, STEP * metres)
    here = fit.to_sheet(points) / dot
    inside = (here > 0).all(axis=1) & (here[:, 0] < grey.shape[1]) & (here[:, 1] < grey.shape[0])
    points, way, here = points[inside], way[inside], here[inside]
    if len(points) < MIN_SAMPLES:
        raise FitError("För lite av lagrets linjer ligger på kartan. Kontrollera passpunkterna och lagret.")
    if len(points) > MAX_SAMPLES:
        chosen = np.linspace(0, len(points) - 1, MAX_SAMPLES).astype(int)
        points, way, here = points[chosen], way[chosen], here[chosen]
    reach = search / dot
    corner = np.maximum(here.min(axis=0) - 2 * reach, 0).astype(int)  # bara den delen av sidan behövs
    far = (here.max(axis=0) + 2 * reach).astype(int)
    marks = ink(grey[corner[1]:far[1], corner[0]:far[0]])

    centre = points.mean(axis=0)
    span = max(float(np.sqrt(np.mean(np.sum((points - centre) ** 2, axis=1)))), 1.0)
    unit = (points - centre) / span
    design = np.column_stack([unit, np.ones(len(unit))])
    inverse = np.linalg.inv(fit.matrix[:, :2]) / dot
    start = np.column_stack([inverse * span, inverse @ (centre - fit.matrix[:, 2]) - corner])  # enheter -> bildpunkter

    found: list[tuple] = []
    for _ in range(3):  # låg passpunkterna långt fel räcker det inte att leta en gång
        before = found[0][0] if found else 0.0
        for change in _rough(marks, design, start, reach):
            matrix, affine = _exact(marks, design, way, _changed(start, change), CLOSE / dot)
            place, along = design @ matrix.T, _along(way, matrix)
            found.append((_shares(marks, place, along, CLOSE / dot), affine, matrix, place, along))
        found.sort(key=lambda item: -item[0])
        start = found[0][2]
        if found[0][0] > CLEAR or found[0][0] < before + 0.02:
            break
    share, affine, matrix, place, along = found[0]
    apart = 2 * CLOSE / dot
    others = [item[0] for item in found[1:] if np.sqrt(np.mean(np.sum((item[3] - place) ** 2, axis=1))) > apart]
    rival = max(others, default=0.0)
    if share < MIN_SHARE:
        raise FitError(f"Linjerna i lagret känns inte igen på kartan: bara {share:.0%} av dem ligger på ett streck.")
    if share - rival < MIN_GAIN:
        raise FitError(f"Det går inte att avgöra vilka streck på kartan som är lagrets linjer: {share:.0%} stämmer i ett läge och {rival:.0%} i ett annat.")

    lost = _lost(design[:, :2], _strokes(marks, place, along, np.arange(-CLOSE / dot, CLOSE / dot + 0.5, 1.0)).max(axis=1) > SEEN)
    if lost > MAX_LOST:
        raise FitError(f"Kartan passar bara på en del av området: på {lost:.0%} av det stämmer inte linjerna.")

    back = np.linalg.inv(matrix[:, :2]) * span  # bildpunkter -> meter
    result = Fit(np.column_stack([back / dot, centre - back @ (matrix[:, 2] + corner)]), affine, share=share)
    offsets = np.arange(-1.5 * CLOSE / dot, 1.5 * CLOSE / dot + 0.25, 0.5)
    profile = _strokes(marks, place, along, offsets)
    seen = profile.max(axis=1) > SEEN
    miss = _middle(profile[seen], offsets)
    result.typical = float(np.sqrt(np.mean(miss ** 2)) * dot * metres)
    return result


def _lost(unit: np.ndarray, seen: np.ndarray) -> float:
    """Hur stor del av linjerna som ligger i trakter där de flesta inte återfanns. Då är kartan sned eller fel skalad."""
    low, high = unit.min(axis=0), unit.max(axis=0)
    cell = np.minimum(((unit - low) / np.maximum(high - low, 1e-9) * 4).astype(int), 3) @ np.array([4, 1])
    total, good = np.bincount(cell, minlength=16), np.bincount(cell, weights=seen, minlength=16)
    return float(total[(total >= 25) & (good < 0.5 * total)].sum() / total.sum())


def _along(way: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    turned = way @ matrix[:, :2].T
    return turned / np.hypot(*turned.T)[:, None]


def _changed(start: np.ndarray, change: np.ndarray) -> np.ndarray:
    """change: flytt i x och y, skala och vridning, alla i bildpunkter i kanten av området."""
    size = np.sqrt(abs(np.linalg.det(start[:, :2])))
    linear = np.array([[1 + change[2] / size, -change[3] / size], [change[3] / size, 1 + change[2] / size]]) @ start[:, :2]
    return np.column_stack([linear, start[:, 2] + change[:2]])


def _rough(marks: np.ndarray, design: np.ndarray, start: np.ndarray, reach: float) -> list[np.ndarray]:
    """De bästa lägena när hela kartan flyttas, vrids och skalas. Bilden är först suddig, sedan allt skarpare. Flera lägen
    lämnas, så att det märks om grannlinjerna passar nästan lika bra."""
    few = design[np.linspace(0, len(design) - 1, min(len(design), 2500)).astype(int)]

    def value(image: np.ndarray, change: np.ndarray, which: np.ndarray = few) -> float:
        return float(_look(image, which @ _changed(start, change).T).mean())

    soft = _blur(_blur(marks, 4), 4)
    tries, step = np.arange(-reach, reach + 1, 8.0), 8.0
    grid = [(value(soft, np.array([right, down, 0, turn]), few[::6]), right, down, turn)
            for turn in np.arange(-reach / 2, reach / 2 + 1, 10.0) for right in tries for down in tries]
    grid.sort(reverse=True)
    starts: list[np.ndarray] = [np.zeros(4)]
    for _, right, down, turn in grid:
        if all(np.hypot(right - s[0], down - s[1]) + abs(turn - s[3]) > 1.5 * step for s in starts[1:]):
            starts.append(np.array([right, down, 0, turn]))
        if len(starts) > KEPT:
            break
    for blur in (4, 2, 1):
        soft = _blur(_blur(marks, blur), blur)
        better = []
        for change in starts:
            best, step = value(soft, change), blur * 1.5
            while step > 0.25 * blur:
                moved = False
                for axis in range(4):
                    for sign in (-1, 1):
                        attempt = change.copy()
                        attempt[axis] += sign * step
                        this = value(soft, attempt)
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


def _exact(marks: np.ndarray, design: np.ndarray, way: np.ndarray, matrix: np.ndarray, close: float) -> tuple[np.ndarray, bool]:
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
        full = np.column_stack([design[seen] * normal[:, :1], design[seen] * normal[:, 1:]])
        size, linear = np.sqrt(abs(np.linalg.det(matrix[:, :2]))), matrix[:, :2]
        moves = np.zeros((6, 6))  # flytt, skala, vridning, och papperets krympning åt två håll
        moves[0, 2] = moves[1, 5] = 1
        for n, shape in enumerate(([[1, 0], [0, 1]], [[0, -1], [1, 0]], [[1, 0], [0, -1]], [[0, 1], [1, 0]]), 2):
            moves[n] = np.column_stack([np.array(shape) @ linear / size, [0, 0]]).ravel()
        affine = turn >= 3 and _all_ways(normal, design[seen, :2])
        moves = moves if affine else moves[:4]
        system, target = full @ moves.T * root[:, None], miss * root
        if affine:  # papper krymper någon promille: mer än så ska linjerna visa tydligt
            now = _shrink(matrix) * size
            hold = np.zeros((2, 6))
            hold[0, 4] = hold[1, 5] = np.sqrt(len(miss)) * spread / (SHRINK * size) / 10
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


def _all_ways(normal: np.ndarray, unit: np.ndarray) -> bool:
    """Finns det linjer åt flera håll i hela området? Annars går papperets krympning inte att skilja från en flytt."""
    ways = np.linalg.eigvalsh(normal.T @ normal / len(normal))
    spread = np.linalg.svd(unit - unit.mean(axis=0), compute_uv=False)
    return ways[0] > 0.12 and spread[1] > 0.25 * spread[0] and len(unit) > 200
