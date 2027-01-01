"""The installable package (decisions.md D48): what pyproject.toml puts in the wheel, and the
``dcct solve`` command against the solver. The installed wheel itself is tried by CI and
``scripts/check_wheel.py``."""

import fnmatch
import tomllib

import pytest

from dcct import cli
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack

DATA_PACKAGES = {"dcct._files.config": "config",
                 "dcct._files.data.properties": "data/properties",
                 "dcct._files.models": "models"}


@pytest.fixture(scope="module")
def setup():
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)


def test_every_package_of_src_and_the_three_data_folders_are_listed(setup):
    tool = setup["tool"]["setuptools"]
    src = REPO_ROOT / "src"
    found = {".".join(p.parent.relative_to(src).parts) for p in (src / "dcct").rglob("__init__.py")}
    assert set(tool["packages"]) == found | set(DATA_PACKAGES)
    assert tool["package-dir"] == {"": "src"} | DATA_PACKAGES
    assert setup["project"]["scripts"]["dcct"] == "dcct.cli:main"


@pytest.mark.parametrize(("package", "folder"), DATA_PACKAGES.items())
def test_every_file_of_a_data_folder_goes_into_the_wheel(setup, package, folder):
    patterns = setup["tool"]["setuptools"]["package-data"][package]
    entries = [p for p in (REPO_ROOT / folder).iterdir() if p.name != ".gitkeep"]
    assert entries and all(p.is_file() for p in entries)  # a subfolder would be left out
    missed = [p.name for p in entries if not any(fnmatch.fnmatch(p.name, s) for s in patterns)]
    assert not missed


def app_start(u, T_amb):
    cfg = load_config()
    annual = load_config(REPO_ROOT / "config" / "annual.json")["policies"]
    limit = cfg["constraints"]["w_class_limits_C"][cfg["constraints"]["w_class"]]
    return {"u": u, "T_amb": T_amb, "RH_room": 0.5, "T_fws_set": limit + annual["B_offset_K"],
            "s_tcs": annual["s_tcs"], "V_fws_frac": annual["V_fws_frac"],
            "R_tim_Kcm2W": cfg["plate"]["R_tim_Kcm2W"], "phi_UA": cfg["cdu"]["phi_UA"],
            "gpus_in_series": cfg["gpus_in_series"]}


def test_solve_prints_the_solvers_numbers(capsys):
    assert cli.main(["solve", "--load", "0.9", "--outdoor", "20"]) == 0
    shown, out = capsys.readouterr().out, solve_rack(app_start(0.9, 20.0), load_config())
    for text in (f"{out['T_j_max']:.1f} °C", "limit 90 °C", f"{out['P_IT_W'] / 1e3:.2f} kW",
                 f"{out['P_cool_W'] / 1e3:.2f} kW", f"{out['P_total_W'] / 1e3:.2f} kW",
                 f"{out['T_fws_ret']:.1f} °C", "chiller off", "Every limit is met.",
                 "not measurements"):
        assert text in shown, text


def test_solve_names_a_broken_limit(capsys):
    assert cli.main(["solve", "--load", "1", "--outdoor", "45"]) == 0
    shown, out = capsys.readouterr().out, solve_rack(app_start(1.0, 45.0), load_config())
    broken = [name for flag, name in cli.LIMITS.items() if out[flag]]
    assert ("chiller on" in shown) == (out["W_chiller_W"] > 0)
    assert all(name in shown for name in broken)
    assert ("Every limit is met." in shown) == (not broken)


def test_every_limit_of_the_solver_has_a_name():
    assert set(cli.LIMITS) == {f"C{i}" for i in range(1, 8)}


@pytest.mark.parametrize(("argv", "word"), [
    (["solve", "--load", "2", "--outdoor", "20"], "u"),
    (["solve", "--load", "0.9", "--outdoor", "nan"], "T_amb"),
    (["solve", "--load", "0.9"], "--outdoor"),
])
def test_bad_input_gives_a_short_message_and_a_failure_code(argv, word, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(argv)
    said = capsys.readouterr().err
    assert stop.value.code == 2 and word in said and "Traceback" not in said
