<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 점수 계산

확정된 평가 정책 ID는 `ossp-2026-prompt-router-v1`, JSON 형식 버전은
정수 `1`입니다. 정책은 비용 단위 `credits`, 토큰 단위 `1,000,000`, 공통
문맥 한도 `32,768`, 기준 모델 `ax31-light`를 함께 고정합니다.

## 비용 계수

| 모델 | 고정 비용 | 입력 토큰 계수 | 출력 토큰 계수 |
| --- | ---: | ---: | ---: |
| `ax31-light` | 0 | 1 | 4 |
| `ax31` | 0 | 2.127 | 8.509 |
| `axk1-think` | 0 | 6.565 | 26.260 |

문항 하나의 비용은 다음과 같습니다.

```text
episode_cost =
    fixed_cost
  + input_tokens  * input_token_rate  / token_unit
  + output_tokens * output_token_rate / token_unit
```

## 예산

각 등급의 기준 비용은 같은 데이터 구분(split)의 모든 문항에
`ax31-light`를 선택했을 때의 비용입니다.

```text
budget_ratio = total_cost / light_baseline_cost
budget_limit = light_baseline_cost * budget_multiplier
```

| 등급 | 최대 비용 비율 | 가중치 | 한도 초과 |
| --- | ---: | ---: | --- |
| Fast | 1.25 | 0.4 | 등급 점수 0 |
| Balanced | 2.0 | 0.3 | 등급 점수 0 |
| Premium | 4.0 | 0.3 | 등급 점수 0 |

비용이 한도와 정확히 같으면 통과합니다. 한도를 조금이라도 초과하면 해당
등급의 점수는 0입니다. self-check는 등급 한도의 95% 이상을 사용하면
`near_budget`을 표시합니다.

## 품질 점수

예산 안에 있으면 선택한 모델의 문항별 `score` 평균이 등급 점수입니다.

```text
quality_points_total = sum(selected outcome scores)
tier_score = quality_points_total / number_of_episodes
```

최종 점수는 세 등급의 정확한 품질 점수 합계에 가중치를 적용한 뒤 전체 문항
수로 나눈 값입니다.

```text
final_score =
    (0.4 * fast_quality_points_total
   + 0.3 * balanced_quality_points_total
   + 0.3 * premium_quality_points_total)
    / number_of_episodes
```

## 정밀도와 감사 정보

모든 비용·품질 연산은 160자리 `Decimal` 문맥에서 수행합니다. 비용 한도는
반올림하기 전 값으로 비교합니다. 표시용 비율과 점수는 소수점 12자리에서
half-even 방식으로 양자화한 뒤 불필요한 끝자리 0을 제거합니다.

self-check 보고서에는 정규화한 정책의 SHA-256, 모델별 선택 수,
선택된 입력·출력 토큰과 생성 수, 정확한 예산 한도, 비용·토큰 단위,
`quality_points_total`, 소수점 자릿수와 반올림 규칙이 포함됩니다. 정책
SHA-256은 기본값을 채운 정책 객체를 십진 문자열로 정규화하고, 키를 정렬한
공백 없는 UTF-8 JSON의 SHA-256으로 계산합니다.
