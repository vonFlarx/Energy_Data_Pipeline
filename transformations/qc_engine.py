"""Quality-control checks for the Silver layer (RQ4).

Rules (project_guidelines.md): never drop rows; append boolean flag columns
so analysts can see and filter questionable values themselves.

Each check returns a boolean Series aligned with the input (True = flagged).
``apply_qc`` adds the standard columns:

    qc_flag_missing      value is null
    qc_flag_range        value outside [lo, hi]
    qc_flag_step         |change vs. previous value of the same series| > max_step
    qc_flag_persistence  value unchanged for at least ``min_run`` consecutive rows
    qc_flag_any          OR of all flags above

Series are identified by ``group_cols`` (e.g. zone + sequence) and ordered by
``time_col``; steps and runs never cross series or gaps in time.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class QCRule:
    lo: float | None = None           # range check lower bound (inclusive)
    hi: float | None = None           # range check upper bound (inclusive)
    max_step: float | None = None     # step check: max absolute change between neighbours
    min_run: int | None = None        # persistence: flag runs of >= min_run identical values


def check_range(values: pd.Series, lo: float | None, hi: float | None) -> pd.Series:
    flag = pd.Series(False, index=values.index)
    if lo is not None:
        flag |= values < lo
    if hi is not None:
        flag |= values > hi
    return flag.fillna(False)


def _ordered_groups(df: pd.DataFrame, group_cols: list[str], time_col: str):
    ordered = df.sort_values([*group_cols, time_col])
    keys = [ordered[c] for c in group_cols] if group_cols else [pd.Series(0, index=ordered.index)]
    return ordered, keys


def _contiguous(ordered: pd.DataFrame, keys, time_col: str, duration_col: str | None) -> pd.Series:
    """True where a row directly follows the previous row of the same series."""
    same_series = pd.Series(True, index=ordered.index)
    for k in keys:
        same_series &= k.eq(k.shift())
    if duration_col and duration_col in ordered:
        expected = ordered[time_col].shift() + pd.to_timedelta(ordered[duration_col].shift(), unit="min")
        same_series &= ordered[time_col].eq(expected)
    return same_series


def check_step(df: pd.DataFrame, value_col: str, max_step: float, group_cols: list[str],
               time_col: str, duration_col: str | None = "duration_minutes") -> pd.Series:
    ordered, keys = _ordered_groups(df, group_cols, time_col)
    contiguous = _contiguous(ordered, keys, time_col, duration_col)
    step = ordered[value_col].diff().abs()
    flag = (contiguous & (step > max_step)).fillna(False)
    return flag.reindex(df.index)


def check_persistence(df: pd.DataFrame, value_col: str, min_run: int, group_cols: list[str],
                      time_col: str, duration_col: str | None = "duration_minutes") -> pd.Series:
    ordered, keys = _ordered_groups(df, group_cols, time_col)
    contiguous = _contiguous(ordered, keys, time_col, duration_col)
    same_value = ordered[value_col].eq(ordered[value_col].shift()) & contiguous
    run_id = (~same_value).cumsum()
    run_len = run_id.map(run_id.value_counts())
    flag = (run_len >= min_run) & ordered[value_col].notna()
    return flag.reindex(df.index)


def apply_qc(df: pd.DataFrame, value_col: str, rule: QCRule, group_cols: list[str],
             time_col: str = "timestamp_utc") -> pd.DataFrame:
    """Return a copy of ``df`` with the standard qc_flag_* columns appended."""
    out = df.copy()
    out["qc_flag_missing"] = out[value_col].isna()
    out["qc_flag_range"] = check_range(out[value_col], rule.lo, rule.hi)
    out["qc_flag_step"] = (check_step(out, value_col, rule.max_step, group_cols, time_col)
                           if rule.max_step is not None else False)
    out["qc_flag_persistence"] = (check_persistence(out, value_col, rule.min_run, group_cols, time_col)
                                  if rule.min_run is not None else False)
    flags = ["qc_flag_missing", "qc_flag_range", "qc_flag_step", "qc_flag_persistence"]
    out[flags] = out[flags].astype(bool)
    out["qc_flag_any"] = out[flags].any(axis=1)
    return out
