"""Policies A, F (best fixed setting) and C against policy B, from the stored tables (D41)."""

import pandas as pd

SITES, WORKLOADS = ("phoenix", "ashburn", "dublin"), ("training", "inference")


def comparison_rows(split: pd.DataFrame, annual: pd.DataFrame) -> pd.DataFrame:
    """One W32 row per site × workload: change against B W32 [%] of A, F and C, A's hours over a
    limit [h].

    Args:
        split: ``best_fixed_v1.csv``.
        annual: ``policy_c_v2.csv``.
    """
    s = split[split["w_class"] == "W32"].set_index(["site", "workload"])
    a = annual[(annual["policy"] == "A") & (annual["w_class"] == "W32")].set_index(
        ["site", "workload"])
    rows = []
    for key in [(site, workload) for site in SITES for workload in WORKLOADS]:
        E_B = s.loc[key, "E_B_MWh"]
        rows.append({"site": key[0], "workload": key[1],
                     "A": 100 * (a.loc[key, "E_total_MWh"] - E_B) / E_B,
                     "F": -s.loc[key, "from_fixed_pct"], "C": -s.loc[key, "saving_pct"],
                     "A_hours": int(a.loc[key, "hours_any_uncontrolled"])})
    return pd.DataFrame(rows)
