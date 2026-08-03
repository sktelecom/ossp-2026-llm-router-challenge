<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 기준 라우터 컨테이너

[`Dockerfile`](Dockerfile)은 약한 프롬프트 기반 기준 라우터를 표준
`router-run` 인터페이스로 실행합니다. 입력 JSON의 컨테이너 내부 경로는
`/challenge/input/inputs.json`, 출력은
`/challenge/output/submission.json`, 임시 경로는 `/tmp`입니다.

구체적인 인자, 파일 권한, 제한 시간 초과와 비정상 종료, 출력 검증,
CPU, RAM, 프로세스·스레드 수의 후보 모델 측정용 잠정값은
[`../docs/RUNTIME.md`](../docs/RUNTIME.md)에 정의합니다. 운영자 측 기술 장애,
최대 3회 실행, 첫 유효 결과와 전체 실격 사유는
[`../docs/ENFORCEMENT.md`](../docs/ENFORCEMENT.md)에 정의합니다.
공식 오케스트레이터에는 결과 경로 밖의 운영자 소유 `0700` 비공개 작업
디렉터리를 별도로 전달해야 합니다.

컨테이너는 네트워크 없이, 비특권 UID/GID `65532:65532`, 읽기 전용 파일 시스템에서
실행하도록 설계했습니다. 참가자에게는 시도별 4 MiB 제한 출력 볼륨과
256 MiB `/tmp`만 쓰기 가능하며 GPU나 별도 device를 전달하지 않습니다.
암묵적인 공유 메모리 쓰기 공간은 `--ipc none`으로 막고, 이미지의 모든
`VOLUME` 선언은 실행 전에 거부합니다. 참가자와 운영자 도우미에는
`--ulimit core=0:0`을 적용합니다. Linux의 파이프형 코어 수집기는 이
한도를 무시하므로 운영 실행기는 Docker 데몬 커널의 `core_pattern`도
저널에 기록된 운영자 도우미에서 검사하고 파이프 수집기가 설정된 호스트에서는
참가자 컨테이너 실행을 중단합니다.
출력 볼륨은 고정 기반 이미지의 운영자 도우미가 검사하고 회수하므로 호스트
결과 디렉터리는 참가자에게 마운트하지 않습니다. 기반 이미지 출처와 다이제스트는
[`BASE_IMAGE.md`](BASE_IMAGE.md)에 기록합니다.

Docker 생성·제거 요청이 불확실하면 운영 실행기는 프롬프트나 로그를 담지
않는 영속 정리 저널을 남기고 자동 재시도를 중단합니다. 정확한 이름과 라벨을
비롯해 Docker context와 Engine ID까지 결속하는 복구 방식은
[`../docs/RUNTIME.md`](../docs/RUNTIME.md)에
정의합니다.

Colima의 Docker 호환 실행기에서 실제 이미지 빌드와 네트워크 없음, GPU 없음,
비특권 사용자, 읽기 전용 루트 파일 시스템 조건을 검증했습니다. 통합 테스트는
`OSSP_RUN_CONTAINER_TESTS=1`로 켤 수 있습니다. 로컬 4,400문항 호스트·격리
컨테이너 측정 결과와 아직 확정하지 않은 자원 한도 제안은
[`../docs/runtime-benchmark.md`](../docs/runtime-benchmark.md)에, 소형
다국어 인코더 탐색은
[`../docs/encoder-resource-study.md`](../docs/encoder-resource-study.md)에
있습니다.
