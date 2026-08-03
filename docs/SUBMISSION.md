<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 제출 형식

## 등급별 JSON

로컬 라우터 실행 결과는 다음 파일 세 개로 구성합니다.

```text
submission/
├── fast.json
├── balanced.json
└── premium.json
```

각 파일은 `schema_version`, `challenge_id`, `policy_id`, `split`, `tier`,
`decisions`만 포함합니다. `decisions`의 각 항목은 `episode_id`와
`model_id`만 가집니다.

```json
{
  "schema_version": 1,
  "challenge_id": "ossp-2026-llm-router-challenge",
  "policy_id": "ossp-2026-prompt-router-v1",
  "split": "toy",
  "tier": "fast",
  "decisions": [
    {
      "episode_id": "toy-001",
      "model_id": "ax31-light"
    }
  ]
}
```

실제 파일에는 입력의 모든 문항이 정확히 한 번씩 있어야 합니다.

## 로컬 점검

```console
PYTHONPATH=src python3 -m ossp_router.cli self-check \
  --input data/toy/inputs.json \
  --outcomes data/toy/outcomes.json \
  --submissions build/toy-submission \
  --report build/toy-report.json
```

self-check는 형식, 문항 범위, 모델 ID, 예산과 점수를 검사합니다. 이 명령은
네트워크나 GPU를 사용하지 않습니다.

## 최종 제출 단위

최종 제출에는 평가할 공개 저장소의 커밋 SHA와 컨테이너 이미지
다이제스트(digest)가 필요합니다. 컨테이너 한 번은 한 등급의 제출 JSON
하나를 생성하며, 명령과 경로는 [`RUNTIME.md`](RUNTIME.md)를 따릅니다.
이미지는 `registry/repository@sha256:<64자리 소문자 16진수>`로 제출하며
`latest` 같은 변경 가능한 태그, 태그만 있는 참조와 축약 다이제스트는
공식 실행에서 거부합니다. 운영 기록에는 제출 다이제스트와 확인한 로컬
image ID의 대응 관계를 남깁니다. Dockerfile 또는 기반 이미지의 `VOLUME`
선언은 제한 밖 익명 쓰기 공간을 만들 수 있으므로 허용하지 않습니다.

컨테이너에 사전, 토크나이저, 학습한 분류기나 소형 언어 처리 모델을 포함하면
제출 저장소에 다음 정보를 기록해야 합니다.

- 이름과 용도
- 공개 업스트림 URL과 고정 리비전(revision)
- 포함한 파일의 SHA-256
- 고정 리비전에서 확인한 라이선스 근거 URL과 필요한 NOTICE·저작권 고지
- 기반 모델 계보와 알려진 학습 자료 출처·라이선스 설명
- 직접 변환했다면 원본 SHA-256, 변환 도구·버전·옵션과 결과 SHA-256

비공개·접근 제한 아티팩트나 실행 중 다운로드는 허용하지 않습니다. 후보
모델을 자원 측정 문서에 기재했다는 사실만으로 제출 허용이나 라이선스 검토가
완료된 것은 아닙니다.

실행 오류와 최대 3회 처리 방식은 [`ENFORCEMENT.md`](ENFORCEMENT.md)에
정의합니다. 정확한 제출 횟수, 일정, 동점 처리 절차와 최종 실행 자원 한도는
아직 확정하지 않았습니다.
