from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .config import load_config


_VERSION = re.compile(r"\b(\d+(?:\.\d+)+)\b")


class EnvironmentDiscoveryError(ValueError):
    pass


@dataclass(frozen=True)
class VersionProbe:
    version: str | None
    diagnostics: tuple[str, ...]


@dataclass(frozen=True)
class ComsolEnvironment:
    found: bool
    source: str | None
    platform: str
    bin_directory: str | None
    batch_command: str | None
    compile_command: str | None
    version_command: tuple[str, str] | None
    version: str | None
    diagnostics: tuple[str, ...]
    license_checked: bool = False

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["version_command"] = list(self.version_command) if self.version_command else None
        payload["diagnostics"] = list(self.diagnostics)
        return payload


def _platform_name(platform: str | None = None) -> str:
    value = platform or sys.platform
    return "Windows" if value.lower().startswith(("win", "windows")) else "Linux" if value.lower().startswith("linux") else value


def user_config_path(environ: Mapping[str, str] | None = None, platform: str | None = None) -> Path | None:
    env = os.environ if environ is None else environ
    if _platform_name(platform) == "Windows":
        appdata = env.get("APPDATA")
        return Path(appdata) / "rf-cavity-cae" / "config.toml" if appdata else None
    config_home = env.get("XDG_CONFIG_HOME")
    return (Path(config_home) if config_home else Path.home() / ".config") / "rf-cavity-cae" / "config.toml"


def _candidate_bins(raw: str | Path) -> list[Path]:
    path = Path(raw).expanduser()
    if path.name.lower() == "comsolbatch.exe":
        return [path.parent]
    return [path, path / "bin" / "win64", path / "Multiphysics" / "bin" / "win64"]


def normalize_comsol_bin(raw: str | Path) -> Path | None:
    for candidate in _candidate_bins(raw):
        batch = candidate / "comsolbatch.exe"
        compile_exe = candidate / "comsolcompile.exe"
        version_exe = candidate / "comsol.exe"
        if batch.is_file() and compile_exe.is_file() and version_exe.is_file():
            return candidate.resolve()
    return None


def _probe_version(command: Path, timeout_seconds: int = 15) -> VersionProbe:
    args = (str(command), "-version")
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=creationflags)
        stdout, stderr = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, text=True, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
        stdout, stderr = process.communicate(timeout=5)
        return VersionProbe(None, (f"version command timed out after {timeout_seconds}s: {args!r}", f"stdout={stdout!r}", f"stderr={stderr!r}"))
    except OSError as exc:
        return VersionProbe(None, (f"version command could not start: {args!r}: {exc}",))
    if process.returncode != 0:
        return VersionProbe(None, (f"version command failed exit_code={process.returncode} timed_out=False: {args!r}", f"stdout={stdout!r}", f"stderr={stderr!r}"))
    match = _VERSION.search(stdout + "\n" + stderr)
    if match is None:
        return VersionProbe(None, (f"version command returned no parseable version exit_code={process.returncode} timed_out=False: {args!r}", f"stdout={stdout!r}", f"stderr={stderr!r}"))
    return VersionProbe(match.group(1), (f"version command succeeded exit_code={process.returncode} timed_out=False: {args!r}",))


def _version_key(version: str | None) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".")) if version else ()


def _user_config_candidate(path: Path) -> str | None:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise EnvironmentDiscoveryError(f"cannot parse COMSOL user config {path}: {exc}") from exc
    comsol = data.get("comsol")
    if not isinstance(comsol, dict) or "bin" not in comsol:
        return None
    value = comsol["bin"]
    if not isinstance(value, str) or not value:
        raise EnvironmentDiscoveryError(f"COMSOL user config has invalid comsol.bin: {path}")
    return value


def _windows_registry_candidates() -> list[str]:
    if os.name != "nt":
        return []
    try:
        import winreg  # type: ignore[attr-defined]
    except ImportError:
        return []
    locations: list[str] = []
    for base in (r"SOFTWARE\COMSOL", r"SOFTWARE\WOW6432Node\COMSOL"):
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
        except OSError:
            continue
        with key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                try:
                    child = winreg.OpenKey(key, winreg.EnumKey(key, index))
                    with child:
                        value, _ = winreg.QueryValueEx(child, "InstallLocation")
                        if isinstance(value, str):
                            locations.append(value)
                except OSError:
                    continue
    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, uninstall)
    except OSError:
        return locations
    with key:
        for index in range(winreg.QueryInfoKey(key)[0]):
            try:
                child = winreg.OpenKey(key, winreg.EnumKey(key, index))
                with child:
                    display, _ = winreg.QueryValueEx(child, "DisplayName")
                    location, _ = winreg.QueryValueEx(child, "InstallLocation")
                    if isinstance(display, str) and "COMSOL" in display.upper() and isinstance(location, str):
                        locations.append(location)
            except OSError:
                continue
    return locations


def _default_windows_candidates() -> list[str]:
    root = Path(r"C:\Program Files\COMSOL")
    return [str(path) for path in root.glob("COMSOL*/Multiphysics/bin/win64")]


def _path_candidates(which: Callable[[str], str | None]) -> list[str]:
    batch = which("comsolbatch.exe")
    return [batch] if batch else []


def _result(bin_directory: Path, source: str, platform: str, probe: VersionProbe, diagnostics: Sequence[str]) -> ComsolEnvironment:
    batch = bin_directory / "comsolbatch.exe"
    compile_exe = bin_directory / "comsolcompile.exe"
    version_exe = bin_directory / "comsol.exe"
    messages = tuple(diagnostics) + probe.diagnostics
    if probe.version is None:
        messages += ("executables exist, but version probe failed",)
    return ComsolEnvironment(True, source, platform, str(bin_directory), str(batch), str(compile_exe), (str(batch), "-version"), probe.version, messages)


def discover_comsol(
    *,
    comsol_bin: str | Path | None = None,
    project_config: Path | None = None,
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    user_config: Path | None = None,
    which: Callable[[str], str | None] = shutil.which,
    registry_candidates: Callable[[], list[str]] = _windows_registry_candidates,
    default_candidates: Callable[[], list[str]] = _default_windows_candidates,
    version_probe: Callable[[Path], VersionProbe] = _probe_version,
) -> ComsolEnvironment:
    env = os.environ if environ is None else environ
    name = _platform_name(platform)
    diagnostics: list[str] = []

    def explicit(raw: str | Path, source: str) -> ComsolEnvironment:
        normalized = normalize_comsol_bin(raw)
        if normalized is None:
            raise EnvironmentDiscoveryError(f"{source} COMSOL path is invalid: {raw}")
        return _result(normalized, source, name, version_probe(normalized / "comsolbatch.exe"), diagnostics)

    if comsol_bin is not None:
        return explicit(comsol_bin, "cli")
    for variable in ("CAE_COMSOL_BIN", "COMSOL_BIN"):
        if variable in env:
            return explicit(env[variable], variable)
    config_path = user_config if user_config is not None else user_config_path(env, name)
    if config_path is not None and config_path.is_file():
        configured = _user_config_candidate(config_path)
        if configured is not None:
            return explicit(configured, "user_config")

    automatic: list[tuple[str, str]] = []
    automatic.extend(("PATH", path) for path in _path_candidates(which))
    if name == "Windows":
        automatic.extend(("windows_registry", path) for path in registry_candidates())
        automatic.extend(("default_directory", path) for path in default_candidates())
    found: list[tuple[tuple[int, ...], int, Path, str, VersionProbe]] = []
    for order, (source, raw) in enumerate(automatic):
        normalized = normalize_comsol_bin(raw)
        if normalized is None:
            diagnostics.append(f"automatic candidate invalid source={source}: {raw}")
            continue
        probe = version_probe(normalized / "comsolbatch.exe")
        diagnostics.append(f"automatic candidate source={source} bin={normalized} version={probe.version or 'unavailable'}")
        found.append((_version_key(probe.version), -order, normalized, source, probe))
    if found:
        _, _, normalized, source, probe = max(found, key=lambda item: (item[0], item[1]))
        return _result(normalized, source, name, probe, diagnostics)
    if project_config is not None:
        try:
            config = load_config(project_config)
        except Exception as exc:
            raise EnvironmentDiscoveryError(f"cannot read project config fallback {project_config}: {exc}") from exc
        return explicit(config.execution.comsol_bin, "project_config")
    diagnostics.extend((
        "COMSOL was not found.",
        "Fix with --comsol-bin <bin-directory-or-comsolbatch.exe>.",
        "Or set CAE_COMSOL_BIN to a COMSOL bin directory.",
        "Or set [comsol].bin in the read-only user config.toml.",
    ))
    return ComsolEnvironment(False, None, name, None, None, None, None, None, tuple(diagnostics))
