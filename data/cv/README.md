<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# CV splits (v0–v3)

Train(1760)+Dev(880) 통합 풀(`pool-####`)의 분할 ID입니다. outcomes/inputs는
복제하지 않고 `pool-manifest.v1.json`으로 원본 episode에 조인합니다.

| version | 의미 |
| --- | --- |
| v0 | 기존 public train/dev |
| v1 | 층화 4-fold 파티션 (test 서로소·완전 커버) |
| v2 | 분위수 편향 독립 4분할 — train `axk1-think`↓ / test↑ |
| v3 | 분위수 편향 독립 4분할 — train `axk1-think`↑ / test↓ |

재생성:

```bash
python tools/build_cv_splits.py
```

통계: `reports/cv-stats.json`
