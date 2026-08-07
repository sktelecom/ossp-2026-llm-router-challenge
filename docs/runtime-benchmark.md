<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# Baseline 실행 성능 측정

이 문서는 공개 Train/Dev 입력으로 수행한 Apple Silicon·Colima 공식 플랫폼 참고 측정입니다.
공개 모델별 outcome, 정답, 모델 출력과 최종 평가 자료는 사용하지 않았습니다.

- 문항 수: 2,640
- 반복 횟수: 구현·등급 조합마다 5
- 환경: Darwin 25.3.0 arm64, Python 3.9.6
- 실행 입력 크기: 11.23 MiB
- 반복 사이 운영체제 파일 페이지 캐시 강제 비우기: 아니요

## 호스트 측정 결과

| 구현 | 등급 | 경과 시간 중앙값/최댓값(초) | CPU 중앙값/최댓값(초) | 최대 RSS | 출력 크기 | 결정적 결과 | ID·순서 감사 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| always-light | fast | 0.2073 / 0.2218 | 0.1378 / 0.1450 | 98.97 MiB | 0.19 MiB | 예 | 통과 |
| always-light | balanced | 0.2199 / 0.3684 | 0.1419 / 0.2181 | 99.14 MiB | 0.19 MiB | 예 | 통과 |
| always-light | premium | 0.2091 / 0.2136 | 0.1406 / 0.1437 | 98.77 MiB | 0.19 MiB | 예 | 통과 |
| prompt-heuristic | fast | 2.1612 / 2.1914 | 2.0991 / 2.1021 | 98.97 MiB | 0.19 MiB | 예 | 통과 |
| prompt-heuristic | balanced | 2.1441 / 2.1663 | 2.0844 / 2.1065 | 98.91 MiB | 0.19 MiB | 예 | 통과 |
| prompt-heuristic | premium | 2.1504 / 2.2166 | 2.0938 / 2.1230 | 98.91 MiB | 0.18 MiB | 예 | 통과 |
| feature-budget | fast | 4.9526 / 5.1905 | 4.8674 / 5.0292 | 99.28 MiB | 0.19 MiB | 예 | 통과 |
| feature-budget | balanced | 4.8692 / 4.9194 | 4.7906 / 4.8317 | 99.19 MiB | 0.19 MiB | 예 | 통과 |
| feature-budget | premium | 5.0142 / 6.4811 | 4.9202 / 5.2628 | 98.88 MiB | 0.18 MiB | 예 | 통과 |
| hash-regex | fast | 9.7518 / 12.5048 | 9.5679 / 10.6649 | 100.75 MiB | 0.19 MiB | 예 | 통과 |
| hash-regex | balanced | 9.0321 / 9.7549 | 8.9933 / 9.4266 | 101.81 MiB | 0.19 MiB | 예 | 통과 |
| hash-regex | premium | 9.9896 / 11.1229 | 9.7745 / 9.8224 | 101.69 MiB | 0.19 MiB | 예 | 통과 |

## 격리 컨테이너 측정 결과

컨테이너 시작 시간을 포함한 경과 시간입니다. 모든 구현을 같은 이미지에서
비교하기 위해 측정 중에만 진입점을 바꾸었으며, 공개 `router-run`
인터페이스 검증은 별도의 통합 테스트에서 수행했습니다.

| 구현 | 등급 | 경과 시간 중앙값/최댓값(초) | CPU 중앙값/최댓값(초) | 최대 RSS | 출력 크기 | 결정적 결과 | ID·순서 감사 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| always-light | fast | 0.3771 / 0.6319 | 0.2748 / 0.4422 | 77.37 MiB | 0.19 MiB | 예 | 통과 |
| always-light | balanced | 0.3070 / 0.3947 | 0.2012 / 0.2184 | 77.27 MiB | 0.19 MiB | 예 | 통과 |
| always-light | premium | 0.3751 / 0.5833 | 0.2195 / 0.3600 | 77.36 MiB | 0.19 MiB | 예 | 통과 |
| prompt-heuristic | fast | 1.8510 / 1.8847 | 1.7155 / 1.7553 | 77.34 MiB | 0.19 MiB | 예 | 통과 |
| prompt-heuristic | balanced | 1.9590 / 1.9780 | 1.7838 / 1.8253 | 77.34 MiB | 0.19 MiB | 예 | 통과 |
| prompt-heuristic | premium | 1.7978 / 2.0219 | 1.6653 / 1.8564 | 77.36 MiB | 0.18 MiB | 예 | 통과 |
| feature-budget | fast | 3.8353 / 6.6640 | 3.6982 / 6.0798 | 77.33 MiB | 0.19 MiB | 예 | 통과 |
| feature-budget | balanced | 3.7761 / 4.0553 | 3.6690 / 3.9036 | 77.36 MiB | 0.19 MiB | 예 | 통과 |
| feature-budget | premium | 3.9284 / 3.9725 | 3.8109 / 3.8528 | 77.36 MiB | 0.18 MiB | 예 | 통과 |
| hash-regex | fast | 6.7086 / 6.8452 | 6.5780 / 6.7187 | 77.34 MiB | 0.19 MiB | 예 | 통과 |
| hash-regex | balanced | 6.9509 / 7.0044 | 6.7904 / 6.8169 | 77.37 MiB | 0.19 MiB | 예 | 통과 |
| hash-regex | premium | 6.7192 / 6.8123 | 6.5999 / 6.6871 | 77.37 MiB | 0.19 MiB | 예 | 통과 |

위 컨테이너 결과는 CPU 2코어, 메모리 2.00 GiB, `--memory-swap` 합계 2.00 GiB, PID·스레드 합계 32개로 측정했습니다.
임시 공간은 256.00 MiB였으며, 이 값들은 아래 최종 프로필을 적용한 공식 플랫폼 참고 측정 조건입니다.

공식 플랫폼 cgroup v2 반복 측정의 관측 최댓값:

- `memory.peak`: 81.30 MiB
- `pids.peak`: 7
- CPU 사용량 증가분: 6682419 µs
- `cpu.stat` 최종 사용량/제한 횟수/제한 시간: 6817971 µs / 0 / 0 µs

## 최종 자원 한도

아래 값은 대표 라우터 측정과 공식 출력·이미지 경계 검증을 통과해 동결한 등급별 컨테이너 한 번의 최종 상한입니다.
현재 baseline 측정일은 2026-08-06입니다.

- CPU: 2코어
- 전체 실행 시간: 90초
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
- 컨테이너 안에서 측정한 읽기 전용 루트 파일 시스템 겉보기 크기: 148.67 MiB

위 로컬 값, OCI 매니페스트의 압축 계층 합계와 풀린 루트 파일 시스템은
서로 다른 지표이므로 바꿔 쓸 수 없습니다.

고정한 기반 이미지는 `python:3.11.15-slim-bookworm`이며 다중 플랫폼
인덱스 다이제스트는 `sha256:b18992999dbe963a45a8a4da40ac2b1975be1a776d939d098c647482bcad5cba`입니다.
세부 반복값과 해시는 [runtime-benchmark.json](runtime-benchmark.json)에
기록했습니다.
