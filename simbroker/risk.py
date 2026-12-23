"""Risikokennzahlen, wie sie Fondsanbieter und Bewertungsdienste verwenden.

Risikoklasse 1 bis 7: Marktrisiko nach den EU-Regeln für Basisinformationsblätter (PRIIPs,
Kategorie 2), also Value at Risk nach Cornish-Fisher, umgerechnet in eine Schwankung im Jahr.
Sterne 1 bis 5: risikobereinigte Rendite mit gamma = 2 wie beim Morningstar Rating, eingeteilt
nach Rang im Teilnehmerfeld. Beide Vorbilder verlangen mehrere Jahre an Daten, hier zählt der
simulierte Zeitraum. Ein risikofreier Zins wird nicht abgezogen.
"""
import numpy as np

YEAR = 252
CLASSES = (0.005, 0.05, 0.12, 0.20, 0.30, 0.80)
STARS = (0.10, 0.325, 0.675, 0.90)  # Anteil der Besten für 5, 4, 3 und 2 Sterne
MIN_DAYS = 60


def returns(D, start):
    """Tagesrenditen [Bot, Tag] aus Tagesendwerten; der erste Tag zählt gegen das Startbudget."""
    D = np.where(np.isfinite(D), D, start)
    full = np.concatenate([np.full((len(D), 1), float(start)), D], 1)
    return np.diff(full, axis=1) / np.maximum(full[:, :-1], 1)


def adjusted(r):
    """Risikobereinigte Rendite über den Zeitraum, gamma = 2: Schwankung kostet Punkte."""
    return np.mean(np.maximum(1 + r, 0.01) ** -2.0, -1) ** (-r.shape[-1] / 2) - 1


def equivalent_vol(r):
    """Schwankung im Jahr, die zum Value at Risk bei 97,5 % über ein Jahr passt."""
    sd = r.std(-1)
    z = (r - r.mean(-1, keepdims=True)) / np.maximum(sd, 1e-12)[..., None]
    skew, kurt = (z ** 3).mean(-1), (z ** 4).mean(-1) - 3
    n = YEAR
    var = sd * np.sqrt(n) * (-1.96 + 0.474 * skew / np.sqrt(n) - 0.0687 * kurt / n + 0.146 * skew ** 2 / n) - 0.5 * sd ** 2 * n
    return np.where(sd > 1e-9, np.sqrt(np.maximum(3.842 - 2 * var, 0)) - 1.96, 0)


def ratings(r, field):
    """(Risikoklasse, Sterne) je Bot. 0 heißt: noch zu wenig Handelstage. field: wer zum Vergleichsfeld zählt."""
    moved = np.abs(r) > 1e-9
    days = np.where(moved.any(1), r.shape[1] - moved.argmax(1), 0)  # erst ab dem ersten Kauf zählen
    known = days >= MIN_DAYS
    risk = np.where(known, 1 + np.searchsorted(CLASSES, equivalent_vol(r), "right"), 0)
    score, peers = adjusted(r), field & known
    stars = np.zeros(len(r), int)
    if peers.any():
        ahead = (score[peers][None] > score[:, None]).sum(1) / peers.sum()  # Anteil, der besser ist
        stars = np.where(known, 5 - np.searchsorted(STARS, ahead, "right"), 0)
    return risk, stars


def underwater(path):
    """Größter Rückgang und die längste Strecke unter dem alten Höchststand (in Schritten)."""
    peak = np.maximum.accumulate(path)
    below, longest, run = path < peak * (1 - 1e-9), 0, 0
    for x in below:
        run = run + 1 if x else 0
        longest = max(longest, run)
    return float((path / peak - 1).min()), longest


def figures(r, months, market=None):
    """Kennzahlen eines Verlaufs. months: Monatsschlüssel je Tag. market: Tagesrenditen des Maßstabs."""
    n, sd = len(r), r.std()
    if n < 2:
        return {}
    path = np.append(1.0, np.cumprod(1 + r))
    dd, water = underwater(path)
    year = max(path[-1], 1e-6) ** (YEAR / n) - 1 if n >= MIN_DAYS else None  # kurze Zeiträume nicht hochrechnen
    low = np.sqrt((np.minimum(r, 0) ** 2).mean())
    cut = np.quantile(r, 0.05)
    by_month = [np.prod(1 + r[months == k]) - 1 for k in np.unique(months)]
    ratio = lambda a, b: a / b if a is not None and b > 1e-9 else None
    out = {"vol": sd * YEAR ** 0.5, "vev": float(equivalent_vol(r)), "drawdown": dd, "water": water,
           "var": min(cut, 0), "es": min(r[r <= cut].mean(), 0), "worst_day": r.min(),
           "sharpe": ratio(r.mean() * YEAR ** 0.5, sd), "sortino": ratio(r.mean() * YEAR ** 0.5, low), "calmar": ratio(year, -dd),
           "adjusted": float(adjusted(r)), "months": float(np.mean(np.array(by_month) > 0)), "worst_month": min(by_month)}
    if market is not None and market.std() > 1e-9:
        beta = np.cov(r, market, bias=True)[0, 1] / market.var()
        out |= {"beta": beta, "alpha": (r.mean() - beta * market.mean()) * YEAR,
                "corr": np.corrcoef(r, market)[0, 1] if sd > 1e-9 else 0, "info": ratio((r - market).mean() * YEAR ** 0.5, (r - market).std())}
    return out
