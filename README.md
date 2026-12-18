# PackDrop

A GitHub Action that takes a link, downloads it, compresses it at the **maximum possible ratio**, uploads the result, and hands you a download link.

## How it works

- **Smart inputs:** a single file, a directory listing, a GitHub repository, or a list of URLs (prefix a URL with `@`).
- **Smart recompression:** detects archives that are not compressed at their best ratio, unpacks them, deletes the original immediately, and recompresses at maximum settings.
- **Formats:** `xz` (default, `-9e` extreme), `7z` (LZMA2 Ultra), `zstd` (`-22 --ultra`), `zip`, `gz`, `bz2`.
- **Destinations:**
  - **GitHub Releases** — permanent public links, **2 GiB per asset**. Anything larger is split automatically.
  - **Cloudflare R2** — up to **~5 TiB per object**, **no splitting**, no egress fees. Requires secrets.
  - `both` — the unsplit archive goes to R2, the split copy goes to Releases.

## Does splitting damage the file?

**No.** `split` only cuts bytes; `cat part.* > file` restores the **exact same bytes** and the same SHA256. Nothing is lost or altered — the parts just need to be joined *before* decompression. `restore.sh` does this automatically. With the `r2` target there is no splitting at all.

## Usage

### From the GitHub UI
`Actions` → `PackDrop - Max Compress` → **Run workflow** → fill in `sources` and pick the format and destination.

### From the CLI
```bash
gh workflow run compress.yml \
  -f sources='https://example.com/bigfile.img' \
  -f format=xz \
  -f upload_target=releases

gh run watch          # download links appear in the run summary
```

Multiple sources / a directory listing:
```bash
gh workflow run compress.yml \
  -f sources=$'https://example.com/folder/\nhttps://example.com/other/file.zip' \
  -f format=7z \
  -f crawl_depth=1
```

A list of URLs stored in a remote text file:
```bash
gh workflow run compress.yml -f sources='@https://example.com/urls.txt' -f format=zstd
```

A whole GitHub repository:
```bash
gh workflow run compress.yml \
  -f sources='https://github.com/owner/repo/tree/main' \
  -f format=xz
```

## Inputs

| Input | Default | Description |
|---|---|---|
| `sources` | required | One link per line. `#` for comments, `@URL` for a URL list, `github.com/o/r/tree/...` for a full repo |
| `format` | `xz` | `xz` / `7z` / `zstd` / `zip` / `gz` / `bz2` |
| `upload_target` | `releases` | `releases` / `r2` / `both` |
| `archive_name` | auto | Name of the output archive |
| `release_tag` | auto | Release tag (an existing tag is updated instead of failing) |
| `split_mb` | `1900` | Split threshold for Releases, in MiB (must be < 2048) |
| `r2_prefix` | `compressed` | Destination folder inside the R2 bucket |
| `crawl_depth` | `1` | How deep to crawl a directory listing |
| `threads` | `1` | xz threads: `1` = best ratio, `0` = faster with a slightly worse ratio |
| `extract_archives` | `false` | Unpack **all** downloaded archives before recompressing them |
| `smart_recompress` | `true` | Detect archives that are not near-max compression, unpack them, delete the original immediately, then recompress at maximum ratio |

## Feature: Smart recompression

Enabled by `smart_recompress: true` (default). PackDrop does not assume an archive is already well compressed — it checks, then acts.

### How the check works

1. It detects the archive type from its magic bytes (`zip`, `gzip`, `bzip2`, `xz`, `7z`, `rar`, `tar`).
2. It decompresses a small sample (4 MiB) and compares the archive's real ratio with what `xz -9e` (extreme preset) would achieve on the same data.
3. A file is marked **IMPROVABLE** only if the new ratio is at least 2% better. Otherwise it is marked **already near max** and left alone.

### What it considers improvable

| Input | Verdict |
|---|---|
| zip with `STORED` (no compression) entries | IMPROVABLE |
| `zip -1` / low-level Deflate | IMPROVABLE |
| `gzip -1`, low-level bzip2 | IMPROVABLE |
| `xz -1` or other weak xz preset | IMPROVABLE |
| 7z with `Copy` / `Deflate` methods | IMPROVABLE |
| `xz -9e` or 7z LZMA2 already | already near max — skipped |

### What happens next

- Improvable archives are unpacked, and **the original is deleted immediately after a successful extraction** so it does not consume disk alongside the extracted files. The extracted data then goes through the normal maximum-ratio compression (`xz -9e`, `7z`, `zstd`, etc.).
- Already-max archives are included as-is in the final archive. No time is wasted unpacking and repacking them.
- **Safety:** if extraction fails for any reason, the original file is kept and the failure is logged. The original is only removed after extraction succeeds.

### Example log

```text
[xz] strong.xz: already near max (original ratio ~0.092, xz -9e ~0.092)
[xz] weak.xz: IMPROVABLE (original ratio ~0.152, xz -9e ~0.092)
[zip] weak.zip: IMPROVABLE (contains STORED (uncompressed) entries)
Detected 2 file(s) to unpack and recompress.
```

Set `smart_recompress: false` to skip the detection entirely and keep the previous behavior.

## Cloudflare R2 setup (optional)

1. Create an R2 bucket and enable **public access** (or connect a custom domain).
2. Create an **R2 API token** with `Object Read & Write` on that bucket.
3. In your repository, go to `Settings` → `Secrets and variables` → `Actions` and add:

| Secret | Value |
|---|---|
| `R2_ACCOUNT_ID` | Account ID from the R2 overview page |
| `R2_ACCESS_KEY_ID` | Token Access Key ID |
| `R2_SECRET_ACCESS_KEY` | Token Secret Access Key |
| `R2_BUCKET` | Bucket name |
| `R2_PUBLIC_BASE_URL` | Public bucket URL, e.g. `https://files.example.com` or the `r2.dev` URL |

Then choose `upload_target: r2` (no splitting) or `both`.

## Restoring a file

Every release contains `restore.sh`, `RESTORE.md`, and the checksum files:

```bash
# Download all files into one folder, then:
sudo apt install xz-utils zstd p7zip-full unzip   # if not already installed
bash restore.sh
```

The script joins any parts, runs `sha256sum -c`, and extracts into `*_restored/` folders.

## Limits

- **Releases:** 2 GiB per asset, 1,000 assets per release, no total size or bandwidth limit.
- **R2:** up to ~5 TiB per object via multipart, 10 GB/month free storage, free downloads.
- **Runner:** ~14 GB disk, ~7 GB RAM, 6-hour job limit. An archive larger than the disk cannot be produced on a single runner; use R2 with smaller sources or split the input yourself.
- Already-compressed data (zip/mp4/png/apk) will not shrink much. Files with padding or long zero runs benefit the most.
- Release assets on a public repository are public: anyone with the link can download. For sensitive data, use the private edition or R2 with a protected domain.

## The two editions

| Edition | Repository | Purpose |
|---|---|---|
| Public | [`PackDrop`](https://github.com/omarheshambadr/packdrop) | Fork it, share it, adapt it |
| Private | `packdrop-private` | Your own private working copy |

Both contain the same code. To keep them in sync:

```bash
git remote -v                       # origin = public, private = private copy
git push origin main
git push private main
```

## Project layout

```
.github/workflows/compress.yml   # the workflow
scripts/fetch_sources.py          # smart source fetching
scripts/smart_recompress.py       # detect weakly compressed archives
scripts/extract_archives.py       # unpacking (original removed after success)
scripts/compress.sh               # maximum-ratio compression commands
scripts/restore.sh                # join + verify + extract
```
