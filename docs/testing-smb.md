# Testing the SMB connector

The SMB connector (`backend/src/dossra/providers/builtin/smb.py`) has two test files:

- `backend/tests/test_smb.py`: no NAS needed. Paths, settings, unreachable server, bad refs. Runs everywhere.
- `backend/tests/test_smb_e2e.py`: against a real Samba server that the test starts on `127.0.0.1`. Skipped unless
  Samba is installed and the tests run as root.

## Running the end-to-end tests

On Linux (a dev container, CI, a VM):

```sh
sudo apt-get install -y samba
cd backend
sudo -E env "PATH=$PATH" uv run pytest tests/test_smb.py tests/test_smb_e2e.py -v
```

Root is needed because the test creates two system accounts (`dossratest_ro`, `dossratest_leitung`) and smbd must
switch to them, so that folder permissions are real Unix permissions, like on the Synology. The accounts stay on the
machine afterwards; delete them with `sudo userdel dossratest_ro` etc. if it is not a throwaway machine.

On a Mac, run them in a Linux container instead:

```sh
docker run --rm -it -v "$PWD":/src -w /src/backend -e UV_PROJECT_ENVIRONMENT=/tmp/venv \
  ghcr.io/astral-sh/uv:python3.13-bookworm \
  sh -c "apt-get update && apt-get install -y samba && uv run pytest tests/test_smb_e2e.py -v"
```

In GitHub Actions: `sudo apt-get install -y samba`, then the same `sudo -E env "PATH=$PATH" uv run pytest ...`.

## What the fixture builds

`nas()` in `test_smb_e2e.py` writes a small ARDE-like share into a temp folder, a throwaway `smb.conf` (own port,
own state folders, SMB2+, no guest) and starts `smbd` in its own process session. The share is read only for both
accounts:

| Account | Sees |
|---|---|
| `dossratest_ro` (what Dossra uses) | everything except `_Office/Personal` |
| `dossratest_leitung` | everything |

## What is covered

- Listing: exact file list, size and date from the folder listing, `open_url`.
- Excludes: macOS and Synology clutter (`.DS_Store`, `._*`, `@eaDir`, `#recycle`, `~$*`, `Thumbs.db`) and the
  source's own patterns, including whole folders (`Projekte/*/99_Archiv*`).
- Umlauts and special characters, including names a Mac writes decomposed (NFD). `ref` keeps the NAS spelling so the
  file can be read again; `path` is composed (NFC) so search for "Küche" finds it.
- Folders the NAS account may not read are skipped, and their files cannot be read.
- Two sources on the same NAS with different accounts never share a session.
- `base_path`, and a missing `base_path` fails loudly instead of listing nothing.
- Wrong password and unknown user: `AuthenticationError`, also right after a good session to the same NAS.
- Unreachable server or unknown host: `TransientError`.
- Deleted and new files, `NotFound` for a deleted file, size limit on `read_file`.
- The share is unchanged after listing and reading every file.
- A symlink to a parent folder ends after 32 folder levels instead of looping forever.
- Paging: 2,500 files in pages of 1,000, every file once, same order on every walk.
- Optional: the ARDE demo share. Set `DOSSRA_DEMO_DIR` to the unpacked `ARDE-Demo.zip` (or run
  `demo-data/generate.py`, which writes `demo-data/out`). Every file in `manifest.json` is listed except the
  `*_ignore` edge cases, and the bytes read over SMB match the files.

## Not covered yet

- Real Synology quirks (SMB signing defaults, DFS, macOS `fruit` streams). Run `dossra add-source` against the
  office NAS once before the pilot.
- Paging walks the share again for each page (simple, but slow for 100,000+ files). A cursor that remembers the
  last folder would fix it if the pilot share is that big.
- NTFS ACLs per file (`source_permissions`): the folder rules in Dossra decide, see `docs/architecture.md`.
