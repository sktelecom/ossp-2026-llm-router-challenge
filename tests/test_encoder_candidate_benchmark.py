# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
CANDIDATE_DIRECTORY = ROOT / "benchmarks/encoder_candidates"
if str(CANDIDATE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(CANDIDATE_DIRECTORY))

import candidate_manifest  # noqa: E402
import download_artifacts  # noqa: E402
import runner  # noqa: E402


SPEC = importlib.util.spec_from_file_location(
    "benchmark_encoder_candidates",
    ROOT / "tools/benchmark_encoder_candidates.py",
)
assert SPEC is not None and SPEC.loader is not None
benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


MANIFEST_PATH = CANDIDATE_DIRECTORY / "candidates.json"


class CandidateManifestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest, cls.manifest_sha256 = candidate_manifest.load_manifest(
            MANIFEST_PATH
        )

    def test_candidate_set_and_common_semantics_are_frozen(self) -> None:
        self.assertEqual(
            list(candidate_manifest.EXPECTED_CANDIDATE_KEYS),
            [item["key"] for item in self.manifest["candidates"]],
        )
        self.assertEqual(
            candidate_manifest.EXPECTED_PROFILE,
            self.manifest["profile"],
        )
        self.assertEqual(64, len(self.manifest_sha256))

    def test_all_model_artifacts_pin_commit_size_and_sha256(self) -> None:
        for candidate in self.manifest["candidates"]:
            if candidate["runtime"] == "tfidf":
                self.assertEqual([], candidate["artifacts"])
                continue
            self.assertRegex(
                candidate["upstream"]["revision"],
                r"^[0-9a-f]{40}$",
            )
            self.assertNotIn("/main", candidate["upstream"]["url"])
            for artifact in candidate["artifacts"]:
                with self.subTest(candidate=candidate["key"], role=artifact["role"]):
                    self.assertGreater(artifact["size_bytes"], 0)
                    self.assertRegex(artifact["sha256"], r"^[0-9a-f]{64}$")
                    url = candidate_manifest.artifact_download_url(
                        candidate,
                        artifact,
                    )
                    self.assertIn(candidate["upstream"]["revision"], url)
                    self.assertNotIn("/resolve/main/", url)

    def test_e5_uses_generic_fp32_and_excludes_avx512_qint8(self) -> None:
        e5 = candidate_manifest.candidate_by_key(
            self.manifest,
            "multilingual-e5-small-fp32",
        )
        model = next(item for item in e5["artifacts"] if item["role"] == "model")
        self.assertEqual("onnx/model.onnx", model["repo_path"])
        self.assertEqual(
            "ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665",
            model["sha256"],
        )
        self.assertNotIn("avx512", model["repo_path"])
        self.assertEqual(
            ["onnx/model_qint8_avx512_vnni.onnx"],
            e5["excluded_artifacts"],
        )
        self.assertIn(
            "not-comparable",
            e5["runner"]["numeric_comparability"],
        )

    def test_granite_uses_reviewed_avx2_artifact(self) -> None:
        granite = candidate_manifest.candidate_by_key(
            self.manifest,
            "granite-97m-r2",
        )
        model = next(
            item for item in granite["artifacts"] if item["role"] == "model"
        )
        self.assertEqual("onnx/model_quint8_avx2.onnx", model["repo_path"])
        self.assertEqual(
            "a6022dd8220ea6f6595562a1328ee216f4a94faa55362f2f4747c80f1e78772e",
            model["sha256"],
        )

    def test_manifest_rejects_unsafe_artifact_path(self) -> None:
        modified = copy.deepcopy(self.manifest)
        modified["candidates"][1]["artifacts"][0]["repo_path"] = "../model.onnx"
        with self.assertRaisesRegex(candidate_manifest.ManifestError, "unsafe"):
            candidate_manifest.validate_manifest(modified)

    def test_manifest_rejects_e5_avx512_substitution(self) -> None:
        modified = copy.deepcopy(self.manifest)
        e5 = modified["candidates"][2]
        e5["artifacts"][0]["repo_path"] = "onnx/model_qint8_avx512_vnni.onnx"
        with self.assertRaisesRegex(
            candidate_manifest.ManifestError,
            "artifact provenance|generic FP32",
        ):
            candidate_manifest.validate_manifest(modified)

    def test_manifest_loader_rejects_duplicate_json_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "manifest.json"
            path.write_text(
                '{"schema_version":1,"schema_version":1}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(candidate_manifest.ManifestError, "duplicate"):
                candidate_manifest.load_manifest(path)

    def test_relative_path_validator_fails_closed(self) -> None:
        for value in ("/model.onnx", "../model.onnx", "a/../model.onnx", "./x"):
            with self.subTest(value=value):
                with self.assertRaises(candidate_manifest.ManifestError):
                    candidate_manifest.safe_relative_path(value, "path")
        self.assertEqual(
            pathlib.PurePosixPath("onnx/model.onnx"),
            candidate_manifest.safe_relative_path("onnx/model.onnx", "path"),
        )

    def test_dependency_locks_are_hash_pinned(self) -> None:
        candidate_manifest.validate_repository_files(
            MANIFEST_PATH,
            self.manifest,
        )
        for lock_name in (
            "requirements-onnx.lock",
            "requirements-tfidf.lock",
        ):
            text = (CANDIDATE_DIRECTORY / lock_name).read_text(encoding="utf-8")
            self.assertIn("--hash=sha256:", text)
            self.assertNotIn("==main", text)


class ArtifactDownloaderTest(unittest.TestCase):
    def test_regular_file_size_and_hash_are_verified(self) -> None:
        content = b"pinned artifact"
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "model.onnx"
            path.write_bytes(content)
            record = download_artifacts.validate_artifact_file(
                path,
                expected_size=len(content),
                expected_sha256=hashlib.sha256(content).hexdigest(),
            )
            self.assertEqual(len(content), record["size_bytes"])
            self.assertEqual(hashlib.sha256(content).hexdigest(), record["sha256"])

    def test_hash_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "model.onnx"
            path.write_bytes(b"actual")
            with self.assertRaisesRegex(
                download_artifacts.ArtifactError,
                "SHA-256 mismatch",
            ):
                download_artifacts.validate_artifact_file(
                    path,
                    expected_size=6,
                    expected_sha256="0" * 64,
                )

    def test_failed_download_leaves_no_artifact_or_part_file(self) -> None:
        candidate = {
            "upstream": {
                "model_id": "example/model",
                "revision": "a" * 40,
            }
        }
        artifact = {
            "role": "model",
            "repo_path": "model.onnx",
            "local_path": "model.onnx",
            "size_bytes": 3,
            "sha256": "0" * 64,
        }
        response = io.BytesIO(b"bad")
        response.headers = {"Content-Length": "3"}  # type: ignore[attr-defined]
        with tempfile.TemporaryDirectory() as temporary:
            directory = pathlib.Path(temporary)
            with mock.patch.object(
                download_artifacts,
                "_open_url",
                return_value=response,
            ):
                with self.assertRaisesRegex(
                    download_artifacts.ArtifactError,
                    "verification failed",
                ):
                    download_artifacts.download_artifact(
                        candidate,
                        artifact,
                        directory,
                    )
            self.assertFalse((directory / "model.onnx").exists())
            self.assertFalse((directory / ".model.download.part").exists())

    def test_nonempty_materialization_directory_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = pathlib.Path(temporary)
            (directory / "stale").write_text("x", encoding="utf-8")
            with self.assertRaisesRegex(
                download_artifacts.ArtifactError,
                "must be empty",
            ):
                download_artifacts._prepare_output_directory(directory)


class CandidateRunnerBoundaryTest(unittest.TestCase):
    def test_input_rejects_metadata_outside_v1(self) -> None:
        value = {
            "schema_version": 1,
            "challenge_id": "synthetic",
            "split": "dev",
            "episodes": [{"episode_id": "one", "prompt": "hello"}],
            "task_name": "forbidden",
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "inputs.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            with self.assertRaisesRegex(runner.RunnerError, "keys differ"):
                runner._load_input(path)

    def test_message_projection_is_deterministic_and_id_free(self) -> None:
        first = {
            "episode_id": "secret-one",
            "messages": [
                {"role": "system", "content": "한국어"},
                {"role": "user", "content": "Explain."},
            ],
        }
        second = dict(first)
        second["episode_id"] = "changed"
        expected = "system: 한국어\nuser: Explain."
        self.assertEqual(expected, runner.episode_text(first))
        self.assertEqual(expected, runner.episode_text(second))

    def test_input_loader_rejects_duplicate_keys(self) -> None:
        raw = b'{"schema_version":1,"schema_version":1}'
        with self.assertRaisesRegex(runner.RunnerError, "duplicate"):
            runner._load_unique_json_bytes(raw, "input")

    def test_input_loader_rejects_excessive_json_nesting_cleanly(self) -> None:
        raw = ("[" * 2_000 + "0" + "]" * 2_000).encode("ascii")
        with self.assertRaisesRegex(runner.RunnerError, "nesting"):
            runner._load_unique_json_bytes(raw, "input")

    def test_container_runner_reads_required_private_cgroup_v2_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            files = {
                "cgroup.controllers": "cpu memory pids\n",
                "cpu.stat": (
                    "usage_usec 100\nuser_usec 80\nsystem_usec 20\n"
                    "nr_periods 10\nnr_throttled 1\nthrottled_usec 5\n"
                ),
                "memory.peak": "4096\n",
                "memory.events": (
                    "low 0\nhigh 0\nmax 0\noom 0\noom_kill 0\n"
                    "oom_group_kill 0\n"
                ),
                "pids.peak": "3\n",
                "pids.events": "max 0\n",
            }
            for name, content in files.items():
                (root / name).write_text(content, encoding="ascii")
            with mock.patch.object(runner, "CGROUP_ROOT", root):
                metrics = runner._read_cgroup_v2_metrics()
        self.assertEqual(4096, metrics["memory_peak_bytes"])
        self.assertEqual(3, metrics["pids_peak"])
        self.assertEqual(5, metrics["cpu_stat"]["throttled_usec"])


class BenchmarkCommandTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest, cls.manifest_sha256 = candidate_manifest.load_manifest(
            MANIFEST_PATH
        )

    def test_build_command_is_amd64_and_candidate_specific(self) -> None:
        command = benchmark.build_command(
            docker="/usr/bin/docker",
            candidate_key="static-multilingual",
            manifest_sha256="a" * 64,
            dependency_lock_sha256="b" * 64,
            build_inputs_sha256="d" * 64,
            requirements_lock="requirements-onnx.lock",
            tag="local:test",
        )
        self.assertEqual("/usr/bin/docker", command[0])
        self.assertIn("linux/amd64", command)
        self.assertIn("CANDIDATE_KEY=static-multilingual", command)
        self.assertIn("EXPECTED_MANIFEST_SHA256=" + "a" * 64, command)
        self.assertIn("EXPECTED_DEPENDENCY_LOCK_SHA256=" + "b" * 64, command)
        self.assertIn("EXPECTED_BUILD_INPUTS_SHA256=" + "d" * 64, command)

    def test_run_command_uses_content_id_and_isolation(self) -> None:
        image_id = "sha256:" + "c" * 64
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            input_path = root / "input.json"
            output_directory = root / "output"
            cidfile = root / "container.cid"
            input_path.write_text("{}", encoding="utf-8")
            output_directory.mkdir()
            command = benchmark.run_command(
                docker="/usr/bin/docker",
                image_id=image_id,
                input_path=input_path,
                output_directory=output_directory,
                container_name="ossp-encoder-test-run",
                cidfile=cidfile,
            )
        self.assertIn(image_id, command)
        self.assertIn("none", command[command.index("--network") + 1 :])
        self.assertIn("--read-only", command)
        self.assertIn("--cap-drop", command)
        self.assertIn("--memory-swap", command)
        self.assertIn("--pids-limit", command)
        self.assertIn("--cgroupns", command)
        self.assertEqual("private", command[command.index("--cgroupns") + 1])
        self.assertIn("--pull", command)
        self.assertIn("--name", command)
        self.assertIn("--cidfile", command)
        self.assertIn("--rm", command)
        self.assertIn("io.sktelecom.ossp.encoder-attempt=", " ".join(command))
        self.assertNotIn("latest", command)

    def test_run_command_rejects_mutable_tag(self) -> None:
        with self.assertRaisesRegex(benchmark.BenchmarkError, "content-addressed"):
            benchmark.run_command(
                docker="docker",
                image_id="example:latest",
                input_path=pathlib.Path("/tmp/input"),
                output_directory=pathlib.Path("/tmp/output"),
                container_name="ossp-encoder-test-run",
                cidfile=pathlib.Path("/tmp/nonexistent-test.cid"),
            )

    def test_image_map_rejects_stale_canonical_build_inputs(self) -> None:
        candidate = candidate_manifest.candidate_by_key(self.manifest, "tfidf")
        build_inputs = benchmark._candidate_build_inputs(
            MANIFEST_PATH,
            candidate,
        )
        lock_sha256 = benchmark._sha256_file(
            CANDIDATE_DIRECTORY / candidate["requirements_lock"]
        )
        image_map = {
            "schema_version": 2,
            "report_type": "encoder-candidate-local-image-map",
            "measurement_only": True,
            "platform": "linux/amd64",
            "manifest_sha256": self.manifest_sha256,
            "images": {
                "tfidf": {
                    "candidate_key": "tfidf",
                    "image_id": "sha256:" + "a" * 64,
                    "manifest_sha256": self.manifest_sha256,
                    "dependency_lock_sha256": lock_sha256,
                    "build_inputs_sha256": build_inputs["sha256"],
                    "build_inputs": build_inputs,
                }
            },
        }
        benchmark._validate_image_map(
            image_map,
            manifest_path=MANIFEST_PATH,
            manifest=self.manifest,
            manifest_sha256=self.manifest_sha256,
            candidate_keys=("tfidf",),
        )
        image_map["images"]["tfidf"]["build_inputs_sha256"] = "b" * 64
        with self.assertRaisesRegex(benchmark.BenchmarkError, "stale"):
            benchmark._validate_image_map(
                image_map,
                manifest_path=MANIFEST_PATH,
                manifest=self.manifest,
                manifest_sha256=self.manifest_sha256,
                candidate_keys=("tfidf",),
            )

    def test_external_stderr_is_bounded_and_redacted(self) -> None:
        diagnostic = "token=super-secret " + "x" * 5_000
        bounded = benchmark._bounded_external_text(diagnostic, maximum=100)
        self.assertLessEqual(len(bounded), 112)
        self.assertNotIn("super-secret", bounded)
        self.assertTrue(bounded.startswith("[truncated] "))

    def test_candidate_stderr_limit_is_enforced_while_running(self) -> None:
        result = benchmark._run_candidate_command_bounded(
            [
                sys.executable,
                "-c",
                "import sys; sys.stderr.write('x' * 200000); sys.stderr.flush()",
            ],
            timeout_seconds=5,
            stderr_limit_bytes=4_096,
        )
        self.assertTrue(result["stderr_limit_exceeded"])
        self.assertLessEqual(len(result["stderr"]), 4_096)

    def test_uncertain_late_create_is_cleanup_pending(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            cidfile = pathlib.Path(temporary) / "operator.cid"
            with mock.patch.object(
                benchmark.time,
                "monotonic",
                side_effect=(0.0, 9.0),
            ):
                cleanup = benchmark._cleanup_container(
                    "/usr/bin/docker",
                    cidfile=cidfile,
                    container_name="ossp-encoder-test-cleanup",
                    create_result_uncertain=(
                        benchmark._docker_create_result_uncertain(
                            {
                                "returncode": 125,
                                "timed_out": False,
                                "stderr_limit_exceeded": False,
                            }
                        )
                    ),
                )
        self.assertFalse(cleanup["confirmed_absent"])
        self.assertEqual(
            "cleanup-pending-late-create-uncertain",
            cleanup["status"],
        )
        self.assertEqual(
            "ossp-encoder-test-cleanup",
            cleanup["container_name"],
        )
        self.assertIn(
            "io.sktelecom.ossp.encoder-attempt=",
            cleanup["attempt_label"],
        )

    def test_nonzero_and_stderr_limit_make_create_result_uncertain(self) -> None:
        self.assertTrue(
            benchmark._docker_create_result_uncertain(
                {
                    "returncode": 125,
                    "timed_out": False,
                    "stderr_limit_exceeded": False,
                }
            )
        )
        self.assertTrue(
            benchmark._docker_create_result_uncertain(
                {
                    "returncode": -9,
                    "timed_out": False,
                    "stderr_limit_exceeded": True,
                }
            )
        )
        self.assertFalse(
            benchmark._docker_create_result_uncertain(
                {
                    "returncode": 0,
                    "timed_out": False,
                    "stderr_limit_exceeded": False,
                }
            )
        )

    def test_native_cpu_probe_rejects_qemu_and_missing_avx2(self) -> None:
        with self.assertRaisesRegex(benchmark.BenchmarkError, "QEMU"):
            benchmark._parse_cpuinfo(
                "processor: 0\nmodel name: QEMU Virtual CPU\nflags: avx avx2\n"
            )
        with self.assertRaisesRegex(benchmark.BenchmarkError, "AVX2"):
            benchmark._parse_cpuinfo(
                "processor: 0\nmodel name: Example CPU\nflags: avx sse4_2\n"
            )

    def test_native_cpu_probe_checks_every_logical_processor(self) -> None:
        with self.assertRaisesRegex(benchmark.BenchmarkError, "every logical"):
            benchmark._parse_cpuinfo(
                "processor: 0\nmodel name: Example CPU\nflags: avx avx2\n\n"
                "processor: 1\nmodel name: Example CPU\n"
            )
        with self.assertRaisesRegex(benchmark.BenchmarkError, "Apple"):
            benchmark._parse_cpuinfo(
                "processor: 0\nmodel name: Example CPU\nflags: avx avx2\n\n"
                "processor: 1\nmodel name: Apple Virtual CPU\nflags: avx avx2\n"
            )

    def test_native_environment_label_is_required(self) -> None:
        with self.assertRaisesRegex(benchmark.BenchmarkError, "environment label"):
            benchmark.probe_native_environment(
                "docker",
                operator_attestation=benchmark.NATIVE_OPERATOR_ATTESTATION,
                environment_label="",
            )

    def test_linux_distribution_evidence_records_fields_and_payload_hash(self) -> None:
        payload = (
            b'ID="example"\nVERSION_ID="2026.1"\n'
            b'PRETTY_NAME="Example Linux 2026.1"\nUNRELATED=ignored\n'
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "os-release"
            path.write_bytes(payload)
            evidence = benchmark._linux_distribution_evidence(path)
        self.assertEqual("/etc/os-release", evidence["source"])
        self.assertEqual("example", evidence["id"])
        self.assertEqual("2026.1", evidence["version_id"])
        self.assertEqual("Example Linux 2026.1", evidence["pretty_name"])
        self.assertEqual(hashlib.sha256(payload).hexdigest(), evidence["sha256"])

    def test_native_probe_requires_docker_cgroup_v2(self) -> None:
        cpuinfo = (
            "processor: 0\nmodel name: Example CPU\nflags: avx avx2\n"
        )
        docker_info = {
            "OSType": "linux",
            "Architecture": "amd64",
            "CgroupVersion": "1",
            "Name": "worker-01",
        }
        with mock.patch.object(benchmark.platform, "system", return_value="Linux"), (
            mock.patch.object(benchmark.platform, "machine", return_value="x86_64")
        ), mock.patch.object(
            benchmark.pathlib.Path,
            "read_text",
            return_value=cpuinfo,
        ), mock.patch.object(
            benchmark,
            "_docker_context_evidence",
            return_value={
                "name": "default",
                "endpoint": "unix:///var/run/docker.sock",
                "endpoint_kind": "local-unix-socket",
            },
        ), mock.patch.object(
            benchmark,
            "_docker_json",
            return_value=docker_info,
        ):
            with self.assertRaisesRegex(benchmark.BenchmarkError, "cgroup v2"):
                benchmark.probe_native_environment(
                    "/usr/bin/docker",
                    operator_attestation=benchmark.NATIVE_OPERATOR_ATTESTATION,
                    environment_label="worker-01",
                )

    def test_native_probe_records_vm_label_and_distribution(self) -> None:
        cpuinfo = "processor: 0\nmodel name: Example CPU\nflags: avx avx2\n"
        distribution = {
            "source": "/etc/os-release",
            "id": "example",
            "version_id": "2026.1",
            "pretty_name": "Example Linux",
            "sha256": "a" * 64,
        }
        docker_info = {
            "OSType": "linux",
            "Architecture": "amd64",
            "CgroupVersion": "2",
            "Name": "worker-01",
        }
        with mock.patch.object(benchmark.platform, "system", return_value="Linux"), (
            mock.patch.object(benchmark.platform, "machine", return_value="x86_64")
        ), mock.patch.object(
            benchmark.platform,
            "node",
            return_value="worker-01",
        ), mock.patch.object(
            benchmark.pathlib.Path,
            "read_text",
            return_value=cpuinfo,
        ), mock.patch.object(
            benchmark,
            "_docker_context_evidence",
            return_value={
                "name": "default",
                "endpoint": "unix:///var/run/docker.sock",
                "endpoint_kind": "local-unix-socket",
            },
        ), mock.patch.object(
            benchmark,
            "_docker_json",
            return_value=docker_info,
        ), mock.patch.object(
            benchmark,
            "_linux_distribution_evidence",
            return_value=distribution,
        ):
            evidence = benchmark.probe_native_environment(
                "/usr/bin/docker",
                operator_attestation=benchmark.NATIVE_OPERATOR_ATTESTATION,
                environment_label="worker-01",
            )
        self.assertEqual("worker-01", evidence["environment_label"])
        self.assertEqual(
            "measurement-vm-identifier",
            evidence["environment_label_kind"],
        )
        self.assertEqual(distribution, evidence["host"]["distribution"])

    def test_remote_docker_context_is_rejected(self) -> None:
        responses = [
            mock.Mock(returncode=0, stdout="remote\n", stderr=""),
            mock.Mock(
                returncode=0,
                stdout=json.dumps(
                    [
                        {
                            "Endpoints": {
                                "docker": {"Host": "ssh://worker.example"}
                            }
                        }
                    ]
                ),
                stderr="",
            ),
        ]
        with mock.patch.object(
            benchmark.subprocess,
            "run",
            side_effect=responses,
        ), mock.patch.dict(benchmark.os.environ, {}, clear=True):
            with self.assertRaisesRegex(benchmark.BenchmarkError, "remote TCP/SSH"):
                benchmark._docker_context_evidence("/usr/bin/docker")

    def test_cgroup_v2_metrics_record_peaks_and_boundary_events(self) -> None:
        clean = {
            "cpu_stat": {
                "usage_usec": 100,
                "user_usec": 80,
                "system_usec": 20,
                "nr_periods": 10,
                "nr_throttled": 1,
                "throttled_usec": 5,
            },
            "memory_peak_bytes": 1024,
            "memory_events": {
                "low": 0,
                "high": 0,
                "max": 0,
                "oom": 0,
                "oom_kill": 0,
                "oom_group_kill": 0,
            },
            "pids_peak": 3,
            "pids_events": {"max": 0},
        }
        self.assertTrue(benchmark.validate_cgroup_v2_metrics(clean))
        clipped = copy.deepcopy(clean)
        clipped["memory_events"]["max"] = 1
        self.assertFalse(benchmark.validate_cgroup_v2_metrics(clipped))
        missing = copy.deepcopy(clean)
        del missing["cpu_stat"]["throttled_usec"]
        with self.assertRaisesRegex(benchmark.BenchmarkError, "lacks"):
            benchmark.validate_cgroup_v2_metrics(missing)

    def test_reference_synthetic_input_matches_reviewed_hash(self) -> None:
        raw = benchmark.reference_synthetic_input_bytes()
        self.assertEqual(benchmark.REFERENCE_SYNTHETIC_INPUT_BYTES, len(raw))
        self.assertEqual(
            benchmark.REFERENCE_SYNTHETIC_INPUT_SHA256,
            hashlib.sha256(raw).hexdigest(),
        )

    def test_measurement_methodology_records_cache_and_fresh_run_policy(self) -> None:
        methodology = benchmark._measurement_methodology()
        self.assertIs(True, methodology["fresh_process_per_repetition"])
        self.assertIs(True, methodology["fresh_container_per_repetition"])
        self.assertIs(True, methodology["container_auto_removed_after_repetition"])
        self.assertIs(False, methodology["page_cache_dropped_between_repetitions"])
        self.assertEqual(
            "not-dropped-between-repetitions",
            methodology["page_cache_policy"],
        )

    def test_cli_rejects_excessive_manifest_json_nesting_with_exit_two(self) -> None:
        raw = "[" * 2_000 + "0" + "]" * 2_000
        with tempfile.TemporaryDirectory() as temporary:
            path = pathlib.Path(temporary) / "manifest.json"
            path.write_text(raw, encoding="ascii")
            stderr = io.StringIO()
            with mock.patch.object(sys, "stderr", stderr):
                status = benchmark.main(["--manifest", str(path), "validate"])
        self.assertEqual(2, status)
        self.assertIn("benchmark error:", stderr.getvalue())
        self.assertIn("nesting", stderr.getvalue())

    def test_run_report_validation_fails_on_manifest_change(self) -> None:
        candidate = candidate_manifest.candidate_by_key(self.manifest, "tfidf")
        input_sha = "d" * 64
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
                "manifest_sha256": "e" * 64,
                "dependency_lock": {"sha256": "f" * 64},
                "artifacts": [],
                "runtime_versions": {},
            },
            "workload": {
                "input_sha256": input_sha,
                "input_bytes": 123,
                "episodes": 2,
                "batch_size": 32,
                "max_length_tokens": 128,
            },
            "result": {
                "representation": "csr-v1",
                "shape": [2, 10],
                "dtype": "float32-little-endian",
                "embedding_sha256": "1" * 64,
            },
            "process": {
                "wall_seconds": 1.0,
                "cpu_seconds": 0.5,
                "max_rss_bytes": 1024,
            },
        }
        with self.assertRaisesRegex(benchmark.BenchmarkError, "manifest"):
            benchmark.validate_run_report(
                report,
                candidate=candidate,
                manifest_sha256=self.manifest_sha256,
                dependency_lock_sha256="f" * 64,
                input_sha256=input_sha,
                input_bytes=123,
            )

    def test_measurement_dockerfile_has_no_home_override(self) -> None:
        text = (CANDIDATE_DIRECTORY / "Dockerfile").read_text(encoding="utf-8")
        self.assertNotIn("HOME=", text)
        self.assertNotIn("ARG BASE_IMAGE", text)
        self.assertIn("--require-hashes", text)
        self.assertIn(
            "io.sktelecom.ossp.encoder-build-inputs-sha256",
            text,
        )
        self.assertIn(
            "python:3.11.15-slim-bookworm@sha256:"
            "b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba"
            " AS artifact-fetch",
            text,
        )
        self.assertIn("USER 65532:65532", text)


if __name__ == "__main__":
    unittest.main()
