"""Smoke tests to verify all modules can be imported."""


<<<<<<< HEAD
def test_import_data():
    from auxiliary import data

    assert hasattr(data, "load_analysis_data")


def test_import_estimation():
    from auxiliary import estimation

    for name in (
        "regression_table",
        "eq1_network_model",
        "eq2_price_model",
        "eq3_knowledge_model",
        "eq4_info_iv_model",
    ):
        assert hasattr(estimation, name)


def test_import_plots():
    from auxiliary import plots

    assert hasattr(plots, "plot_dag")


def test_import_heterogeneity():
    from auxiliary import heterogeneity

    assert hasattr(heterogeneity, "fit_causal_forest")
=======
def test_import_tables():
    """Test that tables module can be imported."""
    from auxiliary import tables

    assert hasattr(tables, "create_table1")


def test_import_predictions():
    """Test that predictions module can be imported."""
    from auxiliary import predictions

    assert hasattr(predictions, "prepare_data")


def test_import_plots():
    """Test that plots module can be imported."""
    from auxiliary import plots

    assert hasattr(plots, "plot_figure1")
>>>>>>> origin/main
