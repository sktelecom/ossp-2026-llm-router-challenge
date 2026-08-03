# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

"""Build and repeat pinned encoder measurements on native Linux amd64."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import platform
import re
import secrets
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


ROOT = pathlib.Path(__file__).resolve().parents[1]
CANDIDATE_DIRECTORY = ROOT / "benchmarks/encoder_candidates"
if str(CANDIDATE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(CANDIDATE_DIRECTORY))

from candidate_manifest import (  # noqa: E402
    EXPECTED_CANDIDATE_KEYS,
    ManifestError,
    SHA256_RE,
    candidate_by_key,
    load_manifest,
    validate_repository_files,
)


DEFAULT_MANIFEST = CANDIDATE_DIRECTORY / "candidates.json"
DEFAULT_DOCKERFILE = CANDIDATE_DIRECTORY / "Dockerfile"
NATIVE_OPERATOR_ATTESTATION = "I_ATTEST_NATIVE_LINUX_AMD64_AVX2"
IMAGE_ID_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
BUILD_INPUTS_LABEL = "io.sktelecom.ossp.encoder-build-inputs-sha256"
DEFAULT_CONTAINER_TIMEOUT_SECONDS = 135
REFERENCE_SYNTHETIC_EPISODES = 4_400
REFERENCE_SYNTHETIC_INPUT_BYTES = 11_783_877
REFERENCE_SYNTHETIC_INPUT_SHA256 = (
    "46c073163ef022c7e6ce26d849da58803eaf88d783c56d1325d94a8e18a57685"
)
MEMORY_LIMIT_BYTES = 2 * 1024 * 1024 * 1024
PIDS_LIMIT = 32
REQUIRED_CPU_STAT_FIELDS = {
    "usage_usec",
    "user_usec",
    "system_usec",
    "nr_periods",
    "nr_throttled",
    "throttled_usec",
}
REQUIRED_MEMORY_EVENT_FIELDS = {
    "low",
    "high",
    "max",
    "oom",
    "oom_kill",
    "oom_group_kill",
}
REQUIRED_PIDS_EVENT_FIELDS = {"max"}


class BenchmarkError(RuntimeError):
    """Raised when native evidence or a candidate run fails closed."""


def _sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _candidate_build_inputs(
    manifest_path: pathlib.Path,
    candidate: Mapping[str, Any],
) -> Mapping[str, Any]:
    """Return the canonical source inputs that define one candidate image."""

    paths = (
        ("measurement_tool", pathlib.Path(__file__).resolve()),
        ("dockerfile", DEFAULT_DOCKERFILE),
        ("runner", CANDIDATE_DIRECTORY / "runner.py"),
        ("candidate_manifest", CANDIDATE_DIRECTORY / "candidate_manifest.py"),
        ("download_artifacts", CANDIDATE_DIRECTORY / "download_artifacts.py"),
        ("candidates", manifest_path),
        (
            "dependency_lock",
            manifest_path.parent / str(candidate["requirements_lock"]),
        ),
    )
    entries = [
        {
            "role": role,
            "sha256": _sha256_file(path),
        }
        for role, path in paths
    ]
    encoded = json.dumps(
        entries,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "algorithm": "sha256",
        "entries": entries,
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }


def _read_json_file(path: pathlib.Path, label: str) -> Mapping[str, Any]:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise BenchmarkError(f"{label} is missing") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise BenchmarkError(f"{label} must be a regular non-symlink file")
    def unique_object(pairs: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise BenchmarkError(f"{label} contains duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        value = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                BenchmarkError(f"{label} contains non-finite JSON constant: {value}")
            ),
        )
    except RecursionError as exc:
        raise BenchmarkError(f"{label} exceeds the supported JSON nesting depth") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BenchmarkError(f"{label} is not valid UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise BenchmarkError(f"{label} root must be an object")
    return value


def _write_json_new(path: pathlib.Path, value: Mapping[str, Any]) -> None:
    if path.exists() or path.is_symlink():
        raise BenchmarkError(f"refusing to replace output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.is_symlink():
        raise BenchmarkError("output parent must not be a symlink")
    serialized = (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    temporary = path.parent / f".{path.name}.tmp"
    if temporary.exists() or temporary.is_symlink():
        raise BenchmarkError("stale output temporary file exists")
    try:
        with temporary.open("xb") as target:
            target.write(serialized)
            target.flush()
            os.fsync(target.fileno())
        temporary.replace(path)
    except Exception:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def _write_bytes_new(path: pathlib.Path, value: bytes) -> None:
    if path.exists() or path.is_symlink():
        raise BenchmarkError(f"refusing to replace output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.is_symlink():
        raise BenchmarkError("output parent must not be a symlink")
    temporary = path.parent / f".{path.name}.tmp"
    if temporary.exists() or temporary.is_symlink():
        raise BenchmarkError("stale output temporary file exists")
    try:
        with temporary.open("xb") as target:
            target.write(value)
            target.flush()
            os.fsync(target.fileno())
        temporary.chmod(0o644)
        temporary.replace(path)
    except Exception:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def reference_synthetic_input_bytes() -> bytes:
    """Reuse the reference benchmark generator and verify its frozen bytes."""

    source_directory = ROOT / "src"
    if str(source_directory) not in sys.path:
        sys.path.insert(0, str(source_directory))
    spec = importlib.util.spec_from_file_location(
        "_encoder_reference_benchmark_runtime",
        ROOT / "tools/benchmark_runtime.py",
    )
    if spec is None or spec.loader is None:
        raise BenchmarkError("cannot load the reference synthetic input generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    value = module.make_synthetic_input(REFERENCE_SYNTHETIC_EPISODES)
    raw = (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if (
        len(raw) != REFERENCE_SYNTHETIC_INPUT_BYTES
        or actual_sha256 != REFERENCE_SYNTHETIC_INPUT_SHA256
    ):
        raise BenchmarkError(
            "reference synthetic generator differs from the reviewed "
            "4,400-item input bytes"
        )
    return raw


def _parse_cpuinfo(text: str) -> Mapping[str, Any]:
    blocks = [block for block in text.split("\n\n") if block.strip()]
    if not blocks:
        raise BenchmarkError("/proc/cpuinfo is empty")
    models: List[str] = []
    flag_sets: List[set[str]] = []
    for block in blocks:
        fields: Dict[str, str] = {}
        for line in block.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip().lower()] = value.strip()
        if "processor" not in fields:
            continue
        model = fields.get("model name")
        flags = fields.get("flags")
        if not model or not flags:
            raise BenchmarkError(
                "every logical processor must include model name and flags"
            )
        models.append(model)
        flag_sets.append(set(flags.split()))
    if not models or not flag_sets:
        raise BenchmarkError("CPU model or flags are missing from /proc/cpuinfo")
    common_flags = set.intersection(*flag_sets)
    if any(
        marker in model.lower()
        for model in models
        for marker in ("qemu", "tcg", "apple")
    ):
        raise BenchmarkError(
            "QEMU/TCG/Apple CPU evidence is not accepted as native measurement"
        )
    if "avx2" not in common_flags:
        raise BenchmarkError("every measured CPU must expose AVX2")
    return {
        "models": sorted(set(models)),
        "logical_processors_with_evidence": len(flag_sets),
        "required_flags": ["avx2"],
        "required_flags_present_on_all_processors": True,
    }


def _linux_distribution_evidence(
    path: pathlib.Path = pathlib.Path("/etc/os-release"),
) -> Mapping[str, str]:
    """Read bounded Linux distribution evidence without executing its contents."""

    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise BenchmarkError("cannot read /etc/os-release") from exc
    if not payload or len(payload) > 64 * 1024 or b"\0" in payload:
        raise BenchmarkError("/etc/os-release size or contents are invalid")
    try:
        text = payload.decode("utf-8")
    except UnicodeError as exc:
        raise BenchmarkError("/etc/os-release must be UTF-8") from exc

    fields: Dict[str, str] = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        if key not in {"ID", "VERSION_ID", "PRETTY_NAME"}:
            continue
        value = raw_value.strip()
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in {"'", '"'}
        ):
            value = value[1:-1]
        if (
            not value
            or len(value) > 256
            or any(ord(character) < 0x20 for character in value)
        ):
            raise BenchmarkError(f"/etc/os-release {key} value is invalid")
        fields[key] = value
    if "ID" not in fields or "VERSION_ID" not in fields:
        raise BenchmarkError("/etc/os-release lacks distribution identifiers")
    return {
        "source": "/etc/os-release",
        "id": fields["ID"],
        "version_id": fields["VERSION_ID"],
        "pretty_name": fields.get("PRETTY_NAME", ""),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def _docker_json(docker: str, arguments: Sequence[str]) -> Mapping[str, Any]:
    completed = subprocess.run(
        [docker, *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise BenchmarkError(
            f"Docker command failed: {' '.join(arguments)}: {completed.stderr.strip()}"
        )
    try:
        value = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise BenchmarkError("Docker returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise BenchmarkError("Docker JSON result must be an object")
    return value


def _docker_context_evidence(docker: str) -> Mapping[str, str]:
    if os.environ.get("DOCKER_HOST"):
        raise BenchmarkError(
            "DOCKER_HOST overrides are not accepted for native-completed measurement"
        )
    shown = subprocess.run(
        [docker, "context", "show"],
        check=False,
        capture_output=True,
        text=True,
    )
    if shown.returncode != 0:
        raise BenchmarkError("cannot resolve the active Docker context")
    context_name = shown.stdout.strip()
    if (
        not context_name
        or len(context_name) > 128
        or any(character.isspace() for character in context_name)
    ):
        raise BenchmarkError("active Docker context name is invalid")
    inspected = subprocess.run(
        [docker, "context", "inspect", context_name],
        check=False,
        capture_output=True,
        text=True,
    )
    if inspected.returncode != 0:
        raise BenchmarkError("cannot inspect the active Docker context")
    try:
        values = json.loads(inspected.stdout)
    except json.JSONDecodeError as exc:
        raise BenchmarkError("Docker context inspect returned invalid JSON") from exc
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
        raise BenchmarkError("Docker context inspect returned an unexpected shape")
    endpoints = values[0].get("Endpoints")
    if not isinstance(endpoints, dict):
        raise BenchmarkError("Docker context has no endpoint record")
    docker_endpoint = endpoints.get("docker")
    if not isinstance(docker_endpoint, dict):
        raise BenchmarkError("Docker context has no Docker endpoint")
    host = docker_endpoint.get("Host")
    if not isinstance(host, str) or not host.startswith("unix:///"):
        raise BenchmarkError(
            "remote TCP/SSH Docker contexts are not accepted for native measurement"
        )
    if "\n" in host or "\r" in host or len(host) > 512:
        raise BenchmarkError("Docker Unix socket endpoint is invalid")
    return {
        "name": context_name,
        "endpoint": host,
        "endpoint_kind": "local-unix-socket",
    }


def probe_native_environment(
    docker: str,
    *,
    operator_attestation: Optional[str],
    environment_label: str,
) -> Mapping[str, Any]:
    """Require native Linux x86_64, common AVX2, and an amd64 Docker server."""

    if operator_attestation != NATIVE_OPERATOR_ATTESTATION:
        raise BenchmarkError(
            "native measurement requires the exact operator attestation"
        )
    if (
        not isinstance(environment_label, str)
        or environment_label != environment_label.strip()
        or not 1 <= len(environment_label) <= 128
        or not environment_label.isprintable()
    ):
        raise BenchmarkError(
            "native environment label must be 1-128 printable, trimmed characters"
        )
    host_system = platform.system()
    host_machine = platform.machine().lower()
    if host_system != "Linux" or host_machine not in {"x86_64", "amd64"}:
        raise BenchmarkError(
            "native measurement requires a Linux x86_64 host; emulation is excluded"
        )
    try:
        cpuinfo = pathlib.Path("/proc/cpuinfo").read_text(encoding="ascii")
    except (OSError, UnicodeError) as exc:
        raise BenchmarkError("cannot read /proc/cpuinfo") from exc
    cpu = _parse_cpuinfo(cpuinfo)
    context = _docker_context_evidence(docker)
    docker_info = _docker_json(docker, ("info", "--format", "{{json .}}"))
    docker_os = str(docker_info.get("OSType", "")).lower()
    docker_arch = str(docker_info.get("Architecture", "")).lower()
    if docker_os != "linux" or docker_arch not in {"x86_64", "amd64"}:
        raise BenchmarkError("Docker server must be native Linux amd64")
    if str(docker_info.get("CgroupVersion", "")) != "2":
        raise BenchmarkError("Docker server must use cgroup v2")
    host_node = platform.node().strip()
    daemon_name = str(docker_info.get("Name", "")).strip()
    if not host_node or not daemon_name:
        raise BenchmarkError("host node or Docker daemon name is missing")
    if host_node.lower().split(".", 1)[0] != daemon_name.lower().split(".", 1)[0]:
        raise BenchmarkError(
            "Docker daemon name does not match the measured local host node"
        )
    distribution = _linux_distribution_evidence()
    return {
        "attested_native_linux_amd64_avx2": True,
        "environment_label": environment_label,
        "environment_label_kind": "measurement-vm-identifier",
        "host": {
            "system": host_system,
            "machine": host_machine,
            "node": host_node,
            "cpu": cpu,
            "distribution": distribution,
        },
        "docker": {
            "name": daemon_name,
            "context": context,
            "server_version": docker_info.get("ServerVersion"),
            "operating_system": docker_os,
            "architecture": docker_arch,
            "cgroup_version": docker_info.get("CgroupVersion"),
            "cgroup_driver": docker_info.get("CgroupDriver"),
            "storage_driver": docker_info.get("Driver"),
        },
    }


def _candidate_keys(value: str) -> Tuple[str, ...]:
    if value == "all":
        return EXPECTED_CANDIDATE_KEYS
    if value not in EXPECTED_CANDIDATE_KEYS:
        raise BenchmarkError(f"unknown candidate: {value}")
    return (value,)


def build_command(
    *,
    docker: str,
    candidate_key: str,
    manifest_sha256: str,
    dependency_lock_sha256: str,
    build_inputs_sha256: str,
    requirements_lock: str,
    tag: str,
    dockerfile: pathlib.Path = DEFAULT_DOCKERFILE,
) -> List[str]:
    """Return the exact separate-image build command for one candidate."""

    if candidate_key not in EXPECTED_CANDIDATE_KEYS:
        raise BenchmarkError("unknown candidate")
    if (
        SHA256_RE.fullmatch(manifest_sha256) is None
        or SHA256_RE.fullmatch(dependency_lock_sha256) is None
        or SHA256_RE.fullmatch(build_inputs_sha256) is None
    ):
        raise BenchmarkError("build hashes must be lowercase SHA-256")
    if requirements_lock not in {
        "requirements-onnx.lock",
        "requirements-tfidf.lock",
    }:
        raise BenchmarkError("requirements lock is not reviewed")
    return [
        docker,
        "build",
        "--pull",
        "--platform",
        "linux/amd64",
        "--file",
        str(dockerfile),
        "--build-arg",
        f"CANDIDATE_KEY={candidate_key}",
        "--build-arg",
        f"EXPECTED_MANIFEST_SHA256={manifest_sha256}",
        "--build-arg",
        f"EXPECTED_DEPENDENCY_LOCK_SHA256={dependency_lock_sha256}",
        "--build-arg",
        f"EXPECTED_BUILD_INPUTS_SHA256={build_inputs_sha256}",
        "--build-arg",
        f"REQUIREMENTS_LOCK={requirements_lock}",
        "--tag",
        tag,
        str(ROOT),
    ]


def _inspect_image(
    docker: str,
    reference: str,
    *,
    expected_candidate: Optional[str] = None,
    expected_build_inputs_sha256: Optional[str] = None,
) -> Mapping[str, Any]:
    completed = subprocess.run(
        [docker, "image", "inspect", reference],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise BenchmarkError(f"cannot inspect image {reference}: {completed.stderr.strip()}")
    try:
        values = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise BenchmarkError("docker image inspect returned invalid JSON") from exc
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
        raise BenchmarkError("docker image inspect returned an unexpected shape")
    value = values[0]
    image_id = value.get("Id")
    if not isinstance(image_id, str) or IMAGE_ID_RE.fullmatch(image_id) is None:
        raise BenchmarkError("image has no content-addressed local ID")
    if value.get("Os") != "linux" or value.get("Architecture") != "amd64":
        raise BenchmarkError("image is not linux/amd64")
    labels = ((value.get("Config") or {}).get("Labels") or {})
    if labels.get("io.sktelecom.ossp.measurement-only") != "true":
        raise BenchmarkError("image is not labeled measurement-only")
    if (
        expected_candidate is not None
        and labels.get("io.sktelecom.ossp.encoder-candidate") != expected_candidate
    ):
        raise BenchmarkError("image candidate label differs")
    image_build_inputs_sha256 = labels.get(BUILD_INPUTS_LABEL)
    if expected_build_inputs_sha256 is not None and (
        image_build_inputs_sha256 != expected_build_inputs_sha256
    ):
        raise BenchmarkError(
            "image build-input digest differs from the current canonical inputs"
        )
    environment = (value.get("Config") or {}).get("Env") or []
    if expected_candidate is not None and (
        f"ENCODER_CANDIDATE_KEY={expected_candidate}" not in environment
    ):
        raise BenchmarkError("image candidate environment differs")
    size = value.get("Size")
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise BenchmarkError("image inspect Size is invalid")
    return {
        "image_id": image_id,
        "architecture": "amd64",
        "os": "linux",
        "docker_image_inspect_size_bytes": size,
        "build_inputs_sha256": image_build_inputs_sha256,
    }


def build_images(
    *,
    docker: str,
    manifest_path: pathlib.Path,
    candidate_keys: Sequence[str],
) -> Mapping[str, Any]:
    manifest, manifest_sha256 = load_manifest(manifest_path)
    validate_repository_files(manifest_path, manifest)
    images: Dict[str, Mapping[str, Any]] = {}
    for key in candidate_keys:
        candidate = candidate_by_key(manifest, key)
        lock_path = manifest_path.parent / candidate["requirements_lock"]
        lock_sha256 = _sha256_file(lock_path)
        build_inputs = _candidate_build_inputs(manifest_path, candidate)
        tag = f"ossp-encoder-measurement:{key}-{manifest_sha256[:12]}"
        command = build_command(
            docker=docker,
            candidate_key=key,
            manifest_sha256=manifest_sha256,
            dependency_lock_sha256=lock_sha256,
            build_inputs_sha256=str(build_inputs["sha256"]),
            requirements_lock=candidate["requirements_lock"],
            tag=tag,
            dockerfile=DEFAULT_DOCKERFILE,
        )
        completed = subprocess.run(command, check=False)
        if completed.returncode != 0:
            raise BenchmarkError(f"image build failed for {key}")
        inspected = dict(
            _inspect_image(
                docker,
                tag,
                expected_candidate=key,
                expected_build_inputs_sha256=str(build_inputs["sha256"]),
            )
        )
        inspected.update(
            {
                "candidate_key": key,
                "manifest_sha256": manifest_sha256,
                "dependency_lock_sha256": lock_sha256,
                "build_inputs": build_inputs,
            }
        )
        images[key] = inspected
    return {
        "schema_version": 2,
        "report_type": "encoder-candidate-local-image-map",
        "measurement_only": True,
        "platform": "linux/amd64",
        "manifest_sha256": manifest_sha256,
        "images": images,
    }


def run_command(
    *,
    docker: str,
    image_id: str,
    input_path: pathlib.Path,
    output_directory: pathlib.Path,
    container_name: str,
    cidfile: pathlib.Path,
) -> List[str]:
    """Return the exact networkless command, using only a resolved image ID."""

    if IMAGE_ID_RE.fullmatch(image_id) is None:
        raise BenchmarkError("container runs must use a content-addressed image ID")
    if re.fullmatch(r"ossp-encoder-[a-z0-9][a-z0-9_.-]{0,62}", container_name) is None:
        raise BenchmarkError("container name is invalid")
    if cidfile.exists() or cidfile.is_symlink():
        raise BenchmarkError("cidfile must not already exist")
    return [
        docker,
        "run",
        "--rm",
        "--pull",
        "never",
        "--name",
        container_name,
        "--label",
        f"io.sktelecom.ossp.encoder-attempt={container_name}",
        "--cidfile",
        str(cidfile.resolve()),
        "--platform",
        "linux/amd64",
        "--network",
        "none",
        "--read-only",
        "--user",
        "65532:65532",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--cpus",
        "2",
        "--memory",
        "2g",
        "--memory-swap",
        "2g",
        "--pids-limit",
        "32",
        "--cgroupns",
        "private",
        "--ipc",
        "none",
        "--log-driver",
        "none",
        "--stop-timeout",
        "5",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=268435456,mode=1777",
        "--mount",
        f"type=bind,src={input_path.resolve()},dst=/challenge/input/inputs.json,readonly",
        "--mount",
        f"type=bind,src={output_directory.resolve()},dst=/challenge/output",
        image_id,
        "--input",
        "/challenge/input/inputs.json",
        "--output",
        "/challenge/output/report.json",
    ]


def _bounded_external_text(value: Any, *, maximum: int = 2_000) -> str:
    """Return a small printable diagnostic without common secret assignments."""

    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value or "")
    text = "".join(
        character if character.isprintable() or character in "\n\t" else "�"
        for character in text
    )
    text = re.sub(
        r"(?i)\b(authorization|password|secret|token)\s*[:=]\s*\S+",
        r"\1=[REDACTED]",
        text,
    )
    if len(text) > maximum:
        text = "[truncated] " + text[-maximum:]
    return text


def _run_candidate_command_bounded(
    command: Sequence[str],
    *,
    timeout_seconds: int,
    stderr_limit_bytes: int = 64 * 1024,
) -> Mapping[str, Any]:
    """Run Docker without unbounded stdout/stderr capture."""

    process = subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    if process.stderr is None:
        process.kill()
        raise BenchmarkError("cannot establish bounded candidate stderr pipe")
    os.set_blocking(process.stderr.fileno(), False)
    stderr = bytearray()
    timed_out = False
    stderr_limit_exceeded = False
    deadline = time.monotonic() + timeout_seconds
    termination_deadline: Optional[float] = None
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 and process.poll() is None:
            timed_out = True
            process.kill()
            if termination_deadline is None:
                termination_deadline = time.monotonic() + 2
        readable, _writable, _exceptional = select.select(
            [process.stderr],
            [],
            [],
            max(0.0, min(0.1, remaining)),
        )
        if readable:
            try:
                chunk = os.read(process.stderr.fileno(), 8 * 1024)
            except BlockingIOError:
                chunk = b""
            if chunk:
                remaining_capacity = stderr_limit_bytes - len(stderr)
                stderr.extend(chunk[: max(0, remaining_capacity)])
                if len(chunk) > remaining_capacity:
                    stderr_limit_exceeded = True
                    process.kill()
                    if termination_deadline is None:
                        termination_deadline = time.monotonic() + 2
        if process.poll() is not None:
            while len(stderr) < stderr_limit_bytes:
                try:
                    chunk = os.read(
                        process.stderr.fileno(),
                        min(8 * 1024, stderr_limit_bytes - len(stderr)),
                    )
                except BlockingIOError:
                    break
                if not chunk:
                    break
                stderr.extend(chunk)
            break
        if (
            termination_deadline is not None
            and time.monotonic() >= termination_deadline
        ):
            break
    try:
        returncode = process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        returncode = process.wait(timeout=2)
    process.stderr.close()
    return {
        "returncode": returncode,
        "stderr": bytes(stderr),
        "timed_out": timed_out,
        "stderr_limit_exceeded": stderr_limit_exceeded,
    }


def _container_target(cidfile: pathlib.Path, container_name: str) -> str:
    try:
        candidate = cidfile.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return container_name
    if re.fullmatch(r"[0-9a-f]{64}", candidate) is None:
        return container_name
    return candidate


def _container_state(
    docker: str,
    *,
    cidfile: pathlib.Path,
    container_name: str,
) -> Mapping[str, Any]:
    target = _container_target(cidfile, container_name)
    try:
        completed = subprocess.run(
            [docker, "container", "inspect", "--format", "{{json .State}}", target],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if completed.returncode != 0:
        return {}
    try:
        state = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {}
    return state if isinstance(state, dict) else {}


def _container_ids_by_name(
    docker: str,
    container_name: str,
) -> Optional[Tuple[str, ...]]:
    try:
        completed = subprocess.run(
            [
                docker,
                "container",
                "ls",
                "--all",
                "--quiet",
                "--no-trunc",
                "--filter",
                f"name=^/{container_name}$",
                "--filter",
                f"label=io.sktelecom.ossp.encoder-attempt={container_name}",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    identifiers = tuple(
        line.strip()
        for line in completed.stdout.splitlines()
        if re.fullmatch(r"[0-9a-f]{64}", line.strip()) is not None
    )
    if len(identifiers) != len(
        [line for line in completed.stdout.splitlines() if line.strip()]
    ):
        return None
    return identifiers


def _cleanup_container(
    docker: str,
    *,
    cidfile: pathlib.Path,
    container_name: str,
    create_result_uncertain: bool,
) -> Mapping[str, Any]:
    """Repeatedly remove a unique container and fail closed on late-create doubt."""

    cid_target = _container_target(cidfile, container_name)
    observed = cid_target != container_name
    consecutive_absent = 0
    verification_failed = False
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        identifiers = _container_ids_by_name(docker, container_name)
        if identifiers is None:
            verification_failed = True
            consecutive_absent = 0
        elif identifiers:
            observed = True
            consecutive_absent = 0
            for target in identifiers:
                try:
                    subprocess.run(
                        [docker, "stop", "--timeout", "5", target],
                        check=False,
                        capture_output=True,
                        timeout=10,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    verification_failed = True
                try:
                    subprocess.run(
                        [docker, "rm", "--force", target],
                        check=False,
                        capture_output=True,
                        timeout=10,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    verification_failed = True
        else:
            consecutive_absent += 1
            if consecutive_absent >= 3 and (
                observed or not create_result_uncertain
            ):
                break
        time.sleep(0.2)
    try:
        cidfile.unlink()
    except FileNotFoundError:
        pass
    confirmed_absent = consecutive_absent >= 3
    if create_result_uncertain and not observed:
        status = "cleanup-pending-late-create-uncertain"
        confirmed_absent = False
    elif not confirmed_absent or verification_failed:
        status = "cleanup-pending-verification-failed"
        confirmed_absent = False
    else:
        status = "confirmed-absent-after-bounded-retries"
    return {
        "status": status,
        "confirmed_absent": confirmed_absent,
        "container_was_observed": observed,
        "bounded_retry_seconds": 8,
        "docker_auto_remove_backup": True,
        "container_name": container_name,
        "attempt_label": (
            f"io.sktelecom.ossp.encoder-attempt={container_name}"
        ),
    }


def _docker_create_result_uncertain(
    command_result: Optional[Mapping[str, Any]],
) -> bool:
    return (
        command_result is None
        or command_result.get("timed_out") is True
        or command_result.get("stderr_limit_exceeded") is True
        or command_result.get("returncode") != 0
    )


def _exact_keys(
    value: Mapping[str, Any],
    required: Iterable[str],
    *,
    label: str,
) -> None:
    expected = set(required)
    if set(value) != expected:
        raise BenchmarkError(f"{label} keys differ from schema")


def _nonnegative_integer_mapping(
    value: Any,
    *,
    required: set[str],
    label: str,
) -> Mapping[str, int]:
    if not isinstance(value, dict):
        raise BenchmarkError(f"{label} must be an object")
    if not required.issubset(value):
        raise BenchmarkError(f"{label} lacks required fields")
    for key, item in value.items():
        if (
            not isinstance(key, str)
            or isinstance(item, bool)
            or not isinstance(item, int)
            or item < 0
        ):
            raise BenchmarkError(f"{label} contains an invalid counter")
    return value


def validate_cgroup_v2_metrics(value: Any) -> bool:
    """Validate unified cgroup evidence and return whether limits were untouched."""

    if not isinstance(value, dict):
        raise BenchmarkError("cgroup_v2 must be an object")
    _exact_keys(
        value,
        (
            "cpu_stat",
            "memory_peak_bytes",
            "memory_events",
            "pids_peak",
            "pids_events",
        ),
        label="cgroup_v2",
    )
    _nonnegative_integer_mapping(
        value["cpu_stat"],
        required=REQUIRED_CPU_STAT_FIELDS,
        label="cgroup_v2.cpu_stat",
    )
    memory_events = _nonnegative_integer_mapping(
        value["memory_events"],
        required=REQUIRED_MEMORY_EVENT_FIELDS,
        label="cgroup_v2.memory_events",
    )
    pids_events = _nonnegative_integer_mapping(
        value["pids_events"],
        required=REQUIRED_PIDS_EVENT_FIELDS,
        label="cgroup_v2.pids_events",
    )
    memory_peak = value["memory_peak_bytes"]
    pids_peak = value["pids_peak"]
    if (
        isinstance(memory_peak, bool)
        or not isinstance(memory_peak, int)
        or memory_peak < 1
        or isinstance(pids_peak, bool)
        or not isinstance(pids_peak, int)
        or pids_peak < 1
    ):
        raise BenchmarkError("cgroup_v2 peak values must be positive integers")
    memory_boundary_events = sum(
        memory_events[key]
        for key in ("max", "oom", "oom_kill", "oom_group_kill")
    )
    return (
        memory_peak <= MEMORY_LIMIT_BYTES
        and pids_peak <= PIDS_LIMIT
        and memory_boundary_events == 0
        and pids_events["max"] == 0
    )


def validate_run_report(
    report: Mapping[str, Any],
    *,
    candidate: Mapping[str, Any],
    manifest_sha256: str,
    dependency_lock_sha256: str,
    input_sha256: str,
    input_bytes: int,
) -> None:
    """Validate a candidate report before accepting it into the aggregate."""

    _exact_keys(
        report,
        (
            "schema_version",
            "report_type",
            "measurement_only",
            "candidate",
            "provenance",
            "workload",
            "result",
            "process",
        ),
        label="run report",
    )
    if (
        report["schema_version"] != 1
        or report["report_type"] != "encoder-candidate-run"
        or report["measurement_only"] is not True
    ):
        raise BenchmarkError("run report header is invalid")
    candidate_record = report["candidate"]
    if not isinstance(candidate_record, dict):
        raise BenchmarkError("run report candidate must be an object")
    if (
        candidate_record.get("key") != candidate["key"]
        or candidate_record.get("upstream") != candidate["upstream"]
        or candidate_record.get("runner") != candidate["runner"]
    ):
        raise BenchmarkError("run report candidate provenance differs")
    provenance = report["provenance"]
    if not isinstance(provenance, dict):
        raise BenchmarkError("run report provenance must be an object")
    if provenance.get("manifest_sha256") != manifest_sha256:
        raise BenchmarkError("run report manifest SHA-256 differs")
    lock = provenance.get("dependency_lock")
    if not isinstance(lock, dict) or lock.get("sha256") != dependency_lock_sha256:
        raise BenchmarkError("run report dependency lock differs")
    artifacts = provenance.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) != len(candidate["artifacts"]):
        raise BenchmarkError("run report artifact count differs")
    expected_artifacts = {
        (item["role"], item["local_path"], item["size_bytes"], item["sha256"])
        for item in candidate["artifacts"]
    }
    actual_artifacts = {
        (
            item.get("role"),
            item.get("path"),
            item.get("size_bytes"),
            item.get("sha256"),
        )
        for item in artifacts
        if isinstance(item, dict)
    }
    if actual_artifacts != expected_artifacts:
        raise BenchmarkError("run report artifact provenance differs")
    workload = report["workload"]
    if not isinstance(workload, dict):
        raise BenchmarkError("run report workload must be an object")
    if (
        workload.get("input_sha256") != input_sha256
        or workload.get("input_bytes") != input_bytes
        or workload.get("batch_size") != 32
        or workload.get("max_length_tokens") != 128
        or not isinstance(workload.get("episodes"), int)
        or workload.get("episodes", 0) < 1
    ):
        raise BenchmarkError("run report workload differs")
    result = report["result"]
    if not isinstance(result, dict):
        raise BenchmarkError("run report result must be an object")
    if SHA256_RE.fullmatch(str(result.get("embedding_sha256", ""))) is None:
        raise BenchmarkError("run report embedding SHA-256 is invalid")
    if result.get("representation") != candidate["runner"]["output_representation"]:
        raise BenchmarkError("run report output representation differs")
    shape = result.get("shape")
    if (
        not isinstance(shape, list)
        or len(shape) != 2
        or shape[0] != workload["episodes"]
        or not all(isinstance(item, int) and item >= 1 for item in shape)
    ):
        raise BenchmarkError("run report embedding shape is invalid")
    process = report["process"]
    if not isinstance(process, dict):
        raise BenchmarkError("run report process must be an object")
    for key in ("wall_seconds", "cpu_seconds"):
        value = process.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise BenchmarkError(f"run report {key} is invalid")
    rss = process.get("max_rss_bytes")
    if isinstance(rss, bool) or not isinstance(rss, int) or rss < 1:
        raise BenchmarkError("run report max_rss_bytes is invalid")
    cgroup = process.get("cgroup_v2")
    validate_cgroup_v2_metrics(cgroup)
    memory_events = cgroup["memory_events"]
    pids_events = cgroup["pids_events"]
    boundary_events_clean = (
        sum(
            memory_events[key]
            for key in ("max", "oom", "oom_kill", "oom_group_kill")
        )
        == 0
        and pids_events["max"] == 0
    )
    if (
        process.get("candidate_profile_boundary_events_clean")
        is not boundary_events_clean
    ):
        raise BenchmarkError("run report cgroup boundary assessment differs")


def _validate_input_file(path: pathlib.Path) -> Tuple[str, int]:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise BenchmarkError("input file is missing") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise BenchmarkError("input must be a regular non-symlink file")
    return _sha256_file(path), metadata.st_size


def _validate_image_map(
    image_map: Mapping[str, Any],
    *,
    manifest_path: pathlib.Path,
    manifest: Mapping[str, Any],
    manifest_sha256: str,
    candidate_keys: Sequence[str],
) -> Mapping[str, Mapping[str, Any]]:
    _exact_keys(
        image_map,
        (
            "schema_version",
            "report_type",
            "measurement_only",
            "platform",
            "manifest_sha256",
            "images",
        ),
        label="image map",
    )
    if (
        image_map.get("schema_version") != 2
        or image_map.get("report_type") != "encoder-candidate-local-image-map"
        or image_map.get("measurement_only") is not True
        or image_map.get("platform") != "linux/amd64"
        or image_map.get("manifest_sha256") != manifest_sha256
    ):
        raise BenchmarkError("image map header differs from the current manifest")
    images = image_map.get("images")
    if not isinstance(images, dict):
        raise BenchmarkError("image map images must be an object")
    result: Dict[str, Mapping[str, Any]] = {}
    for key in candidate_keys:
        record = images.get(key)
        if not isinstance(record, dict):
            raise BenchmarkError(f"image map lacks candidate: {key}")
        image_id = record.get("image_id")
        if not isinstance(image_id, str) or IMAGE_ID_RE.fullmatch(image_id) is None:
            raise BenchmarkError(f"image map has a mutable or invalid image reference: {key}")
        if (
            record.get("candidate_key") != key
            or record.get("manifest_sha256") != manifest_sha256
            or SHA256_RE.fullmatch(str(record.get("dependency_lock_sha256", "")))
            is None
        ):
            raise BenchmarkError(f"image map provenance differs: {key}")
        candidate = candidate_by_key(manifest, key)
        current_build_inputs = _candidate_build_inputs(manifest_path, candidate)
        recorded_build_inputs = record.get("build_inputs")
        if (
            not isinstance(recorded_build_inputs, dict)
            or recorded_build_inputs != current_build_inputs
            or record.get("build_inputs_sha256")
            != current_build_inputs["sha256"]
        ):
            raise BenchmarkError(
                f"image map build inputs are stale or incomplete: {key}"
            )
        result[key] = record
    return result


def _measurement_methodology() -> Mapping[str, Any]:
    """Describe repetition isolation and the intentionally unchanged page cache."""

    return {
        "fresh_process_per_repetition": True,
        "fresh_container_per_repetition": True,
        "container_auto_removed_after_repetition": True,
        "page_cache_dropped_between_repetitions": False,
        "page_cache_policy": "not-dropped-between-repetitions",
    }


def measure_images(
    *,
    docker: str,
    manifest_path: pathlib.Path,
    image_map_path: pathlib.Path,
    input_path: pathlib.Path,
    candidate_keys: Sequence[str],
    repetitions: int,
    operator_attestation: str,
    environment_label: str,
    timeout_seconds: int = DEFAULT_CONTAINER_TIMEOUT_SECONDS,
) -> Mapping[str, Any]:
    if repetitions != 5:
        raise BenchmarkError("the frozen candidate comparison requires exactly 5 runs")
    environment = probe_native_environment(
        docker,
        operator_attestation=operator_attestation,
        environment_label=environment_label,
    )
    manifest, manifest_sha256 = load_manifest(manifest_path)
    validate_repository_files(manifest_path, manifest)
    image_map = _read_json_file(image_map_path, "image map")
    image_records = _validate_image_map(
        image_map,
        manifest_path=manifest_path,
        manifest=manifest,
        manifest_sha256=manifest_sha256,
        candidate_keys=candidate_keys,
    )
    input_sha256, input_bytes = _validate_input_file(input_path)
    if (
        input_sha256 != REFERENCE_SYNTHETIC_INPUT_SHA256
        or input_bytes != REFERENCE_SYNTHETIC_INPUT_BYTES
    ):
        raise BenchmarkError(
            "candidate measurement requires the reviewed 4,400-item "
            "reference synthetic input bytes"
        )
    candidates: List[Mapping[str, Any]] = []
    input_episodes: Optional[int] = None
    failed_closed = False

    for key in candidate_keys:
        candidate = candidate_by_key(manifest, key)
        image_record = image_records[key]
        image_id = image_record["image_id"]
        build_inputs_sha256 = str(image_record["build_inputs_sha256"])
        inspected = _inspect_image(
            docker,
            image_id,
            expected_candidate=key,
            expected_build_inputs_sha256=build_inputs_sha256,
        )
        if inspected["image_id"] != image_id:
            raise BenchmarkError("resolved image ID changed before measurement")
        if (
            inspected["docker_image_inspect_size_bytes"]
            != image_record.get("docker_image_inspect_size_bytes")
        ):
            raise BenchmarkError("image inspect Size changed before measurement")
        lock_sha256 = _sha256_file(manifest_path.parent / candidate["requirements_lock"])
        if lock_sha256 != image_record["dependency_lock_sha256"]:
            raise BenchmarkError("dependency lock changed after image build")

        run_records: List[Mapping[str, Any]] = []
        candidate_failure: Optional[Mapping[str, Any]] = None
        with tempfile.TemporaryDirectory(prefix=f"ossp-encoder-{key}-") as temporary:
            temporary_root = pathlib.Path(temporary)
            cidfile_directory = temporary_root / "operator-cidfiles"
            cidfile_directory.mkdir(mode=0o700)
            for repetition in range(1, repetitions + 1):
                run_output = temporary_root / f"run-{repetition}"
                run_output.mkdir(mode=0o777)
                run_output.chmod(0o777)
                container_name = (
                    f"ossp-encoder-{key}-{os.getpid()}-"
                    f"{repetition}-{secrets.token_hex(4)}"
                )
                cidfile = cidfile_directory / f"run-{repetition}.cid"
                command = run_command(
                    docker=docker,
                    image_id=image_id,
                    input_path=input_path,
                    output_directory=run_output,
                    container_name=container_name,
                    cidfile=cidfile,
                )
                started = time.monotonic()
                command_result: Optional[Mapping[str, Any]] = None
                state: Mapping[str, Any] = {}
                cleanup: Mapping[str, Any]
                try:
                    command_result = _run_candidate_command_bounded(
                        command,
                        timeout_seconds=timeout_seconds,
                    )
                    state = _container_state(
                        docker,
                        cidfile=cidfile,
                        container_name=container_name,
                    )
                finally:
                    cleanup = _cleanup_container(
                        docker,
                        cidfile=cidfile,
                        container_name=container_name,
                        create_result_uncertain=(
                            _docker_create_result_uncertain(command_result)
                        ),
                    )
                host_wall_seconds = time.monotonic() - started
                if command_result is None:
                    raise BenchmarkError("candidate process produced no completion state")
                returncode = command_result["returncode"]
                cleanup_pending = cleanup.get("confirmed_absent") is not True
                if (
                    command_result["timed_out"]
                    or command_result["stderr_limit_exceeded"]
                    or returncode != 0
                    or cleanup_pending
                ):
                    oom_killed = state.get("OOMKilled") is True
                    if cleanup_pending:
                        failure_kind = "cleanup-pending"
                    elif command_result["timed_out"]:
                        failure_kind = "timeout"
                    elif command_result["stderr_limit_exceeded"]:
                        failure_kind = "stderr-limit-exceeded"
                    elif oom_killed:
                        failure_kind = "oom"
                    elif returncode == 137:
                        failure_kind = "oom-or-sigkill"
                    else:
                        failure_kind = "nonzero-exit"
                    candidate_failure = {
                        "repetition": repetition,
                        "status": "candidate-ineligible",
                        "host_wall_seconds": round(host_wall_seconds, 9),
                        "failure": {
                            "kind": failure_kind,
                            "exit_code": returncode,
                            "oom_killed": oom_killed,
                            "stderr_limit_exceeded": command_result[
                                "stderr_limit_exceeded"
                            ],
                            "stderr": _bounded_external_text(
                                command_result["stderr"]
                            ),
                        },
                        "cleanup": cleanup,
                        "execution_isolation": {
                            "fresh_container": True,
                            "fresh_process": True,
                            "container_cleanup_requested": True,
                            "page_cache_dropped_before_run": False,
                        },
                        "candidate_profile_unclipped": False,
                    }
                    run_records.append(candidate_failure)
                    break
                report = _read_json_file(run_output / "report.json", "candidate report")
                validate_run_report(
                    report,
                    candidate=candidate,
                    manifest_sha256=manifest_sha256,
                    dependency_lock_sha256=lock_sha256,
                    input_sha256=input_sha256,
                    input_bytes=input_bytes,
                )
                episodes = report["workload"]["episodes"]
                if input_episodes is None:
                    input_episodes = episodes
                elif input_episodes != episodes:
                    raise BenchmarkError("candidate reports disagree on episode count")
                candidate_profile_unclipped = validate_cgroup_v2_metrics(
                    report["process"]["cgroup_v2"]
                )
                run_records.append(
                    {
                        "repetition": repetition,
                        "status": "completed",
                        "host_wall_seconds": round(host_wall_seconds, 9),
                        "execution_isolation": {
                            "fresh_container": True,
                            "fresh_process": True,
                            "container_cleanup_requested": True,
                            "page_cache_dropped_before_run": False,
                        },
                        "process": report["process"],
                        "result": report["result"],
                        "candidate_profile_unclipped": candidate_profile_unclipped,
                        "cleanup": cleanup,
                    }
                )
        if candidate_failure is not None:
            failed_closed = True
            candidates.append(
                {
                    "candidate": {
                        "key": key,
                        "upstream": candidate["upstream"],
                        "artifacts": candidate["artifacts"],
                        "runner": candidate["runner"],
                    },
                    "image": inspected,
                    "dependency_lock_sha256": lock_sha256,
                    "build_inputs_sha256": build_inputs_sha256,
                    "measurement_status": "candidate-ineligible",
                    "repetitions": run_records,
                    "deterministic": False,
                    "candidate_profile_unclipped": False,
                    "eligible_for_limit_derivation": False,
                    "resource_assessment": "candidate-run-failed",
                }
            )
            break
        digests = {
            record["result"]["embedding_sha256"] for record in run_records
        }
        if len(digests) != 1:
            raise BenchmarkError(f"candidate {key} output is not deterministic")
        first_report_result = run_records[0]["result"]
        candidate_profile_unclipped = all(
            record["candidate_profile_unclipped"] for record in run_records
        )
        candidates.append(
            {
                "candidate": {
                    "key": key,
                    "upstream": candidate["upstream"],
                    "artifacts": candidate["artifacts"],
                    "runner": candidate["runner"],
                },
                "image": inspected,
                "dependency_lock_sha256": lock_sha256,
                "build_inputs_sha256": build_inputs_sha256,
                "measurement_status": "completed",
                "repetitions": run_records,
                "deterministic": True,
                "embedding_sha256": first_report_result["embedding_sha256"],
                "candidate_profile_unclipped": candidate_profile_unclipped,
                "eligible_for_limit_derivation": candidate_profile_unclipped,
                "resource_assessment": (
                    "candidate-profile-unclipped"
                    if candidate_profile_unclipped
                    else "candidate-profile-hit"
                ),
            }
        )

    all_candidates_unclipped = all(
        candidate["candidate_profile_unclipped"] for candidate in candidates
    ) and len(candidates) == len(candidate_keys)
    return {
        "schema_version": 2,
        "report_type": "encoder-candidate-native-amd64-screening",
        "measurement_only": True,
        "measurement_status": (
            "failed-closed-partial" if failed_closed else "completed"
        ),
        "manifest_sha256": manifest_sha256,
        "environment": environment,
        "measurement_methodology": _measurement_methodology(),
        "profile": manifest["profile"],
        "input": {
            "sha256": input_sha256,
            "size_bytes": input_bytes,
            "episodes": input_episodes or REFERENCE_SYNTHETIC_EPISODES,
            "kind": "public-synthetic-no-evaluation-content",
        },
        "candidates": candidates,
        "all_candidates_unclipped": all_candidates_unclipped,
        "eligible_for_limit_derivation": all_candidates_unclipped,
        "limitations": [
            "In-container private cgroup-v2 evidence must be cross-checked by the official host-side measurement path.",
            "Docker image inspect Size is not an OCI compressed image size.",
            "OCI compressed layers and extracted rootfs remain a separate image-evidence step.",
            "The report compares resource feasibility only and does not evaluate routing quality.",
            "No participant resource limit becomes final from this report alone.",
        ],
    }


def _docker_path(value: Optional[str]) -> str:
    candidate = value or shutil.which("docker")
    if not candidate:
        raise BenchmarkError("Docker CLI is not available")
    return candidate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reproducible measurement path for four pinned encoder candidates."
    )
    parser.add_argument("--manifest", type=pathlib.Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--docker")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "validate",
        help="validate the manifest, pinned hashes, and dependency locks without Docker",
    )

    prepare_input = subparsers.add_parser(
        "prepare-input",
        help="write the reviewed 4,400-item public synthetic workload",
    )
    prepare_input.add_argument("--output", type=pathlib.Path, required=True)

    build = subparsers.add_parser(
        "build",
        help="build one separate linux/amd64 image per selected candidate",
    )
    build.add_argument("--candidate", default="all")
    build.add_argument("--image-map-output", type=pathlib.Path, required=True)

    measure = subparsers.add_parser(
        "measure",
        help="run existing content-addressed images five times on native Linux amd64",
    )
    measure.add_argument("--candidate", default="all")
    measure.add_argument("--image-map", type=pathlib.Path, required=True)
    measure.add_argument("--input", type=pathlib.Path, required=True)
    measure.add_argument("--json-output", type=pathlib.Path, required=True)
    measure.add_argument("--repetitions", type=int, default=5)
    measure.add_argument("--native-operator-attestation", required=True)
    measure.add_argument("--native-environment-label", required=True)
    return parser


def _write_failure_report_best_effort(
    args: argparse.Namespace,
    error: BaseException,
) -> None:
    if getattr(args, "command", None) != "measure":
        return
    output = getattr(args, "json_output", None)
    if not isinstance(output, pathlib.Path):
        return
    report = {
        "schema_version": 2,
        "report_type": "encoder-candidate-native-amd64-screening",
        "measurement_only": True,
        "measurement_status": "failed-closed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate_selection": getattr(args, "candidate", None),
        "failure": {
            "kind": type(error).__name__,
            "message": _bounded_external_text(error, maximum=1_000),
        },
        "eligible_for_limit_derivation": False,
        "candidates": [],
    }
    try:
        _write_json_new(output, report)
    except (BenchmarkError, OSError):
        pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        manifest, manifest_sha256 = load_manifest(args.manifest)
        validate_repository_files(args.manifest, manifest)
        if args.command == "validate":
            reference_synthetic_input_bytes()
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "measurement_only": True,
                        "manifest_sha256": manifest_sha256,
                        "candidate_keys": list(EXPECTED_CANDIDATE_KEYS),
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )
            return 0
        if args.command == "prepare-input":
            _write_bytes_new(args.output, reference_synthetic_input_bytes())
            return 0

        docker = _docker_path(args.docker)
        keys = _candidate_keys(args.candidate)
        if args.command == "build":
            image_map = build_images(
                docker=docker,
                manifest_path=args.manifest,
                candidate_keys=keys,
            )
            _write_json_new(args.image_map_output, image_map)
            return 0
        if args.command == "measure":
            report = measure_images(
                docker=docker,
                manifest_path=args.manifest,
                image_map_path=args.image_map,
                input_path=args.input,
                candidate_keys=keys,
                repetitions=args.repetitions,
                operator_attestation=args.native_operator_attestation,
                environment_label=args.native_environment_label,
            )
            _write_json_new(args.json_output, report)
            if report.get("measurement_status") != "completed":
                print(
                    "benchmark error: candidate measurement is failed-closed partial",
                    file=sys.stderr,
                )
                return 2
            return 0
        raise BenchmarkError("unknown command")
    except RecursionError as exc:
        _write_failure_report_best_effort(args, exc)
        print(
            "benchmark error: JSON nesting exceeds the supported depth",
            file=sys.stderr,
        )
        return 2
    except (
        BenchmarkError,
        ManifestError,
        OSError,
        subprocess.TimeoutExpired,
    ) as exc:
        _write_failure_report_best_effort(args, exc)
        print(
            f"benchmark error: {_bounded_external_text(exc, maximum=1_000)}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
