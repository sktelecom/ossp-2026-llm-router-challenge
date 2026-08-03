# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "benchmark_runtime",
    ROOT / "tools/benchmark_runtime.py",
)
assert SPEC is not None and SPEC.loader is not None
benchmark_runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark_runtime)


class NativeEnvironmentProbeTest(unittest.TestCase):
    def test_native_mode_requires_explicit_attestation(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "attestation"):
            benchmark_runtime._probe_native_environment(
                docker="/usr/bin/docker",
                attestation=None,
                environment_label="test-linux-amd64",
            )

    def test_native_mode_requires_environment_label(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "environment-label"):
            benchmark_runtime._probe_native_environment(
                docker="/usr/bin/docker",
                attestation=benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                environment_label=None,
            )

    def test_native_mode_rejects_non_linux_host(self) -> None:
        with mock.patch.object(
            benchmark_runtime.platform,
            "system",
            return_value="Darwin",
        ), mock.patch.object(
            benchmark_runtime.platform,
            "machine",
            return_value="arm64",
        ):
            with self.assertRaisesRegex(RuntimeError, "QEMU"):
                benchmark_runtime._probe_native_environment(
                    docker="/usr/local/bin/docker",
                    attestation=benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                    environment_label="test-linux-amd64",
                )

    def test_native_mode_rejects_missing_docker_before_cpu_probe(self) -> None:
        with mock.patch.object(
            benchmark_runtime.platform,
            "system",
            return_value="Linux",
        ), mock.patch.object(
            benchmark_runtime.platform,
            "machine",
            return_value="x86_64",
        ):
            with self.assertRaisesRegex(RuntimeError, "Docker CLI"):
                benchmark_runtime._probe_native_environment(
                    docker=None,
                    attestation=benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                    environment_label="test-linux-amd64",
                )

    def test_native_probe_records_cpu_and_docker_evidence(self) -> None:
        cpuinfo = (
            "processor : 0\n"
            "model name : Example CPU\n"
            "flags : fpu sse4_2 avx avx2\n\n"
            "processor : 1\n"
            "model name : Example CPU\n"
            "flags : fpu sse4_2 avx avx2\n"
        )
        docker_info = {
            "OSType": "linux",
            "Architecture": "x86_64",
            "CgroupVersion": "2",
            "CgroupDriver": "systemd",
            "Driver": "overlay2",
            "ServerVersion": "27.0.0",
            "Name": "native-worker",
        }
        with mock.patch.object(
            benchmark_runtime.platform,
            "system",
            return_value="Linux",
        ), mock.patch.object(
            benchmark_runtime.platform,
            "machine",
            return_value="x86_64",
        ), mock.patch.object(
            benchmark_runtime.pathlib.Path,
            "read_text",
            return_value=cpuinfo,
        ), mock.patch.object(
            benchmark_runtime,
            "_docker_json",
            return_value=docker_info,
        ), mock.patch.object(
            benchmark_runtime,
            "_linux_distribution_evidence",
            return_value={
                "id": "example",
                "version_id": "1",
                "pretty_name": "Example Linux",
                "sha256": "d" * 64,
            },
        ), mock.patch.object(
            benchmark_runtime,
            "_local_docker_context_evidence",
            return_value={
                "context": "default",
                "endpoint_type": "local-unix-socket",
                "host_node": "native-worker",
                "daemon_name": "native-worker",
            },
        ):
            evidence = benchmark_runtime._probe_native_environment(
                docker="/usr/bin/docker",
                attestation=benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                environment_label="test-linux-amd64",
            )
        self.assertEqual("Example CPU", evidence["host"]["cpu"]["model"])
        self.assertIn("avx2", evidence["host"]["cpu"]["flags"])
        self.assertEqual("2", evidence["docker"]["cgroup_version"])
        self.assertEqual("overlay2", evidence["docker"]["storage_driver"])
        self.assertEqual(
            "test-linux-amd64",
            evidence["environment_label"],
        )
        self.assertEqual(
            "local-unix-socket",
            evidence["docker"]["local_context"]["endpoint_type"],
        )

    def test_cpu_features_are_intersected_across_all_processors(self) -> None:
        cpu = benchmark_runtime._parse_cpuinfo(
            "processor : 0\n"
            "model name : Example CPU\n"
            "flags : fpu avx avx2\n\n"
            "processor : 1\n"
            "model name : Example CPU\n"
            "flags : fpu avx\n"
        )
        self.assertEqual(["avx", "fpu"], cpu["flags"])
        self.assertEqual(
            "intersection-across-all-logical-processors",
            cpu["flags_scope"],
        )

    def test_native_probe_rejects_qemu_cpu_model(self) -> None:
        cpuinfo = (
            "processor : 0\n"
            "model name : QEMU Virtual CPU version 2.5+\n"
            "flags : fpu avx avx2\n"
        )
        with mock.patch.object(
            benchmark_runtime.platform,
            "system",
            return_value="Linux",
        ), mock.patch.object(
            benchmark_runtime.platform,
            "machine",
            return_value="x86_64",
        ), mock.patch.object(
            benchmark_runtime.pathlib.Path,
            "read_text",
            return_value=cpuinfo,
        ):
            with self.assertRaisesRegex(RuntimeError, "QEMU"):
                benchmark_runtime._probe_native_environment(
                    docker="/usr/bin/docker",
                    attestation=benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                    environment_label="test-linux-amd64",
                )

    def test_native_main_fails_before_writing_without_image(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = pathlib.Path(temporary)
            json_output = target / "report.json"
            markdown_output = target / "report.md"
            with self.assertRaises(SystemExit):
                benchmark_runtime.main(
                    [
                        "--measurement-mode",
                        "native-linux-amd64",
                        "--native-operator-attestation",
                        benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                        "--json-output",
                        str(json_output),
                        "--markdown-output",
                        str(markdown_output),
                    ]
                )
            self.assertFalse(json_output.exists())
            self.assertFalse(markdown_output.exists())

    def test_native_main_requires_exactly_4400_episodes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = pathlib.Path(temporary)
            json_output = target / "report.json"
            markdown_output = target / "report.md"
            with self.assertRaisesRegex(SystemExit, "4400"):
                benchmark_runtime.main(
                    [
                        "--measurement-mode",
                        "native-linux-amd64",
                        "--native-operator-attestation",
                        benchmark_runtime.NATIVE_OPERATOR_ATTESTATION,
                        "--native-environment-label",
                        "test-linux-amd64",
                        "--container-image",
                        "router:test",
                        "--episodes",
                        "100",
                        "--json-output",
                        str(json_output),
                        "--markdown-output",
                        str(markdown_output),
                    ]
                )
            self.assertFalse(json_output.exists())
            self.assertFalse(markdown_output.exists())

    def test_native_context_rejects_remote_endpoint(self) -> None:
        completed = mock.Mock(
            returncode=0,
            stdout="default\n",
            stderr="",
        )
        inspected = mock.Mock(
            returncode=0,
            stdout='"tcp://remote.example:2376"\n',
            stderr="",
        )
        with mock.patch.dict(benchmark_runtime.os.environ, {}, clear=True):
            with mock.patch.object(
                benchmark_runtime.subprocess,
                "run",
                side_effect=(completed, inspected),
            ):
                with self.assertRaisesRegex(RuntimeError, "원격 daemon"):
                    benchmark_runtime._local_docker_context_evidence(
                        "/usr/bin/docker",
                        {"Name": "native-worker"},
                    )

    def test_native_context_requires_same_host_and_daemon_name(self) -> None:
        completed = mock.Mock(
            returncode=0,
            stdout="default\n",
            stderr="",
        )
        inspected = mock.Mock(
            returncode=0,
            stdout='"unix:///var/run/docker.sock"\n',
            stderr="",
        )
        with mock.patch.dict(benchmark_runtime.os.environ, {}, clear=True):
            with mock.patch.object(
                benchmark_runtime.subprocess,
                "run",
                side_effect=(completed, inspected),
            ), mock.patch.object(
                benchmark_runtime.platform,
                "node",
                return_value="native-worker",
            ):
                with self.assertRaisesRegex(RuntimeError, "호스트 이름"):
                    benchmark_runtime._local_docker_context_evidence(
                        "/usr/bin/docker",
                        {"Name": "remote-worker"},
                    )


class BenchmarkEvidenceTest(unittest.TestCase):
    def test_cpuinfo_parser_requires_model_and_flags(self) -> None:
        with self.assertRaises(RuntimeError):
            benchmark_runtime._parse_cpuinfo("processor : 0\n")

    def test_image_reference_is_resolved_to_local_content_id(self) -> None:
        image_id = "sha256:" + "a" * 64
        completed = mock.Mock(
            returncode=0,
            stdout=json.dumps(
                [
                    {
                        "Id": image_id,
                        "Architecture": "amd64",
                        "Os": "linux",
                        "RepoDigests": ["router@sha256:" + "b" * 64],
                        "Size": 123,
                    }
                ]
            ),
            stderr="",
        )
        with mock.patch.object(
            benchmark_runtime.subprocess,
            "run",
            return_value=completed,
        ) as run:
            resolved = benchmark_runtime._resolve_container_image(
                "/usr/bin/docker",
                "router:latest",
            )
        self.assertEqual(image_id, resolved["resolved_local_content_id"])
        self.assertEqual(image_id, resolved["config_digest"])
        self.assertEqual(
            ["/usr/bin/docker", "image", "inspect", "router:latest"],
            run.call_args.args[0],
        )

    def test_source_manifest_and_artifact_hashes_are_complete(self) -> None:
        manifest = benchmark_runtime._source_tree_manifest()
        artifacts = benchmark_runtime._artifact_hashes()
        self.assertEqual(64, len(manifest["sha256"]))
        paths = {entry["path"] for entry in manifest["entries"]}
        self.assertIn("tools/benchmark_runtime.py", paths)
        self.assertIn("container/Dockerfile", paths)
        self.assertNotIn("PUBLIC_REPO_HANDOFF.md", paths)
        self.assertFalse(any(".egg-info/" in path for path in paths))
        self.assertEqual(
            {
                "benchmark_tool_sha256",
                "dockerfile_sha256",
                "policy_sha256",
            },
            set(artifacts),
        )
        self.assertTrue(all(len(value) == 64 for value in artifacts.values()))

    def test_stale_or_unlabeled_reference_image_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "label"):
            benchmark_runtime._require_image_source_binding(
                {"source_manifest_sha256": None},
                current_source_manifest_sha256="a" * 64,
            )
        with self.assertRaisesRegex(RuntimeError, "stale"):
            benchmark_runtime._require_image_source_binding(
                {"source_manifest_sha256": "b" * 64},
                current_source_manifest_sha256="a" * 64,
            )
        benchmark_runtime._require_image_source_binding(
            {"source_manifest_sha256": "a" * 64},
            current_source_manifest_sha256="a" * 64,
        )

    def test_cgroup_parser_accepts_required_v2_metrics(self) -> None:
        metrics = {
            "cgroup_v2": {
                "cpu_stat": {
                    "usage_usec": 100,
                    "user_usec": 80,
                    "system_usec": 20,
                    "nr_periods": 10,
                    "nr_throttled": 1,
                    "throttled_usec": 5,
                },
                "cpu_usage_delta_usec": 50,
                "memory_peak_bytes": 4096,
                "memory_events": {"max": 0, "oom": 0, "oom_kill": 0},
                "pids_peak": 2,
                "pids_current": 1,
                "pids_events": {"max": 0},
            }
        }
        parsed = benchmark_runtime._validate_cgroup_v2_metrics(metrics)
        self.assertEqual(4096, parsed["memory_peak_bytes"])
        self.assertEqual(2, parsed["pids_peak"])

    def test_cgroup_parser_fails_closed_when_peak_is_missing(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "정수 측정값"):
            benchmark_runtime._validate_cgroup_v2_metrics(
                {
                    "cgroup_v2": {
                        "cpu_stat": {
                            "usage_usec": 100,
                            "user_usec": 80,
                            "system_usec": 20,
                            "nr_periods": 10,
                            "nr_throttled": 1,
                            "throttled_usec": 5,
                        },
                        "cpu_usage_delta_usec": 50,
                        "memory_events": {
                            "max": 0,
                            "oom": 0,
                            "oom_kill": 0,
                        },
                        "pids_peak": 2,
                        "pids_current": 1,
                        "pids_events": {"max": 0},
                    }
                }
            )

    def test_cgroup_parser_requires_throttling_fields(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "cpu.stat"):
            benchmark_runtime._validate_cgroup_v2_metrics(
                {
                    "cgroup_v2": {
                        "cpu_stat": {
                            "usage_usec": 100,
                            "user_usec": 80,
                            "system_usec": 20,
                        },
                        "cpu_usage_delta_usec": 50,
                        "memory_peak_bytes": 4096,
                        "memory_events": {
                            "max": 0,
                            "oom": 0,
                            "oom_kill": 0,
                        },
                        "pids_peak": 2,
                        "pids_current": 1,
                        "pids_events": {"max": 0},
                    }
                }
            )

    def test_cgroup_parser_rejects_limit_events_for_native_completion(
        self,
    ) -> None:
        with self.assertRaisesRegex(RuntimeError, "후보 한도"):
            benchmark_runtime._validate_cgroup_v2_metrics(
                {
                    "cgroup_v2": {
                        "cpu_stat": {
                            "usage_usec": 100,
                            "user_usec": 80,
                            "system_usec": 20,
                            "nr_periods": 10,
                            "nr_throttled": 0,
                            "throttled_usec": 0,
                        },
                        "cpu_usage_delta_usec": 50,
                        "memory_peak_bytes": 4096,
                        "memory_events": {
                            "max": 1,
                            "oom": 0,
                            "oom_kill": 0,
                        },
                        "pids_peak": 2,
                        "pids_current": 1,
                        "pids_events": {"max": 0},
                    }
                }
            )

    def test_container_run_uses_resolved_id_and_official_isolation_flags(
        self,
    ) -> None:
        image_id = "sha256:" + "c" * 64
        cgroup = {
            "cpu_stat": {
                "usage_usec": 100,
                "user_usec": 80,
                "system_usec": 20,
                "nr_periods": 10,
                "nr_throttled": 1,
                "throttled_usec": 5,
            },
            "cpu_usage_delta_usec": 50,
            "memory_peak_bytes": 4096,
            "memory_events": {"max": 0, "oom": 0, "oom_kill": 0},
            "pids_peak": 2,
            "pids_current": 1,
            "pids_events": {"max": 0},
        }
        worker_metrics = {
            "cpu_seconds": 0.1,
            "max_rss_bytes": 4096,
            "processes": 1,
            "threads": 1,
            "cgroup_v2": cgroup,
        }
        with tempfile.TemporaryDirectory() as temporary:
            target = pathlib.Path(temporary)
            input_path = target / "inputs.json"
            output_path = target / "output/submission.json"
            benchmark_runtime.write_json(
                input_path,
                benchmark_runtime.make_synthetic_input(1),
            )
            inputs = benchmark_runtime.load_input(input_path)
            submission = benchmark_runtime.make_submission(
                inputs,
                benchmark_runtime.load_bundled_policy(),
                "fast",
                strategy="always-light",
            )

            def completed(command, **_kwargs):
                benchmark_runtime.write_submission_atomic(
                    output_path,
                    submission,
                )
                return mock.Mock(
                    returncode=0,
                    stdout=json.dumps(worker_metrics),
                    stderr="",
                )

            with mock.patch.object(
                benchmark_runtime.subprocess,
                "run",
                side_effect=completed,
            ) as run:
                result = benchmark_runtime._run_container_once(
                    docker="/usr/bin/docker",
                    image=image_id,
                    strategy="always-light",
                    tier="fast",
                    input_path=input_path,
                    output_path=output_path,
                    inputs=inputs,
                    require_native_cgroup=True,
                )
        command = run.call_args.args[0]
        self.assertIn(image_id, command)
        pull_index = command.index("--pull")
        self.assertEqual("never", command[pull_index + 1])
        cgroupns_index = command.index("--cgroupns")
        self.assertEqual("private", command[cgroupns_index + 1])
        self.assertIn("--ipc", command)
        self.assertIn("--log-driver", command)
        self.assertIn("--ulimit", command)
        ulimit_index = command.index("--ulimit")
        self.assertEqual("core=0:0", command[ulimit_index + 1])
        self.assertEqual(cgroup, result["cgroup_v2"])
        public_command = result["container_argv"]
        self.assertEqual("<docker-cli>", public_command[0])
        self.assertNotIn(str(target), json.dumps(public_command))
        self.assertIn("<operator-cidfile>", public_command)
        self.assertIn(
            "type=bind,src=<synthetic-input>,"
            "dst=/challenge/input/inputs.json,readonly",
            public_command,
        )
        self.assertIn(
            "type=bind,src=<benchmark-output>,dst=/challenge/output",
            public_command,
        )

    def test_proposal_records_native_status_but_stays_provisional(self) -> None:
        repetition = {
            "elapsed_seconds": 9.0,
            "max_rss_bytes": 9 * 1024,
            "output_bytes": 9 * 512,
        }
        container_repetition = {
            "elapsed_seconds": 1.0,
            "max_rss_bytes": 1024,
            "output_bytes": 512,
        }
        results = [{"repetitions": [repetition]}]
        cgroup = {
            "cpu_stat": {
                "usage_usec": 100,
                "user_usec": 80,
                "system_usec": 20,
                "nr_periods": 10,
                "nr_throttled": 1,
                "throttled_usec": 5,
            },
            "cpu_usage_delta_usec": 50,
            "memory_peak_bytes": 4096,
            "memory_events": {"max": 0, "oom": 0, "oom_kill": 0},
            "pids_peak": 2,
            "pids_current": 1,
            "pids_events": {"max": 0},
        }
        container_results = [
            {
                "repetitions": [
                    {
                        **container_repetition,
                        "cgroup_v2": cgroup,
                    }
                ]
            }
        ]
        container = {
            "runtime_available": False,
            "runtime_server": None,
            "runtime_context": None,
        }
        proposal = benchmark_runtime._proposal(
            results,
            container_results,
            container,
            native_linux_amd64_completed=True,
        )
        self.assertTrue(
            proposal["validation"]["native_linux_amd64_completed"]
        )
        self.assertEqual(
            "provisional-not-final",
            proposal["platform_proposal"]["status"],
        )
        self.assertIn(
            "최종 자원 한도",
            " ".join(proposal["limitations"]),
        )
        observed = proposal["reference_router_observed_max"][
            "cgroup_v2_observed_max"
        ]
        self.assertEqual(4096, observed["memory_peak_bytes"])
        self.assertEqual(2, observed["pids_peak"])
        reference_max = proposal["reference_router_observed_max"]
        self.assertEqual("container-only", reference_max["source"])
        self.assertEqual(1.0, reference_max["elapsed_seconds"])
        self.assertEqual(1024, reference_max["max_rss_bytes"])
        self.assertNotIn(
            "cgroup memory.peak",
            proposal["reference_router_observed_max"][
                "not_measured_by_process_worker"
            ],
        )

    def test_native_result_validity_fails_closed(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "결정성"):
            benchmark_runtime._require_native_result_validity(
                [
                    {
                        "strategy": "prompt-heuristic",
                        "tier": "fast",
                        "deterministic": False,
                        "id_and_order_invariant": True,
                    }
                ]
            )

    def test_summary_includes_cgroup_observed_max(self) -> None:
        cgroup = {
            "cpu_stat": {
                "usage_usec": 100,
                "nr_throttled": 2,
                "throttled_usec": 7,
            },
            "cpu_usage_delta_usec": 50,
            "memory_peak_bytes": 4096,
            "pids_peak": 3,
        }
        summary = benchmark_runtime._summary_stats(
            [
                {
                    "elapsed_seconds": 1.0,
                    "cpu_seconds": 0.5,
                    "max_rss_bytes": 2048,
                    "processes": 1,
                    "threads": 1,
                    "output_bytes": 512,
                    "cgroup_v2": cgroup,
                }
            ]
        )
        self.assertEqual(
            {
                "cpu_usage_delta_usec": 50,
                "cpu_usage_usec": 100,
                "cpu_nr_throttled": 2,
                "cpu_throttled_usec": 7,
                "memory_peak_bytes": 4096,
                "pids_peak": 3,
            },
            summary["cgroup_v2_observed_max"],
        )

    def test_report_pair_rolls_back_when_second_publish_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = pathlib.Path(temporary)
            json_output = target / "report.json"
            markdown_output = target / "report.md"
            json_output.write_text("old-json", encoding="utf-8")
            markdown_output.write_text("old-markdown", encoding="utf-8")
            real_replace = benchmark_runtime.os.replace

            def replace(source, destination):
                if (
                    pathlib.Path(source).suffix == ".staged"
                    and pathlib.Path(destination) == markdown_output
                ):
                    raise OSError("injected publish failure")
                return real_replace(source, destination)

            with mock.patch.object(
                benchmark_runtime,
                "_markdown",
                return_value="new-markdown",
            ), mock.patch.object(
                benchmark_runtime.os,
                "replace",
                side_effect=replace,
            ):
                with self.assertRaisesRegex(OSError, "injected"):
                    benchmark_runtime._publish_report_pair(
                        json_output=json_output,
                        markdown_output=markdown_output,
                        report={"schema_version": 3},
                    )
            self.assertEqual(
                "old-json",
                json_output.read_text(encoding="utf-8"),
            )
            self.assertEqual(
                "old-markdown",
                markdown_output.read_text(encoding="utf-8"),
            )
            self.assertEqual(
                {"report.json", "report.md"},
                {path.name for path in target.iterdir()},
            )

    def test_report_pair_rejects_stale_crash_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = pathlib.Path(temporary)
            json_output = target / "report.json"
            markdown_output = target / "report.md"
            marker = benchmark_runtime._report_transaction_marker_path(
                json_output,
                markdown_output,
            )
            marker.write_text('{"status":"publish-in-progress"}\n', encoding="utf-8")
            with mock.patch.object(
                benchmark_runtime,
                "_markdown",
                return_value="new-markdown",
            ):
                with self.assertRaisesRegex(RuntimeError, "transaction marker"):
                    benchmark_runtime._publish_report_pair(
                        json_output=json_output,
                        markdown_output=markdown_output,
                        report={"schema_version": 3},
                    )
            self.assertTrue(marker.exists())
            self.assertFalse(json_output.exists())
            self.assertFalse(markdown_output.exists())


if __name__ == "__main__":
    unittest.main()
