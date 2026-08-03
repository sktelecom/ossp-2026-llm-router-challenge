<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 컨테이너 실행 규격

## 한 번의 실행

컨테이너 한 번은 한 등급의 제출 JSON 하나를 생성합니다. 표준 호출 형식과
인자 순서는 다음과 같습니다.

```console
router-run \
  --input /challenge/input/inputs.json \
  --tier fast \
  --output /challenge/output/submission.json
```

`--tier`에는 `fast`, `balanced`, `premium` 중 하나를 사용합니다. 운영자는
같은 커밋에서 빌드한 동일한 이미지 다이제스트를 등급마다 한 번씩 실행합니다.
이름이 있는 인자이므로 순서를 바꿔도 동작하지만, 실행 기록에는 위 순서를
사용합니다. 입력 전체를 한 배치로 전달하며 표준 경로는 다음과 같습니다.

| 용도 | 컨테이너 내부 경로 | 접근 |
| --- | --- | --- |
| 입력 파일 | `/challenge/input/inputs.json` | 읽기 전용 |
| 제출 파일 | `/challenge/output/submission.json` | 제한 출력 볼륨 안에서 쓰기 가능 |
| 임시 디렉터리 | `/tmp` | 실행마다 비우는 tmpfs |

출력은 v1 제출 형식의 JSON 하나여야 합니다. 성공 시 종료 코드는 `0`이고
출력 파일 권한은 `0644`입니다. 입력·인자·형식 또는 파일 쓰기 오류는
종료 코드 `2`와 표준 오류의 짧은 설명으로 알립니다. 표준 출력의 성공
메시지는 점수에 사용하지 않습니다. 운영자는 표준 출력과 표준 오류를
비차단 파이프로 동시에 읽고 각각 256 KiB까지만 메모리에 보관합니다. 각
스트림의 총 방출량이 1 MiB를 넘으면 실행 실패로 종료합니다. 참가자
컨테이너에는 `--log-driver none`을 적용하므로 Docker의 기본 로그 파일이
별도로 커지지 않습니다.

출력은 같은 디렉터리의 임시 파일에 완전히 쓴 뒤 원자적으로 교체합니다.
부분 JSON은 유효한 결과로 사용하지 않습니다. 출력 파일의 잠정 한도는
4 MiB이며, 4,400문항 측정값 0.33 MiB에 4배 이상의 여유와 4 MiB 최소값을
적용했습니다. 시도마다 크기 4 MiB, inode 64개의 별도 tmpfs 기반 Docker
볼륨을 만들기 때문에 `submission.json` 외 보조 파일을 써서 호스트 디스크
한도를 우회할 수 없습니다. 참가 규칙의 최종 자원 한도는 아닙니다.

## 이미지 빌드

```console
docker build \
  --pull \
  --file container/Dockerfile \
  --tag ossp-router:phase-c \
  .
```

Dockerfile은 `python:3.11.15-slim-bookworm`의 다중 플랫폼 인덱스
다이제스트를 고정합니다. 빌드 중 `pip`, `apt`, `curl`, `wget`을 실행하지
않으며 저장소의 `src/`와 컨테이너 진입점만 복사합니다. 기반 이미지 출처와
라이선스 주의사항은 [`../container/BASE_IMAGE.md`](../container/BASE_IMAGE.md)에
기록했습니다.

최종 제출에서는 공개 저장소의 평가할 커밋 SHA에서 이미지를 빌드하고, 그
이미지를 레지스트리에 푸시한 뒤 얻은 이미지 다이제스트와 커밋 SHA의 대응
관계를 기록해야 합니다. 평가 대상 커밋 이후의 파일은 이미지에 넣지 않습니다.

## 공식 등급 실행

공식 실행 경로는 `router-evaluate-tier`입니다. 다음 값은 형식 예시이며 현재
저장소에는 아직 평가 커밋이나 제출 이미지가 없습니다.

```console
router-evaluate-tier \
  --runtime docker \
  --image registry.example/challenge/router@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  --commit-sha 0123456789abcdef0123456789abcdef01234567 \
  --input /operator/input/inputs.json \
  --tier fast \
  --output-directory /operator/runs/fast \
  --private-work-directory /operator/private/fast \
  --image-size-evidence /operator/image-evidence/linux-amd64.json \
  --record /operator/runs/fast/execution-record.json
```

명령행 종료 코드는 운영 스케줄러의 제어 신호이고, 채점·등급 0점·실격·수동
검토의 세부 판정은 구조화된 실행 기록의 `status`를 기준으로 합니다.

| 종료 코드 | 운영 의미 | 스케줄러 처리 |
| ---: | --- | --- |
| `0` | 자동 처리 가능한 종결 상태 | 기록의 `valid`, `tier_score_zero`, `disqualified`에 따라 처리 |
| `2` | 운영 입력 또는 설정 오류 | 설정을 고친 뒤 새 작업으로 실행 |
| `4` | 실행기 또는 감사의 인프라 보류 | 운영 장애를 복구한 뒤 재실행 |
| `5` | `review_required` 또는 감사 결과 누락 | 자동 채점과 자동 재시도를 중단하고 수동 검토 |
| `6` | 이미지 크기 사전검증 탈락 | 참가자 컨테이너를 실행하거나 공식 시도 횟수를 소비하지 않고 접수 결과로 기록 |

종료 코드만으로 점수나 실격 여부를 정하지 않습니다. 특히 코드 `5`는 참가자
실행 실패 횟수에 포함하거나 자동 실격으로 처리하는 값이 아닙니다.

`--private-work-directory`는 결과 출력 경로와 겹치지 않는 등급별 전용
디렉터리여야 합니다. 운영자가 소유하고 권한이 정확히 `0700`이며 실행
시작 전 비어 있어야 합니다. 이전 프로세스가 강제 종료되어 파일이 남아
있으면 실행기는 새 평가를 시작하지 않습니다. 운영자는 해당 비공개 경로의
잔여물을 확인하고 안전하게 정리한 뒤 다시 실행합니다. 따라서 강제 종료
경로에서도 프롬프트 사본이 결과 보관·공개 경로에 들어가지 않습니다.

공식 실행기는 출력 루트 잠금을 얻은 뒤 원본 입력을 이 비공개 작업 경로에
한 번만 고정합니다. 스냅샷은 권한 `0600`의 임시 파일로
완성한 뒤 컨테이너의 비특권 UID가 읽을 수 있도록 파일 자체만 `0444`로
게시합니다. 호스트의 다른 사용자는 권한 `0700`인 부모 디렉터리를 통과할 수
없고, 컨테이너에는 이 파일을 읽기 전용으로만 바인드합니다. 복사한
파일을 다시 v1 입력 형식으로 읽어 호출 시 전달한 입력 객체와 일치하는지
확인합니다. 모든 공식 재시도는 이 파일만 읽기 전용으로 마운트하고 실행
기록의 입력 SHA-256도 같은 바이트에서 계산합니다. 원본 경로가 실행 중
교체되더라도 재시도별 입력과 기록 해시가 달라지지 않습니다.

ID·순서 변경 감사 입력도 같은 비공개 작업공간에서 `0600` 임시 파일로
원자 작성한 뒤 읽기 전용 바인드를 위해 `0444`로 게시합니다. 공식 실행과
감사가 모두 끝나면 이 작업공간을 실행 기록 게시
전에 삭제합니다. 결과 트리의 `audit/`에는 프롬프트 본문을 담은 입력 파일을
보존하지 않으며, 구조화된 기록에는 감사 입력의 SHA-256과 불투명 ID 대응만
남깁니다.

변경 가능한 태그와 짧거나 대문자인 다이제스트는 실행 전에 거부합니다.
각 제출·등급에는 재사용하지 않는 고유 출력 디렉터리를 배정합니다. 실행
기록은 그 디렉터리 바로 아래의 `.json` 파일이어야 하며, 공식 실행과 감사
전체의 루트 잠금을 보유한 상태에서 임시 파일 `fsync`와 원자적 교체로
게시합니다. 잠금을 얻지 못한 경쟁 프로세스는 기존 실행 기록을 덮지 않습니다.
운영자는 제출한 repository digest를 `docker image inspect`로 한 번
확인하고, `RepoDigests`의 대응 관계와 로컬 content-addressed image ID,
운영체제·아키텍처를 기록합니다. Docker 저장 방식에 따라 관측된 `.Id`는
image config digest 또는 선택한 플랫폼 manifest digest일 수 있으므로 두
경우를 모두 증거와 대조합니다. 모든 공식 재시도와 감사 재실행은 제출한
repository digest에 `--platform linux/amd64 --pull never`를 적용해
실행합니다. 로컬 통합 테스트에서만 레지스트리
다이제스트가 없는 전체 `sha256:<64자리 image ID>`를 하위 실행기에 직접
전달합니다. 검사 명령은 필요한 필드만 요청하고 stdout 1 MiB, stderr
64 KiB의 스트리밍 한도를 적용합니다. 이미지가 선언한 `VOLUME`은 명시한
출력·임시 공간 밖에 쓰기 가능한 익명 볼륨을 만들 수 있으므로 경로와
관계없이 거부합니다. 이 검사는 공식 이미지 확인과 매 시도 하위 실행
경계에서 모두 적용합니다. 검사 응답에는 참가자가 늘릴 수 있는 전체
`VOLUME` 경로나 컨테이너 런타임 오류 문자열을 싣지 않고 존재 여부만
불리언으로 요청합니다.

Docker의 로컬 이미지 검사 API가 보고하는 `Size`는 선택한 OCI
매니페스트의 압축 계층 합계나 병합된 rootfs의 겉보기 크기와 같은 지표가
아닙니다. 공식 실행기는 이 값을 대신 사용하지 않습니다. 운영자는 참가자
컨테이너를 실행하기 전, 네트워크 접근이 허용된 통제된 전처리 단계에서
제출 이미지를 OCI layout으로 고정합니다. `router-measure-image`는 layout의
index와 `linux/amd64` 매니페스트 원문을 다이제스트로 검증하고 계층 descriptor의
`size` 합계를 계산합니다. 플랫폼을 명시한 Docker 검사에서 관측된 ID가
매니페스트 digest 또는 config digest 중 하나인지 확인하고, 제출 repository
digest를 `--platform linux/amd64 --pull never`로 고정해 만든 컨테이너를
`docker export`한 tar 헤더의 일반 파일 크기를 합산해 병합 rootfs의 겉보기
크기를 측정합니다. 참가자 프로그램의 stdout, 이미지 라벨이나 임의 파일은
측정 증거로 사용하지 않습니다. 매니페스트 응답과 export 스트림은 운영자
상한을 적용해 읽고, tar를 디스크에 풀지 않은 채 순차적으로 검사하여 잠정
한도 초과가 확인되면 즉시 중단해야 합니다.
측정용 `docker create` 전에 증거 출력 경로에 운영자 소유 `0600` 자원
저널을 먼저 게시합니다. 생성 결과가 불확실하고 고유 이름의 컨테이너를
확인하지 못하면 짧은 재검사 뒤에도 저널을 삭제하지 않습니다. 저널에는
임의의 컨테이너 이름과 시도 토큰이 남으며, 다음 측정은 이 저널이 존재하는
동안 새 Docker 자원을 만들지 않습니다. 운영자는 저널의 이름과 라벨을
대조해 잔여 컨테이너를 정리하거나 Docker 데몬 재시작 뒤 부재를 확인한 후
저널을 해소해야 합니다. 정리 명령은 저널에 기록된 Docker 실행 명령·context와
daemon identity, 고유 컨테이너 이름과 시도 라벨이 모두 일치할 때만 해당
컨테이너를 제거합니다.
Docker CLI가 nonzero 종료 코드를 반환했더라도 데몬이 생성 요청을 받지
않았다는 증거로 사용하지 않습니다. 성공 응답으로 생성을 확인하지 못한 모든
경우를 불확실 상태로 기록하며, 컨테이너가 곧바로 보이지 않는다는 이유만으로
저널을 자동 삭제하지 않습니다.

```console
router-measure-image \
  --runtime docker \
  --output /operator/image-evidence/linux-amd64.json \
  --cleanup-pending
```

불확실한 create 뒤 컨테이너가 관측되지 않는 경우에는 Docker 데몬을
재시작해 지연 요청이 남지 않았음을 운영자가 확인한 뒤에만
`--confirm-daemon-restarted`를 함께 사용합니다.

```console
router-measure-image \
  --runtime docker \
  --oci-layout /operator/oci-layout/submission \
  --image registry.example/challenge/router@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  --output /operator/image-evidence/linux-amd64.json
```

이 결과는 `operator-image-size-evidence` v1 JSON으로 기록합니다. 증거에는
제출 repository digest, 선택한 플랫폼 매니페스트 digest, config digest,
`linux`/`amd64`, 두 바이트 측정값과 고정된 측정 방식
`oci-manifest-layer-descriptors-v1`,
`docker-export-tar-apparent-size-v1`을 포함합니다. `--image-size-evidence`
경로의 상위 디렉터리는 운영자 소유 `0700` 실제 디렉터리여야 하고, 증거는
운영자 소유 `0600`, 하드 링크가 없는 16 KiB 이하 일반 파일이어야 합니다.
심볼릭 링크, 중복 JSON 키, 추가·누락 필드, 대응하지 않는 관측 ID·플랫폼·측정 방식 또는
증거 누락은 실행 전에 운영자 인프라 장애로 닫힙니다. 측정값이 Phase C
잠정 한도를 넘으면 `submission_preflight_rejected`로 기록하고 종료 코드
`6`을 반환합니다. 이는 운영 설정 오류나 참가자 실행 실패가 아니며 자동
재시도하지 않습니다. 선언된 `VOLUME`도 같은 사전거부 상태와 종료 코드로
처리하되 실행 기록의 `reason_code`는 `declared_volume_not_allowed`로
구분합니다. 모든 공식 재시도와 감사는 확인된 동일한 repository digest와
플랫폼을 사용하고, 관측된 로컬 ID는 감사 정보로 별도 기록합니다.

시도별 출력 경계는 다음과 같습니다.

1. 운영자가 호스트 결과 경로의 이전 `submission.json`을 먼저 제거해 실패한
   재실행이 과거 유효 결과를 남기지 않게 합니다.
2. 운영자가 `size=4m`, `nr_inodes=64`, `noexec`, `nosuid`, `nodev`인 tmpfs
   기반 Docker 볼륨을 실행 식별 라벨과 함께 새로 만듭니다.
3. 고정 다이제스트 기반의 운영자 도우미와 참가자 컨테이너만 이 볼륨을
   공유합니다. 참가자에게 호스트 결과 디렉터리는 보이지 않습니다.
4. 참가자 종료 후 도우미가 루트 항목이 `submission.json` 하나뿐이고
   심볼릭 링크·하드 링크·FIFO가 아닌 일반 파일인지 확인합니다.
5. 최대 4 MiB만 읽어 운영자 전용 시도 디렉터리로 옮긴 뒤 공개 v1 형식을
   검증합니다.
6. 참가자 컨테이너, 도우미와 볼륨의 실행 식별 라벨을 확인하고 해당 시도
   소유가 맞을 때만 제거한 뒤 검증된 결과를 게시합니다.

GPU 장치나 별도 장치(device)를 전달하지 않습니다. 루트 파일 시스템은 읽기
전용이고 제한 출력 볼륨과 `/tmp`만 쓸 수 있습니다. 프로세스는 숫자 UID/GID
`65532:65532`로 실행되며 리눅스 권한(capability)을 갖지 않습니다.
공유 메모리의 암묵적인 쓰기 공간을 만들지 않도록 `--ipc none`도 적용합니다.
호스트나 다른 컨테이너의 cgroup 계층 노출을 줄이기 위해
`--cgroupns private`도 명시합니다.
참가자 프로세스와 운영자 도우미에는 `--ulimit core=0:0`을 적용하여 코어
파일 생성을 막습니다. Linux는 `core_pattern`이 `|`로 시작하는 파이프
수집기일 때 이 한도를 적용하지 않으므로, 정리 저널을 먼저 기록하고 고정
다이제스트 기반의 운영자 도우미를 시작한 뒤 그 도우미에서 Docker 데몬
커널의 `/proc/sys/kernel/core_pattern`을 확인합니다. 따라서 이 검사 자체가
저널 밖의 Docker 자원을 만들지 않습니다. 파이프 수집기가 설정된
호스트에서는 참가자 컨테이너를 시작하지 않고 운영자 인프라 장애로 평가를
보류합니다.
실행 중 내려받기, 외부 추론 호출, 비공개 패키지 또는 비공개 모델 사용은
허용하지 않습니다.

macOS에서 Colima를 사용할 때 운영체제가 보호하는 폴더의 바인드 마운트가
거절될 수 있습니다. 이 경우 입력과 출력 디렉터리를 홈 바로 아래의 Colima가
공유할 수 있는 임시 디렉터리에 두고 절대 경로를 지정합니다. 이는 로컬 파일
공유 설정의 차이이며 컨테이너 내부 경로와 공개 실행 형식은 바꾸지 않습니다.
tmpfs 옵션을 사용하는 Docker `local` 볼륨을 지원하지 않는 rootless
실행기나 Windows 컨테이너는 현재 공식 실행 환경 후보가 아닙니다. 운영자는
평가 전에 같은 볼륨 생성·회수 시험을 수행하며, 이 기능의 실패는 참가자
실행 실패가 아니라 운영자 인프라 장애입니다.

실제 참가자 명령에는 `--cpus 2`, `--memory 2g`, `--memory-swap 2g`,
`--pids-limit 32`, `/tmp`의 `size=256m`도 적용합니다. 위 CPU 2코어,
메모리 2 GiB, 추가 스왑 없음, 프로세스·스레드 합계 32개,
등급별 잠정 실행 시간 120초, 임시 공간 256 MiB는
[소형 모델 자원 탐색](encoder-resource-study.md)에 사용하는 잠정 실험
한도입니다. 참가 규칙의 최종 자원 한도는 아닙니다.

로컬 측정에서는 `docker image inspect`의 `Size`가 45.22 MiB, 컨테이너
안에서 측정한 읽기 전용 루트 파일 시스템 겉보기 크기 하한이 148.39
MiB였고, Docker 29의 로컬 이미지 목록은 221 MB로 표시됐습니다. 압축·압축
해제와 로컬 스냅샷 계상 방식이 다른 값입니다. 선택한 플랫폼의 OCI
매니페스트(manifest)에 기록된 압축 계층(layer) 합계 잠정 한도 1 GiB와
풀린 루트 파일 시스템(rootfs)의 겉보기 크기(apparent size) 잠정 한도 2
GiB도 이 값들과 구분합니다. 현재 공식 실행 경로는 위 전처리 증거가 없거나
두 잠정 한도를 넘으면 실행 전에 닫힙니다. 이 값은 Phase C 측정과 Linux
amd64 재검증을 위한 후보이며 참가 규칙의 최종 자원 한도가 아닙니다.

`linux/amd64`는 최종 평가 플랫폼 후보이며 아직 확정되지 않았습니다. 현재
격리 측정은 Colima의 Linux arm64 환경에서 수행했습니다. 실제(native) Linux
amd64 CPU VM과 최소 CPU 명령어 집합을 확정하기 전에는 amd64 지원이나 성능
검증이 완료된 것으로 보지 않습니다.

## 시간 초과와 종료

운영자 실행기는 등급별 잠정 실행 시간 120초가 지나면 호스트 프로세스 그룹을
종료합니다. 참가자 컨테이너에는 고유 이름과 실행 식별 라벨을 붙입니다.
운영자는 제한 시간 초과나 로그 한도 초과 뒤에도 이름으로 컨테이너를 찾고,
라벨과 ID가 해당 시도와 일치할 때 `docker stop --timeout 5`와
`docker rm --force`를 호출합니다. Docker는 먼저
`SIGTERM`을 전달하고 5초 안에 끝나지 않으면 `SIGKILL`로 종료합니다. 메모리나
프로세스 한도를 넘겨 컨테이너 런타임이 종료한 경우도 실행 실패로 분류합니다.
생성 명령이 실패한 직후 자원이 아직 보이지 않는 경합을 고려해 짧은
0.1·0.3·0.6초 간격으로 이름과 라벨을 다시 확인한 뒤 운영 장애로
기록합니다.
이미지별 종료 신호와 상태 검사 부하가 실행 조건을 바꾸지 않도록
`--stop-signal SIGTERM`과 `--no-healthcheck`를 명시합니다.
종료 코드, 제한 시간, stdout·stderr에서 보관·UTF-8 정규화한 텍스트의
바이트 수와 SHA-256, 출력 검증 결과를 실행 기록에 남깁니다. 이 값은 원시
바이트의 다이제스트가 아닙니다. 로그 원문은 구조화된 공식 기록에 넣지
않습니다. `docker run`이 끝난 뒤 제한된 형식으로 `State`, 실행 식별 라벨과
ID를 다시 읽어 `StartedAt`, `State.Error` 존재 여부, OOM 여부와 실제 종료 코드를
확인합니다. 시작되지 않았거나 런타임 오류가 남은 종료 코드 `125`는 운영자
인프라 장애이고, 실제로 시작·종료한 참가자 프로세스의 `125`는 실행
실패입니다. Docker 규약의 `126`, `127`도 참가자 이미지의 명령 실행
실패로 처리합니다.

[`src/ossp_router/runtime.py`](../src/ossp_router/runtime.py)의
`build_isolated_container_command`와 `run_isolated_container_once`는 위
인자, 제한 출력 볼륨과 시간 초과 정리를 같은 잠정 자원 프로필에서
생성합니다. [`src/ossp_router/orchestrator.py`](../src/ossp_router/orchestrator.py)는
이미지 확인, 최대 3회 실행, 첫 유효 결과와 감사 재실행을 하나의 구조화된
등급 기록으로 묶습니다. 한 등급의 공식 실행과 ID·순서 변경 감사 전체는
등급 출력 루트의 단일 잠금을 함께 사용하므로 두 운영 프로세스가 같은 감사
입력이나 결과 디렉터리를 교차해서 쓸 수 없습니다. 루트 잠금을 얻은 직후
`official/`과 `audit/` 양쪽의 정리 저널을 먼저 검사하며, 어느 한쪽에라도
이전 저널이 남아 있으면 이미지 확인이나 새 Docker 변경 요청을 시작하지
않습니다.

## 늦게 생성되는 Docker 자원 복구

Docker 명령행 프로세스를 시간 초과로 종료해도 데몬에 전달된 생성 요청이
나중에 완료될 수 있습니다. 운영 실행기는 첫 Docker 변경 명령 전에 출력
디렉터리에 권한 `0600`의 영속 정리 저널을 원자적으로 기록하고 파일과
디렉터리를 `fsync`합니다. 저널에는 무작위 실행 식별값과 참가자 컨테이너,
운영자 도우미, 출력 볼륨의 이름·역할, 실제 Docker 실행 명령·context와
Docker Engine ID를 기록하며 프롬프트, 제출 내용과 로그는 기록하지 않습니다.
Engine ID는 첫 Docker 변경 요청 전에 크기가 제한된 `docker info` 조회로
확인합니다. 참가자 정리, 도우미·볼륨 정리와 최종 저널 삭제 직전에도 다시
확인하며, 실행 중 ID가 달라지면 제거를 중단하고 저널을 보존합니다.
복구 시 실행 명령·context와 Engine ID가 모두 정확히 일치해야 하며, 같은
context 이름이 다른 데몬 endpoint를 가리키도록 바뀌면 어떤 자원도 검사하거나
제거하지 않습니다. 같은 출력 디렉터리는 별도 잠금 파일로 직렬화합니다.
단순 잠금 경합은 잔여 자원 상태가 아니므로
`cleanup_pending`으로 표시하지 않습니다.

생성 여부나 제거 완료 여부가 불확실하면 저널을 남기고 결과에
`cleanup_pending`을 표시합니다. 이 상태는 운영자 인프라 장애이며 같은 등급의
공식 재시도와 감사 재실행을 즉시 중단합니다. 다음 실행 전 복구기는 저널의
정확한 이름과 실행 식별 라벨이 모두 일치할 때만 참가자 컨테이너, 도우미,
볼륨 순서로 제거합니다. 다른 라벨과 충돌하면 어떤 자원도 추측해 제거하지
않습니다. 운영 스케줄러는 해당 실행 작업자를 복구가 끝날 때까지 격리하고
같은 출력 루트를 다른 작업에 재사용하지 않아야 합니다.

불확실한 생성 요청 뒤 자원이 계속 보이지 않는다는 사실만으로 저널을
삭제하지 않습니다. 실제로 나타난 자원을 제거했거나 운영자가 Docker 데몬을
재시작하여 이전 요청이 더는 완료될 수 없음을 확인한 뒤 다음 명령을
사용합니다.

```console
router-cleanup-resources \
  --output-directory /operator/runs/fast/official \
  --docker-context colima \
  --confirm-daemon-restarted

router-cleanup-resources \
  --output-directory /operator/runs/fast/audit \
  --docker-context colima \
  --confirm-daemon-restarted
```

데몬 재시작 확인 없이 명령을 실행해도 이미 나타난 동일 라벨 자원은 안전하게
제거하지만, 한 번도 관찰되지 않은 역할이 남아 있으면 종료 코드 `4`로 복구
보류를 유지합니다. `--docker-context`는 저널을 만들 때 사용한 context와
같아야 합니다. 실제로 저널이 있는 하위 디렉터리에만 복구 명령을 실행하면
됩니다. 정상 실행에서는 저널이 자원 제거 확인 뒤 삭제됩니다.

잔여 저널 때문에 공식 실행이 시작 전에 차단되면 저널의 무작위 시도 ID를
실행 기록의 `cleanup_attempt_id`와 비교합니다. 같은 시도의
`cleanup_pending` 상세 기록만 보존합니다. 이전 `valid` 기록, 다른 시도의
기록, 손상되거나 ID를 확인할 수 없는 기록은
`operator_cleanup_pending`, `cleanup_pending: true`와 현재 시도 ID를 담은
최소 기록으로 원자적으로 교체합니다. 따라서 오래된 성공 기록이 현재
정리 보류 상태를 가릴 수 없습니다.

## 출력 검증

종료 코드 `0`만으로 성공으로 보지 않습니다. 운영자는 다음 항목을 모두
검사하고 첫 유효 결과만 사용합니다.

- 출력 파일 존재, 크기와 UTF-8 JSON 형식
- 출력 공간에 다른 파일·디렉터리·링크가 없는지 여부
- v1 `schema_version`, 실행 등급과 `policy_id`
- 입력과 같은 `challenge_id`와 `split`
- 모든 입력 문항의 결정이 정확히 한 번씩 존재하는지 여부
- 문항 누락·중복·추가와 알 수 없는 모델 ID

실패 분류와 최대 3회 실행 절차는
[`ENFORCEMENT.md`](ENFORCEMENT.md)에 정의합니다.

공식 `router-evaluate-tier` 명령은 ID·순서 변경 감사를 생략하는 옵션을
제공하지 않습니다. 내부 API를 시험 목적으로 감사 없이 호출한 기록은
`valid`가 아니라 `audit_skipped`이며 공식 채점 가능 상태로 사용하지
않습니다.

## 검증 명령

표준 라이브러리 테스트는 항상 실행합니다.

```console
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py'
```

Docker 호환 CLI와 실행기가 동작하는 환경에서는 격리 빌드·실행 테스트를
추가로 켭니다. macOS에서는 Colima로 이 검사를 수행할 수 있으며 Docker
Desktop은 필수 의존성이 아닙니다.

```console
OSSP_RUN_CONTAINER_TESTS=1 \
  PYTHONPATH=src python3 -m unittest tests.test_runtime
```

이 검사는 같은 소스로 두 번 깨끗하게 빌드했을 때 런타임 파일의 경로·권한·
내용과 주요 설정이 같은지 확인하고, 네트워크 없음·읽기 전용 루트·비특권
사용자 조건에서 toy 입력이 처리되는지 시험합니다. 작은 보조 출력과 8 MiB
보조 출력이 모두 거부되고 시도 후 컨테이너·볼륨이 남지 않는지도 확인합니다.
일반적인 이미지 빌드는
계층 생성 시각 때문에 이미지 다이제스트까지 같다고 보장하지 않으므로 최종
제출에는 실제로 평가할 이미지 다이제스트를 커밋 SHA와 함께 기록합니다.
