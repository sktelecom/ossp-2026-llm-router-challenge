#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
# SPDX-License-Identifier: Apache-2.0
"""Build pooled 4-way CV split ID lists (v0–v3) from public Train/Dev outcomes."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SEED = 20260810
N_FOLDS = 4
EXPENSIVE = "axk1-think"
MODELS = ("ax31-light", "ax31", "axk1-think")


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _aime_ids(root: Path) -> set[str]:
    ids: set[str] = set()
    for split in ("train", "dev"):
        for ep in _load(root / "data" / split / "aime-selection.json")["episodes"]:
            ids.add(ep["episode_id"])
    return ids


def _build_pool(root: Path) -> list[dict[str, Any]]:
    aime = _aime_ids(root)
    pool: list[dict[str, Any]] = []
    n = 0
    for split in ("train", "dev"):
        outcomes = _load(root / "data" / split / "outcomes.json")
        for ep in outcomes["episodes"]:
            n += 1
            oid = ep["episode_id"]
            scores = {m: float(ep["models"][m]["score"]) for m in MODELS}
            pool.append(
                {
                    "pool_id": f"pool-{n:04d}",
                    "original_split": split,
                    "original_episode_id": oid,
                    "source_kind": "aime" if oid in aime else "base",
                    "scores": scores,
                }
            )
    if n != 2640:
        raise SystemExit(f"expected 2640 episodes, got {n}")
    return pool


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def _fold_stats(pool_by_id: dict[str, dict[str, Any]], train: list[str], test: list[str]) -> dict[str, Any]:
    def side(ids: list[str]) -> dict[str, Any]:
        rows = [pool_by_id[i] for i in ids]
        out: dict[str, Any] = {"n": len(ids)}
        for m in MODELS:
            out[m] = round(_mean([r["scores"][m] for r in rows]), 6)
        out["aime_n"] = sum(1 for r in rows if r["source_kind"] == "aime")
        return out

    return {"train": side(train), "test": side(test)}


def _stratified_folds(pool: list[dict[str, Any]], seed: int) -> list[list[str]]:
    """Proper partition: each episode in exactly one test fold."""
    rng = random.Random(seed)
    buckets: dict[tuple[Any, ...], list[str]] = defaultdict(list)
    for row in pool:
        # ponytail: coarse stratum (score, source); finer multi-model strata if imbalance grows
        key = (row["scores"][EXPENSIVE], row["source_kind"])
        buckets[key].append(row["pool_id"])
    folds: list[list[str]] = [[] for _ in range(N_FOLDS)]
    for key in sorted(buckets):
        ids = buckets[key][:]
        rng.shuffle(ids)
        for i, pid in enumerate(ids):
            folds[i % N_FOLDS].append(pid)
    for f in folds:
        f.sort()
    return folds


def _v1_splits(pool: list[dict[str, Any]], seed: int) -> list[tuple[list[str], list[str]]]:
    test_folds = _stratified_folds(pool, seed)
    all_ids = {r["pool_id"] for r in pool}
    out: list[tuple[list[str], list[str]]] = []
    for test in test_folds:
        test_set = set(test)
        train = sorted(all_ids - test_set)
        out.append((train, sorted(test)))
    return out


def _quantile_index(n: int, rank: int) -> int:
    """Map 0-based rank to quartile 0..3."""
    return min(3, (rank * 4) // n)


def _biased_independent_splits(
    pool: list[dict[str, Any]],
    seed: int,
    *,
    high_in_test: bool,
) -> list[tuple[list[str], list[str]]]:
    """
    Four independent biased splits (not a covering partition).

    A single 4-fold partition cannot make every fold's test mean exceed the
    global mean; independent draws are required for v2/v3.
    """
    n = len(pool)
    test_size = n // N_FOLDS  # 660
    ordered = sorted(
        pool,
        key=lambda r: (r["scores"][EXPENSIVE], r["pool_id"]),
    )
    # ranks: low score -> 0
    rank = {r["pool_id"]: i for i, r in enumerate(ordered)}
    quartiles: list[list[str]] = [[] for _ in range(4)]
    for r in ordered:
        quartiles[_quantile_index(n, rank[r["pool_id"]])].append(r["pool_id"])

    # v2 (high_in_test): test enrichment weights toward Q3; v3 opposite
    if high_in_test:
        weights = (0.10, 0.15, 0.25, 0.50)
    else:
        weights = (0.50, 0.25, 0.15, 0.10)

    targets = [int(round(test_size * w)) for w in weights]
    # fix rounding to exact test_size
    while sum(targets) > test_size:
        targets[targets.index(max(targets))] -= 1
    while sum(targets) < test_size:
        targets[targets.index(max(targets))] += 1

    splits: list[tuple[list[str], list[str]]] = []
    for fold in range(N_FOLDS):
        rng = random.Random(seed + fold * 97)
        test: list[str] = []
        for q, need in enumerate(targets):
            bucket = quartiles[q][:]
            rng.shuffle(bucket)
            # rotate start so folds differ
            start = (fold * max(1, len(bucket) // N_FOLDS)) % max(1, len(bucket))
            rotated = bucket[start:] + bucket[:start]
            take = min(need, len(rotated))
            test.extend(rotated[:take])
            # if short (tiny quartile), fill from same bucket remainder later
            if take < need:
                # ponytail: spill into adjacent quartile toward the bias direction
                adj = q + (1 if high_in_test else -1)
                adj = min(3, max(0, adj))
                extra = [x for x in quartiles[adj] if x not in test]
                rng.shuffle(extra)
                test.extend(extra[: need - take])
        # de-dupe preserve order, pad/trim to test_size
        seen: set[str] = set()
        uniq: list[str] = []
        for pid in test:
            if pid not in seen:
                seen.add(pid)
                uniq.append(pid)
        if len(uniq) < test_size:
            prefer = sorted(
                (r for r in pool if r["pool_id"] not in seen),
                key=lambda r: (r["scores"][EXPENSIVE], r["pool_id"]),
                reverse=high_in_test,
            )
            for r in prefer:
                uniq.append(r["pool_id"])
                seen.add(r["pool_id"])
                if len(uniq) >= test_size:
                    break
        test_ids = sorted(uniq[:test_size])
        test_set = set(test_ids)
        train_ids = sorted(r["pool_id"] for r in pool if r["pool_id"] not in test_set)
        splits.append((train_ids, test_ids))
    return splits


def _assert_v2_v3(
    pool_by_id: dict[str, dict[str, Any]],
    splits: list[tuple[list[str], list[str]]],
    *,
    high_in_test: bool,
) -> None:
    for i, (train, test) in enumerate(splits):
        tr = _mean([pool_by_id[p]["scores"][EXPENSIVE] for p in train])
        te = _mean([pool_by_id[p]["scores"][EXPENSIVE] for p in test])
        ok = te > tr if high_in_test else te < tr
        if not ok:
            raise SystemExit(
                f"fold {i} bias failed: train={tr:.4f} test={te:.4f} high_in_test={high_in_test}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    root: Path = args.root
    out_root = root / "data" / "cv"

    pool = _build_pool(root)
    pool_by_id = {r["pool_id"]: r for r in pool}

    manifest = {
        "schema_version": 1,
        "challenge_id": "ossp-2026-llm-router-challenge",
        "seed": args.seed,
        "n_pool": len(pool),
        "expensive_model": EXPENSIVE,
        "episodes": [
            {
                "pool_id": r["pool_id"],
                "original_split": r["original_split"],
                "original_episode_id": r["original_episode_id"],
                "source_kind": r["source_kind"],
            }
            for r in pool
        ],
    }
    _dump(out_root / "pool-manifest.v1.json", manifest)

    # v0: original split
    v0_train = [r["pool_id"] for r in pool if r["original_split"] == "train"]
    v0_dev = [r["pool_id"] for r in pool if r["original_split"] == "dev"]
    v0 = {
        "version": "v0",
        "description": "original public train/dev",
        "train": v0_train,
        "test": v0_dev,
        "stats": _fold_stats(pool_by_id, v0_train, v0_dev),
    }
    _dump(out_root / "v0" / "split-ids.json", v0)

    reports: dict[str, Any] = {"seed": args.seed, "versions": {}}

    def write_folds(
        version: str,
        splits: list[tuple[list[str], list[str]]],
        *,
        kind: str,
        note: str,
    ) -> None:
        fold_reports = []
        for i, (train, test) in enumerate(splits):
            base = out_root / version / f"fold-{i}"
            _dump(base / "train-ids.json", {"version": version, "fold": i, "split": "train", "ids": train})
            _dump(base / "test-ids.json", {"version": version, "fold": i, "split": "test", "ids": test})
            stats = _fold_stats(pool_by_id, train, test)
            fold_reports.append({"fold": i, "stats": stats})
        reports["versions"][version] = {"kind": kind, "note": note, "folds": fold_reports}

    v1 = _v1_splits(pool, args.seed)
    # cover check
    covered = sorted({pid for _, test in v1 for pid in test})
    if covered != sorted(pool_by_id):
        raise SystemExit("v1 is not a covering partition")
    write_folds(
        "v1",
        v1,
        kind="stratified_partition",
        note="each episode in exactly one test fold; strata=(axk1-think score, source_kind)",
    )

    v2 = _biased_independent_splits(pool, args.seed + 1000, high_in_test=True)
    _assert_v2_v3(pool_by_id, v2, high_in_test=True)
    write_folds(
        "v2",
        v2,
        kind="quantile_biased_independent",
        note="independent folds; axk1-think high quantiles enriched in test",
    )

    v3 = _biased_independent_splits(pool, args.seed + 2000, high_in_test=False)
    _assert_v2_v3(pool_by_id, v3, high_in_test=False)
    write_folds(
        "v3",
        v3,
        kind="quantile_biased_independent",
        note="independent folds; axk1-think low quantiles enriched in test",
    )

    reports["v0"] = v0["stats"]
    reports["manifest_sha256"] = _sha256_bytes(_canonical(manifest))
    _dump(out_root / "reports" / "cv-stats.json", reports)

    readme = """<!--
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
"""
    (out_root / "README.md").write_text(readme, encoding="utf-8")
    print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
