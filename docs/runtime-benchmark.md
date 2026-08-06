<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 기준 라우터 실행 성능 측정

이 문서는 공개 합성 입력으로 수행한 Apple Silicon·Colima 공식 플랫폼 참고 측정입니다.
실제 Train/Dev나
최종 평가 문항, 정답, 모델 출력은 사용하지 않았습니다.

- 문항 수: 4,400
- 반복 횟수: 구현·등급 조합마다 5
- 환경: Darwin 25.3.0 arm64, Python 3.9.6
- 합성 입력 크기: 11.24 MiB
- 반복 사이 운영체제 파일 페이지 캐시 강제 비우기: 아니요

## 호스트 측정 결과

| 구현 | 등급 | 경과 시간 중앙값/최댓값(초) | CPU 중앙값/최댓값(초) | 최대 RSS | 출력 크기 | 결정적 결과 | ID·순서 감사 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| always-light | fast | 0.1608 / 0.1614 | 0.1266 / 0.1286 | 61.72 MiB | 0.33 MiB | 예 | 통과 |
| always-light | balanced | 0.1604 / 0.1636 | 0.1256 / 0.1276 | 61.73 MiB | 0.33 MiB | 예 | 통과 |
| always-light | premium | 0.1621 / 0.1643 | 0.1276 / 0.1282 | 61.73 MiB | 0.33 MiB | 예 | 통과 |
| prompt-heuristic | fast | 1.3219 / 1.3397 | 1.2797 / 1.2812 | 61.75 MiB | 0.33 MiB | 예 | 통과 |
| prompt-heuristic | balanced | 1.3470 / 1.3813 | 1.2818 / 1.3347 | 61.75 MiB | 0.33 MiB | 예 | 통과 |
| prompt-heuristic | premium | 1.3364 / 1.3532 | 1.2776 / 1.2853 | 61.72 MiB | 0.32 MiB | 예 | 통과 |
| feature-budget | fast | 3.0256 / 3.0733 | 2.9842 / 3.0419 | 62.05 MiB | 0.33 MiB | 예 | 통과 |
| feature-budget | balanced | 3.0126 / 3.0370 | 2.9770 / 3.0028 | 62.11 MiB | 0.31 MiB | 예 | 통과 |
| feature-budget | premium | 3.0439 / 3.0673 | 2.9833 / 3.0112 | 62.02 MiB | 0.33 MiB | 예 | 통과 |
| hash-regex | fast | 7.6584 / 8.5238 | 7.5846 / 8.2028 | 63.50 MiB | 0.33 MiB | 예 | 통과 |
| hash-regex | balanced | 7.5803 / 7.6006 | 7.5106 / 7.5284 | 63.48 MiB | 0.32 MiB | 예 | 통과 |
| hash-regex | premium | 7.5487 / 7.5720 | 7.4908 / 7.5160 | 63.55 MiB | 0.31 MiB | 예 | 통과 |

## 격리 컨테이너 측정 결과

컨테이너 시작 시간을 포함한 경과 시간입니다. 모든 구현을 같은 이미지에서
비교하기 위해 측정 중에만 진입점을 바꾸었으며, 공개 `router-run`
인터페이스 검증은 별도의 통합 테스트에서 수행했습니다.

| 구현 | 등급 | 경과 시간 중앙값/최댓값(초) | CPU 중앙값/최댓값(초) | 최대 RSS | 출력 크기 | 결정적 결과 | ID·순서 감사 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| always-light | fast | 0.2729 / 0.3984 | 0.1788 / 0.2042 | 45.11 MiB | 0.33 MiB | 예 | 통과 |
| always-light | balanced | 0.2646 / 0.2770 | 0.1730 / 0.1779 | 45.20 MiB | 0.33 MiB | 예 | 통과 |
| always-light | premium | 0.2668 / 0.2806 | 0.1728 / 0.1764 | 45.24 MiB | 0.33 MiB | 예 | 통과 |
| prompt-heuristic | fast | 1.1754 / 1.1996 | 1.0837 / 1.0984 | 45.22 MiB | 0.33 MiB | 예 | 통과 |
| prompt-heuristic | balanced | 1.2519 / 1.2580 | 1.1560 / 1.1567 | 45.21 MiB | 0.33 MiB | 예 | 통과 |
| prompt-heuristic | premium | 1.1752 / 1.1792 | 1.0757 / 1.0779 | 45.23 MiB | 0.32 MiB | 예 | 통과 |
| feature-budget | fast | 2.5321 / 2.5386 | 2.4389 / 2.4433 | 45.21 MiB | 0.33 MiB | 예 | 통과 |
| feature-budget | balanced | 2.5440 / 2.5620 | 2.4441 / 2.4515 | 45.23 MiB | 0.31 MiB | 예 | 통과 |
| feature-budget | premium | 2.5446 / 2.6045 | 2.4454 / 2.5125 | 45.23 MiB | 0.33 MiB | 예 | 통과 |
| hash-regex | fast | 5.6011 / 5.6958 | 5.5075 / 5.5866 | 45.22 MiB | 0.33 MiB | 예 | 통과 |
| hash-regex | balanced | 5.7595 / 5.7859 | 5.6323 / 5.6819 | 45.24 MiB | 0.32 MiB | 예 | 통과 |
| hash-regex | premium | 5.6097 / 5.7153 | 5.5097 / 5.6213 | 45.24 MiB | 0.31 MiB | 예 | 통과 |

위 컨테이너 결과는 CPU 2코어, 메모리 2.00 GiB, `--memory-swap` 합계 2.00 GiB, PID·스레드 합계 32개로 측정했습니다.
임시 공간은 256.00 MiB였으며, 이 값들은 아래 최종 프로필을 적용한 공식 플랫폼 참고 측정 조건입니다.

공식 플랫폼 cgroup v2 반복 측정의 관측 최댓값:

- `memory.peak`: 49.10 MiB
- `pids.peak`: 6
- CPU 사용량 증가분: 5562704 µs
- `cpu.stat` 최종 사용량/제한 횟수/제한 시간: 5682627 µs / 0 / 0 µs

## 최종 자원 한도

아래 값은 대표 라우터 측정과 공식 출력·이미지 경계 검증을 통과해 동결한 등급별 컨테이너 한 번의 최종 상한입니다.
현재 기준 라우터 측정일은 2026-08-06입니다.

- CPU: 2코어
- 전체 실행 시간: 120초
- 메모리: 2.00 GiB, 추가 스왑 없음
- 프로세스·스레드: 합계 32개
- 제한 출력 볼륨: 4.00 MiB, inode 64개
- 실행 로그: 스트림별 0.25 MiB 보관, 1.00 MiB 출력량 한도
- 임시 디렉터리: 256.00 MiB
- 선택한 플랫폼의 OCI 매니페스트(manifest)에 기록된 압축 계층(layer) 크기 합계 최종 한도: 1.00 GiB
- 풀린 실행 루트 파일 시스템(rootfs)의 겉보기 크기(apparent size) 최종 한도: 2.00 GiB

Apple Silicon 호스트·Colima·linux/arm64 대표 측정과 공식 출력·이미지 경계 통합 검증을 마쳐 위 한도를 동결했습니다.

## 컨테이너 측정 상태

Docker 컨텍스트 `colima`에서 네트워크 없음, 읽기 전용 루트, 비특권 사용자, CPU·메모리·프로세스 제한을 적용해 실제 실행했습니다.
컨테이너 서버 환경은 linux/arm64입니다.

- `docker image inspect`에서 얻은 이미지 `Size`: `ossp-router:measurement` (45.29 MiB)
- 컨테이너 안에서 측정한 읽기 전용 루트 파일 시스템 겉보기 크기: 148.66 MiB

위 로컬 값, OCI 매니페스트의 압축 계층 합계와 풀린 루트 파일 시스템은
서로 다른 지표이므로 바꿔 쓸 수 없습니다.

고정한 기반 이미지는 `python:3.11.15-slim-bookworm`이며 다중 플랫폼
인덱스 다이제스트는 `sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba`입니다.
세부 반복값과 해시는 [runtime-benchmark.json](runtime-benchmark.json)에
기록했습니다.
