# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

"""Validate the immutable, measurement-only encoder candidate manifest."""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple
from urllib.parse import quote


EXPECTED_CANDIDATE_KEYS = (
    "tfidf",
    "static-multilingual",
    "multilingual-e5-small-fp32",
    "granite-97m-r2",
)
EXPECTED_PROFILE = {
    "platform": "linux/amd64",
    "minimum_cpu_isa": "avx2",
    "batch_size": 32,
    "max_length_tokens": 128,
    "repetitions": 5,
    "onnx_intra_op_threads": 2,
    "onnx_inter_op_threads": 1,
    "tokenizer_add_special_tokens": True,
    "tokenizer_padding": "right-to-longest-in-batch",
    "tokenizer_truncation": "right-longest-first",
    "embedding_storage_dtype": "float32-little-endian",
}
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
REVISION_RE = re.compile(r"[0-9a-f]{40}\Z")
IMAGE_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
MODEL_ID_RE = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z")
CANDIDATE_KEY_RE = re.compile(r"[a-z0-9][a-z0-9-]*\Z")
ALLOWED_LOCKS = {"requirements-onnx.lock", "requirements-tfidf.lock"}
EXPECTED_BASE_REFERENCE = (
    "python:3.11.15-slim-bookworm@sha256:"
    "b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba"
)
EXPECTED_AMD64_BASE_MANIFEST = (
    "sha256:28255a3ace7eb4c48bc1b57b90af29e1bc82b4fd6c60614a8e3dce61b87ff941"
)
EXPECTED_MODEL_PROVENANCE = {
    "static-multilingual": {
        "model_id": "sentence-transformers/static-similarity-mrl-multilingual-v1",
        "revision": "7264ea07c5365a11d7e6d87dbb6195889a13054f",
        "declared_license": "Apache-2.0",
        "artifacts": {
            "onnx/model_int8.onnx": (
                108_424_888,
                "9eaf678438a0c2669e7388e90fd8ef25c3138dd3155cb0d62fd8114760405a3a",
            ),
            "0_StaticEmbedding/tokenizer.json": (
                2_563_370,
                "11aaf894a4ccf3d95e8830e27c0f8152791fbbff2b988e29a265580b86edd216",
            ),
        },
    },
    "multilingual-e5-small-fp32": {
        "model_id": "intfloat/multilingual-e5-small",
        "revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
        "declared_license": "MIT",
        "artifacts": {
            "onnx/model.onnx": (
                470_268_510,
                "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665",
            ),
            "onnx/tokenizer.json": (
                17_082_730,
                "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
            ),
        },
    },
    "granite-97m-r2": {
        "model_id": "ibm-granite/granite-embedding-97m-multilingual-r2",
        "revision": "835ad14087e140460703cf0fae09f97d469d65c2",
        "declared_license": "Apache-2.0",
        "artifacts": {
            "onnx/model_quint8_avx2.onnx": (
                98_247_878,
                "a6022dd8220ea6f6595562a1328ee216f4a94faa55362f2f4747c80f1e78772e",
            ),
            "tokenizer.json": (
                25_301_672,
                "4f2842d568e2724370aec203652a42ac783c7937f8347a1a2cc7506d71f1582f",
            ),
        },
    },
}
EXPECTED_ONNX_RUNNERS = {
    "static-multilingual": {
        "text_prefix": "",
        "tokenizer_pad_token": "[PAD]",
        "onnx_inputs": ["input_ids", "attention_mask"],
        "onnx_output": "sentence_embedding",
        "pooling": "model-sentence-embedding",
        "embedding_dimensions": 1024,
    },
    "multilingual-e5-small-fp32": {
        "text_prefix": "query: ",
        "tokenizer_pad_token": "<pad>",
        "onnx_inputs": ["input_ids", "attention_mask", "token_type_ids"],
        "onnx_output": "last_hidden_state",
        "pooling": "attention-mask-mean",
        "embedding_dimensions": 384,
    },
    "granite-97m-r2": {
        "text_prefix": "",
        "tokenizer_pad_token": "<|endoftext|>",
        "onnx_inputs": ["input_ids", "attention_mask"],
        "onnx_output": "last_hidden_state",
        "pooling": "cls-first-token",
        "embedding_dimensions": 384,
    },
}


class ManifestError(ValueError):
    """Raised when measurement provenance is incomplete or mutable."""


def _unique_object(pairs: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_manifest(path: pathlib.Path) -> Tuple[Mapping[str, Any], str]:
    """Load, hash, and validate a manifest without accepting duplicate keys."""

    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ManifestError(f"cannot read manifest: {path}") from exc
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ManifestError(f"non-finite JSON constant: {value}")
            ),
        )
    except RecursionError as exc:
        raise ManifestError("manifest JSON nesting exceeds the supported depth") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"invalid manifest JSON: {exc}") from exc
    validate_manifest(value)
    return value, hashlib.sha256(raw).hexdigest()


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError(f"{label} must be an object")
    return value


def _sequence(value: Any, label: str) -> Sequence[Any]:
    if not isinstance(value, list):
        raise ManifestError(f"{label} must be an array")
    return value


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
        raise ManifestError(f"{label} keys differ: missing={missing}, extra={extra}")


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ManifestError(f"{label} must be a nonblank, trimmed string")
    return value


def safe_relative_path(value: Any, label: str) -> pathlib.PurePosixPath:
    """Return a normalized relative POSIX path or fail closed."""

    text = _text(value, label)
    path = pathlib.PurePosixPath(text)
    if path.is_absolute() or text != path.as_posix():
        raise ManifestError(f"{label} must be a normalized relative POSIX path")
    if any(part in {"", ".", ".."} for part in path.parts):
        raise ManifestError(f"{label} contains an unsafe path component")
    return path


def _validate_artifact(value: Any, label: str) -> Mapping[str, Any]:
    artifact = _mapping(value, label)
    _exact_keys(
        artifact,
        ("role", "repo_path", "local_path", "size_bytes", "sha256"),
        label=label,
    )
    role = _text(artifact["role"], f"{label}.role")
    if role not in {"model", "tokenizer"}:
        raise ManifestError(f"{label}.role is not supported")
    safe_relative_path(artifact["repo_path"], f"{label}.repo_path")
    local_path = safe_relative_path(artifact["local_path"], f"{label}.local_path")
    if len(local_path.parts) != 1:
        raise ManifestError(f"{label}.local_path must be a single filename")
    size = artifact["size_bytes"]
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ManifestError(f"{label}.size_bytes must be a positive integer")
    digest = artifact["sha256"]
    if not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None:
        raise ManifestError(f"{label}.sha256 must be 64 lowercase hex digits")
    return artifact


def _validate_upstream(value: Any, label: str, *, runtime: str) -> None:
    upstream = _mapping(value, label)
    if runtime == "tfidf":
        _exact_keys(
            upstream,
            ("project", "version", "url", "declared_license"),
            label=label,
        )
        if upstream["project"] != "scikit-learn" or upstream["version"] != "1.9.0":
            raise ManifestError("TF-IDF dependency pin changed")
    else:
        _exact_keys(
            upstream,
            ("model_id", "revision", "url", "declared_license"),
            label=label,
        )
        model_id = _text(upstream["model_id"], f"{label}.model_id")
        revision = _text(upstream["revision"], f"{label}.revision")
        if MODEL_ID_RE.fullmatch(model_id) is None:
            raise ManifestError(f"{label}.model_id is invalid")
        if REVISION_RE.fullmatch(revision) is None:
            raise ManifestError(f"{label}.revision must be a full commit SHA")
        expected_url = f"https://huggingface.co/{model_id}/tree/{revision}"
        if upstream["url"] != expected_url:
            raise ManifestError(f"{label}.url is not bound to model_id and revision")
    license_id = _text(upstream["declared_license"], f"{label}.declared_license")
    if license_id not in {"Apache-2.0", "BSD-3-Clause", "MIT"}:
        raise ManifestError(f"{label}.declared_license is not reviewed")


def _validate_runner(
    value: Any,
    label: str,
    *,
    runtime: str,
) -> Mapping[str, Any]:
    runner = _mapping(value, label)
    projection = runner.get("text_projection")
    if projection != "prompt-as-is-or-role-colon-space-content-joined-by-newline":
        raise ManifestError(f"{label}.text_projection changed")
    if runner.get("normalization") != "l2":
        raise ManifestError(f"{label}.normalization must be l2")
    if runtime == "tfidf":
        expected = {
            "text_projection",
            "pre_token_truncation",
            "analyzer",
            "ngram_range",
            "lowercase",
            "max_features",
            "tf",
            "idf",
            "normalization",
            "output_representation",
        }
        _exact_keys(runner, expected, label=label)
        if (
            runner["pre_token_truncation"]
            != "first-128-whitespace-separated-items"
            or runner["analyzer"] != "char"
            or runner["ngram_range"] != [3, 5]
            or runner["lowercase"] is not True
            or runner["max_features"] != 50_000
            or runner["tf"] != "raw-count"
            or runner["idf"] != "smooth"
            or runner["output_representation"] != "csr-v1"
        ):
            raise ManifestError("TF-IDF runner semantics changed")
        return runner

    _exact_keys(
        runner,
        (
            "text_projection",
            "text_prefix",
            "tokenizer_pad_token",
            "onnx_inputs",
            "onnx_output",
            "pooling",
            "normalization",
            "embedding_dimensions",
            "output_representation",
        ),
        optional=("numeric_comparability",),
        label=label,
    )
    _text(runner["tokenizer_pad_token"], f"{label}.tokenizer_pad_token")
    input_names = _sequence(runner["onnx_inputs"], f"{label}.onnx_inputs")
    if (
        not input_names
        or any(not isinstance(name, str) for name in input_names)
        or len(set(input_names)) != len(input_names)
    ):
        raise ManifestError(f"{label}.onnx_inputs must be unique and nonempty")
    if any(name not in {"input_ids", "attention_mask", "token_type_ids"} for name in input_names):
        raise ManifestError(f"{label}.onnx_inputs contains an unsupported input")
    if "input_ids" not in input_names or "attention_mask" not in input_names:
        raise ManifestError(f"{label}.onnx_inputs lacks required inputs")
    if runner["onnx_output"] not in {"sentence_embedding", "last_hidden_state"}:
        raise ManifestError(f"{label}.onnx_output is unsupported")
    if runner["pooling"] not in {
        "model-sentence-embedding",
        "attention-mask-mean",
        "cls-first-token",
    }:
        raise ManifestError(f"{label}.pooling is unsupported")
    dimensions = runner["embedding_dimensions"]
    if isinstance(dimensions, bool) or dimensions not in {384, 1024}:
        raise ManifestError(f"{label}.embedding_dimensions is invalid")
    if runner["output_representation"] != "dense-f32le-v1":
        raise ManifestError(f"{label}.output_representation changed")
    return runner


def validate_manifest(value: Any) -> None:
    """Validate the frozen candidate set and runner semantics."""

    manifest = _mapping(value, "manifest")
    _exact_keys(
        manifest,
        ("schema_version", "measurement_only", "base_image", "profile", "candidates"),
        label="manifest",
    )
    if manifest["schema_version"] != 1 or manifest["measurement_only"] is not True:
        raise ManifestError("manifest must be schema v1 and measurement-only")

    base_image = _mapping(manifest["base_image"], "base_image")
    _exact_keys(
        base_image,
        ("reference", "linux_amd64_manifest_digest"),
        label="base_image",
    )
    reference = _text(base_image["reference"], "base_image.reference")
    if reference != EXPECTED_BASE_REFERENCE:
        raise ManifestError("base image must use the reviewed digest-pinned reference")
    digest = base_image["linux_amd64_manifest_digest"]
    if (
        not isinstance(digest, str)
        or IMAGE_DIGEST_RE.fullmatch(digest) is None
        or digest != EXPECTED_AMD64_BASE_MANIFEST
    ):
        raise ManifestError("linux amd64 base image manifest digest changed")

    profile = _mapping(manifest["profile"], "profile")
    if profile != EXPECTED_PROFILE:
        raise ManifestError("common measurement profile changed")

    raw_candidates = _sequence(manifest["candidates"], "candidates")
    keys: List[str] = []
    candidate_map: Dict[str, Mapping[str, Any]] = {}
    for index, raw_candidate in enumerate(raw_candidates):
        label = f"candidates[{index}]"
        candidate = _mapping(raw_candidate, label)
        _exact_keys(
            candidate,
            (
                "key",
                "display_name",
                "runtime",
                "requirements_lock",
                "upstream",
                "artifacts",
                "runner",
            ),
            optional=("excluded_artifacts",),
            label=label,
        )
        key = _text(candidate["key"], f"{label}.key")
        if CANDIDATE_KEY_RE.fullmatch(key) is None or key in candidate_map:
            raise ManifestError(f"{label}.key is invalid or duplicated")
        keys.append(key)
        candidate_map[key] = candidate
        _text(candidate["display_name"], f"{label}.display_name")
        runtime = candidate["runtime"]
        if runtime not in {"tfidf", "onnx"}:
            raise ManifestError(f"{label}.runtime is unsupported")
        lock = safe_relative_path(
            candidate["requirements_lock"], f"{label}.requirements_lock"
        )
        if len(lock.parts) != 1 or lock.as_posix() not in ALLOWED_LOCKS:
            raise ManifestError(f"{label}.requirements_lock is not reviewed")
        _validate_upstream(candidate["upstream"], f"{label}.upstream", runtime=runtime)
        artifacts = [
            _validate_artifact(item, f"{label}.artifacts[{artifact_index}]")
            for artifact_index, item in enumerate(
                _sequence(candidate["artifacts"], f"{label}.artifacts")
            )
        ]
        if runtime == "tfidf":
            if artifacts:
                raise ManifestError("TF-IDF must not download model artifacts")
        else:
            roles = [artifact["role"] for artifact in artifacts]
            local_paths = [artifact["local_path"] for artifact in artifacts]
            if sorted(roles) != ["model", "tokenizer"] or len(set(local_paths)) != 2:
                raise ManifestError(f"{label} must pin one model and one tokenizer")
        _validate_runner(candidate["runner"], f"{label}.runner", runtime=runtime)

    if tuple(keys) != EXPECTED_CANDIDATE_KEYS:
        raise ManifestError("candidate set or order changed")

    if candidate_map["tfidf"]["requirements_lock"] != "requirements-tfidf.lock":
        raise ManifestError("TF-IDF dependency lock changed")
    for key, expected in EXPECTED_MODEL_PROVENANCE.items():
        candidate = candidate_map[key]
        if candidate["requirements_lock"] != "requirements-onnx.lock":
            raise ManifestError(f"{key} dependency lock changed")
        upstream = candidate["upstream"]
        for field in ("model_id", "revision", "declared_license"):
            if upstream[field] != expected[field]:
                raise ManifestError(f"{key} upstream {field} changed")
        artifacts = {
            item["repo_path"]: (item["size_bytes"], item["sha256"])
            for item in candidate["artifacts"]
        }
        if artifacts != expected["artifacts"]:
            raise ManifestError(f"{key} artifact provenance changed")
        runner = candidate["runner"]
        for field, expected_value in EXPECTED_ONNX_RUNNERS[key].items():
            if runner[field] != expected_value:
                raise ManifestError(f"{key} runner {field} changed")

    e5 = candidate_map["multilingual-e5-small-fp32"]
    e5_model = next(item for item in e5["artifacts"] if item["role"] == "model")
    if e5_model["repo_path"] != "onnx/model.onnx":
        raise ManifestError("E5 must use the official generic FP32 ONNX file")
    if "avx512" in e5_model["repo_path"].lower():
        raise ManifestError("E5 AVX512 artifact cannot establish the AVX2 baseline")
    if e5.get("excluded_artifacts") != ["onnx/model_qint8_avx512_vnni.onnx"]:
        raise ManifestError("E5 excluded AVX512 artifact must remain explicit")
    if (
        e5["runner"].get("numeric_comparability")
        != "not-comparable-to-AVX512-VNNI-qint8-screening"
    ):
        raise ManifestError("E5 FP32/qint8 numeric non-comparability is missing")

    granite = candidate_map["granite-97m-r2"]
    granite_model = next(
        item for item in granite["artifacts"] if item["role"] == "model"
    )
    if granite_model["repo_path"] != "onnx/model_quint8_avx2.onnx":
        raise ManifestError("Granite must use the reviewed AVX2 artifact")


def validate_repository_files(
    manifest_path: pathlib.Path,
    manifest: Mapping[str, Any],
) -> None:
    """Ensure every referenced dependency lock exists next to the manifest."""

    directory = manifest_path.parent
    for candidate in manifest["candidates"]:
        lock = directory / candidate["requirements_lock"]
        if not lock.is_file() or lock.is_symlink():
            raise ManifestError(f"missing or symlinked dependency lock: {lock.name}")
        text = lock.read_text(encoding="utf-8")
        if "--hash=sha256:" not in text:
            raise ManifestError(f"dependency lock lacks hashes: {lock.name}")


def candidate_by_key(
    manifest: Mapping[str, Any],
    key: str,
) -> Mapping[str, Any]:
    for candidate in manifest["candidates"]:
        if candidate["key"] == key:
            return candidate
    raise ManifestError(f"unknown candidate key: {key}")


def artifact_download_url(candidate: Mapping[str, Any], artifact: Mapping[str, Any]) -> str:
    """Build an immutable Hugging Face resolve URL from validated fields."""

    upstream = candidate["upstream"]
    model_id = upstream["model_id"]
    revision = upstream["revision"]
    encoded_model = "/".join(quote(part, safe="") for part in model_id.split("/"))
    encoded_path = "/".join(
        quote(part, safe="") for part in artifact["repo_path"].split("/")
    )
    return (
        f"https://huggingface.co/{encoded_model}/resolve/{revision}/"
        f"{encoded_path}?download=true"
    )
