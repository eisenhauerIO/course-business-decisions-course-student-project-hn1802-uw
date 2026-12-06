"""Unit tests for the Monte Carlo helpers."""

import numpy as np
import pandas as pd
import pyfixest as pf
import pytest

from auxiliary.plots import plot_selection_bias
from auxiliary.simulation import (
    assign_by_score,
    clustered_se,
    group_means,
    ols_within,
    permute_within,
    run_selection_by_size,
    run_selection_simulation,
)


def test_permute_within_keeps_each_villages_values():
    g = np.array([0, 0, 0, 1, 1, 1])
    v = np.array([1.0, 2.0, 3.0, 10.0, 20.0, 30.0])
    out = permute_within(v, g, np.random.default_rng(0))
    assert sorted(out[:3]) == [1.0, 2.0, 3.0] and sorted(out[3:]) == [10.0, 20.0, 30.0]


def test_ols_within_recovers_coefficients_with_village_effects():
    rng = np.random.default_rng(1)
    g = np.repeat(np.arange(20), 15)
    X = rng.normal(size=(g.size, 2))
    y = X @ np.array([2.0, -1.0]) + rng.normal(size=20)[g] * 5
    assert ols_within(y, X, g) == pytest.approx([2.0, -1.0])


def test_group_means_broadcasts_2d():
    out = group_means(
        np.array([[1.0, 10.0], [3.0, 30.0], [5.0, 50.0]]), np.array([0, 0, 1])
    )
    assert out.tolist() == [[2.0, 20.0], [2.0, 20.0], [5.0, 50.0]]


def _toy(n_villages=20, size=15, seed=2):
    rng = np.random.default_rng(seed)
    village = np.repeat(np.arange(n_villages), size)
    knowledge = rng.integers(0, 6, village.size) / 5
    takeup = (rng.random(village.size) < 0.3 + 0.3 * knowledge).astype(float)
    return pd.DataFrame(
        {
            "village": village,
            "address": village,
            "understanding": knowledge,
            "takeup_survey": takeup,
        }
    )


def test_assign_by_score_keeps_each_villages_values():
    g = np.array([7, 2, 7, 2, 7, 9])
    v = np.array([1.0, 10.0, 2.0, 20.0, 3.0, 5.0])
    y0 = np.array([0.1, 0.9, -0.4, -0.2, 0.5, 0.3])
    out = assign_by_score(v, y0, g, 0.5, np.random.default_rng(0))
    for code in (2, 7, 9):
        assert sorted(out[g == code]) == sorted(v[g == code])


def test_assign_by_score_sorts_on_y0_at_lambda_one():
    g = np.array([0, 0, 0, 1, 1, 1])
    v = np.array([3.0, 1.0, 2.0, 30.0, 10.0, 20.0])
    y0 = np.array([0.0, 1.0, 2.0, 2.0, 1.0, 0.0])
    out = assign_by_score(v, y0, g, 1.0, np.random.default_rng(0))
    assert out.tolist() == [1.0, 2.0, 3.0, 30.0, 20.0, 10.0]


@pytest.mark.parametrize("lam", [-0.1, 1.1])
def test_assign_by_score_rejects_lambda_outside_unit_interval(lam):
    with pytest.raises(ValueError):
        assign_by_score(
            np.ones(2), np.ones(2), np.zeros(2), lam, np.random.default_rng(0)
        )


def test_clustered_se_matches_pyfixest():
    df = _toy()
    df["address"] = df["village"] * 2 + (df.index % 2)
    fit = pf.feols(
        "takeup_survey ~ understanding | village",
        df,
        vcov={"CRV1": "address"},
        ssc=pf.ssc(k_fixef="full"),
    )
    g = df["village"].to_numpy()
    x = df["understanding"].to_numpy()
    y = df["takeup_survey"].to_numpy()
    x_dm, y_dm = x - group_means(x, g), y - group_means(y, g)
    resid = y_dm - fit.coef()["understanding"] * x_dm
    se = clustered_se(x_dm, resid, df["address"].to_numpy(), 20)
    assert se == pytest.approx(fit.se()["understanding"], rel=1e-6)


def test_selection_bias_is_zero_at_random_and_grows_with_lambda():
    res, estimates, beta0 = run_selection_simulation(
        _toy(), lambdas=(0, 0.1, 0.25), n_simulations=300
    )
    assert [estimates[lam].mean() for lam in (0, 0.1, 0.25)] == pytest.approx(
        res["mean"].tolist()
    )
    assert res["bias"].iloc[0] == pytest.approx(0, abs=0.02)
    assert res["bias"].is_monotonic_increasing and res["corr"].is_monotonic_increasing
    assert res["coverage"].iloc[0] > 0.85 > res["coverage"].iloc[-1]
    assert res["mean"].to_numpy() - beta0 == pytest.approx(res["bias"].to_numpy())


def test_selection_by_size_skips_draws_without_variation():
    res, estimates, _ = run_selection_by_size(_toy(), [20, 100], n_simulations=200)
    assert list(estimates) == [20, 100]
    assert res["n"].tolist() == [20, 100]
    assert np.isfinite(res[["mean", "bias", "sd", "coverage"]].to_numpy()).all()


@pytest.mark.parametrize(
    "column", ["takeup_survey", "understanding", "village", "address"]
)
def test_selection_rejects_missing_values(column):
    df = _toy().astype({column: float})
    df.loc[0, column] = np.nan
    with pytest.raises(ValueError):
        run_selection_simulation(df, lambdas=(0,), n_simulations=2)


def test_plot_selection_bias_has_bias_and_coverage_panels():
    res = pd.DataFrame(
        {"corr": [0.0, 0.1], "bias": [0.0, 0.17], "coverage": [0.95, 0.1]}
    )
    fig = plot_selection_bias(res)
    assert len(fig.axes) == 2
    assert fig.axes[0].lines[0].get_ydata().tolist() == [0.0, 0.17]
    assert fig.axes[1].lines[0].get_ydata().tolist() == [0.95, 0.1]
