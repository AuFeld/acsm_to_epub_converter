# ACSM to EPUB Converter

Convert DRM-protected ACSM files to DRM-free, Kindle-ready EPUB files using [libgourou](https://forge.soutade.fr/soutade/libgourou), an open-source implementation of Adobe's ADEPT protocol, running inside Docker.

## Prerequisites

- **Python 3.11+** (uses `tomllib` for config parsing)
- **Docker** -- installed and running ([Get Docker](https://docs.docker.com/get-docker/)), required for ACSM conversion only (not needed for `--fix-only`)

## Quick Start

```bash
# 1. Clone the repo
git clone <repo-url> && cd acsm_to_epub_converter

# 2. One-time setup (builds Docker image + creates Adobe device credentials)
python3 convert.py --setup

# 3. Convert an ACSM file (Kindle fixes applied automatically via config.toml)
python3 convert.py DRM_and_Punishment.acsm

# Or fix an existing EPUB for Kindle (no Docker needed)
python3 convert.py --fix-only DRM_and_Punishment.epub
```

The output EPUB will be saved to the `output/` directory. Kindle compatibility fixes are applied by default (configured in `config.toml`).

## Usage

### First-Time Setup

Run `--setup` once to build the Docker image and register an anonymous Adobe device:

```bash
python3 convert.py --setup
```

This:

1. Compiles libgourou inside a Docker container from the included `Dockerfile`, producing three CLI tools: `adept_activate`, `acsmdownloader`, and `adept_remove`.
2. Runs `adept_activate --anonymous` to register an anonymous Adobe device. Credentials are saved to a local `.adept/` directory and reused for all future conversions.

You only need to run `--setup` once. If you skip it, the script will run setup automatically on your first conversion.

#### Anonymous vs. your own account

By default, setup registers an **anonymous** Adobe device, which is all most users need. If you instead want to activate with your own account -- for example to download books already fulfilled to that account -- pass `--adobe-id` with the account email:

```bash
python3 convert.py --setup --adobe-id you@example.com
```

You are prompted for the password in the terminal. It is never stored; only the resulting device credentials are saved to `.adept/`.

> **Note (2025):** Adobe's eBook platform -- Adobe Content Server, the Reader Mobile SDK, and Adobe Digital Editions -- was transferred to Wipro Engineering and is now accessed through **ByteBooks**. Create a ByteBooks ID using the same email as your old Adobe ID; wherever an "Adobe ID" is requested (including here), sign in with your ByteBooks ID. See Adobe's [transition FAQ](https://helpx.adobe.com/captivate/kb/eol-faq-adobe-digital-editions.html) for details.

### Convert a Single File

```bash
python3 convert.py DRM_and_Punishment.acsm
```

### Convert Multiple Files

```bash
python3 convert.py book1.acsm book2.acsm book3.acsm
```

### Kindle Compatibility Fixes

By default, `config.toml` ships with `device.target = "kindle"`, so Kindle fixes are applied automatically on every conversion. You can also force them with `--kindle` on the command line.

Four fixes are applied automatically (inspired by [kindle-epub-fix](https://github.com/innocenat/kindle-epub-fix)):

1. **UTF-8 encoding** -- adds the `<?xml encoding="utf-8"?>` declaration to HTML/XHTML files that lack one (Kindle assumes ISO-8859-1 otherwise, causing garbled special characters).
2. **Body ID links** -- removes `#id` fragments from links that point to `<body>` elements (Kindle rejects these as unresolved hyperlinks).
3. **Language metadata** -- adds or corrects the `dc:language` tag in the OPF metadata so Kindle accepts the book.
4. **Stray images** -- removes `<img>` tags with no `src` attribute.

To specify a language other than English:

```bash
python3 convert.py --language fr DRM_and_Punishment.acsm
```

To disable Kindle fixes, set `device.target = "none"` in `config.toml` (see [Configuration](#configuration) below).

### Fix an Existing EPUB (No ACSM Conversion)

If you already have an EPUB file and just need to apply Kindle compatibility fixes, use `--fix-only`. This skips the ACSM download/DRM-removal steps entirely and does not require Docker:

```bash
python3 convert.py --fix-only existing_book.epub
```

Multiple files work too:

```bash
python3 convert.py --fix-only book1.epub book2.epub
```

The fixed EPUB is saved to the output directory (default `./output/`, or set via `-o` / `config.toml`).

### Custom Output Directory

```bash
python3 convert.py -o ~/Books/ DRM_and_Punishment.acsm
```

To set a permanent output directory, edit `output.directory` in `config.toml`.

### Full Options

```
usage: convert.py [-h] [--setup] [-o OUTPUT_DIR] [--kindle] [--fix-only]
                  [--language LANG] [--adobe-id EMAIL] [files ...]

Convert ACSM files to DRM-free EPUB files.

positional arguments:
  files                 One or more .acsm or .epub files to process.

options:
  -h, --help            show this help message and exit
  --setup               Build Docker image and activate an anonymous Adobe
                        device (run once).
  -o, --output-dir      Directory to save converted EPUB files
                        (default: from config.toml).
  --kindle              Apply Kindle compatibility fixes to the output EPUB.
  --fix-only            Apply Kindle fixes to existing EPUB files
                        (no ACSM conversion, no Docker required).
  --language LANG       Language code for Kindle metadata fix
                        (default: from config.toml).
  --adobe-id EMAIL      Adobe/ByteBooks account email to activate with during
                        --setup (prompts for the password; default: anonymous).
```

All options default to the values in `config.toml`. CLI flags override the config when provided.

## Configuration

Settings are stored in `config.toml` at the project root. Edit this file to set your preferences so you don't need to pass CLI flags every time.

```toml
[output]
# Directory to save converted EPUB files (relative or absolute path)
directory = "output"

[device]
# Target reading device. Applies device-specific EPUB fixes automatically.
# Options: "kindle", "none"
target = "kindle"

# Language code for metadata fixes (ISO 639-1, e.g. "en", "fr", "ja")
language = "en"

# Adobe/ByteBooks account email for --setup activation (empty = anonymous)
adobe_id = ""
```

### Settings Reference

| Setting              | Description                                                      | Default      | CLI Override     |
|----------------------|------------------------------------------------------------------|--------------|------------------|
| `output.directory`   | Where converted EPUBs are saved (relative or absolute path)      | `"output"`   | `-o`             |
| `device.target`      | Target device for EPUB fixes (`"kindle"` or `"none"`)            | `"kindle"`   | `--kindle`       |
| `device.language`    | Language code for metadata fixes                                 | `"en"`       | `--language`     |
| `device.adobe_id`    | Account email for `--setup` activation (empty = anonymous)       | `""`         | `--adobe-id`     |

### Example: Disable Kindle Fixes

```toml
[device]
target = "none"
```

With this config, `python3 convert.py book.acsm` produces a plain EPUB with no device-specific fixes applied.

### Example: Custom Output to Home Directory

```toml
[output]
directory = "/Users/me/Books"
```

### Precedence

CLI flags always override config values. For example, if the config sets `output.directory = "output"` but you pass `-o ~/Desktop`, the desktop path wins. The `--kindle` flag can force Kindle fixes on even if the config has `device.target = "none"`.

## How It Works

### ACSM Conversion

Each ACSM conversion performs these steps automatically:

1. **Download** -- `acsmdownloader` reads the ACSM token, contacts Adobe's fulfillment server, and downloads the encrypted EPUB.
2. **DRM Removal** -- `adept_remove` strips the Adobe ADEPT DRM using the device credentials created during setup.
3. **Device Fixes** -- if `device.target` is set in `config.toml` (default: `"kindle"`), the EPUB is unpacked, patched for device compatibility, and repacked.

Temporary intermediate files are cleaned up after each conversion.

### Fix-Only Mode

With `--fix-only`, only step 3 runs -- the EPUB is patched in place without any ACSM download or DRM removal. Docker is not required.

## Troubleshooting

### "Docker is not available"

Docker Desktop must be installed and the daemon must be running.

```bash
# Verify Docker is working
docker info
```

If this fails, start Docker Desktop or run `sudo systemctl start docker` (Linux).

### "Device activation failed"

This can happen if Adobe's activation servers are temporarily unreachable. Wait a moment and try again:

```bash
python3 convert.py --setup
```

If activation keeps failing, check your network connection and ensure Docker has internet access.

### "Download failed"

- **Expired ACSM token** -- ACSM files have an expiration date. Open the `.acsm` file in a text editor and check the `<expiration>` field. If it has passed, re-download the ACSM from your library.
- **Network issues** -- The download contacts Adobe's fulfillment servers. Ensure Docker has internet access.

### "DRM removal failed"

- Make sure you have not deleted or replaced the `.adept/` directory since downloading the book. The same device credentials used to download the EPUB must be present for DRM removal.
- If you need to start fresh, delete `.adept/` and run `python3 convert.py --setup`, then re-download and convert the ACSM file.

### "No downloaded file found"

The ACSM fulfillment may have returned an unexpected format. Run the conversion again with the ACSM file. If the problem persists, the ACSM token may be invalid or already consumed.

### Docker Image Build Failures

If the Docker build fails (e.g., due to network issues fetching dependencies):

```bash
# Remove any partial image and retry
docker rmi libgourou-converter 2>/dev/null
python3 convert.py --setup
```

### Re-running Setup

Setup is safe to re-run. It will skip activation if credentials already exist:

```bash
python3 convert.py --setup
```

To force a fresh activation, delete the `.adept/` directory first:

```bash
rm -rf .adept
python3 convert.py --setup
```

## Project Structure

```
.
├── convert.py          # CLI script that orchestrates the conversion
├── config.toml         # User configuration (device target, output dir, language)
├── Dockerfile          # Multi-stage build that compiles libgourou
├── .adept/             # Adobe device credentials (created by --setup, git-ignored)
└── output/             # Converted EPUB files (git-ignored)
```
