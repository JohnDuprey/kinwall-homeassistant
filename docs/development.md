# Development

## Run the tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest -q tests/
```

CI also runs Home Assistant's hassfest and the HACS check.

The Kinwall release tracker has its own tests, which don't need Home Assistant:

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
```

## Versions and releases

This repo ships two things, each with its own version:

- **The integration**: `version` in `custom_components/kinwall/manifest.json`. When a push to
  `main` changes it, the **Validate** workflow publishes a `v<version>` GitHub release, and the
  Marketplace (or HACS) installs those releases. Commits that don't change the version, app updates
  included, don't reach integration users.
- **The app (add-on)**: `version` in `kinwall/config.yaml`. It's the Kinwall server version the app
  runs, and the `ghcr.io/johnduprey/kinwall` image tag it pulls. Home Assistant's app store reads
  it from `main`, so merging a change makes the update available.

## Tracking Kinwall server releases

The **Track Kinwall releases** workflow checks for a new stable
[Kinwall release](https://github.com/JohnDuprey/kinwall/releases) every hour; you can also run it
from **Actions → Track Kinwall releases → Run workflow**. Once the release's Docker image has both
`linux/amd64` and `linux/arm64` builds, it opens a `chore(app): run Kinwall x.y.z` pull request
from `app/kinwall-x.y.z` that updates `kinwall/config.yaml` and adds the release notes to the top
of `kinwall/CHANGELOG.md`. It doesn't change the integration's version.

- Each version gets one pull request. Later checks leave it, and any edits to it, alone. Closing it
  skips that version.
- A newer release gets its own pull request, and its changelog links to every change since the
  version the app runs now.
- Nothing merges on its own: review and merge the pull request to make the update available in
  Home Assistant. If the image is still building, the next check tries again.

The workflow uses the repository's `GITHUB_TOKEN`, so turn on **Settings → Actions → General →
Workflow permissions → Allow GitHub Actions to create and approve pull requests**. It only creates
pull requests; it never approves them. GitHub may ask you to approve the checks on a pull request a
bot opened.
