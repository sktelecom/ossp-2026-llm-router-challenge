<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# Data licenses and distribution policy

## Current status

No benchmark prompts, outcomes, generations, gold answers, or source archives
are distributed. The only data files are independently authored toy inputs and
content-free toy outcomes. A dataset license text will be added only with
approved material that actually uses it; its presence will not by itself be
evidence that an upstream revision was cleared.

The root [`LICENSE`](LICENSE) covers original project code and documentation.
It does not relicense benchmark data. Each data source retains its own
copyright, license, attribution, notice, and distribution conditions.

## Candidate public source matrix

The following matrix covers source families that may be used for public
Train/Dev material. It does not describe the composition of the private final
evaluation. Every entry must be reverified against an immutable public
upstream revision before its material is added.

| Task configuration | Declared upstream license | Distribution mode |
| --- | --- | --- |
| Belebele Korean | `CC-BY-SA-4.0` | Redistributable only with attribution and share-alike compliance |
| HRMCR | `Apache-2.0` | Redistributable |
| GSM8K | `MIT` | Redistributable |
| DeepMind Mathematics interpolation | `Apache-2.0` | Reproduce from a pinned generator |
| DeepMind Mathematics extrapolation | `Apache-2.0` | Reproduce from a pinned generator |
| AIME public development material | Dataset repository declares `Apache-2.0`; rights in problem text are not presumed | Source-fetch-only |
| TruthfulQA binary | `Apache-2.0` | Redistributable |
| RuleTaker | `Apache-2.0` | Redistributable |
| CRUXEval input prediction | `MIT` | Redistributable |
| CRUXEval output prediction | `MIT` | Redistributable |
| BABILong 16K | `Apache-2.0 AND BSD-3-Clause` | Redistributable only with both notices |

Exact public counts and revisions belong in the source records released with
the approved Train/Dev files. Sealed source counts, selection criteria, and
aggregate outcomes remain operator-only until final evaluation is complete.

## License reference files

- [`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt), from the
  [Apache Software Foundation](https://www.apache.org/licenses/LICENSE-2.0.txt)
- [`LICENSES/CC-BY-SA-4.0.txt`](LICENSES/CC-BY-SA-4.0.txt), used by the
  Contributor Covenant in [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)

MIT and BSD-3-Clause texts are not included because no current file uses them.
Add the exact applicable license and upstream notice together with the first
approved file that uses it.

The planned matrix records BABILong as `Apache-2.0 AND BSD-3-Clause`; `AND` is
intentional in that release design and must not be silently changed to an `OR`
choice. Before materialization, the exact artifact-to-license mapping,
copyright holders, license evidence, and required notices must be verified
file by file. This planning table alone is not source-level license evidence.

For Belebele Korean, a later distribution must preserve the approved creator
and source attribution, link the CC-BY-SA-4.0 license, indicate changes, and
apply the required share-alike terms to adaptations. Only the exact Korean
evaluation artifact covered by the approved source record may be included;
adjacent upstream material is out of scope unless separately reviewed.

For AIME material, a repository license declaration is not treated as
permission to redistribute underlying problem text. No AIME prompt may be
committed. A later phase may provide only an approved, pinned user-run
fetch/materialization recipe and expected content hashes for public Train/Dev
material. Retrieved content, caches, fixtures, and container layers must
remain outside the repository and release artifacts.

## Required source record

Before any source is materialized, its record under `data/sources/` must
include:

- stable source identifier and covered task configurations;
- canonical public upstream URL and immutable commit SHA;
- license evidence URL, evidence hash, and review status;
- exact input paths and expected content hashes;
- deterministic transformations and expected schema;
- distribution mode and files permitted for release; and
- approved attribution and notice wording.

Source names belong in provenance documentation, never in the router runtime
schema.

## Outcome separation

Public Train/Dev prompts and content-free outcomes must be separate files.
Outcomes may contain only the fields allowed by the public protocol. Model
answers, generated text, reasoning traces, raw
requests, gold answers, output hashes, and private serving errors must never be
published.

## Release gate

Final source pins, license evidence, attribution, and third-party notice
wording are still incomplete, as recorded in
[`docs/DEVELOPMENT_STATUS.md`](docs/DEVELOPMENT_STATUS.md). No entry in this
file is a substitute for source-by-source legal review.
