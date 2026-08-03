<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# OSSP 2026 LLM Router Challenge

이 과제에서는 입력 프롬프트의 내용만 보고 다음 세 평가용 모델 프로필 중 하나를
선택하는 라우터를 만듭니다.

- `ax31-light`
- `ax31`
- `axk1-think`

라우터는 모델을 직접 호출하지 않습니다. 운영자는 라우터가 선택한 모델과
미리 계산해 둔 모델별 평가 결과를 결합하여 품질과 비용을 계산합니다.

## 입력

입력 JSON에는 정수 `schema_version: 1`, `challenge_id`, 데이터 구분을
나타내는 `split`, `episodes`가 들어 있습니다. 각 문항은 최대 128자인
불투명한 `episode_id`와 다음 둘 중 하나만 포함합니다.

- 비어 있지 않은 `prompt`
- `system`, `user`, `assistant` 역할과 `content`로 구성된 비어 있지 않은
  `messages`

과제명, 데이터 출처, 정답, 모델 출력, 비용은 라우터에 제공되지 않습니다.

## 출력

라우터는 `fast`, `balanced`, `premium` 세 등급에 대해 각각 제출 JSON을
만듭니다. 모든 입력 문항마다 `episode_id`와 `model_id`를 정확히 한 번
기록해야 합니다.

| 등급 | 최대 비용 비율 | 최종 점수 가중치 |
| --- | ---: | ---: |
| Fast | 1.25 | 0.4 |
| Balanced | 2.0 | 0.3 |
| Premium | 4.0 | 0.3 |

비용 비율은 같은 입력 전체를 `ax31-light`로 선택했을 때의 비용을 1로 둔
상대값입니다. 한도를 넘은 등급의 점수는 0입니다.

## 3분 예제

별도 패키지를 설치하지 않고 표준 라이브러리만으로 실행 확인용 예제(toy)를
실행할 수 있습니다.

```console
PYTHONPATH=src python3 baselines/always_light.py \
  --input data/toy/inputs.json \
  --output-dir build/toy-submission

PYTHONPATH=src python3 baselines/prompt_heuristic.py \
  --input data/toy/inputs.json \
  --tier balanced \
  --output build/prompt-heuristic-balanced.json

PYTHONPATH=src python3 -m ossp_router.cli self-check \
  --input data/toy/inputs.json \
  --outcomes data/toy/outcomes.json \
  --submissions build/toy-submission \
  --report build/toy-report.json
```

첫 번째 명령은 모든 문항에 `ax31-light`를 선택하는 기준 제출물을 만듭니다.
두 번째 명령은 프롬프트 길이, 언어, 코드·수학 기호 같은 단순 특징만 사용하는
의도적으로 약한 기준 제출물 하나를 만듭니다. 마지막 명령은 세 등급의
all-light 제출 형식, 문항 누락 여부, 비용 한도와 점수를 검사합니다.
정책 파일은 패키지에 포함된 동결 v1을 기본으로 사용하며, 별도 파일을
검사할 때만 `--policy`를 지정합니다.

## 문서

- [과제 규칙](docs/CHALLENGE_RULES.md)
- [점수 계산](docs/SCORING.md)
- [데이터 카드](docs/DATA_CARD.md)
- [제출 형식](docs/SUBMISSION.md)
- [컨테이너 실행 규격](docs/RUNTIME.md)
- [실행 오류와 규칙 집행](docs/ENFORCEMENT.md)
- [4,400문항 실행 성능 측정](docs/runtime-benchmark.md)
- [소형 다국어 인코더 자원 탐색](docs/encoder-resource-study.md)
- [고정 인코더 후보 재측정 하네스](benchmarks/encoder_candidates/README.md)
- [Linux amd64 자원 한도 확정 절차](docs/NATIVE_AMD64_MEASUREMENT.md)
- [데이터 라이선스](DATA_LICENSES.md)
- [아직 확정되지 않은 기술 항목](docs/DEVELOPMENT_STATUS.md)
- [검토 안내](docs/REVIEW_GUIDE.md)
- [개발 방법](DEVELOPING.md)
- [기여 방법](CONTRIBUTING.md)

## 현재 구현 범위

현재 저장소에는 엄격한 입력·결과·제출 검증, Decimal 기반 기준 점수 계산,
all-light 기준 라우터, 약한 프롬프트 기준 라우터, 한 등급 컨테이너 실행
인터페이스, 변경 불가능한 이미지 확인, 제한 출력 볼륨, 최대 3회 실행과
ID·순서 감사 오케스트레이터가 들어 있습니다. 참가자 제공 학습·개발
데이터와 최종 평가 자료는 포함하지 않습니다. arm64 로컬 컨테이너에서
수행한 자원 측정과 소형 모델 탐색에 사용한 후보값은 최종 자원 한도가
아닙니다.

이 저장소는 내부 저장소의 Git 이력, 운영 설정, 비공개 평가 자료를 포함하지
않는 별도 구현입니다.

## 라이선스

프로젝트가 직접 작성한 코드와 문서는 [Apache License 2.0](LICENSE)으로
제공합니다. 이 라이선스는 제3자 벤치마크 자료를 재라이선스하지 않습니다.
자료별 조건은 [DATA_LICENSES.md](DATA_LICENSES.md)에 따로 기록합니다.
