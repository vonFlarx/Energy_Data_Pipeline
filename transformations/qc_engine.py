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
    persistence_ignore: float | None = None  # value whose long runs are normal (e.g. 0)


def _num(values: pd.Series) -> pd.Series:
    """Plain float64, whatever dtype the column arrived in (numpy, nullable, Arrow)."""
    return pd.to_numeric(values, errors="coerce").astype("float64")


def check_range(values: pd.Series, lo: float | None, hi: float | None) -> pd.Series:
    values = _num(values)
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
        same_series &= k.eq(k.shift()).fillna(False).astype(bool)
    if duration_col and duration_col in ordered:
        expected = ordered[time_col].shift() + pd.to_timedelta(ordered[duration_col].shift(), unit="min")
        same_series &= ordered[time_col].eq(expected).fillna(False).astype(bool)
    return same_series


def check_step(df: pd.DataFrame, value_col: str, max_step: float, group_cols: list[str],
               time_col: str, duration_col: str | None = "duration_minutes") -> pd.Series:
    ordered, keys = _ordered_groups(df, group_cols, time_col)
    contiguous = _contiguous(ordered, keys, time_col, duration_col)
    step = _num(ordered[value_col]).diff().abs()
    flag = (contiguous & (step > max_step)).fillna(False)
    return flag.reindex(df.index)


def check_persistence(df: pd.DataFrame, value_col: str, min_run: int, group_cols: list[str],
                      time_col: str, duration_col: str | None = "duration_minutes",
                      ignore_value: float | None = None) -> pd.Series:
    """Flag runs of identical values. ``ignore_value`` (e.g. 0 for snow depth in
    summer or dry days) is never flagged, because long runs of it are normal."""
    ordered, keys = _ordered_groups(df, group_cols, time_col)
    contiguous = _contiguous(ordered, keys, time_col, duration_col)
    values = _num(ordered[value_col])
    same_value = (values.eq(values.shift()) & contiguous).astype(bool)
    run_id = (~same_value).cumsum()
    run_len = run_id.map(run_id.value_counts())
    flag = (run_len >= min_run) & values.notna()
    if ignore_value is not None:
        flag &= values.ne(ignore_value)
    return flag.reindex(df.index)


def apply_qc(df: pd.DataFrame, value_col: str, rule: QCRule, group_cols: list[str],
             time_col: str = "timestamp_utc") -> pd.DataFrame:
    """Return a copy of ``df`` with the standard qc_flag_* columns appended."""
    out = df.copy()
    out["qc_flag_missing"] = out[value_col].isna()
    out["qc_flag_range"] = check_range(out[value_col], rule.lo, rule.hi)
    out["qc_flag_step"] = (check_step(out, value_col, rule.max_step, group_cols, time_col)
                           if rule.max_step is not None else False)
    out["qc_flag_persistence"] = (check_persistence(out, value_col, rule.min_run, group_cols, time_col,
                                                    ignore_value=rule.persistence_ignore)
                                  if rule.min_run is not None else False)
    flags = ["qc_flag_missing", "qc_flag_range", "qc_flag_step", "qc_flag_persistence"]
    out[flags] = out[flags].astype(bool)
    out["qc_flag_any"] = out[flags].any(axis=1)
    return out


def apply_qc_multi(df: pd.DataFrame, rules: dict[str, QCRule], group_cols: list[str],
                   time_col: str) -> pd.DataFrame:
    """QC for wide tables with several measured columns per row (e.g. weather).

    Every column in ``rules`` is checked with its own rule. The row-level
    flags are the OR over all columns, and ``qc_detail`` names what failed,
    e.g. "snow_depth_cm:step;temp_mean_c:range". ``qc_flag_missing`` means the
    row has no value at all: stations legitimately measure only a subset of
    parameters, so a single empty column is not an error.
    """
    out = df.copy()
    flags = {name: pd.Series(False, index=out.index) for name in ("range", "step", "persistence")}
    detail = pd.Series("", index=out.index)
    for col, rule in rules.items():
        if col not in out:
            continue
        checks = {"range": check_range(out[col], rule.lo, rule.hi)}
        if rule.max_step is not None:
            checks["step"] = check_step(out, col, rule.max_step, group_cols, time_col)
        if rule.min_run is not None:
            checks["persistence"] = check_persistence(out, col, rule.min_run, group_cols, time_col,
                                                      ignore_value=rule.persistence_ignore)
        for name, flag in checks.items():
            flag = flag.astype(bool)
            flags[name] |= flag
            detail = detail.where(~flag, detail + f"{col}:{name};")
    present = [c for c in rules if c in out]
    out["qc_flag_missing"] = out[present].isna().all(axis=1) if present else True
    for name, flag in flags.items():
        out[f"qc_flag_{name}"] = flag
    names = ["qc_flag_missing", "qc_flag_range", "qc_flag_step", "qc_flag_persistence"]
    out[names] = out[names].astype(bool)
    out["qc_flag_any"] = out[names].any(axis=1)
    out["qc_detail"] = detail.str.rstrip(";")
    return out
