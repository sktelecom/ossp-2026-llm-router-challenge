<!--
SPDX-FileCopyrightText: Copyright 2026 SK TELECOM CO., LTD.
SPDX-License-Identifier: Apache-2.0
-->

# Contributing

## Pre-release status

External contributions are not open yet. Maintainers and private security and
conduct reporting paths must be designated before participation opens. Invited
reviewers may use this document to prepare compliant changes.

## Developer Certificate of Origin

This project uses the
[Developer Certificate of Origin 1.1](https://developercertificate.org/)
(DCO), not a Contributor License Agreement. Every commit in a contribution
must contain a sign-off made by the person submitting it:

```text
Signed-off-by: Your Name <your.email@example.com>
```

Add the sign-off with:

```console
git commit --signoff
```

The sign-off certifies that you created the contribution or otherwise have the
right to submit it under the licenses recorded in the repository, and that you
understand the contribution and sign-off record may be retained and
redistributed. Do not sign off for another person.

The DCO is a certification of origin and submission rights. It is not a
copyright assignment, a separate patent or copyright license, or a substitute
for an employer's required approval. Unless a file states otherwise, an
intentional contribution submitted for inclusion is handled under the
project's Apache-2.0 license.

SK Telecom employees must follow the company's contribution approval process
and use their company email address. External contributors may use an address
they control.

## What may be contributed

Contributions must be independently authored or supported by verified,
compatible redistribution rights. Do not submit:

- code or Git history copied from an internal evaluation framework;
- private outcomes, hidden split mappings, evaluator order, or private result
  files;
- prompts or other dataset content whose distribution mode is
  `source-fetch-only`;
- model answers, generated text, reasoning traces, gold answers, or serving
  logs;
- credentials, private keys, internal hostnames, storage paths, or non-public
  URLs; or
- third-party code, data, or documentation without its source, license
  evidence, attribution, and required notices.

For dataset-related changes, follow [`DATA_LICENSES.md`](DATA_LICENSES.md) and
the source-record requirements in [`data/sources/README.md`](data/sources/README.md).
The root Apache-2.0 license must never be presented as relicensing a dataset.

## Change workflow

Before submitting a change:

1. Keep the change within the scope documented in
   [`docs/DEVELOPMENT_STATUS.md`](docs/DEVELOPMENT_STATUS.md).
2. Add the SK Telecom SPDX header to original source and configuration files
   wherever the format supports comments.
3. Preserve third-party copyright, license, and notice text without replacing
   it with the project header.
4. Run the checks in [`DEVELOPING.md`](DEVELOPING.md).
5. Confirm that each commit has your DCO sign-off.
6. Explain any new dependency or third-party material, including its exact
   source and license.

Pull requests should be small enough to review, describe observable behavior,
and include tests proportional to the change. Security vulnerabilities and
conduct reports must not be filed as public issues; follow the private paths in
[`SECURITY.md`](SECURITY.md) and
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
