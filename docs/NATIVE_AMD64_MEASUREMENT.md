<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# Linux amd64 자원 한도 확정 절차

이 문서는 최종 평가 플랫폼과 성능 관련 자원 한도를 확정하기 전에 수행할
측정 절차를 정의합니다. Apple Silicon에서 실행한 amd64 컨테이너, QEMU,
Rosetta와 그 밖의 교차 아키텍처 에뮬레이션 결과는 기능 확인에는 사용할 수
있지만 이 절차의 네이티브 측정으로 인정하지 않습니다.

## 측정 대상

공개 합성 프롬프트 4,400개로 다음 구현을 측정합니다.

- 모든 문항에 `ax31-light`를 선택하는 기준 라우터
- 약한 프롬프트 기반 기준 라우터
- 문자 3–5그램 TF-IDF
- Static multilingual INT8
- Multilingual E5-small의 AVX2 또는 범용 amd64 구현
- Granite 97M R2 INT8 AVX2

특정 인코더가 이 목록에 있다는 사실은 참가자 제출 허용, 품질 보증 또는
공식 기준 라우터 채택을 뜻하지 않습니다. 인코더 측정은 가벼운 다국어 의미
특징을 사용할 수 있는 자원 범위를 정하기 위한 것입니다.

각 구현은 새 컨테이너와 새 프로세스로 최소 5회 실행합니다. 모델과
토크나이저 로딩은 실행 시간에 포함하고, 다운로드와 이미지 빌드는
포함하지 않습니다. 실행 중 네트워크는 차단합니다. 파일 시스템 페이지
캐시는 반복마다 강제로 비우지 않으며, 이 조건을 보고서에 기록합니다.

## 인정하는 환경

네이티브 측정 환경은 다음 조건을 모두 만족해야 합니다.

- 호스트 운영체제가 Linux이고 `uname -m`이 `x86_64`
- Docker 서버가 `linux/amd64`
- 운영자가 물리 호스트도 x86-64라고 확인
- Docker context가 같은 호스트의 로컬 Unix socket을 사용하고, 호스트
  이름과 Docker daemon 이름이 일치
- cgroup v2의 `cpu.stat`, `memory.peak`, `memory.events`,
  `pids.peak`, `pids.events`를 읽을 수 있음
- 같은 VM 유형, vCPU 수와 CPU 기능을 전체 반복에서 유지
- GPU를 전달하지 않음

CPU 모델, 공통 CPU flags, 커널, 배포판, VM 유형, Docker 버전과
cgroup·storage driver, 로컬 context 결속 정보를 기계 판독 보고서에
남깁니다. TCP·SSH 원격 Docker daemon의 실행 결과는 로컬
`/proc/cpuinfo`와 같은 CPU에서 실행되었다고 볼 수 없으므로 완료
근거로 인정하지 않습니다.
최소 CPU 명령어 집합의 현재 후보는 AVX2입니다. 모든 대표 후보를 AVX2
조건에서 다시 측정하기 전에는 이를 최종 조건으로 확정하지 않습니다.
AVX512 전용 E5 아티팩트의 ARM64 실행 결과는 AVX2 후보의 근거로 사용하지
않습니다.

기준 라우터 측정은 다음 명령으로 실행합니다.

```console
SOURCE_MANIFEST_SHA256="$(
  PYTHONPATH=src python3 tools/benchmark_runtime.py \
    --print-source-manifest-sha256
)"
docker build \
  --file container/Dockerfile \
  --build-arg "SOURCE_MANIFEST_SHA256=${SOURCE_MANIFEST_SHA256}" \
  --tag ossp-router:native-reference \
  .
PYTHONPATH=src python3 tools/benchmark_runtime.py \
  --measurement-mode native-linux-amd64 \
  --native-operator-attestation I_ATTEST_NATIVE_LINUX_AMD64 \
  --native-environment-label github-hosted-ubuntu-24.04-standard \
  --container-image ossp-router:native-reference \
  --json-output build/native-amd64-reference/runtime-benchmark.json \
  --markdown-output build/native-amd64-reference/runtime-benchmark.md
```

위 빌드는 호스트 기본 플랫폼을 사용하므로 Apple Silicon의 기존 arm64
로컬 screening 이미지도 같은 build arg를 넣어 다시 만들 수 있습니다.
측정기는 로컬 image ID로 해석한 뒤
`io.sktelecom.ossp.source-manifest-sha256` OCI label을 현재 공개 소스
manifest와 비교합니다. label이 없거나 현재 값과 다르면 native와
local-screening 모두 stale 이미지로 거부합니다.

`native-linux-amd64` 모드는 환경이나 cgroup 필수값을 확인하지 못하면
보고서를 게시하지 않습니다. 수동 실행을 재현하는
[`native-amd64-reference-benchmark.yml`](../.github/workflows/native-amd64-reference-benchmark.yml)
워크플로도 준비되어 있습니다. dispatch할 때 운영자는 native attestation과
감사 가능한 runner/VM 환경 label을 두 required input에 직접 입력해야 하며,
워크플로는 이를 대신 선택하거나 하드코딩하지 않습니다. 이 워크플로가
있다는 사실만으로 측정을
완료한 것은 아니며, 실행 산출물을 검토해 저장소의 보고서로 채택해야 합니다.

인코더 후보는
[`benchmarks/encoder_candidates/README.md`](../benchmarks/encoder_candidates/README.md)의
고정 산출물과 실행 절차를 사용합니다. 수동 실행용
[`native-amd64-encoder-candidates.yml`](../.github/workflows/native-amd64-encoder-candidates.yml)
워크플로는 합성 입력과 모델 산출물을 업로드하지 않고 측정 메타데이터만
남깁니다. 실제 워크플로 실행과 결과 검토 전에는 후보 성능을 확정하지
않습니다.

## 고정할 실행 경계

탐색 단계에서도 CPU는 2코어로 제한합니다. 시간, 메모리, PID와 저장공간은
관측값이 후보 한도에 잘리지 않도록 충분히 큰 탐색 상한을 사용합니다.
확인 단계에서는 계산한 최종 후보값을 그대로 적용합니다.

두 단계 모두 다음 격리 조건을 유지합니다.

- 네트워크 없음, GPU 없음, 비특권 UID/GID `65532:65532`
- 읽기 전용 루트 파일 시스템
- capability 전체 제거, `no-new-privileges`, `--ipc none`,
  `--cgroupns private`
- 코어 덤프 비활성화와 Docker 로그 드라이버 비활성화
- 실행마다 비우는 `/tmp`와 출력 공간
- 입력 읽기 전용 마운트
- 고정한 로컬 content-addressed image ID와 `--pull never`

기준 라우터 컨테이너는 가능한 한 공식 실행기와 같은 출력 볼륨,
운영자 도우미, 정리 저널과 종료 절차를 사용합니다. 측정용 진입점으로
교체한 결과는 공식 실행 동등값이 아니라 별도 탐색값으로 표시합니다.

## 반복마다 기록할 값

- 호스트 monotonic 경과 시간
- cgroup `cpu.stat`의 `usage_usec`, `user_usec`, `system_usec`,
  `nr_throttled`, `throttled_usec`
- cgroup `memory.peak`, `memory.events`
- cgroup `pids.peak`, `pids.events`
- 프로세스 트리의 RSS와 프로세스·운영체제 스레드 수 표본 피크
- `/tmp`와 출력 공간의 바이트·inode 사용량 표본 피크
- 출력 바이트 수와 SHA-256
- 종료 코드와 OOM·PID 한도 이벤트

기준 라우터는 같은 입력과 등급의 출력 해시가 모든 반복에서 일치해야
합니다. 문항 ID와 순서를 바꾼 감사 입력에서도 프롬프트별 선택이
유지되어야 합니다. 결정성 또는 감사가 실패하면 네이티브 완료 보고서를
생성하지 않습니다.

## 소스와 이미지 결속

보고서에는 다음 값을 포함합니다.

- 측정 대상 커밋 SHA 또는 공개 트리 파일 명세의 SHA-256
- `tools/benchmark_runtime.py`, `container/Dockerfile`, 정책 파일의
  SHA-256
- 합성 입력의 바이트 수와 SHA-256
- 로컬 image ID, 구성 다이제스트, 운영체제와 아키텍처
- 저장소 다이제스트가 있으면 해당 repository digest
- 실제 실행 인자와 적용한 자원 프로필

이미지 빌드 뒤 소스 파일이 하나라도 바뀌면 새 source manifest digest로
이미지를 다시 빌드해야 합니다. 이전 image ID가 로컬에 남아 있어도 label
비교를 통과하지 못합니다.

JSON/Markdown 보고서 쌍은 게시 전에 같은 출력 쌍에 대한 durable transaction
marker를 기록하고 파일과 디렉터리를 `fsync`합니다. Python 예외는 기존
두 파일로 rollback하고 marker를 제거합니다. 프로세스·호스트 crash로 marker가
남은 경우 다음 실행은 두 파일 중 하나만 새 세대일 수 있다고 보고 fail-closed
거부합니다. 운영자가 두 파일과 숨김 marker에 기록된 경로를 확인해 일관된
세대로 복구한 뒤에만 marker를 명시적으로 제거해야 합니다.

변경 가능한 이미지 태그는 보고서의 측정 대상을 식별하는 값으로 사용하지
않습니다. 태그를 한 번 image ID로 해석한 뒤 전체 반복에서 그 ID만
사용합니다.

## 이미지와 루트 파일 시스템

선택한 `linux/amd64` OCI 매니페스트에 나열된 각 압축 계층 descriptor의
`size` 합계를 기록합니다. 같은 digest가 여러 번 나열되어도 각 descriptor를
합산해 보수적으로 판정합니다. `docker image inspect Size`, 로컬 이미지 목록의
표시값과 압축 계층 합계는 서로 다른 지표이므로 바꿔 쓰지 않습니다.

풀린 루트 파일 시스템은 병합된 컨테이너 파일 시스템을 tar로 내보낸 뒤
일반 파일의 겉보기 크기를 합산하는 방식처럼 오류 없이 재현할 수 있는
하나의 방법으로 측정합니다. 읽기 오류가 있는 `du` 결과는 최종 근거로
사용하지 않습니다.

## 한도 산정

탐색 반복에서 관측한 대표 후보 전체의 최댓값에 다음 규칙을 적용합니다.

- 시간: `max(120초, 30초 단위 올림(1.25 × max(경과시간, CPU초 / 2)))`
- 메모리: `max(2 GiB, 256 MiB 단위 올림(1.25 × memory.peak))`
- PID·스레드: `max(32, 8개 단위 올림(1.25 × pids.peak))`
- 출력: `1 MiB 단위 올림(max(공개 형식 최악 크기, 2 × 실측 최대값))`
- OCI 압축 계층: `128 MiB 단위 올림(1.25 × 대표 이미지 최대값)`
- 풀린 rootfs: `256 MiB 단위 올림(1.25 × 대표 이미지 최대값)`

산식이 대회 의도보다 큰 값을 만들면 자동으로 한도를 늘리지 않습니다.
상단 후보를 제외할지, 기능 범위를 줄일지, 한도를 늘릴지를 운영 정책으로
결정하고 이유를 기록합니다.

현재 후보인 120초·2 GiB·PID 32·OCI 1 GiB·rootfs 2 GiB를 유지하려면
탐색 최댓값이 각각 96초·1.6 GiB·25개·약 819 MiB·1.6 GiB 이하여야
합니다. 이 80% 기준은 산식 적용 전에 현재 후보를 빠르게 판정하기 위한
값입니다.

## 확정 조건

산정한 한도로 모든 대표 후보를 다시 각각 5회 실행합니다. 다음 조건을 모두
만족해야 성능 관련 한도를 확정합니다.

- 모든 확인 반복이 유효하게 종료
- cgroup OOM, 메모리 한도와 PID 한도 이벤트가 모두 0
- 기준 라우터의 결정성과 ID·순서 감사 통과
- 같은 소스·입력·이미지 식별값을 보고서에서 확인
- 별도의 깨끗한 Linux amd64 작업자에서 기준 라우터 결과를 교차 확인

운영자 인프라 장애로 무효가 된 반복은 표본에서 빼고 다시 실행합니다.
측정 대상의 시간 초과, OOM, 비정상 종료는 제거하지 않고 후보 부적합
결과로 기록합니다.

출력 4 MiB와 inode 64, 스트림별 로그 보관 256 KiB·방출 1 MiB,
추가 스왑 없음, 종료 유예 5초와 격리·오류 처리 방식은 성능 측정과
독립적인 운영 경계로 유지합니다. 나머지 성능 관련 값과 최소 CPU 조건은
위 확인을 통과하기 전까지 잠정값입니다.
