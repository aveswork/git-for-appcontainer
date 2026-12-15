# Git for Windows in AppContainer

Build a Windows x64 Git overlay with AppContainer support. The build combines
[Git for Windows](https://github.com/git-for-windows/git),
[its MSYS2 runtime](https://github.com/git-for-windows/msys2-runtime)
and [curl](https://github.com/curl/curl). A single Git fork would cover only
one of these sources. This repository keeps their revisions and patches together.

The output includes the Git programs, the MSYS2 runtime DLL, curl and the
corresponding helper libraries. Bring a compatible Windows shell distribution
and your own launcher. The build does not install Git system-wide, supply
a complete PortableGit tree, sign binaries or publish a release.

Current version: 2.56.1

The overlay uses the `mingw64/` layout. We tested its launchers with the x64
PortableGit 2.51.2 base (`v2.51.2.windows.1`). A distribution whose launchers
select `ucrt64/bin/git.exe` would continue to run its original Git. Check the
wrapper version and helper paths after installing an overlay.

## Build with GitHub Actions

Open **Actions → Build and test → Run workflow**. The default, `latest`,
fetches new upstream inputs. Select `candidate` or `locked` to rebuild a
pinned combination. To keep the files, enable **Share tested files with
repository readers for 14 days**.
The job uses a fresh GitHub-hosted Windows runner. It has read-only repository
access and needs no custom secrets. Download the artifact from the run page
within 14 days. Without retention the job only reports the test results and hashes.
In this public repository, signed-in users with read access can
[download retained artifacts](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts).
Review the distribution terms before enabling retention.

| Track | Local command | Input |
| --- | --- | --- |
| Locked | `python build.py` | Pinned baseline in [sources.lock.json](sources.lock.json) |
| Candidate | `python build.py --next` | Pinned upgrade in [sources.next.json](sources.next.json) |
| Latest | `python build.py --latest` | New upstream revisions with the candidate patch series |

Both pinned builds use the same MSYS2 runtime commit. It includes upstream
support for running forked processes with the address layout Windows enforces
in an AppContainer. The older Git and curl versions remain available in the
locked build. The SDK's own host runtime is independent of the DLL being built.

Latest resolves stable Git for Windows and curl releases plus the current
`main` commit from the Git for Windows MSYS2 runtime fork. That last input
is a development revision. The SDK stays pinned. A patch conflict, unexpected
digest, untrusted package or failed runtime test stops the job. Latest does
not modify either checked-in lock file.

## Build locally

Use Windows x64, Git, Python 3.10 or later and a short, writable directory
on a local drive. Use a standard account on an isolated build machine.
Review changes before building an upstream revision. The recipes execute
third-party build scripts. Do not use a runner with signing keys or deployment
credentials.

```powershell
git clone https://github.com/aveswork/git-for-appcontainer.git C:\src\git-ac
cd C:\src\git-ac
python build.py --latest
```

The first build fetches the pinned [Git SDK](https://github.com/git-for-windows/git-sdk-64)
under `.work`. It installs missing build dependencies from that SDK's signed
package database and verifies the package inventory. Later builds reuse those
downloads. To reuse a trusted and already provisioned SDK, add
`--sdk C:\path\to\git-sdk-64`. The build never upgrades a supplied SDK.
Git uses the upstream C implementation with `NO_RUST=YesPlease`.

On macOS, Linux or Windows, run these checks without compiling Windows binaries.

```sh
python3 -m unittest discover -s tests -v
python3 build.py --check
python3 build.py --latest --check
```

Source checks verify the Git commit IDs, archive hashes and ordered patches.
They use a temporary index and leave the working tree untouched. The resolved
input file is written to `.work/checked-inputs.json`. A successful source check
does not prove the binaries run.

## What gets tested

The Windows build rejects files containing the local SDK or build directory.
It checks Git's reported version, makes a local commit, checks
the repository, clones it, reads a path containing spaces and checks curl's
OpenSSL backend. A shell pipeline runs with the rebuilt MSYS2 DLL. A separate
test creates a disposable AppContainer without network capabilities, verifies
the child token and runs Git against a read-only fixture. An MSYS2 test client
exchanges bytes across a pipe with a forked child in the same container.
A Bash pipeline and a shell invocation of Git must also produce the expected
text without network capabilities. The fixture and temporary profile are
removed after the test. If Windows assigns the new test repository to the
Administrators group, the harness sets the owner of the temporary worktree and
its `.git` directory to the runner account. The package gets explicit read
and execute permissions on both directories inside the temporary fixture.
Git's ownership checks stay enabled.

The Git patches handle path resolution and valid inherited standard handles.
The runtime patches cover shared objects, private pipes and restricted identities.
No application sandbox policy is installed here. A consuming application should
test its own launcher, shell binaries, ACLs and network policy before upgrading.

## Keep a tested build

Each successful build writes a new directory under `dist`.

| File | Purpose |
| --- | --- |
| `git-appcontainer-windows-x64.zip` | Overlay with `mingw64/` and `usr/` paths |
| `manifest.json` | Version, input identities and per-file SHA-256 digests |
| `sources.lock.json` | Exact inputs resolved for this build |
| `sources.zip` | Upstream Git, MSYS2 and curl archives, patches, recipes, tools and notices |
| `library-sources.zip` | Versioned SDK library source packages, signatures and build recipes |
| `SHA256SUMS` | Digests of the other five files |

Review the candidate, keep the source bundle and inspect the dependency notices
before distributing binaries. Keep both source bundles with the binary overlay. The SDK itself is a build
tool and is fetched separately. See [third-party notices](THIRD_PARTY.md).

### Prepare a draft in GitHub Actions

1. Run **Build and test** on `main` with retention enabled. Review the
   result, its resolved versions and the notices. Copy the numeric run ID
   at the end of the run URL.
2. Open [Prepare release draft](https://github.com/aveswork/git-for-appcontainer/actions/workflows/draft.yml)
   and choose **Run workflow** on `main`. Enter the run ID and a new tag.
3. Review the draft under **Releases**. It includes the six files, the build
   commit, a link to the run and the SHA-256 digests. Publication is manual.

Only this separate, manually started job has release write access. It checks
the source run, tag, file list and checksums. It does not clone a repository,
execute the downloaded programs or rebuild them. Creating a draft does not
make an already retained Actions artifact private.

### Prepare a draft with the GitHub CLI

After reviewing the build, download and extract the workflow artifact. Run
these commands from the directory containing the six files, using the
full commit ID from the successful run and a new tag of your choice.

```powershell
$commit = Read-Host 'Commit ID from the successful workflow run'
$tag = Read-Host 'New release tag'
if ($tag -notmatch '^[a-z0-9][a-z0-9.-]+$') { throw 'Use a simple version tag' }
if ($commit -notmatch '^[a-f0-9]{40}$') { throw 'Expected a full commit ID' }
$files = 'git-appcontainer-windows-x64.zip', 'library-sources.zip', 'sources.zip', 'manifest.json', 'sources.lock.json'
$checks = Get-Content -LiteralPath SHA256SUMS
foreach ($file in $files) {
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash.ToLowerInvariant()
    if ($checks -cnotcontains "$hash  $file") { throw "Digest mismatch for $file" }
}
gh release create $tag --draft --repo aveswork/git-for-appcontainer --target $commit --title $tag --notes "Built from $commit" @files SHA256SUMS
```

The [GitHub CLI draft command](https://cli.github.com/manual/gh_release_create)
leaves publication to a maintainer. Checksums from the same download detect
corruption. For a consuming project, review and pin the release tag and the
expected archive digest separately. Verify that digest before extraction.
Update both together after testing an upgrade. To roll back, select the
previous reviewed pair.

## License

The original build scripts, workflow, tests and documentation use the
[MIT license](LICENSE). Git, MSYS2, their patches, curl and other dependencies
retain their [respective licenses](THIRD_PARTY.md).
