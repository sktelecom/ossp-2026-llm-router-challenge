<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 소형 인코더 네이티브 측정 경로

이 디렉터리는 참가자 제출 예제가 아니라 자원 한도 검토를 위한 측정 전용
도구입니다. 문자 단위 TF-IDF, Static multilingual, Multilingual E5-small,
Granite 97M R2를 실제 Linux amd64 환경에서 같은 입력 조건으로 비교합니다.
후보로 포함했다는 사실은 공식 허용 목록, 품질 순위, 사용 권장 또는
재배포 승인을 뜻하지 않습니다.

## 고정한 조건

- 플랫폼: 네이티브 `linux/amd64`, 모든 논리 CPU에서 AVX2 확인
- 입력: 공개 합성 프롬프트 4,400개
- 반복: 후보별 새 컨테이너와 새 프로세스로 5회
- 반복 사이 운영체제 파일 페이지 캐시: 강제로 비우지 않음
- 문맥형 후보: 최대 128토큰, 배치 32
- 토크나이저: 오른쪽 자르기, 배치에서 가장 긴 입력까지 오른쪽 채우기,
  특수 토큰 포함
- 출력 저장 형식: little-endian `float32`
- 실행: 네트워크 없음, 읽기 전용 루트, UID/GID `65532:65532`
- 측정 결속: 로컬 Unix socket Docker context, 호스트 node와 Docker daemon
  이름 일치, cgroup v2와 private cgroup namespace
- 후보마다 별도 이미지 사용, 반복 중에는 변경 가능한 태그가 아니라 로컬
  내용 기반 image ID만 사용

메시지 배열은 각 메시지를 `role: content`로 바꾼 뒤 줄바꿈으로 연결합니다.
문자 단위 TF-IDF는 공백으로 나눈 앞 128개 항목만 사용하고, 3–5그램,
최대 50,000개 특징, smooth IDF와 L2 정규화를 적용합니다. 문맥형 후보의
pooling(토큰 표현을 문장 벡터로 모으는 방식)은 다음과 같습니다.

| 후보 | 고정 산출물 | pooling | 정규화 |
| --- | --- | --- | --- |
| Static multilingual | `onnx/model_int8.onnx` | 모델의 `sentence_embedding` | L2 |
| Multilingual E5-small | 범용 FP32 `onnx/model.onnx` | attention mask 평균 | L2 |
| Granite 97M R2 | `onnx/model_quint8_avx2.onnx` | 첫 번째 CLS 토큰 | L2 |

E5의 이전 ARM 탐색에 사용한
`onnx/model_qint8_avx512_vnni.onnx`는 AVX2 최소 조건의 근거로 재사용하지
않습니다. 이 경로는 업스트림의 범용 FP32 ONNX 파일을 사용합니다. FP32와
AVX512-VNNI qint8 결과는 수치적으로 동일한 구현이 아니므로 임베딩 해시나
실행 시간을 직접 같은 계열의 반복값처럼 합치지 않습니다.

정확한 모델 리비전, 업스트림 파일 경로, 바이트 수와 SHA-256은
[`candidates.json`](candidates.json)에 있습니다. 빌드 시에만 고정한 URL에서
파일을 내려받으며, 바이트 수와 SHA-256이 모두 맞아야 이미지 빌드가
계속됩니다. 모델 파일, 토크나이저, 임베딩, 다운로드 캐시는 저장소에
기록하지 않습니다.

Python 의존성도 버전만 고정하지 않고 PyPI 배포 파일 해시를
`requirements-*.lock`에 기록했습니다. 기반 이미지는 다중 플랫폼 인덱스
다이제스트(digest)와 amd64 매니페스트 다이제스트를 함께 기록합니다.
잠금 파일은 `uv 0.11.6`의 `uv pip compile --generate-hashes
--only-binary=:all: --python-platform x86_64-manylinux_2_28
--python-version 3.11`로 각 `requirements-*.in` 파일에서 생성했습니다.

## 실행 순서

먼저 Docker 없이 manifest와 의존성 잠금 파일을 확인할 수 있습니다.

```sh
python3 tools/benchmark_encoder_candidates.py validate
```

후보 비교에는 임의 입력을 쓰지 않습니다. 기존 기준 라우터 측정기와 같은
4,400개 공개 합성 입력을 다음 명령으로 만듭니다. 생성 결과는
11,783,877바이트이며 SHA-256은
`46c073163ef022c7e6ce26d849da58803eaf88d783c56d1325d94a8e18a57685`여야
합니다. 크기나 해시가 다르면 준비와 측정이 모두 중단됩니다.

```sh
python3 tools/benchmark_encoder_candidates.py prepare-input \
  --output /tmp/public-synthetic-inputs.json
```

모델 다운로드가 필요한 이미지 빌드와 네트워크가 차단된 반복 실행을
분리합니다. 다음 명령은 후보마다 별도 이미지를 만들고, 변경 가능한 로컬
태그를 내용 기반 image ID로 해석한 결과를 임시 image map에 기록합니다.
측정 도구 자체, Dockerfile, `runner.py`, `candidate_manifest.py`,
`download_artifacts.py`, `candidates.json`, 후보별 dependency lock의
SHA-256 목록을 canonical
JSON으로 해시한 build-input digest도 OCI label과 image map 양쪽에
기록합니다.

```sh
python3 tools/benchmark_encoder_candidates.py build \
  --candidate all \
  --image-map-output /tmp/ossp-encoder-images.json
```

실제 측정은 네이티브 Linux amd64 작업자에서만 실행합니다. 아래 확인 문자열은
운영자가 호스트가 에뮬레이션이 아니며 모든 측정 CPU에 AVX2가 있음을 직접
확인했다는 표시입니다.

```sh
python3 tools/benchmark_encoder_candidates.py measure \
  --candidate all \
  --image-map /tmp/ossp-encoder-images.json \
  --input /tmp/public-synthetic-inputs.json \
  --json-output /tmp/ossp-encoder-native-amd64.json \
  --native-operator-attestation I_ATTEST_NATIVE_LINUX_AMD64_AVX2 \
  --native-environment-label example-amd64-worker-01
```

측정 직전에 build-input digest를 현재 파일들에서 다시 계산하고 image map 및
실제 image label과 모두 비교합니다. 어느 파일이든 이미지 빌드 뒤 바뀌었거나
label/map이 없으면 stale 이미지를 fail-closed 거부하고 새 빌드를 요구합니다.

같은 순서를 수동으로 시작하는
[`native-amd64-encoder-candidates.yml`](../../.github/workflows/native-amd64-encoder-candidates.yml)
워크플로도 있습니다. dispatch할 때 운영자가 native attestation과 감사 가능한
runner/VM 환경 label을 required input으로 직접 입력해야 합니다. 이 워크플로는
모델 이미지나 합성 프롬프트를 산출물로
올리지 않고 이미지 식별값과 측정 JSON만 보관합니다. 워크플로가 존재한다는
사실만으로 측정이 완료된 것은 아니며, 성공한 산출물의 환경·해시·반복값을
검토해야 합니다.

Apple Silicon의 amd64 에뮬레이션 결과는 기능 확인에는 쓸 수 있지만 이
보고서로 만들 수 없습니다. 각 논리 CPU의 모델명과 flags를 모두 확인하고,
QEMU·TCG·Apple 표식이 하나라도 있으면 거부합니다. `/etc/os-release`의
배포판 ID, 버전, 표시 이름과 원문 SHA-256도 보고서에 기록합니다.
`DOCKER_HOST`, 원격 TCP/SSH context, 호스트 node와 이름이 다른 daemon,
cgroup v1도 거부합니다. 환경 레이블은 1–128자의 측정 VM 식별값이며
보고서에 그대로 기록됩니다.

각 실행은 `--cgroupns private`를 사용하고 컨테이너가 종료되기 전에
`cpu.stat`의 6개 필수 필드, `memory.peak`, `memory.events`, `pids.peak`,
`pids.events`를 읽습니다. 메모리 `max`·OOM 계열 또는 PID `max` 이벤트가
발생하면 해당 후보를 `candidate-profile-hit`으로 기록하고 한도 산정에
사용할 수 없는 값으로 표시합니다.

집계 JSON은 반복마다 새 컨테이너와 새 프로세스를 사용했다는 사실,
고유 container name과 cidfile을 사용해 bounded `docker stop`/`docker rm`으로
정리한다는 사실, 반복 사이 페이지 캐시를 강제로 비우지 않았다는 사실도
기계가 읽을 수 있는 필드로 기록합니다. timeout, OOM, 비정상 종료는 표본에서
삭제하지 않고 `candidate-ineligible` 반복으로 남기며 집계 상태를
`failed-closed-partial`로 게시합니다. CLI도 비정상 종료하므로 workflow가
image map만 업로드한 성공처럼 보이지 않습니다. 측정 전 검증처럼 집계가
시작되기 전 실패도 최소 `failed-closed` JSON을 best-effort로 남깁니다.
외부 stderr 진단은 길이를 제한하고 일반적인 secret 할당을 redaction합니다.
cidfile은 컨테이너에 마운트하지 않는 운영자 전용 임시 디렉터리에 두며,
고유 attempt label과 이름이 모두 맞는 컨테이너만 정리합니다. timeout 뒤
late create 가능성을 bounded 반복 확인으로 해소하지 못하면
`cleanup-pending`으로 명시해 완료로 취급하지 않습니다. `--rm`도 daemon
측 보조 정리 경계로 함께 적용합니다.

실제 반복 전에
[`docs/NATIVE_AMD64_MEASUREMENT.md`](../../docs/NATIVE_AMD64_MEASUREMENT.md)의
호스트 측 cgroup 교차 확인, OCI 압축 계층과 rootfs 측정 절차도 적용해야
합니다. 이 도구의 프로세스 RSS, CPU 시간과 `docker image inspect Size`만으로
최종 자원 한도를 확정해서는 안 됩니다.

## 배포와 라이선스 경계

Dockerfile과 실행 코드는 Apache-2.0이지만, 빌드된 측정 이미지에는 별도
업스트림 조건이 적용되는 모델과 Python 패키지가 들어갑니다. 따라서 이미지
라이선스 레이블은 `NOASSERTION`이며, 이 이미지를 공식 기준 라우터나 릴리스
산출물로 배포하지 않습니다. manifest의 `declared_license`는 해당 업스트림이
표시한 값의 기록일 뿐, 학습 자료 계보·고지·재배포 적합성에 대한 프로젝트의
승인이 아닙니다.
