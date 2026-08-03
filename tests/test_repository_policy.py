# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0

"""Repository structure, licensing, and participant-document checks."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import re
import statistics
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
COPYRIGHT_TAG = "SPDX-File" + "CopyrightText:"
LICENSE_TAG = "SPDX-License-" + "Identifier:"

CANONICAL_LICENSE_HASHES = {
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "LICENSES/Apache-2.0.txt": (
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    ),
    "LICENSES/CC-BY-SA-4.0.txt": (
        "28a9529c7d0bb4dc51f4bf5c116a3d16ef247a052f7591466768ddf563fd1cf5"
    ),
}

REQUIRED_FILES = {
    ".github/CODEOWNERS",
    ".github/workflows/native-amd64-encoder-candidates.yml",
    ".github/workflows/native-amd64-reference-benchmark.yml",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "DATA_LICENSES.md",
    "DEVELOPING.md",
    "GOVERNANCE.md",
    "LICENSE",
    "MANIFEST.in",
    "NOTICE",
    "pyproject.toml",
    "README.md",
    "REUSE.toml",
    "SECURITY.md",
    "setup.cfg",
    "configs/routing-policy.v1.json",
    "container/BASE_IMAGE.md",
    "container/Dockerfile",
    "container/entrypoint.py",
    "docs/CHALLENGE_RULES.md",
    "docs/DATA_CARD.md",
    "docs/DEVELOPMENT_STATUS.md",
    "docs/ENFORCEMENT.md",
    "docs/NATIVE_AMD64_MEASUREMENT.md",
    "docs/RUNTIME.md",
    "docs/REVIEW_GUIDE.md",
    "docs/SCORING.md",
    "docs/SUBMISSION.md",
    "docs/encoder-resource-study.json",
    "docs/encoder-resource-study.md",
    "docs/runtime-benchmark.json",
    "docs/runtime-benchmark.md",
    "baselines/README.md",
    "baselines/prompt_heuristic.py",
    "benchmarks/encoder_candidates/Dockerfile",
    "benchmarks/encoder_candidates/README.md",
    "benchmarks/encoder_candidates/candidate_manifest.py",
    "benchmarks/encoder_candidates/candidates.json",
    "benchmarks/encoder_candidates/candidates.json.license",
    "benchmarks/encoder_candidates/download_artifacts.py",
    "benchmarks/encoder_candidates/requirements-onnx.in",
    "benchmarks/encoder_candidates/requirements-onnx.lock",
    "benchmarks/encoder_candidates/requirements-tfidf.in",
    "benchmarks/encoder_candidates/requirements-tfidf.lock",
    "benchmarks/encoder_candidates/runner.py",
    "schemas/input.v1.schema.json",
    "schemas/outcome.v1.schema.json",
    "schemas/policy.v1.schema.json",
    "schemas/submission.v1.schema.json",
    "src/ossp_router/cli.py",
    "src/ossp_router/heuristic.py",
    "src/ossp_router/image_evidence.py",
    "src/ossp_router/operator_helper.py",
    "src/ossp_router/orchestrator.py",
    "src/ossp_router/protocol.py",
    "src/ossp_router/resources/routing-policy.v1.json",
    "src/ossp_router/runtime.py",
    "src/ossp_router/scoring.py",
    "tests/test_operator_helper.py",
    "tests/test_orchestrator.py",
    "tests/test_prompt_heuristic.py",
    "tests/test_retry_policy.py",
    "tests/test_runtime.py",
    "tools/benchmark_encoder_candidates.py",
    "tools/benchmark_runtime.py",
}

DATA_CONFIGURATIONS = {
    "AIME public development material",
    "BABILong 16K",
    "Belebele Korean",
    "CRUXEval input prediction",
    "CRUXEval output prediction",
    "DeepMind Mathematics extrapolation",
    "DeepMind Mathematics interpolation",
    "GSM8K",
    "HRMCR",
    "RuleTaker",
    "TruthfulQA binary",
}


class RepositoryPolicyTest(unittest.TestCase):
    def test_required_files_exist(self) -> None:
        missing = sorted(path for path in REQUIRED_FILES if not (ROOT / path).is_file())
        self.assertEqual([], missing)
        self.assertFalse((ROOT / "docs/RELEASE_BLOCKERS.md").exists())

    def test_canonical_license_texts_are_unmodified(self) -> None:
        for relative_path, expected_hash in CANONICAL_LICENSE_HASHES.items():
            with self.subTest(path=relative_path):
                digest = hashlib.sha256((ROOT / relative_path).read_bytes()).hexdigest()
                self.assertEqual(expected_hash, digest)

    def test_commentable_files_have_spdx_tags(self) -> None:
        candidates = []
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(ROOT)
            if relative.parts[0] in {
                ".git",
                ".ruff_cache",
                ".venv",
                "build",
                "dist",
            }:
                continue
            if any(part.endswith(".egg-info") for part in relative.parts):
                continue
            if relative.parts[0] == "LICENSES" or relative.as_posix() in {
                "LICENSE",
                "NOTICE",
            }:
                continue
            if path.suffix in {".cfg", ".md", ".py", ".toml"} or path.name in {
                ".gitignore",
                "CODEOWNERS",
            }:
                candidates.append(path)

        missing = []
        for path in candidates:
            text = path.read_text(encoding="utf-8")
            if COPYRIGHT_TAG not in text or LICENSE_TAG not in text:
                missing.append(path.relative_to(ROOT).as_posix())
        self.assertEqual([], sorted(missing))

    def test_data_matrix_covers_all_task_configurations(self) -> None:
        text = (ROOT / "DATA_LICENSES.md").read_text(encoding="utf-8")
        missing = sorted(name for name in DATA_CONFIGURATIONS if name not in text)
        self.assertEqual([], missing)
        self.assertIn("Apache-2.0 AND BSD-3-Clause", text)
        self.assertEqual(1, text.count("Source-fetch-only"))

    def test_policy_values_match_participant_docs(self) -> None:
        policy_path = ROOT / "configs/routing-policy.v1.json"
        bundled_path = ROOT / "src/ossp_router/resources/routing-policy.v1.json"
        self.assertEqual(policy_path.read_bytes(), bundled_path.read_bytes())
        self.assertEqual(
            "a2f467eb738a6e56fee991743bc4af8ad1866223223fc1b594b9172d8043048a",
            hashlib.sha256(policy_path.read_bytes()).hexdigest(),
        )
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        self.assertEqual(1, policy["schema_version"])
        self.assertEqual(1_000_000, policy["token_unit"])
        self.assertEqual(32_768, policy["context_limit_tokens"])
        self.assertNotIn("challenge_id", policy)
        self.assertNotIn("warning_threshold", policy)
        for document in ("README.md", "docs/SCORING.md"):
            text = (ROOT / document).read_text(encoding="utf-8")
            for tier, expected_weight in (
                ("fast", "0.4"),
                ("balanced", "0.3"),
                ("premium", "0.3"),
            ):
                self.assertEqual(
                    expected_weight, str(float(policy["tiers"][tier]["weight"]))
                )
                self.assertIn(expected_weight, text)

    def test_participant_docs_do_not_reference_planning_handoff(self) -> None:
        forbidden = (
            "PUBLIC_" + "REPO_HANDOFF",
            "RELEASE_BLOCKERS",
            "clean-room",
            "/" + "Users/",
            "private-" + "results",
            "입력 계약",
            "출력 계약",
            "결과 계약",
            "wire schema",
            "canonical SHA",
            "변경 불가능한 commit SHA",
            "tie-break",
            "AIME 2024",
            "AIME 2025",
        )
        documents = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
        findings = []
        for document in documents:
            text = document.read_text(encoding="utf-8")
            for needle in forbidden:
                if needle in text:
                    findings.append(f"{document.relative_to(ROOT)}: {needle}")
        self.assertEqual([], findings)

    def test_rules_cover_runtime_audit_and_submission_boundaries(self) -> None:
        rules = (ROOT / "docs/CHALLENGE_RULES.md").read_text(encoding="utf-8")
        required_phrases = (
            "제출 소스, 의존성, 컨테이너와 실행",
            "문항 ID와 순서를 바꾼 입력",
            "공개 Train/Dev 자료의 사용",
            "동일한 라우터 프로그램과",
            "문항별로 미리 계산한 번역문",
            "비공개 Git submodule",
            "제출한 커밋에서 컨테이너 이미지를 재현 가능하게",
            "제출 커밋과 컨테이너 이미지 다이제스트",
            "변경 가능한 이미지 태그는 받지 않으며",
        )
        missing = sorted(phrase for phrase in required_phrases if phrase not in rules)
        self.assertEqual([], missing)

        container = (ROOT / "container/README.md").read_text(encoding="utf-8")
        for phrase in (
            "입력 JSON의 컨테이너 내부 경로",
            "제한 시간 초과와 비정상 종료",
            "CPU, RAM, 프로세스·스레드 수",
            "읽기 전용 파일 시스템",
            "운영자 측 기술 장애",
        ):
            self.assertIn(phrase, container)

        enforcement = (ROOT / "docs/ENFORCEMENT.md").read_text(encoding="utf-8")
        for phrase in (
            "최초 실행을 포함하여 최대 3회",
            "첫 번째 유효한 결과",
            "공식 실행 횟수에 포함하지 않습니다",
            "전체 제출 실격 사유",
            "예산 초과는 참가 자격이나 공정성 위반이 아닙니다",
            "review_required",
            "inconclusive_infrastructure",
            "종료 코드 `5`",
            "자동 채점과 자동 재시도를 중단",
            "`cleanup_attempt_id`",
            "`audit_skipped`",
            "운영자 소유의 권한 `0700`",
            "결과 출력 경로와 분리된",
        ):
            self.assertIn(phrase, enforcement)

        runtime = (ROOT / "docs/RUNTIME.md").read_text(encoding="utf-8")
        for phrase in (
            "/challenge/input/inputs.json",
            "/challenge/output/submission.json",
            "SIGTERM",
            "SIGKILL",
            "tmpfs 기반 Docker",
            "--log-driver none",
            "--pull never",
            "참가 규칙의 최종 자원 한도는 아닙니다",
            "구조화된 실행 기록의 `status`",
            "원본 입력을 이 비공개 작업 경로에",
            "ID·순서 변경 감사를 생략하는 옵션을",
            "--private-work-directory",
        ):
            self.assertIn(phrase, runtime)

    def test_native_amd64_measurement_policy_is_fail_closed(self) -> None:
        measurement = (
            ROOT / "docs/NATIVE_AMD64_MEASUREMENT.md"
        ).read_text(encoding="utf-8")
        for phrase in (
            "교차 아키텍처 에뮬레이션 결과",
            "cgroup v2",
            "물리 호스트도 x86-64",
            "최소 CPU 명령어 집합의 현재 후보는 AVX2",
            "변경 가능한 이미지 태그",
            "OCI 매니페스트",
            "1.25 ×",
            "별도의 깨끗한 Linux amd64 작업자",
            "나머지 성능 관련 값과 최소 CPU 조건은",
        ):
            self.assertIn(phrase, measurement)

        workflow = (
            ROOT
            / ".github/workflows/native-amd64-reference-benchmark.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertIn("runs-on: ubuntu-24.04", workflow)
        self.assertIn("--measurement-mode native-linux-amd64", workflow)
        self.assertIn("native_operator_attestation:", workflow)
        self.assertIn("native_environment_label:", workflow)
        self.assertGreaterEqual(workflow.count("required: true"), 2)
        self.assertIn(
            '--native-operator-attestation "${NATIVE_OPERATOR_ATTESTATION}"',
            workflow,
        )
        self.assertIn(
            '--native-environment-label "${NATIVE_ENVIRONMENT_LABEL}"',
            workflow,
        )
        self.assertNotIn(
            "--native-operator-attestation I_ATTEST_NATIVE_LINUX_AMD64",
            workflow,
        )
        self.assertIn("SOURCE_MANIFEST_SHA256=", workflow)
        for action in re.findall(r"uses:\s+([^\s#]+)", workflow):
            self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")

    def test_native_encoder_workflow_is_manual_and_metadata_only(self) -> None:
        workflow = (
            ROOT
            / ".github/workflows/native-amd64-encoder-candidates.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("\n  push:", workflow)
        self.assertNotIn("\n  pull_request:", workflow)
        self.assertIn("runs-on: ubuntu-24.04", workflow)
        self.assertIn("native_operator_attestation:", workflow)
        self.assertIn("native_environment_label:", workflow)
        self.assertGreaterEqual(workflow.count("required: true"), 2)
        self.assertIn(
            '--native-operator-attestation "${NATIVE_OPERATOR_ATTESTATION}"',
            workflow,
        )
        self.assertIn(
            '--native-environment-label "${NATIVE_ENVIRONMENT_LABEL}"',
            workflow,
        )
        self.assertNotIn(
            "--native-operator-attestation "
            "I_ATTEST_NATIVE_LINUX_AMD64_AVX2",
            workflow,
        )
        self.assertIn("Remove the synthetic prompt file", workflow)
        upload_section = workflow.split(
            "- name: Upload measurement metadata only", 1
        )[1]
        self.assertIn("image-map.json", upload_section)
        self.assertIn("encoder-candidates.json", upload_section)
        for forbidden in (
            "public-synthetic-inputs.json",
            ".onnx",
            ".safetensors",
            "model-cache",
        ):
            self.assertNotIn(forbidden, upload_section)
        for action in re.findall(r"uses:\s+([^\s#]+)", workflow):
            self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")

    def test_runtime_benchmark_report_is_internally_consistent(self) -> None:
        report = json.loads(
            (ROOT / "docs/runtime-benchmark.json").read_text(encoding="utf-8")
        )
        self.assertEqual(3, report["schema_version"])
        self.assertEqual(
            "reference-router-runtime-benchmark",
            report["report_type"],
        )
        self.assertEqual("local-screening", report["measurement_mode"])
        self.assertEqual(
            "local-screening-completed",
            report["measurement_status"],
        )
        self.assertIsNone(report["native_environment_evidence"])
        self.assertEqual(4_400, report["input"]["episodes"])
        self.assertEqual(5, report["repetitions"])
        self.assertFalse(
            report["measurement_methodology"][
                "page_cache_dropped_between_repetitions"
            ]
        )
        self.assertEqual(
            "sha256",
            report["source_tree_manifest"]["algorithm"],
        )
        self.assertEqual(
            report["source_tree_manifest"]["sha256"],
            report["resolved_image"]["source_manifest_sha256"],
        )
        specification = importlib.util.spec_from_file_location(
            "_repository_policy_benchmark_runtime",
            ROOT / "tools/benchmark_runtime.py",
        )
        self.assertIsNotNone(specification)
        self.assertIsNotNone(specification.loader)
        benchmark_runtime = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(benchmark_runtime)
        self.assertEqual(
            benchmark_runtime._source_tree_manifest(),
            report["source_tree_manifest"],
        )
        expected_pairs = {
            (strategy, tier)
            for strategy in ("always-light", "prompt-heuristic")
            for tier in ("fast", "balanced", "premium")
        }
        all_results = []
        for collection_name in ("results", "container_results"):
            results = report[collection_name]
            self.assertEqual(
                expected_pairs,
                {(result["strategy"], result["tier"]) for result in results},
            )
            for result in results:
                repetitions = result["repetitions"]
                self.assertEqual(report["repetitions"], len(repetitions))
                self.assertTrue(result["deterministic"])
                self.assertTrue(result["id_and_order_invariant"])
                self.assertEqual(
                    1,
                    len({item["output_sha256"] for item in repetitions}),
                )
                summary = result["summary"]
                elapsed = [item["elapsed_seconds"] for item in repetitions]
                cpu = [item["cpu_seconds"] for item in repetitions]
                self.assertEqual(min(elapsed), summary["elapsed_seconds_min"])
                self.assertEqual(
                    statistics.median(elapsed),
                    summary["elapsed_seconds_median"],
                )
                self.assertEqual(max(elapsed), summary["elapsed_seconds_max"])
                self.assertEqual(min(cpu), summary["cpu_seconds_min"])
                self.assertEqual(
                    statistics.median(cpu),
                    summary["cpu_seconds_median"],
                )
                self.assertEqual(max(cpu), summary["cpu_seconds_max"])
                self.assertEqual(
                    max(item["max_rss_bytes"] for item in repetitions),
                    summary["max_rss_bytes"],
                )
                self.assertEqual(
                    max(item["output_bytes"] for item in repetitions),
                    summary["output_bytes"],
                )
            all_results.extend(results)

        repetitions = [
            item
            for result in all_results
            for item in result["repetitions"]
        ]
        observed = report["resource_limit_proposal"][
            "reference_router_observed_max"
        ]
        self.assertEqual(
            max(item["elapsed_seconds"] for item in repetitions),
            observed["elapsed_seconds"],
        )
        self.assertEqual(
            max(item["max_rss_bytes"] for item in repetitions),
            observed["max_rss_bytes"],
        )
        self.assertEqual(
            max(item["output_bytes"] for item in repetitions),
            observed["output_bytes"],
        )
        self.assertTrue(observed["elapsed_rss_output_within_candidate_profile"])
        measurement = report["measurement_profile"]["container"]
        self.assertEqual(2, measurement["cpu_cores"])
        self.assertEqual(2 * 1024**3, measurement["memory_bytes"])
        self.assertEqual(
            measurement["memory_bytes"],
            measurement["memory_swap_total_bytes"],
        )
        self.assertEqual(32, measurement["pids_limit"])
        self.assertEqual(
            256 * 1024**2,
            measurement["temporary_storage_bytes"],
        )
        self.assertEqual("private", measurement["cgroup_namespace"])
        self.assertEqual("none", measurement["network"])
        self.assertIsInstance(
            report["container"]["runtime_rootfs_apparent_is_lower_bound"],
            bool,
        )
        benchmark_markdown = (
            ROOT / "docs/runtime-benchmark.md"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "아래 잠정 프로필을 적용한 로컬 선별 측정 조건",
            benchmark_markdown,
        )
        self.assertNotIn(
            "아래의 새 잠정 프로필로 다시 측정한 수치가 아닙니다",
            benchmark_markdown,
        )
        proposal = report["resource_limit_proposal"]
        self.assertEqual("2026-07-26", proposal["proposal_updated_at"])
        self.assertTrue(proposal["proposal_evidence"]["validated"])
        self.assertEqual(
            "docs/encoder-resource-study.json",
            proposal["proposal_evidence"]["report"],
        )

    def test_encoder_study_is_measurement_only_and_matches_candidate_profile(
        self,
    ) -> None:
        study = json.loads(
            (ROOT / "docs/encoder-resource-study.json").read_text(encoding="utf-8")
        )
        benchmark = json.loads(
            (ROOT / "docs/runtime-benchmark.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            "offline-resource-screening-no-model-artifacts",
            study["report_type"],
        )
        profile = study["candidate_profile"]
        proposal = benchmark["resource_limit_proposal"]
        for key in (
            "status",
            "scope",
            "cpu_cores",
            "wall_time_seconds",
            "memory_bytes",
            "memory_swap_total_bytes",
            "processes_and_threads_total",
            "temporary_storage_bytes",
            "output_bytes",
            "output_inodes",
            "retained_log_bytes_per_stream",
            "emitted_log_bytes_per_stream",
            "oci_compressed_image_limit_bytes",
            "rootfs_apparent_limit_bytes",
        ):
            self.assertEqual(profile[key], proposal[key])

        expected_candidates = {
            "tfidf",
            "static-multilingual",
            "multilingual-minilm",
            "multilingual-e5-small",
            "granite-97m-r2",
            "potion-multilingual-128m",
        }
        self.assertEqual(
            expected_candidates,
            {candidate["key"] for candidate in study["candidates"]},
        )
        self.assertFalse(study["artifact_redistribution_approved"])
        self.assertFalse(study["official_baseline"])
        self.assertFalse(study["submission_allowlist"])
        self.assertEqual(
            [
                "tfidf",
                "static-multilingual",
                "multilingual-e5-small",
                "granite-97m-r2",
            ],
            study["follow_up_native_linux_amd64_shortlist"],
        )
        for candidate in study["candidates"]:
            self.assertTrue(candidate["deterministic_output"])
            self.assertIn(candidate["repetitions"], (3, 5))
            wall = candidate["wall_seconds"]
            self.assertLessEqual(wall["min"], wall["median"])
            self.assertLessEqual(wall["median"], wall["max"])
            self.assertEqual(candidate["repetitions"], len(wall["values"]))
            self.assertRegex(candidate["embedding_sha256"], r"^[0-9a-f]{64}$")
            if "upstream_url" in candidate:
                self.assertIn(candidate["revision"], candidate["upstream_url"])
                self.assertRegex(candidate["revision"], r"^[0-9a-f]{40}$")
                self.assertRegex(candidate["artifact"]["sha256"], r"^[0-9a-f]{64}$")
                self.assertRegex(candidate["tokenizer"]["sha256"], r"^[0-9a-f]{64}$")
                self.assertNotIn("path", candidate["artifact"])
                self.assertIn("upstream_repo_path", candidate["artifact"])

        length_profile = study["length_sweep_profile"]
        self.assertFalse(length_profile["candidate_wall_time_limit_enforced"])
        self.assertFalse(length_profile["oom_kill_evidence_collected"])
        self.assertTrue(
            any(
                result.get("wall_seconds", 0)
                > profile["wall_time_seconds"]
                for result in study["length_sweep"]
            )
        )
        for result in study["length_sweep"]:
            if result.get("return_code") == 137:
                self.assertEqual(
                    "exit-137-cause-unconfirmed",
                    result["failure"],
                )

        markdown = (ROOT / "docs/encoder-resource-study.md").read_text(
            encoding="utf-8"
        )
        for phrase in (
            "가중치, 토크나이저, 변환 산출물, 다운로드 캐시",
            "참가자 제출 허용",
            "재배포 적합성을 승인했다는 의미가",
            "실제(native) Linux amd64 측정은",
        ):
            self.assertIn(phrase, markdown)

    def test_relative_markdown_links_resolve(self) -> None:
        pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        broken = []
        for document in ROOT.rglob("*.md"):
            text = document.read_text(encoding="utf-8")
            for target in pattern.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                relative_target = target.split("#", 1)[0]
                resolved = (document.parent / relative_target).resolve()
                if not resolved.exists():
                    broken.append(
                        f"{document.relative_to(ROOT).as_posix()} -> {target}"
                    )
        self.assertEqual([], sorted(broken))

    def test_codeowners_does_not_guess_an_account(self) -> None:
        lines = (ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").splitlines()
        ownership_rules = [
            line for line in lines if line.strip() and not line.lstrip().startswith("#")
        ]
        self.assertEqual([], ownership_rules)

    def test_sensitive_and_materialized_paths_are_ignored(self) -> None:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in (
            "PUBLIC_REPO_HANDOFF.md",
            "/.local-data/",
            "/data/cache/",
            "/data/materialized/",
            "*.key",
            "*.pem",
        ):
            self.assertIn(pattern, text)
        self.assertNotIn("*.json", text)

        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        for pattern in (
            ".git",
            ".local-data",
            "PUBLIC_REPO_HANDOFF.md",
            "data",
            "docs",
            "tests",
        ):
            self.assertIn(pattern, dockerignore)

    def test_public_tree_has_no_internal_paths_secrets_or_model_artifacts(
        self,
    ) -> None:
        excluded_roots = {".git", ".ruff_cache", ".venv", "build", "dist"}
        excluded_files = {"PUBLIC_" + "REPO_HANDOFF.md"}
        text_files = []
        for path in ROOT.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(ROOT)
            if relative.parts[0] in excluded_roots or relative.name in excluded_files:
                continue
            if any(part.endswith(".egg-info") for part in relative.parts):
                continue
            text_files.append(path)

        forbidden_text = (
            "/" + "Users/",
            "private-" + "results",
            "release-" + "planning",
            "INTERNAL_" + "RELEASE_CHECKLIST",
            "BEGIN " + "PRIVATE KEY",
        )
        secret_patterns = (
            re.compile(r"AKIA[0-9A-Z]{16}"),
            re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
            re.compile(r"hf_[A-Za-z0-9]{20,}"),
            re.compile(r"sk-[A-Za-z0-9]{20,}"),
            re.compile(r"xox[baprs]-[A-Za-z0-9-]{20,}"),
        )
        findings = []
        for path in text_files:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                findings.append(
                    f"binary:{path.relative_to(ROOT).as_posix()}"
                )
                continue
            for needle in forbidden_text:
                if needle in text:
                    findings.append(
                        f"{path.relative_to(ROOT).as_posix()}:{needle}"
                    )
            for pattern in secret_patterns:
                if pattern.search(text):
                    findings.append(
                        f"{path.relative_to(ROOT).as_posix()}:{pattern.pattern}"
                    )
        self.assertEqual([], sorted(findings))

        model_suffixes = {
            ".bin",
            ".npy",
            ".npz",
            ".onnx",
            ".pickle",
            ".pkl",
            ".pt",
            ".safetensors",
        }
        model_artifacts = sorted(
            path.relative_to(ROOT).as_posix()
            for path in text_files
            if path.suffix.lower() in model_suffixes
        )
        self.assertEqual([], model_artifacts)

    def test_phase_c_policy_does_not_change_frozen_v1(self) -> None:
        policy = json.loads(
            (ROOT / "configs/routing-policy.v1.json").read_text(encoding="utf-8")
        )
        self.assertEqual(1, policy["schema_version"])
        self.assertEqual("ossp-2026-prompt-router-v1", policy["policy_id"])
        dockerfile = (ROOT / "container/Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(
            dockerfile,
            r"FROM python:3\.11\.15-slim-bookworm@sha256:[0-9a-f]{64}",
        )
        self.assertIn(
            'io.sktelecom.ossp.source-manifest-sha256="${SOURCE_MANIFEST_SHA256}"',
            dockerfile,
        )

    def test_repository_contains_no_symbolic_links(self) -> None:
        excluded_roots = {".git", ".ruff_cache", ".venv", "build", "dist"}
        links = sorted(
            path.relative_to(ROOT).as_posix()
            for path in ROOT.rglob("*")
            if path.is_symlink()
            and path.relative_to(ROOT).parts[0] not in excluded_roots
            and not any(
                part.endswith(".egg-info")
                for part in path.relative_to(ROOT).parts
            )
        )
        self.assertEqual([], links)


if __name__ == "__main__":
    unittest.main()
    "tests/test_benchmark_runtime.py",
    "tests/test_encoder_candidate_benchmark.py",
