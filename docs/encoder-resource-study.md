<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 소형 다국어 인코더 자원 탐색

이 문서는 TF-IDF와 한국어를 지원하는 소형 임베딩 후보가 어느 정도의
컨테이너 자원을 필요로 하는지 확인한 오프라인 탐색 측정입니다. 실제
Train/Dev나 최종 평가 문항, 정답, 모델 출력은 사용하지 않았습니다.

프로젝트는 아래 모델의 가중치, 토크나이저, 변환 산출물, 다운로드 캐시 또는
생성한 임베딩을 저장소, 공식 기준 라우터 이미지나 릴리스 산출물에 포함하지
않습니다. 표의 라이선스는 측정한 업스트림 리비전(revision)의 선언값이며
프로젝트가 학습 데이터의 권리관계나 재배포 적합성을 승인했다는 의미가
아닙니다.
후보로 기재되었다는 사실은 공식 기준 라우터 채택, 참가자 제출 허용, 사용
권장 또는 업스트림의 대회 보증을 뜻하지 않습니다.

## 측정 조건

- 공개 합성 프롬프트: 4,400개
- 호스트: Darwin 25.3.0 arm64
- 컨테이너: Colima의 Linux arm64, Docker 29.5.2
- 실행 제한: CPU 2코어, 메모리 2 GiB, 프로세스·스레드 합계 32개
- 스왑(swap): 측정 당시 Docker `--memory-swap` 인자를 지정하지 않음
- 격리: 네트워크 없음, 읽기 전용 루트, UID/GID `65532:65532`
- 임시 디렉터리: 실행마다 비우는 256 MiB 임시 파일 시스템(tmpfs)
- 문맥형(contextual) 모델 공통 조건: 최대 128토큰, 배치 32

각 반복은 새 컨테이너와 새 프로세스로 시작했습니다. 이미지 pull과 빌드
시간은 제외했지만 모델과 토크나이저 로딩은 포함했습니다. 호스트의 파일
페이지 캐시는 반복 사이에 비우지 않았습니다. 후속 후보 프로필에는
`--memory-swap 2g`를 함께 적용해 2 GiB 밖의 추가 스왑을 허용하지 않습니다.

## 128토큰 탐색 결과

| 후보 | 반복 | 경과 시간 중앙값/범위 | 최대 RSS | `docker image inspect Size` | 판단 |
| --- | ---: | ---: | ---: | ---: | --- |
| TF-IDF 문자 3–5그램 | 5 | 2.30초 / 2.17–2.38초 | 156.1 MiB | 121.8 MiB | 희소 특징 하한 |
| Static multilingual INT8 | 5 | 2.48초 / 2.42–2.66초 | 289.4 MiB | 167.5 MiB | 정적 의미 특징 |
| Multilingual MiniLM INT8 | 3 | 58.46초 / 58.44–58.89초 | 670.4 MiB | 168.9 MiB | 문맥형 대조군 |
| Multilingual E5-small INT8 | 5 | 62.32초 / 62.23–65.14초 | 643.7 MiB | 177.3 MiB | 문맥형 중간점 |
| Granite 97M R2 INT8 | 5 | 80.26초 / 80.14–80.88초 | 1,322.0 MiB | 165.0 MiB | sub-100M 상단 |
| Potion multilingual 128M | 3 | 3.46초 / 3.42–3.58초 | 1,593.9 MiB | 539.8 MiB | 빠르지만 FP32 상주 비용이 큼 |

각 후보의 반복 출력 해시는 모두 일치했습니다. 이 결정성 확인은 모델 품질
평가가 아닙니다. 합성 입력으로 공식 점수나 실제 라우팅 성능을 추정해서는
안 됩니다.

후속 실제 Linux amd64 비교의 우선 후보는 TF-IDF, Static multilingual,
Multilingual E5-small과 Granite 97M R2입니다. 희소 특징 하한, 정적 의미
특징, 문맥형 중간점과 자원 상단을 각각 비교하기 위한 구성이며 공식 허용
목록이나 품질 순위가 아닙니다. Multilingual MiniLM은 문맥형 구현의 비교군으로
남기고, Potion은 빠르지만 이번 실행에서 메모리 사용량이 커 우선순위를
낮춥니다.

## 입력 길이 민감도

이 추가 탐색은 120초 후보값을 고르기 위한 관찰이므로 120초 제한을 적용하지
않았습니다. 측정 당시와 같이 메모리 2 GiB를 지정하고 `--memory-swap`은
지정하지 않았습니다.

| 후보 | 최대 길이 | 배치 | 경과 시간 | 최대 RSS | 결과 |
| --- | ---: | ---: | ---: | ---: | --- |
| Static multilingual INT8 | 512 | 32 | 2.84초 | 289.4 MiB | 성공 |
| Multilingual E5-small INT8 | 256 | 16 | 137.87초 | 738.2 MiB | 성공 |
| Multilingual E5-small INT8 | 512 | 8 | 345.93초 | 935.9 MiB | 성공 |
| Granite 97M R2 INT8 | 256 | 16 | 171.78초 | 측정 전 종료 | 종료 코드 137 |
| Granite 97M R2 INT8 | 512 | 8 | 180.66초 | 측정 전 종료 | 종료 코드 137 |

Granite는 메모리 2 GiB를 지정한 실행에서 종료 코드 `137`로 끝났습니다.
그러나 Docker의 `OOMKilled`, cgroup `memory.events`나 `memory.peak`를
기록하지 않아 메모리 부족이 원인이라고 확정할 수 없습니다. 이 결과는
파라미터 수만으로 실행 자원 적합성을 판단해서는 안 되고 입력 길이와 배치도
실행 프로필에 포함해야 함을 보여 줍니다.

## 측정한 업스트림

| 후보 | 고정 리비전 | 업스트림 선언 라이선스 | 검토 상태 |
| --- | --- | --- | --- |
| [Static multilingual](https://huggingface.co/sentence-transformers/static-similarity-mrl-multilingual-v1/tree/7264ea07c5365a11d7e6d87dbb6195889a13054f) | `7264ea07c5365a11d7e6d87dbb6195889a13054f` | Apache-2.0 | 혼합 학습 자료별 권리 검토 미완료 |
| [Multilingual MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42) | `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` | Apache-2.0 | 학습 자료 리비전·권리 검토 미완료 |
| [Multilingual E5-small](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3) | `614241f622f53c4eeff9890bdc4f31cfecc418b3` | MIT | 학습 자료 계보와 MS MARCO 조건 검토 미완료 |
| [Granite 97M R2](https://huggingface.co/ibm-granite/granite-embedding-97m-multilingual-r2/tree/835ad14087e140460703cf0fae09f97d469d65c2) | `835ad14087e140460703cf0fae09f97d469d65c2` | Apache-2.0 | 상대적으로 명확하나 재배포 승인 아님 |
| [Potion multilingual 128M](https://huggingface.co/minishlab/potion-multilingual-128M/tree/73908c3438cf03b6a01bcb9611d62b23d0726f08) | `73908c3438cf03b6a01bcb9611d62b23d0726f08` | MIT | 기반 모델·multilingual C4 계보 검토 미완료 |

TF-IDF 구현에는 `scikit-learn 1.9.0`을 사용했습니다. 이 패키지를 나중에
공식 이미지에 포함한다면 BSD-3-Clause 고지를 보존해야 합니다. 특정 모델
아티팩트를 배포하기로 결정하면 모델, 토크나이저, 기반 모델, 학습 자료 계보와
변환 도구를 다시 검토하고 적용되는 라이선스와 고지를 추가해야 합니다.

정확한 모델 파일 경로, 파일 SHA-256, 반복값과 이미지 크기는
[`encoder-resource-study.json`](encoder-resource-study.json)에 기록했습니다.

## 잠정 자원 프로필

탐색 결과를 바탕으로 등급별 컨테이너 한 번에 다음 실험 상한을 사용합니다.

- CPU: 2코어
- 전체 실행 시간: 120초
- 메모리: 2 GiB, 추가 스왑 없음
- 프로세스·스레드: 합계 32개
- 제한 출력 볼륨: 4 MiB, inode 64개
- 실행 로그: 스트림별 256 KiB 보관, 1 MiB 방출
- 임시 디렉터리: 256 MiB
- 선택한 플랫폼의 OCI 매니페스트에 기록된 압축 계층 크기 합계: 1 GiB
- 풀린 실행 루트 파일 시스템의 겉보기 크기: 2 GiB

이 프로필은 정적 특징과 소형 문맥형 인코더의 가벼운 사용을 허용하되
긴 입력 전체 처리와 여러 문맥형 모델의 반복 실행에는 제약이 생기도록
고른 값입니다. 참가 규칙의 최종 자원 한도는 아닙니다.

`linux/amd64`는 최종 평가 플랫폼 후보이며 실제(native) Linux amd64 측정은
아직 완료하지 않았습니다. 이번에 사용한 E5와 Granite 파일 이름에는 각각
AVX512-VNNI와 AVX2가 포함돼 있지만 ARM64에서 실행됐다는 사실만으로 어느
아키텍처의 성능이나 최소 명령어 집합도 확정할 수 없습니다. 최종 결정 전에는
실제 Linux amd64에서 후보별 5회 측정, cgroup `memory.peak`, CPU 사용량,
운영체제 프로세스·스레드 피크와 OCI 매니페스트 크기를 다시 기록해야 합니다.
