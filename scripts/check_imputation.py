#!/usr/bin/env python3
"""How good are the filled-in regional values? Hide values we know, fill them in, and compare.

Notebook 04 fills 2,716 half-hours that have no regional carbon intensity, using K-Nearest Neighbours on the national
generation mix. This takes the real gaps, moves them to random places where the answer is known, and fills those with
the notebook's method and with simpler ones. 100 rounds with a fixed seed, about a minute. It needs that many because one
round's average miss varies by about 3 g/kWh, and in some regions by as much as 12.

  python3 scripts/check_imputation.py
"""
import pathlib
import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

DATA = pathlib.Path(__file__).resolve().parents[1] / "data/processed"
REGIONS = ["North Scotland", "South Scotland", "North West England", "North East England", "Yorkshire",
           "North Wales and Merseyside", "South Wales", "West Midlands", "East Midlands", "East England",
           "South West England", "South England", "London", "South East England"]
FEATURES = ["GENERATION", "CARBON_INTENSITY", "GAS", "COAL", "NUCLEAR", "WIND", "HYDRO", "IMPORTS", "BIOMASS", "SOLAR",
            "FOSSIL", "LOW_CARBON", "ZERO_CARBON", "RENEWABLE"]  # the notebook's list
ROUNDS = 100


def load():
    mix = pd.read_csv(DATA / "generation_mix.csv", usecols=["DATETIME", *FEATURES])
    regional = pd.read_csv(DATA / "regional_carbon_intensity.csv")
    mix["t"] = pd.to_datetime(mix["DATETIME"], utc=True)
    regional["t"] = pd.to_datetime(regional["datetime"], utc=True)
    both = mix.merge(regional[["t", *REGIONS]].drop_duplicates("t"), on="t", how="left").sort_values("t")
    both = both[both["t"].between(regional["t"].min(), regional["t"].max()) & both["GENERATION"].notna()]
    return both[FEATURES].to_numpy(float), both[REGIONS].to_numpy(float)


def gap_lengths(missing):
    edges = np.flatnonzero(np.diff(np.r_[0, missing.astype(int), 0]))
    return edges[1::2] - edges[::2]


def hide(missing, lengths, rng):
    """The real gaps, moved to random places where every value is known."""
    taken, hidden = missing.copy(), []
    for n in lengths:
        while True:
            a = rng.integers(1, len(missing) - n - 1)
            if not taken[a - 1:a + n + 1].any():
                break
        taken[a:a + n] = True
        hidden += range(a, a + n)
    return np.sort(hidden)


def knn(x, y, hidden, train):
    nearest = NearestNeighbors(n_neighbors=3).fit(x[train]).kneighbors(x[hidden], return_distance=False)
    return y[train][nearest].mean(axis=1)


def straight_line(x, y, hidden, train):
    y = y.copy()
    y[hidden] = np.nan
    return pd.DataFrame(y).interpolate(limit_direction="both").to_numpy()[hidden]


def overall_average(x, y, hidden, train):
    return np.tile(y[train].mean(axis=0), (len(hidden), 1))


def main():
    x, y = load()
    missing = np.isnan(y[:, 0])
    known = np.flatnonzero(~missing)
    lengths = gap_lengths(missing)
    print(f"{missing.sum():,} of {len(y):,} half-hours have no regional data ({missing.mean():.1%}), in {len(lengths)} gaps\n")
    methods = {"K-Nearest Neighbours, as in notebook 04": knn, "straight line across the gap": straight_line,
               "the overall average, every time": overall_average}
    rng, truths = np.random.default_rng(7), []
    misses, close, scores = ({name: [] for name in methods} for _ in range(3))
    for _ in range(ROUNDS):
        hidden = hide(missing, lengths, rng)
        truth, train = y[hidden], np.setdiff1d(known, hidden)  # no method sees the hidden values
        truths.append(truth.mean(axis=0))
        for name, method in methods.items():
            filled = method(x, y, hidden, train)
            error = np.abs(filled - truth)
            misses[name].append(error.mean(axis=0))
            close[name].append(100 * (error <= 0.1 * truth).mean())  # a true zero (3% of values) needs exactly zero
            scores[name].append(100 - 100 * np.abs(filled.mean(axis=0) / y[train].mean(axis=0) - 1))  # notebook 04's "quality score"

    true = np.mean(truths, axis=0)  # by region, like each method's misses
    miss = {name: np.mean(m, axis=0) for name, m in misses.items()}
    print(pd.DataFrame({
        "average miss, g/kWh": {name: m.mean() for name, m in miss.items()},
        "as % of average truth": {name: 100 * m.mean() / true.mean() for name, m in miss.items()},
        "within 10% of truth, %": {name: np.mean(c) for name, c in close.items()},
        "notebook 04's score": {name: np.mean(s) for name, s in scores.items()},
    }).round(1).to_string())

    neighbours, line = miss["K-Nearest Neighbours, as in notebook 04"], miss["straight line across the gap"]
    print("\nK-Nearest Neighbours by region\n" + pd.DataFrame({
        "average truth, g/kWh": true, "average miss, g/kWh": neighbours, "as % of average truth": 100 * neighbours / true,
        "straight line's miss, g/kWh": line,
    }, index=REGIONS).sort_values("as % of average truth").round(1).to_string())


if __name__ == "__main__":
    main()
