#!/usr/bin/env python3
"""How good are the filled-in regional values? Hide values we know, fill them in, and compare.

Notebook 04 fills 2,716 half-hours that have no regional carbon intensity, using K-Nearest Neighbours on the national
generation mix. This takes the real gaps, moves them to random places where the answer is known, and fills those with
the notebook's method and with simpler ones. Five rounds, fixed seed, about ten seconds.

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
ROUNDS = 5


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
    rng, results = np.random.default_rng(7), []
    for _ in range(ROUNDS):
        hidden = hide(missing, lengths, rng)
        truth, train = y[hidden], np.setdiff1d(known, hidden)  # no method sees the hidden values
        for name, method in (("K-Nearest Neighbours, as in notebook 04", knn), ("straight line across the gap", straight_line),
                             ("the overall average, every time", overall_average)):
            filled = method(x, y, hidden, train)
            error = np.abs(filled - truth)
            score = 100 - 100 * np.abs(filled.mean(axis=0) / y[train].mean(axis=0) - 1)  # notebook 04's "quality score"
            results.append((name, error.mean(), 100 * error.sum() / truth.sum(), 100 * (error <= 0.1 * truth).mean(), score.mean()))
    table = pd.DataFrame(results, columns=["method", "average miss, g/kWh", "as % of average truth", "within 10% of truth, %", "notebook 04's score"])
    print(table.groupby("method", sort=False).mean().round(1).to_string())


if __name__ == "__main__":
    main()
