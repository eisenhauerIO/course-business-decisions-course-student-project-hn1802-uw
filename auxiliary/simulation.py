"""Monte Carlo simulation: sampling variation of the Knowledge slope.

The simulated world keeps the real households of the paper's main sample (second-round
households shown their friends' first-round decisions) and builds outcomes with a
known truth:

    y_i = Y0_i + beta0 * Knowledge_i

``Knowledge`` is the insurance knowledge score. ``Y0_i`` is observed take-up with the
real link to ``Knowledge`` projected out, and ``beta0`` is the coefficient on the real
data, treated as the truth. In every simulation the observed ``Knowledge`` values are
randomly permuted among households of the same village, so ``Knowledge`` is unrelated
to ``Y0``, and ``beta0`` is re-estimated with village fixed effects.

Outcomes are linear (a linear probability model) and are not forced into [0, 1].

The ``selection`` functions break that independence by degrees. Each village keeps
its ``Knowledge`` values, but households are ranked on
``lam * z_y0 + (1 - lam) * noise`` and the k-th highest value goes to the k-th highest
score. ``lam = 0`` is random assignment; larger ``lam`` gives higher ``Knowledge``
to households with higher baseline take-up ``Y0``.
"""

import numpy as np
import pandas as pd
from scipy import stats

LAMBDAS = (0, 0.02, 0.05, 0.1, 0.15, 0.25)


def group_means(values, groups):
    """Group means broadcast back to each row (works for 1-D and 2-D ``values``)."""
    codes = np.unique(groups, return_inverse=True)[1]
    counts = np.bincount(codes)
    values = np.asarray(values, float)
    if values.ndim == 1:
        return (np.bincount(codes, values) / counts)[codes]
    cols = [group_means(values[:, k], groups) for k in range(values.shape[1])]
    return np.column_stack(cols)


def ols_within(y, X, groups):
    """OLS coefficients of ``y`` on the columns of ``X`` after removing group means."""
    X = np.asarray(X, float).reshape(len(y), -1)
    X_dm = X - group_means(X, groups)
    y_dm = np.asarray(y, float) - group_means(y, groups)
    return np.linalg.lstsq(X_dm, y_dm, rcond=None)[0]


def permute_within(values, groups, rng):
    """Randomly permute ``values`` among the households of each group."""
    codes = np.unique(groups, return_inverse=True)[1]
    who = np.lexsort((rng.random(len(values)), codes))
    out = np.empty(len(values))
    out[who] = np.asarray(values, float)[np.lexsort((values, codes))]
    return out


def _setup(sample):
    """Village codes, Knowledge, the baseline Y0 and the true beta0 of a sample."""
    village = sample["village"].to_numpy()
    takeup = sample["takeup_survey"].to_numpy(dtype=float)
    knowledge = sample["understanding"].to_numpy(dtype=float)
    beta0 = ols_within(takeup, knowledge, village)[0]
    return village, knowledge, takeup - beta0 * knowledge, beta0


def run_simulation(sample, n_simulations=500, seed=481):
    """Slope estimates when Knowledge is randomly assigned, and the truth.

    Parameters
    ----------
    sample : pandas.DataFrame
        Main sample with ``takeup_survey``, ``understanding`` and ``village``.
    n_simulations : int
        Number of draws (500 keeps the sampling distribution stable and the run
        fast).
    seed : int

    Returns
    -------
    estimates : numpy.ndarray
        One estimate of the slope on ``Knowledge`` per simulation.
    beta0 : float
        The true effect built into the outcomes.
    """
    rng = np.random.default_rng(seed)
    village, knowledge, y0, beta0 = _setup(sample)

    estimates = []
    for _ in range(n_simulations):
        k = permute_within(knowledge, village, rng)
        estimates.append(ols_within(y0 + beta0 * k, k, village)[0])
    return np.array(estimates), beta0


def run_simulation_by_size(sample, sample_sizes, n_simulations=500, seed=481):
    """Repeat the simulation on random subsamples of different sizes.

    In every simulation ``n`` households are drawn without replacement from
    ``sample``, their ``Knowledge`` values are randomly permuted within villages, and
    the slope is re-estimated with village fixed effects. The true effect and each
    household's baseline ``Y0`` are those of the full ``sample``.

    Returns
    -------
    estimates_by_size : dict
        ``{n: array of n_simulations estimates}``.
    beta0 : float
        The true effect built into the outcomes.
    """
    rng = np.random.default_rng(seed)
    village, knowledge, y0, beta0 = _setup(sample)

    estimates_by_size = {}
    for n in sample_sizes:
        estimates = []
        for _ in range(n_simulations):
            i = rng.choice(len(sample), n, replace=False)
            k = permute_within(knowledge[i], village[i], rng)
            estimates.append(ols_within(y0[i] + beta0 * k, k, village[i])[0])
        estimates_by_size[n] = np.array(estimates)
    return estimates_by_size, beta0


def assign_by_score(values, y0, groups, lam, rng):
    """Reassign ``values`` within each group, in the order of a noisy ``y0`` score.

    ``lam`` in [0, 1] sets how much the score depends on ``y0`` (demeaned by group
    and standardized) rather than on standard normal noise.
    """
    if not 0 <= lam <= 1:
        raise ValueError(f"lam must lie in [0, 1], got {lam}")
    codes = np.unique(groups, return_inverse=True)[1]
    z = np.asarray(y0, float) - group_means(y0, groups)
    sd = z.std()
    z = z / sd if sd > 0 else z
    score = lam * z + (1 - lam) * rng.standard_normal(len(codes))
    out = np.empty(len(codes))
    out[np.lexsort((score, codes))] = np.asarray(values, float)[
        np.lexsort((values, codes))
    ]
    return out


def clustered_se(x_dm, resid, clusters, n_groups):
    """Cluster-robust (CRV1) standard error of the slope on one demeaned regressor.

    The small-sample correction counts all ``n_groups`` fixed effects, as in the
    replication tables.
    """
    codes = np.unique(clusters, return_inverse=True)[1]
    scores = np.bincount(codes, x_dm * resid)
    n, g, k = len(x_dm), len(scores), 1 + n_groups
    correction = g / (g - 1) * (n - 1) / (n - k)
    return np.sqrt(correction * (scores @ scores)) / (x_dm @ x_dm)


def _selection_setup(sample):
    columns = ["takeup_survey", "understanding", "village", "address"]
    if sample[columns].isna().any().any():
        raise ValueError(f"sample has missing values in {columns}")
    return (*_setup(sample), sample["address"].to_numpy())


def _selection_draws(data, lam, n, n_simulations, rng):
    """Summary and estimates of the slope over draws at dependence ``lam``."""
    village, knowledge, y0, beta0, address = data
    draws = []
    for _ in range(n_simulations):
        if n is None:
            i = np.arange(len(y0))
        else:
            i = rng.choice(len(y0), n, replace=False)
        k = assign_by_score(knowledge[i], y0[i], village[i], lam, rng)
        k_dm = k - group_means(k, village[i])
        n_groups = len(np.unique(village[i]))
        n_clusters = len(np.unique(address[i]))
        # Skip draws where the slope or its standard error is not defined.
        if k_dm @ k_dm < 1e-12 or n_clusters < 2 or len(i) <= 1 + n_groups:
            continue
        u_dm = y0[i] - group_means(y0[i], village[i])
        y_dm = u_dm + beta0 * k_dm
        estimate = k_dm @ y_dm / (k_dm @ k_dm)
        se = clustered_se(k_dm, y_dm - estimate * k_dm, address[i], n_groups)
        covered = abs(estimate - beta0) <= stats.t.ppf(0.975, n_clusters - 1) * se
        draws.append((np.corrcoef(k_dm, u_dm)[0, 1], estimate, covered))
    corr, estimates, covered = np.array(draws, float).T
    summary = {
        "corr": corr.mean(),
        "mean": estimates.mean(),
        "bias": estimates.mean() - beta0,
        "sd": estimates.std(),
        "coverage": covered.mean(),
    }
    return summary, estimates


def run_selection_simulation(sample, lambdas=LAMBDAS, n_simulations=500, seed=481):
    """The slope estimate as ``Knowledge`` depends more and more on ``Y0``.

    Parameters
    ----------
    sample : pandas.DataFrame
        Main sample with ``takeup_survey``, ``understanding``, ``village`` and
        ``address`` (the clustering unit).
    lambdas : sequence of float
        Strengths of the dependence, each in [0, 1].

    Returns
    -------
    results : pandas.DataFrame
        One row per ``lam``: realized within-village correlation of ``Knowledge``
        and ``Y0``, mean estimate, bias, standard deviation and 95% CI coverage.
    estimates : dict
        ``{lam: array of estimates}``.
    beta0 : float
        The true effect built into the outcomes.
    """
    rng = np.random.default_rng(seed)
    data = _selection_setup(sample)
    rows, estimates = [], {}
    for lam in lambdas:
        summary, estimates[lam] = _selection_draws(data, lam, None, n_simulations, rng)
        rows.append({"lam": lam, **summary})
    return pd.DataFrame(rows), estimates, data[3]


def run_selection_by_size(sample, sample_sizes, lam=0.1, n_simulations=500, seed=481):
    """``run_selection_simulation`` at one ``lam`` on random subsamples.

    Returns a table with one row per sample size ``n``, ``{n: array of estimates}``
    and ``beta0``.
    """
    rng = np.random.default_rng(seed)
    data = _selection_setup(sample)
    rows, estimates = [], {}
    for n in sample_sizes:
        summary, estimates[n] = _selection_draws(data, lam, n, n_simulations, rng)
        rows.append({"n": n, **summary})
    return pd.DataFrame(rows), estimates, data[3]
