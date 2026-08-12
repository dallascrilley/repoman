# Security Policy

## Supported versions

Plumbline is a single-branch project. Security fixes land on `main` and ship in
the next release. Older tags are not patched.

## Reporting a vulnerability

Report suspected vulnerabilities privately through
[GitHub Security Advisories](https://github.com/dallascrilley/plumbline/security/advisories/new).
Please do not open a public issue for a security report.

Include the version or commit, the affected command, and a reproduction. I aim
to acknowledge within 7 days and to publish a fix or a mitigation before the
advisory goes public.

## What Plumbline touches

Reviewing the trust boundary is easier than trusting a promise, so here is what
the tool actually does:

- It reads source files under the configured `target.include_dirs` and reads git
  history through GitPython for churn analysis. It does not write to your git
  history.
- It writes reports to `output.output_dir` (default `plumbline-reports/`) and,
  when asked, to the baseline and suppression files in the repository root.
- It makes no network calls unless you pass `--llm-polish`. That flag sends one
  payload per finding to the configured provider: the title, the remediation
  text, and the severity, category, and rule labels
  (`PolishInput` in `plumbline/polishers/base.py`). Source code and file paths
  are not part of that payload, and the polisher cannot change severity, paths,
  or costs. Keys are read from `OPENROUTER_API_KEY` or
  `GOOGLE_API_KEY` / `GEMINI_API_KEY` in the environment and are never written
  to reports.

Scanning an untrusted repository runs no code from that repository. Plumbline
parses files with static analysis libraries; it does not import or execute them.
