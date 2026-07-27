from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from cae_workflow import cli, environment
from cae_workflow.environment import ComsolEnvironment, EnvironmentDiscoveryError, VersionProbe, discover_comsol
from cae_workflow.state import RunStatus, new_run_state


ROOT = Path(__file__).resolve().parents[1]


def _bin(tmp_path: Path, name: str) -> Path:
    directory = tmp_path / name / "Multiphysics" / "bin" / "win64"
    directory.mkdir(parents=True)
    for executable in ("comsolbatch.exe", "comsolcompile.exe", "comsol.exe"):
        (directory / executable).write_text("stub", encoding="utf-8")
    return directory


def _probe(version: str = "6.4"):
    return lambda _path: VersionProbe(version, ("stub version",))


def test_cli_directory_and_comsolbatch_path_discover_successfully(tmp_path: Path) -> None:
    directory = _bin(tmp_path, "six")
    first = discover_comsol(comsol_bin=directory, platform="Windows", version_probe=_probe())
    second = discover_comsol(comsol_bin=directory / "comsolbatch.exe", platform="Windows", version_probe=_probe())
    assert first.source == second.source == "cli"
    assert first.bin_directory == second.bin_directory == str(directory.resolve())
    assert first.version == "6.4"
    assert first.version_command == (str(directory / "comsolbatch.exe"), "-version")


def test_explicit_and_environment_invalid_paths_fail_without_fallback(tmp_path: Path) -> None:
    valid = _bin(tmp_path, "valid")
    with pytest.raises(EnvironmentDiscoveryError, match="cli COMSOL path is invalid"):
        discover_comsol(comsol_bin=tmp_path / "missing", platform="Windows", default_candidates=lambda: [str(valid)], version_probe=_probe())
    with pytest.raises(EnvironmentDiscoveryError, match="CAE_COMSOL_BIN"):
        discover_comsol(environ={"CAE_COMSOL_BIN": str(tmp_path / "missing"), "COMSOL_BIN": str(valid)}, platform="Windows", version_probe=_probe())


def test_cae_environment_variable_precedes_comsol_bin(tmp_path: Path) -> None:
    first, second = _bin(tmp_path, "first"), _bin(tmp_path, "second")
    result = discover_comsol(environ={"CAE_COMSOL_BIN": str(first), "COMSOL_BIN": str(second)}, platform="Windows", version_probe=_probe())
    assert result.source == "CAE_COMSOL_BIN"
    assert result.bin_directory == str(first.resolve())


def test_user_toml_success_and_invalid_path_failure(tmp_path: Path) -> None:
    directory = _bin(tmp_path, "user")
    config = tmp_path / "config.toml"
    config.write_text(f'[comsol]\nbin = "{directory.as_posix()}"\n', encoding="utf-8")
    assert discover_comsol(user_config=config, platform="Windows", version_probe=_probe()).source == "user_config"
    config.write_text('[comsol]\nbin = "D:/missing"\n', encoding="utf-8")
    with pytest.raises(EnvironmentDiscoveryError, match="user_config COMSOL path is invalid"):
        discover_comsol(user_config=config, platform="Windows", version_probe=_probe())


def test_path_registry_and_default_candidate_discovery(tmp_path: Path) -> None:
    path_bin, registry_bin, default_bin = _bin(tmp_path, "path"), _bin(tmp_path, "registry"), _bin(tmp_path, "default")
    path = discover_comsol(platform="Windows", which=lambda _: str(path_bin / "comsolbatch.exe"), registry_candidates=lambda: [str(registry_bin)], default_candidates=lambda: [str(default_bin)], version_probe=_probe())
    registry = discover_comsol(platform="Windows", which=lambda _: None, registry_candidates=lambda: [str(registry_bin)], default_candidates=lambda: [str(default_bin)], version_probe=_probe())
    default = discover_comsol(platform="Windows", which=lambda _: None, registry_candidates=lambda: [], default_candidates=lambda: [str(default_bin)], version_probe=_probe())
    assert (path.source, registry.source, default.source) == ("PATH", "windows_registry", "default_directory")


def test_automatic_multiple_versions_select_highest_parseable_version(tmp_path: Path) -> None:
    older, newer = _bin(tmp_path, "older"), _bin(tmp_path, "newer")
    def probe(path: Path) -> VersionProbe:
        return VersionProbe("6.5" if "newer" in str(path) else "6.4", ())
    result = discover_comsol(platform="Windows", which=lambda _: None, registry_candidates=lambda: [str(older), str(newer)], default_candidates=lambda: [], version_probe=probe)
    assert result.bin_directory == str(newer.resolve())
    assert result.version == "6.5"


def test_project_config_is_lowest_priority_compatibility_fallback(tmp_path: Path) -> None:
    directory = _bin(tmp_path, "project")
    config = tmp_path / "project.yaml"
    config.write_text(
        "schema_version: '1.0'\nworkflow_mode: m3_parameterized\nname: test\nproject_root: ..\nrun_root: runs\n"
        "source:\n  java: a\n  cold_rf_model: b\n  thermal_structural_model: c\n  reference_iteration_csv: d\n  reference_mapping_csv: e\n  reference_qsh_csv: f\n  parameterized_template: g\n"
        "parameters:\n  total_power: '40[W]'\n  convection_coefficient: '2000[W/(m^2*K)]'\n  contour_points: 27\n  max_outer_iterations: 5\n"
        f"execution:\n  comsol_bin: '{directory.as_posix()}'\n  timeout_minutes: 120\n"
        "validation:\n  mode_correlation_min: 0.99\n  thermal_balance_error_max: 1e-9\n  loss_fraction_l1_change_max: 1e-3\n  relative_temperature_change_max: 1e-3\n  relative_displacement_change_max: 1e-3\n  frequency_change_hz_max: 1\n  required_consecutive_passes: 2\n"
        "regression:\n  max_delta_temperature: {reference: '1[K]', absolute_tolerance: '1[K]'}\n  max_displacement: {reference: '1[um]', absolute_tolerance: '1[um]'}\n  detuning: {reference: '1[kHz]', absolute_tolerance: '1[kHz]'}\n",
        encoding="utf-8",
    )
    result = discover_comsol(project_config=config, platform="Windows", which=lambda _: None, registry_candidates=lambda: [], default_candidates=lambda: [], version_probe=_probe())
    assert result.source == "project_config"


def test_not_found_has_manual_fix_hints_and_timeout_does_not_crash(tmp_path: Path) -> None:
    missing = discover_comsol(platform="Windows", which=lambda _: None, registry_candidates=lambda: [], default_candidates=lambda: [])
    assert not missing.found
    assert "--comsol-bin" in "\n".join(missing.diagnostics)
    directory = _bin(tmp_path, "timeout")
    timed_out = discover_comsol(comsol_bin=directory, platform="Windows", version_probe=lambda _: VersionProbe(None, ("version command timed out after 15s",)))
    assert timed_out.found and timed_out.version is None
    assert "executables exist, but version probe failed" in timed_out.diagnostics


def test_json_contract_is_stable_and_doctor_has_no_run_or_registry_dependency(tmp_path: Path) -> None:
    directory = _bin(tmp_path, "json")
    payload = discover_comsol(comsol_bin=directory, platform="Windows", version_probe=_probe()).to_dict()
    assert set(payload) == {"found", "source", "platform", "bin_directory", "batch_command", "compile_command", "version_command", "version", "diagnostics", "license_checked"}
    assert payload["license_checked"] is False
    assert not (tmp_path / "runs").exists()
    assert not (tmp_path / "registry").exists()


def test_real_version_probe_timeout_terminates_the_spawned_process_tree(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Process:
        pid = 4242
        returncode = -9
        calls = 0

        def communicate(self, timeout: int):
            self.calls += 1
            if self.calls == 1:
                raise environment.subprocess.TimeoutExpired(["comsol.exe", "-version"], timeout)
            return "", ""

        def kill(self) -> None:
            return None

    process = Process()
    commands: list[list[str]] = []
    monkeypatch.setattr(environment.subprocess, "Popen", lambda *_args, **_kwargs: process)
    monkeypatch.setattr(environment.subprocess, "run", lambda args, **_kwargs: commands.append(args))
    result = environment._probe_version(tmp_path / "comsol.exe", timeout_seconds=15)
    assert result.version is None
    assert commands == [["taskkill", "/PID", "4242", "/T", "/F"]]
    assert "timed out after 15s" in result.diagnostics[0]


def test_comsolbatch_version_output_is_parsed_without_hardcoding(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Process:
        returncode = 0

        def communicate(self, timeout: int):
            return "COMSOL Multiphysics 6.4.0.293\n", ""

    command: list[str] = []
    monkeypatch.setattr(environment.subprocess, "Popen", lambda args, **_kwargs: command.extend(args) or Process())
    result = environment._probe_version(tmp_path / "comsolbatch.exe")
    assert command[-2:] == [str(tmp_path / "comsolbatch.exe"), "-version"]
    assert result.version == "6.4.0.293"


def test_run_comsol_override_uses_discovery_without_modifying_project_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = ROOT / "configs" / "baseline_40w.yaml"
    before = config_path.read_bytes()
    bin_directory = _bin(tmp_path, "override")
    discovered = ComsolEnvironment(True, "cli", "Windows", str(bin_directory), str(bin_directory / "comsolbatch.exe"), str(bin_directory / "comsolcompile.exe"), (str(bin_directory / "comsolbatch.exe"), "-version"), "6.4.0.293", (), False)
    captured: dict[str, object] = {}
    state = new_run_state("test", "baseline", "hash", {})
    state.status = RunStatus.ACCEPTED
    def discover(**kwargs: object) -> ComsolEnvironment:
        captured["discover"] = kwargs
        return discovered
    monkeypatch.setattr(cli, "check_required_paths", lambda *_args: [])
    monkeypatch.setattr(cli, "discover_comsol", discover)
    monkeypatch.setattr(cli, "execute_baseline", lambda config, force, comsol_bin_override: (captured.update({"config": config, "override": comsol_bin_override}) or (tmp_path, state)))
    monkeypatch.setattr(cli, "generate_reports", lambda _run_dir: SimpleNamespace(markdown=tmp_path / "report.md", html=tmp_path / "report.html"))
    assert cli.main(["run", str(config_path), "--comsol-bin", str(bin_directory)]) == 0
    assert captured["override"] == bin_directory
    assert captured["discover"] == {"comsol_bin": str(bin_directory), "project_config": config_path}
    assert config_path.read_bytes() == before
