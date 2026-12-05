# Import pandas for reading CSV files
import pandas as pd

# Import Path for platform-independent file paths
from pathlib import Path

# Import lru_cache to keep each file in memory after the first read
from functools import lru_cache


# Get project root folder (AI Journey)
BASE_DIR = Path(__file__).resolve().parents[1]

# Point to datasets folder
DATA_DIR = BASE_DIR / "datasets"


# Read each CSV from disk only once; every caller gets its own copy, so one caller
# changing its table can never affect another
@lru_cache(maxsize=None)
def _read_csv(file_name):
    return pd.read_csv(DATA_DIR / file_name)


def read_dataset(file_name):
    return _read_csv(file_name).copy()


# Load warehouse KPI fact table
def load_kpi_data():
    return read_dataset("warehouse_kpi_data.csv")


# Load KPI benchmark thresholds
def load_benchmarks():
    return read_dataset("warehouse_benchmarks.csv")


# Load recommendation rules
def load_recommendation_rules():
    return read_dataset("recommendation_rules.csv")


# Run only when this file is executed directly
if __name__ == "__main__": 

    # Print dataset dimensions
    for loader in (load_kpi_data, load_benchmarks, load_recommendation_rules):
        print(f"{loader.__name__}: {loader().shape}")
