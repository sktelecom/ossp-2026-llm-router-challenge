# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

"""Run one measurement-only encoder candidate with frozen semantics."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import pathlib
import resource
import stat
import sys
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from candidate_manifest import (
    ManifestError,
    SHA256_RE,
    artifact_download_url,
    candidate_by_key,
    load_manifest,
)
from download_artifacts import ArtifactError, validate_artifact_file


MAX_INPUT_BYTES = 64 * 1024 * 1024
EXPECTED_RUNTIME_VERSIONS = {
    "numpy": "2.3.2",
    "onnxruntime": "1.22.1",
    "scikit-learn": "1.9.0",
    "tokenizers": "0.21.4",
}
MESSAGE_ROLES = {"system", "user", "assistant"}
CGROUP_ROOT = pathlib.Path("/sys/fs/cgroup")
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


class RunnerError(RuntimeError):
    """Raised when input, provenance, or encoder output is not reproducible."""


def _unique_object(pairs: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RunnerError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load_unique_json_bytes(raw: bytes, label: str) -> Any:
    try:
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                RunnerError(f"non-finite JSON constant in {label}: {value}")
            ),
        )
    except RecursionError as exc:
        raise RunnerError(f"{label} JSON nesting exceeds the supported depth") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RunnerError(f"invalid {label} JSON: {exc}") from exc


def _exact_keys(
    value: Mapping[str, Any],
    required: Iterable[str],
    *,
    optional: Iterable[str] = (),
    label: str,
) -> None:
    required_set = set(required)
    allowed = required_set | set(optional)
    missing = sorted(required_set - set(value))
    extra = sorted(set(value) - allowed)
    if missing or extra:
        raise RunnerError(f"{label} keys differ: missing={missing}, extra={extra}")


def _text(value: Any, label: str, *, maximum: Optional[int] = None) -> str:
    if not isinstance(value, str) or not value:
        raise RunnerError(f"{label} must be a nonempty string")
    if maximum is not None and len(value) > maximum:
        raise RunnerError(f"{label} exceeds {maximum} characters")
    return value


def _load_input(path: pathlib.Path) -> Tuple[Mapping[str, Any], bytes]:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise RunnerError("input file is missing") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise RunnerError("input must be a regular non-symlink file")
    if metadata.st_size < 1 or metadata.st_size > MAX_INPUT_BYTES:
        raise RunnerError("input size is outside the measurement boundary")
    raw = path.read_bytes()
    value = _load_unique_json_bytes(raw, "input")
    if not isinstance(value, dict):
        raise RunnerError("input root must be an object")
    _exact_keys(
        value,
        ("schema_version", "challenge_id", "split", "episodes"),
        label="input",
    )
    if value["schema_version"] != 1:
        raise RunnerError("input schema_version must be 1")
    _text(value["challenge_id"], "challenge_id")
    _text(value["split"], "split")
    episodes = value["episodes"]
    if not isinstance(episodes, list) or not episodes:
        raise RunnerError("episodes must be a nonempty array")
    seen = set()
    for index, episode in enumerate(episodes):
        label = f"episodes[{index}]"
        if not isinstance(episode, dict):
            raise RunnerError(f"{label} must be an object")
        _exact_keys(
            episode,
            ("episode_id",),
            optional=("prompt", "messages"),
            label=label,
        )
        episode_id = _text(episode["episode_id"], f"{label}.episode_id", maximum=128)
        if episode_id in seen:
            raise RunnerError(f"duplicate episode_id: {episode_id}")
        seen.add(episode_id)
        has_prompt = "prompt" in episode and episode["prompt"] is not None
        has_messages = "messages" in episode and episode["messages"] is not None
        if has_prompt == has_messages:
            raise RunnerError(f"{label} must contain exactly one of prompt or messages")
        if has_prompt:
            _text(episode["prompt"], f"{label}.prompt")
            continue
        messages = episode["messages"]
        if not isinstance(messages, list) or not messages:
            raise RunnerError(f"{label}.messages must be a nonempty array")
        for message_index, message in enumerate(messages):
            message_label = f"{label}.messages[{message_index}]"
            if not isinstance(message, dict):
                raise RunnerError(f"{message_label} must be an object")
            _exact_keys(message, ("role", "content"), label=message_label)
            role = _text(message["role"], f"{message_label}.role")
            if role not in MESSAGE_ROLES:
                raise RunnerError(f"{message_label}.role is not allowed")
            _text(message["content"], f"{message_label}.content")
    return value, raw


def episode_text(episode: Mapping[str, Any]) -> str:
    """Project a v1 prompt/messages episode to the exact measured text."""

    if "prompt" in episode and episode["prompt"] is not None:
        return episode["prompt"]
    return "\n".join(
        f"{message['role']}: {message['content']}" for message in episode["messages"]
    )


def _verify_runtime_versions(runtime: str) -> Mapping[str, str]:
    packages = (
        ("numpy", "scikit-learn")
        if runtime == "tfidf"
        else ("numpy", "onnxruntime", "tokenizers")
    )
    result: Dict[str, str] = {}
    for package in packages:
        try:
            version = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError as exc:
            raise RunnerError(f"required runtime package is missing: {package}") from exc
        expected = EXPECTED_RUNTIME_VERSIONS[package]
        if version != expected:
            raise RunnerError(
                f"runtime package version mismatch for {package}: "
                f"expected {expected}, got {version}"
            )
        result[package] = version
    return result


def _read_regular_file(path: pathlib.Path, label: str) -> bytes:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise RunnerError(f"{label} is missing") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise RunnerError(f"{label} must be a regular non-symlink file")
    return path.read_bytes()


def _verify_dependency_lock(
    path: pathlib.Path,
    expected_sha256: str,
) -> Mapping[str, Any]:
    if SHA256_RE.fullmatch(expected_sha256) is None:
        raise RunnerError("expected dependency lock SHA-256 is invalid")
    raw = _read_regular_file(path, "dependency lock")
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected_sha256:
        raise RunnerError("dependency lock SHA-256 differs from the image build argument")
    if b"--hash=sha256:" not in raw:
        raise RunnerError("dependency lock does not contain distribution hashes")
    return {"path": path.name, "size_bytes": len(raw), "sha256": actual}


def _verify_artifacts(
    candidate: Mapping[str, Any],
    artifact_directory: pathlib.Path,
    manifest_sha256: str,
) -> Sequence[Mapping[str, Any]]:
    provenance_path = artifact_directory / "provenance.json"
    provenance_raw = _read_regular_file(provenance_path, "artifact provenance")
    provenance = _load_unique_json_bytes(provenance_raw, "artifact provenance")
    if not isinstance(provenance, dict):
        raise RunnerError("artifact provenance root must be an object")
    _exact_keys(
        provenance,
        (
            "schema_version",
            "measurement_only",
            "manifest_sha256",
            "candidate_key",
            "upstream",
            "artifacts",
        ),
        label="artifact provenance",
    )
    if (
        provenance["schema_version"] != 1
        or provenance["measurement_only"] is not True
        or provenance["manifest_sha256"] != manifest_sha256
        or provenance["candidate_key"] != candidate["key"]
        or provenance["upstream"] != candidate["upstream"]
    ):
        raise RunnerError("artifact provenance does not match the bundled manifest")
    if not isinstance(provenance["artifacts"], list):
        raise RunnerError("artifact provenance artifacts must be an array")

    recorded_by_role: Dict[str, Mapping[str, Any]] = {}
    for record in provenance["artifacts"]:
        if not isinstance(record, dict):
            raise RunnerError("artifact provenance record must be an object")
        _exact_keys(
            record,
            (
                "path",
                "size_bytes",
                "sha256",
                "source_url",
                "upstream_repo_path",
                "role",
            ),
            label="artifact provenance record",
        )
        role = record["role"]
        if role in recorded_by_role:
            raise RunnerError("artifact provenance role is duplicated")
        recorded_by_role[role] = record

    verified: List[Mapping[str, Any]] = []
    for artifact in candidate["artifacts"]:
        record = recorded_by_role.get(artifact["role"])
        if record is None:
            raise RunnerError("artifact provenance record is missing")
        expected_record = {
            "path": artifact["local_path"],
            "size_bytes": artifact["size_bytes"],
            "sha256": artifact["sha256"],
            "source_url": artifact_download_url(candidate, artifact),
            "upstream_repo_path": artifact["repo_path"],
            "role": artifact["role"],
        }
        for key, expected in expected_record.items():
            if record.get(key) != expected:
                raise RunnerError(f"artifact provenance differs for {artifact['role']}.{key}")
        file_record = validate_artifact_file(
            artifact_directory / artifact["local_path"],
            expected_size=artifact["size_bytes"],
            expected_sha256=artifact["sha256"],
        )
        verified.append(
            {
                "role": artifact["role"],
                "upstream_repo_path": artifact["repo_path"],
                **file_record,
            }
        )
    if len(recorded_by_role) != len(candidate["artifacts"]):
        raise RunnerError("artifact provenance contains an extra record")
    return verified


def _l2_normalize(array: Any) -> Any:
    import numpy as np

    array = np.asarray(array, dtype=np.float32, order="C")
    if array.ndim != 2 or not np.isfinite(array).all():
        raise RunnerError("embedding matrix must be finite and rank 2")
    squared = np.multiply(array, array, dtype=np.float32)
    norms = np.sqrt(
        np.sum(squared, axis=1, keepdims=True, dtype=np.float32),
        dtype=np.float32,
    )
    if not np.isfinite(norms).all() or np.any(norms <= 0):
        raise RunnerError("embedding matrix contains a zero or invalid norm")
    normalized = np.divide(array, norms, dtype=np.float32)
    if not np.isfinite(normalized).all():
        raise RunnerError("normalized embedding matrix is not finite")
    return np.ascontiguousarray(normalized, dtype=np.float32)


def _dense_digest(array: Any) -> Mapping[str, Any]:
    import numpy as np

    dense = np.asarray(array, dtype="<f4", order="C")
    if dense.ndim != 2 or not np.isfinite(dense).all():
        raise RunnerError("dense output must be a finite rank-2 float32 matrix")
    digest = hashlib.sha256()
    digest.update(b"dense-f32le-v1\0")
    digest.update(np.asarray(dense.shape, dtype="<i8").tobytes(order="C"))
    digest.update(dense.tobytes(order="C"))
    return {
        "representation": "dense-f32le-v1",
        "shape": list(dense.shape),
        "dtype": "float32-little-endian",
        "embedding_sha256": digest.hexdigest(),
    }


def _csr_digest(matrix: Any) -> Mapping[str, Any]:
    import numpy as np

    csr = matrix.tocsr(copy=True)
    csr.sum_duplicates()
    csr.eliminate_zeros()
    csr.sort_indices()
    if not np.isfinite(csr.data).all():
        raise RunnerError("TF-IDF output contains a non-finite value")
    indptr = np.asarray(csr.indptr, dtype="<i8", order="C")
    indices = np.asarray(csr.indices, dtype="<i8", order="C")
    data = np.asarray(csr.data, dtype="<f4", order="C")
    digest = hashlib.sha256()
    digest.update(b"csr-v1\0")
    digest.update(np.asarray(csr.shape, dtype="<i8").tobytes(order="C"))
    digest.update(indptr.tobytes(order="C"))
    digest.update(indices.tobytes(order="C"))
    digest.update(data.tobytes(order="C"))
    return {
        "representation": "csr-v1",
        "shape": list(csr.shape),
        "dtype": "float32-little-endian",
        "nonzero_values": int(csr.nnz),
        "embedding_sha256": digest.hexdigest(),
    }


def _run_tfidf(
    texts: Sequence[str],
    candidate: Mapping[str, Any],
    max_length: int,
) -> Mapping[str, Any]:
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer

    runner = candidate["runner"]
    truncated = [" ".join(text.split()[:max_length]) for text in texts]
    vectorizer = TfidfVectorizer(
        analyzer="char",
        ngram_range=tuple(runner["ngram_range"]),
        lowercase=runner["lowercase"],
        max_features=runner["max_features"],
        dtype=np.float32,
        norm="l2",
        use_idf=True,
        smooth_idf=True,
        sublinear_tf=False,
        binary=False,
    )
    matrix = vectorizer.fit_transform(truncated)
    result = dict(_csr_digest(matrix))
    result["features"] = len(vectorizer.vocabulary_)
    return result


def _onnx_session(candidate: Mapping[str, Any], artifact_directory: pathlib.Path) -> Any:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    session = ort.InferenceSession(
        str(artifact_directory / "model.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    runner = candidate["runner"]
    actual_inputs = [item.name for item in session.get_inputs()]
    if actual_inputs != runner["onnx_inputs"]:
        raise RunnerError(
            f"ONNX inputs differ: expected {runner['onnx_inputs']}, got {actual_inputs}"
        )
    for item in session.get_inputs():
        if item.type != "tensor(int64)":
            raise RunnerError(f"ONNX input {item.name} must be tensor(int64)")
    output_names = [item.name for item in session.get_outputs()]
    if runner["onnx_output"] not in output_names:
        raise RunnerError(
            f"ONNX output {runner['onnx_output']} is missing; got {output_names}"
        )
    return session


def _run_onnx(
    texts: Sequence[str],
    candidate: Mapping[str, Any],
    artifact_directory: pathlib.Path,
    *,
    max_length: int,
    batch_size: int,
) -> Mapping[str, Any]:
    import numpy as np
    from tokenizers import Tokenizer

    runner = candidate["runner"]
    tokenizer = Tokenizer.from_file(str(artifact_directory / "tokenizer.json"))
    pad_token = runner["tokenizer_pad_token"]
    pad_id = tokenizer.token_to_id(pad_token)
    if pad_id is None:
        raise RunnerError(f"tokenizer does not contain pad token {pad_token!r}")
    tokenizer.enable_truncation(
        max_length=max_length,
        stride=0,
        strategy="longest_first",
        direction="right",
    )
    tokenizer.enable_padding(
        direction="right",
        pad_id=pad_id,
        pad_type_id=0,
        pad_token=pad_token,
    )
    session = _onnx_session(candidate, artifact_directory)
    batches: List[Any] = []
    prefix = runner["text_prefix"]
    for start in range(0, len(texts), batch_size):
        batch_texts = [prefix + text for text in texts[start : start + batch_size]]
        encodings = tokenizer.encode_batch(batch_texts, add_special_tokens=True)
        input_ids = np.asarray([encoding.ids for encoding in encodings], dtype=np.int64)
        attention_mask = np.asarray(
            [encoding.attention_mask for encoding in encodings],
            dtype=np.int64,
        )
        type_ids = np.asarray(
            [encoding.type_ids for encoding in encodings],
            dtype=np.int64,
        )
        if (
            input_ids.ndim != 2
            or input_ids.shape != attention_mask.shape
            or input_ids.shape != type_ids.shape
            or input_ids.shape[1] > max_length
        ):
            raise RunnerError("tokenizer returned an invalid padded batch")
        all_inputs = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
            "token_type_ids": type_ids,
        }
        feed = {name: all_inputs[name] for name in runner["onnx_inputs"]}
        raw = session.run([runner["onnx_output"]], feed)[0]
        output = np.asarray(raw, dtype=np.float32)
        if runner["pooling"] == "model-sentence-embedding":
            if output.ndim != 2:
                raise RunnerError("static ONNX output must have rank 2")
            pooled = output
        elif runner["pooling"] == "attention-mask-mean":
            if output.ndim != 3 or output.shape[:2] != attention_mask.shape:
                raise RunnerError("mean-pooled ONNX output shape is invalid")
            mask = attention_mask[:, :, None].astype(np.float32)
            counts = np.sum(mask, axis=1, dtype=np.float32)
            if np.any(counts <= 0):
                raise RunnerError("tokenized input contains an empty attention mask")
            pooled = np.sum(output * mask, axis=1, dtype=np.float32) / counts
        elif runner["pooling"] == "cls-first-token":
            if output.ndim != 3 or output.shape[:2] != attention_mask.shape:
                raise RunnerError("CLS-pooled ONNX output shape is invalid")
            pooled = output[:, 0, :]
        else:
            raise RunnerError("unsupported pooling mode")
        if pooled.shape != (len(batch_texts), runner["embedding_dimensions"]):
            raise RunnerError(
                f"pooled embedding shape differs: got {list(pooled.shape)}"
            )
        batches.append(_l2_normalize(pooled))
    embeddings = np.concatenate(batches, axis=0)
    return _dense_digest(embeddings)


def _write_json_new(path: pathlib.Path, value: Mapping[str, Any]) -> None:
    if path.exists() or path.is_symlink():
        raise RunnerError("refusing to replace an existing output file")
    if not path.parent.is_dir() or path.parent.is_symlink():
        raise RunnerError("output parent must be an existing non-symlink directory")
    serialized = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    if len(serialized) > 1024 * 1024:
        raise RunnerError("measurement report exceeds 1 MiB")
    temporary = path.parent / f".{path.name}.tmp"
    if temporary.exists() or temporary.is_symlink():
        raise RunnerError("stale output temporary file exists")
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


def _read_cgroup_key_values(path: pathlib.Path) -> Mapping[str, int]:
    try:
        text = path.read_text(encoding="ascii")
    except (OSError, UnicodeError) as exc:
        raise RunnerError(f"cannot read cgroup v2 metric: {path.name}") from exc
    result: Dict[str, int] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 2 or fields[0] in result:
            raise RunnerError(f"invalid cgroup v2 key/value line in {path.name}")
        try:
            value = int(fields[1])
        except ValueError as exc:
            raise RunnerError(f"invalid cgroup v2 integer in {path.name}") from exc
        if value < 0:
            raise RunnerError(f"negative cgroup v2 value in {path.name}")
        result[fields[0]] = value
    if not result:
        raise RunnerError(f"empty cgroup v2 metric: {path.name}")
    return result


def _read_cgroup_integer(path: pathlib.Path) -> int:
    try:
        value = int(path.read_text(encoding="ascii").strip())
    except (OSError, UnicodeError, ValueError) as exc:
        raise RunnerError(f"cannot read cgroup v2 integer: {path.name}") from exc
    if value < 0:
        raise RunnerError(f"negative cgroup v2 integer: {path.name}")
    return value


def _read_cgroup_v2_metrics() -> Mapping[str, Any]:
    """Read metrics from the container's unified cgroup before it exits."""

    try:
        controllers = CGROUP_ROOT.joinpath("cgroup.controllers").read_text(
            encoding="ascii"
        )
    except (OSError, UnicodeError) as exc:
        raise RunnerError("unified cgroup v2 is not available in the container") from exc
    controller_set = set(controllers.split())
    if not {"cpu", "memory", "pids"}.issubset(controller_set):
        raise RunnerError("cgroup v2 does not expose cpu, memory, and pids controllers")

    cpu_stat = _read_cgroup_key_values(CGROUP_ROOT / "cpu.stat")
    if not REQUIRED_CPU_STAT_FIELDS.issubset(cpu_stat):
        missing = sorted(REQUIRED_CPU_STAT_FIELDS - set(cpu_stat))
        raise RunnerError(f"cgroup cpu.stat lacks required fields: {missing}")
    memory_events = _read_cgroup_key_values(CGROUP_ROOT / "memory.events")
    if not REQUIRED_MEMORY_EVENT_FIELDS.issubset(memory_events):
        missing = sorted(REQUIRED_MEMORY_EVENT_FIELDS - set(memory_events))
        raise RunnerError(f"cgroup memory.events lacks required fields: {missing}")
    pids_events = _read_cgroup_key_values(CGROUP_ROOT / "pids.events")
    if not REQUIRED_PIDS_EVENT_FIELDS.issubset(pids_events):
        missing = sorted(REQUIRED_PIDS_EVENT_FIELDS - set(pids_events))
        raise RunnerError(f"cgroup pids.events lacks required fields: {missing}")
    memory_peak = _read_cgroup_integer(CGROUP_ROOT / "memory.peak")
    pids_peak = _read_cgroup_integer(CGROUP_ROOT / "pids.peak")
    if memory_peak < 1 or pids_peak < 1:
        raise RunnerError("cgroup v2 peak metrics must be positive")
    return {
        "cpu_stat": dict(cpu_stat),
        "memory_peak_bytes": memory_peak,
        "memory_events": dict(memory_events),
        "pids_peak": pids_peak,
        "pids_events": dict(pids_events),
    }


def run_candidate(
    *,
    input_path: pathlib.Path,
    output_path: pathlib.Path,
    manifest_path: pathlib.Path,
    artifact_directory: pathlib.Path,
    dependency_lock_path: pathlib.Path,
    candidate_key: str,
    expected_manifest_sha256: str,
    expected_dependency_lock_sha256: str,
) -> Mapping[str, Any]:
    started_wall = time.monotonic()
    started_cpu = time.process_time()
    manifest, manifest_sha256 = load_manifest(manifest_path)
    if (
        SHA256_RE.fullmatch(expected_manifest_sha256) is None
        or manifest_sha256 != expected_manifest_sha256
    ):
        raise RunnerError("bundled manifest differs from the image build argument")
    candidate = candidate_by_key(manifest, candidate_key)
    lock_record = _verify_dependency_lock(
        dependency_lock_path,
        expected_dependency_lock_sha256,
    )
    artifacts = _verify_artifacts(candidate, artifact_directory, manifest_sha256)
    versions = _verify_runtime_versions(candidate["runtime"])
    input_value, input_raw = _load_input(input_path)
    texts = [episode_text(episode) for episode in input_value["episodes"]]
    profile = manifest["profile"]
    if candidate["runtime"] == "tfidf":
        result = _run_tfidf(texts, candidate, profile["max_length_tokens"])
    else:
        result = _run_onnx(
            texts,
            candidate,
            artifact_directory,
            max_length=profile["max_length_tokens"],
            batch_size=profile["batch_size"],
        )
    cpu_seconds = time.process_time() - started_cpu
    wall_seconds = time.monotonic() - started_wall
    usage = resource.getrusage(resource.RUSAGE_SELF)
    cgroup_v2 = _read_cgroup_v2_metrics()
    memory_event_total = sum(
        cgroup_v2["memory_events"][key]
        for key in ("max", "oom", "oom_kill", "oom_group_kill")
    )
    pids_event_total = cgroup_v2["pids_events"]["max"]
    report = {
        "schema_version": 1,
        "report_type": "encoder-candidate-run",
        "measurement_only": True,
        "candidate": {
            "key": candidate["key"],
            "upstream": candidate["upstream"],
            "runner": candidate["runner"],
        },
        "provenance": {
            "manifest_sha256": manifest_sha256,
            "dependency_lock": lock_record,
            "artifacts": artifacts,
            "runtime_versions": versions,
        },
        "workload": {
            "input_sha256": hashlib.sha256(input_raw).hexdigest(),
            "input_bytes": len(input_raw),
            "episodes": len(texts),
            "batch_size": profile["batch_size"],
            "max_length_tokens": profile["max_length_tokens"],
        },
        "result": result,
        "process": {
            "wall_seconds": round(wall_seconds, 9),
            "cpu_seconds": round(cpu_seconds, 9),
            "max_rss_bytes": int(usage.ru_maxrss) * 1024,
            "cgroup_v2": cgroup_v2,
            "candidate_profile_boundary_events_clean": (
                memory_event_total == 0 and pids_event_total == 0
            ),
        },
    }
    _write_json_new(output_path, report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a pinned measurement-only encoder candidate."
    )
    parser.add_argument("--input", type=pathlib.Path, required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument(
        "--manifest",
        type=pathlib.Path,
        default=pathlib.Path(__file__).with_name("candidates.json"),
    )
    parser.add_argument(
        "--artifact-directory",
        type=pathlib.Path,
        default=pathlib.Path("/opt/encoder-artifacts"),
    )
    parser.add_argument(
        "--dependency-lock",
        type=pathlib.Path,
        default=pathlib.Path("/opt/benchmark/requirements.lock"),
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    required_environment = {
        "ENCODER_CANDIDATE_KEY": os.environ.get("ENCODER_CANDIDATE_KEY"),
        "EXPECTED_MANIFEST_SHA256": os.environ.get("EXPECTED_MANIFEST_SHA256"),
        "EXPECTED_DEPENDENCY_LOCK_SHA256": os.environ.get(
            "EXPECTED_DEPENDENCY_LOCK_SHA256"
        ),
    }
    missing = sorted(key for key, value in required_environment.items() if not value)
    if missing:
        print(f"runner error: missing image provenance environment: {missing}", file=sys.stderr)
        return 2
    try:
        run_candidate(
            input_path=args.input,
            output_path=args.output,
            manifest_path=args.manifest,
            artifact_directory=args.artifact_directory,
            dependency_lock_path=args.dependency_lock,
            candidate_key=required_environment["ENCODER_CANDIDATE_KEY"] or "",
            expected_manifest_sha256=required_environment[
                "EXPECTED_MANIFEST_SHA256"
            ]
            or "",
            expected_dependency_lock_sha256=required_environment[
                "EXPECTED_DEPENDENCY_LOCK_SHA256"
            ]
            or "",
        )
    except RecursionError:
        print(
            "runner error: JSON nesting exceeds the supported depth",
            file=sys.stderr,
        )
        return 2
    except (ArtifactError, ManifestError, RunnerError, OSError, ValueError) as exc:
        print(f"runner error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
