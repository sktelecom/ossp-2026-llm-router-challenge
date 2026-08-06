<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 제출 안내

## 제출 흐름

1. 이 저장소를 참가 팀의 GitHub 계정이나 조직으로 fork합니다.
2. 참가 fork에서 라우터를 구현하고 로컬 점검을 마칩니다.
3. 최종 fork와 커밋을 공개하고 같은 커밋에서 `linux/arm64` 이미지를
   빌드합니다.
4. 이미지를 공개 레지스트리에 push하고 전체 다이제스트를 확인합니다.
5. `submission-ossp-skt.json`을 작성해 공식 대회 접수 절차로 제출합니다.

로컬 clone 등 개발 방법과 브랜치 이름은 자유입니다. 최종 제출 시점부터 평가가
끝날 때까지는 평가할 fork와 커밋을 별도 권한 없이 열 수 있어야 합니다.
브랜치 이름이 아니라 제출한 전체 커밋 SHA가 평가 대상을 고정합니다.

심사 전에는 원본 과제 저장소로 pull request(PR)를 보낼 필요가 없습니다.
심사가 끝난 뒤 수상작에는 공개 예제로 소개할 수 있도록 별도의 PR을 요청할 수
있으며, 이 PR은 공식 제출이나 심사 조건이 아닙니다.

## 최종 제출 체크리스트

- 공개 fork에서 제출 커밋을 별도 권한 없이 열 수 있습니다.
- 심사에 필요한 전체 소스코드가 제출 커밋에 포함되어 있습니다.
- 같은 커밋에서 빌드한 `linux/arm64` 이미지가 공개 레지스트리에 있습니다.
- 이미지 참조는 태그가 아니라 `@sha256:...` 전체 다이제스트입니다.
- 저장소와 이미지에 포함한 파일의 라이선스 근거가 공개되어 있습니다.
- `submission-ossp-skt.json`이 스키마 검증을 통과합니다.

## 라우터 선택 결과 확인

라우터는 로컬 실행 시 등급별 선택 결과 JSON을 만듭니다.

```text
submission/
├── fast.json
├── balanced.json
└── premium.json
```

각 파일의 `decisions`에는 실행 입력의 모든 `episode_id`와 선택한 `model_id`가
정확히 한 번씩 있어야 합니다. 전체 형식은
[`submission.v1.schema.json`](../schemas/submission.v1.schema.json)에
정의합니다.

toy 자료로 세 파일의 형식, 문항 범위, 모델 ID, 예산과 점수를 확인할 수
있습니다.

```console
PYTHONPATH=src python3 -m ossp_router.cli self-check \
  --input data/toy/inputs.json \
  --outcomes data/toy/outcomes.json \
  --submissions build/toy-submission \
  --report build/toy-report.json
```

이 등급별 JSON은 로컬 점검과 공식 평가 실행 중 생성되는 결과이며, 대회
사이트에 직접 제출하는 기술 정보 파일과 다릅니다.

## 컨테이너 이미지

컨테이너 실행 명령과 경로는 [`RUNTIME.md`](RUNTIME.md)를 따릅니다. 이미지는
`registry/repository@sha256:<64자리 소문자 16진수>` 형태로 제출합니다.
`latest` 같은 태그만 있는 참조와 축약 다이제스트는 받지 않습니다.

예를 들어 Buildx에서는 공식 플랫폼을 다음처럼 지정할 수 있습니다.

```console
docker buildx build --platform linux/arm64 --push \
  --tag registry.example.com/team/router:submission .
```

사전, 토크나이저, 학습한 분류기나 소형 언어 처리 모델을 포함했다면 저장소에
다음 정보를 기록합니다.

- 이름, 용도와 공개 업스트림 URL
- 고정한 버전 또는 리비전과 포함 파일의 SHA-256
- 라이선스 근거와 필요한 NOTICE·저작권 고지
- 직접 변환했다면 원본과 결과의 SHA-256, 변환 도구·옵션

AI 모델을 사용한다면 최소한 가중치를 공개한 모델이어야 합니다. 파인튜닝한
모델이나 직접 개발한 모델은 원본 라이선스가 허용하는 범위에서 별도 승인 없이
받을 수 있는 공개 위치에 가중치와 실행에 필요한 코드를 게시해야 합니다.

실행 중 다운로드하거나 비공개·접근 제한 파일에 의존할 수 없습니다.
허용 라이선스는 [`CHALLENGE_RULES.md`](CHALLENGE_RULES.md)를 따릅니다.

## 기술 제출 정보 파일

공식 접수 파일의 이름은 `submission-ossp-skt.json`이며 다음 여섯 필드만
허용합니다.

```json
{
  "schema_version": 1,
  "challenge_id": "ossp-2026-llm-router-challenge",
  "repository_url": "https://github.com/example/router",
  "commit_sha": "0123456789abcdef0123456789abcdef01234567",
  "image_digest": "registry.example.com/team/router@sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "primary_license": "Apache-2.0"
}
```

`commit_sha`는 전체 40자리 소문자 16진수입니다. `image_digest`는 저장소 이름과
전체 이미지 다이제스트를 포함합니다. `primary_license`에는 주된 코드
라이선스를 기록합니다. 정확한 형식은
[`technical-submission.v1.schema.json`](../schemas/technical-submission.v1.schema.json)에
정의합니다.

작성한 파일은 저장소 루트에서 다음 명령으로 검증할 수 있습니다. `--file`을
생략하면 `submission-ossp-skt.json`을 검사합니다.

```console
python3 tools/validate_technical_submission.py
```

## 일정과 접수

출품작 제출 기간은 2026년 7월 18일부터 8월 27일 18:00(대한민국 표준시)까지
이며, [공식 대회 접수 사이트](https://osscontest.kr/)의 출품작 제출 절차를
따릅니다. 마감 전에는 복수로 제출할 수 있으며, 마지막으로 접수된 제출물을
심사합니다. `submission-ossp-skt.json`의 실제 업로드 위치, 허용 확장자·용량과
장애 시 대체 접수 방법은 대회 운영진의 최종 안내를 기준으로 합니다.

공개 저장소 커밋 SHA와 변경 불가능한 이미지 다이제스트가 모두 있어야
유효합니다. 접수 완료 여부와 최종 접수 시각은 공식 사이트의 확인 기록을
기준으로 합니다. 실시간 비공개 순위표나 중간 점수 확인은 제공하지 않습니다.

수상팀은 수상일로부터 5년 동안 제출 저장소를 공개 상태로 유지해야 합니다.

공개 질문과 하네스 오류는 GitHub Issues에서 받습니다. 출품 파일이나 민감한
내용은 공개 이슈에 첨부하지 마십시오.
