"""Temporal validation: never train on the future.

    Train      → older years
    Validation → second-newest year  (model/hyper-parameter comparison)
    Test       → newest year, held out until the end

Rolling-origin cross-validation on the training period gives a distribution of out-of-time errors.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

MIN_TRAIN_YEARS = 2


@dataclass
class TemporalSplit:
    train_years: list[int]
    validation_year: int
    test_year: int

    def as_dict(self) -> dict:
        return {"training_period": [min(self.train_years), max(self.train_years)], "train_years": self.train_years,
                "validation_period": self.validation_year, "test_period": self.test_year}


class InsufficientHistory(ValueError):
    pass


def temporal_split(usable_years: list[int]) -> TemporalSplit:
    years = sorted(set(int(y) for y in usable_years))
    if len(years) < MIN_TRAIN_YEARS + 2:
        raise InsufficientHistory(
            f"{len(years)} usable year(s) after building lag features; at least {MIN_TRAIN_YEARS + 2} are required "
            f"({MIN_TRAIN_YEARS} train + 1 validation + 1 test). ML analysis is unavailable for this dataset.")
    return TemporalSplit(years[:-2], years[-2], years[-1])


def rolling_origin_folds(train_years: list[int], min_train: int = MIN_TRAIN_YEARS) -> list[tuple[list[int], int]]:
    """Expanding-window folds inside the training period: ([y0..yk], yk+1)."""
    ys = sorted(train_years)
    return [(ys[:i], ys[i]) for i in range(min_train, len(ys))]


def select(panel: pd.DataFrame, years) -> pd.DataFrame:
    years = [years] if isinstance(years, int) else list(years)
    return panel[panel["year"].isin(years)]
