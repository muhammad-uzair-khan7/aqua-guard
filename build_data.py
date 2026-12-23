"""Scores both years and checks the models. Run once, or again after a data change:

    .venv\\Scripts\\python build_data.py
"""
from __future__ import annotations

import warnings
from concurrent.futures import ProcessPoolExecutor

from services.pipeline import build_year
from utils.constants import YEARS


def build_all() -> None:
    from services.evaluation import evaluate
    from services.hydraulics import leak_patterns

    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(build_year, YEARS))
    leak_patterns()
    evaluate()


if __name__ == "__main__":
    warnings.simplefilter("ignore")
    print("Scoring 2018 and 2019. This takes about a minute.")
    build_all()
    print("Done. Start the application with: .venv\\Scripts\\streamlit run app.py")
