<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# 데이터 디렉터리

- `toy/`: 이 저장소에서 새로 작성한 프로토콜 예제
- `train/`, `dev/`: 검토를 마친 공개 프롬프트와 모델 출력 본문을 제외한
  평가 결과 파일을 위한 위치
- `sources/`: 고정한 출처, 라이선스 근거, 귀속, 재현 가능한 변환 기록

현재 포함된 데이터는 `toy/`뿐입니다. 실제 벤치마크 자료는 출처별 권리와
배포 방식을 확인하고 [`DATA_LICENSES.md`](../DATA_LICENSES.md)에 근거를
기록한 뒤에만 추가합니다. 로컬에서 가져오거나 생성한 자료는
`data/materialized/` 또는 캐시 디렉터리인 `data/cache/`에 두며 Git 추적
대상이 아닙니다.
