# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

"""Download pinned model files at image-build time and verify every byte."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import stat
import sys
import urllib.request
from typing import Any, BinaryIO, Dict, Mapping, Optional, Sequence

from candidate_manifest import (
    ManifestError,
    SHA256_RE,
    artifact_download_url,
    candidate_by_key,
    load_manifest,
)


CHUNK_BYTES = 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 120
USER_AGENT = "ossp-2026-encoder-resource-measurement/1"


class ArtifactError(RuntimeError):
    """Raised when a pinned artifact cannot be verified exactly."""


def _sha256_stream(stream: BinaryIO, destination: BinaryIO) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = stream.read(CHUNK_BYTES)
        if not chunk:
            break
        if not isinstance(chunk, bytes):
            raise ArtifactError("download stream did not return bytes")
        destination.write(chunk)
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def validate_artifact_file(
    path: pathlib.Path,
    *,
    expected_size: int,
    expected_sha256: str,
) -> Dict[str, Any]:
    """Hash a regular, non-symlink file and compare size and SHA-256."""

    try:
        metadata = path.lstat()
    except OSError as exc:
        raise ArtifactError(f"artifact is missing: {path.name}") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise ArtifactError(f"artifact is not a regular non-symlink file: {path.name}")
    if metadata.st_size != expected_size:
        raise ArtifactError(
            f"artifact size mismatch for {path.name}: "
            f"expected {expected_size}, got {metadata.st_size}"
        )
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    actual_sha256 = digest.hexdigest()
    if actual_sha256 != expected_sha256:
        raise ArtifactError(
            f"artifact SHA-256 mismatch for {path.name}: "
            f"expected {expected_sha256}, got {actual_sha256}"
        )
    return {
        "path": path.name,
        "size_bytes": metadata.st_size,
        "sha256": actual_sha256,
    }


def _open_url(url: str, timeout: int) -> BinaryIO:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/octet-stream",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )
    return urllib.request.urlopen(request, timeout=timeout)


def download_artifact(
    candidate: Mapping[str, Any],
    artifact: Mapping[str, Any],
    output_directory: pathlib.Path,
    *,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """Download one artifact to a new file; never replace an existing path."""

    destination = output_directory / artifact["local_path"]
    temporary = output_directory / f".{artifact['role']}.download.part"
    if destination.exists() or destination.is_symlink():
        raise ArtifactError(f"refusing to replace existing artifact: {destination.name}")
    if temporary.exists() or temporary.is_symlink():
        raise ArtifactError(f"stale temporary artifact exists: {temporary.name}")

    url = artifact_download_url(candidate, artifact)
    try:
        with _open_url(url, timeout) as response:
            content_length: Optional[str] = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    reported_size = int(content_length)
                except ValueError as exc:
                    raise ArtifactError("download returned an invalid Content-Length") from exc
                if reported_size != artifact["size_bytes"]:
                    raise ArtifactError(
                        f"download Content-Length mismatch for {destination.name}: "
                        f"expected {artifact['size_bytes']}, got {reported_size}"
                    )
            with temporary.open("xb") as target:
                actual_sha256, actual_size = _sha256_stream(response, target)
                target.flush()
                os.fsync(target.fileno())
    except Exception:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise

    if actual_size != artifact["size_bytes"] or actual_sha256 != artifact["sha256"]:
        temporary.unlink()
        raise ArtifactError(
            f"downloaded artifact verification failed for {destination.name}: "
            f"size={actual_size}, sha256={actual_sha256}"
        )
    temporary.chmod(0o444)
    temporary.replace(destination)
    verified = validate_artifact_file(
        destination,
        expected_size=artifact["size_bytes"],
        expected_sha256=artifact["sha256"],
    )
    verified["source_url"] = url
    verified["upstream_repo_path"] = artifact["repo_path"]
    verified["role"] = artifact["role"]
    return verified


def _prepare_output_directory(path: pathlib.Path) -> None:
    if path.exists() or path.is_symlink():
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISDIR(metadata.st_mode):
            raise ArtifactError("output path must be a non-symlink directory")
        if any(path.iterdir()):
            raise ArtifactError("output directory must be empty")
    else:
        path.mkdir(parents=True, mode=0o755)


def materialize_candidate(
    manifest_path: pathlib.Path,
    candidate_key: str,
    output_directory: pathlib.Path,
    *,
    expected_manifest_sha256: str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> Mapping[str, Any]:
    """Materialize a single candidate and write immutable provenance."""

    if SHA256_RE.fullmatch(expected_manifest_sha256) is None:
        raise ArtifactError("expected manifest SHA-256 is invalid")
    manifest, manifest_sha256 = load_manifest(manifest_path)
    if manifest_sha256 != expected_manifest_sha256:
        raise ArtifactError(
            "manifest SHA-256 differs from the build argument; refusing download"
        )
    candidate = candidate_by_key(manifest, candidate_key)
    _prepare_output_directory(output_directory)

    verified = [
        download_artifact(
            candidate,
            artifact,
            output_directory,
            timeout=timeout,
        )
        for artifact in candidate["artifacts"]
    ]
    provenance = {
        "schema_version": 1,
        "measurement_only": True,
        "manifest_sha256": manifest_sha256,
        "candidate_key": candidate["key"],
        "upstream": candidate["upstream"],
        "artifacts": verified,
    }
    provenance_path = output_directory / "provenance.json"
    serialized = (
        json.dumps(
            provenance,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    try:
        with provenance_path.open("xb") as target:
            target.write(serialized)
            target.flush()
            os.fsync(target.fileno())
    except OSError as exc:
        raise ArtifactError("cannot write artifact provenance") from exc
    provenance_path.chmod(0o444)
    return provenance


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download one pinned measurement candidate at image-build time."
    )
    parser.add_argument("--manifest", type=pathlib.Path, required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-directory", type=pathlib.Path, required=True)
    parser.add_argument("--expected-manifest-sha256", required=True)
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.timeout_seconds < 1 or args.timeout_seconds > 600:
        raise ArtifactError("timeout must be between 1 and 600 seconds")
    try:
        materialize_candidate(
            args.manifest,
            args.candidate,
            args.output_directory,
            expected_manifest_sha256=args.expected_manifest_sha256,
            timeout=args.timeout_seconds,
        )
    except (ArtifactError, ManifestError) as exc:
        print(f"artifact error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
