# Security Policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's private vulnerability reporting:
https://github.com/lukislp/studyatrium-hacs/security/advisories/new

Do not open a public issue for security problems. You will get an acknowledgement within a few
days and a fix or mitigation plan before any public disclosure.

## Supported versions

Only the latest release receives security fixes.

## Verifying a release

Release tags are created by the lktec-bot GitHub App through the GitHub API; the tag itself carries
no signature. The release asset `studylife.zip` (what HACS installs) comes with `SHA256SUMS`, a
Sigstore bundle per file and a GitHub build provenance attestation; the commands are in each
release's notes, for example `gh attestation verify studylife.zip -R lukislp/studyatrium-hacs`.
