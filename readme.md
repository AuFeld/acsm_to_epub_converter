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

# Send directly to Kindle after conversion (see Send to Kindle section below)
KINDLE_SMTP_PASSWORD=xxxx python3 convert.py --send-to-kindle DRM_and_Punishment.acsm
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

### Send to Kindle

Automatically email the output EPUB to your Kindle after conversion or fix-only processing, using Amazon's [Send to Kindle](https://www.amazon.com/sendtokindle/email) email service.

#### One-Time Setup

1. **Find your Kindle email address** -- go to [Manage Your Content & Devices > Preferences > Personal Document Settings](https://www.amazon.com/hz/mycd/digital-console/contentlist/pdocs/dateDsc). It looks like `yourname@kindle.com`.

2. **Add your sender email to the approved list** -- on the same page, under "Approved Personal Document E-mail List", add the email address you'll send from. Amazon silently rejects emails from unapproved senders.

3. **Configure `config.toml`** -- fill in the `[kindle]` section:

```toml
[kindle]
send = false
email = "yourname@kindle.com"
sender_email = "you@gmail.com"
smtp_host = "smtp.gmail.com"
smtp_port = 587
```

4. **Set your SMTP password** -- create a `.env` file in the project root (it is git-ignored):

```
KINDLE_SMTP_PASSWORD=your-app-password
```

Alternatively, export it in your shell for the current session:

```bash
export KINDLE_SMTP_PASSWORD="your-app-password"
```

Shell environment variables always take precedence over the `.env` file.

> **Gmail users**: Google requires an [App Password](https://myaccount.google.com/apppasswords) instead of your regular password. Generate one under your Google Account security settings and use it as the value above.

#### Usage

Pass `--send-to-kindle` on the command line:

```bash
# Convert and send
python3 convert.py --send-to-kindle DRM_and_Punishment.acsm

# Fix and send
python3 convert.py --fix-only --send-to-kindle existing_book.epub
```

To send by default on every run (no flag needed), set `kindle.send = true` in `config.toml`. The `--send-to-kindle` flag overrides this setting when present.

Amazon's file size limit for email attachments is 200 MB. The script will skip sending and print an error if a file exceeds this.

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
                  [--language LANG] [--send-to-kindle] [files ...]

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
  --send-to-kindle      Send the output EPUB to your Kindle via email.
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

[kindle]
# Send converted EPUBs to your Kindle via email after processing.
# Requires KINDLE_SMTP_PASSWORD to be set (via .env file or shell environment).
send = false
email = ""                   # Your Kindle email (e.g. "yourname@kindle.com")
sender_email = ""            # Your email address (must be on Kindle's approved list)
smtp_host = "smtp.gmail.com"
smtp_port = 587
```

### Settings Reference

| Setting              | Description                                                      | Default            | CLI Override       |
|----------------------|------------------------------------------------------------------|--------------------|--------------------|
| `output.directory`   | Where converted EPUBs are saved (relative or absolute path)      | `"output"`         | `-o`               |
| `device.target`      | Target device for EPUB fixes (`"kindle"` or `"none"`)            | `"kindle"`         | `--kindle`         |
| `device.language`    | Language code for metadata fixes                                 | `"en"`             | `--language`       |
| `kindle.send`        | Send EPUB to Kindle after processing                             | `false`            | `--send-to-kindle` |
| `kindle.email`       | Your Kindle email address (e.g. `yourname@kindle.com`)           | `""`               | --                 |
| `kindle.sender_email`| Email address to send from (must be on Kindle's approved list)   | `""`               | --                 |
| `kindle.smtp_host`   | SMTP server hostname                                             | `"smtp.gmail.com"` | --                 |
| `kindle.smtp_port`   | SMTP server port                                                 | `587`              | --                 |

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
4. **Send to Kindle** (optional) -- if `--send-to-kindle` is passed or `kindle.send = true` in config, the EPUB is emailed to your Kindle.

Temporary intermediate files are cleaned up after each conversion.

### Fix-Only Mode

With `--fix-only`, only step 3 runs -- the EPUB is patched in place without any ACSM download or DRM removal. Docker is not required. The optional Send to Kindle step (step 4) applies here as well.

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

### "Send to Kindle failed: authentication error"

- **Gmail users** must use an [App Password](https://myaccount.google.com/apppasswords), not their regular Google password. Generate one under Security > 2-Step Verification > App Passwords.
- Verify that `KINDLE_SMTP_PASSWORD` is set -- either in a `.env` file in the project root or as a shell environment variable: `echo $KINDLE_SMTP_PASSWORD`
- Double-check that `kindle.sender_email` in `config.toml` matches the account the App Password belongs to.

### "Send to Kindle failed: connection error"

- Verify `kindle.smtp_host` and `kindle.smtp_port` in `config.toml`. Gmail uses `smtp.gmail.com` on port `587`; Outlook uses `smtp-mail.outlook.com` on port `587`.
- Check your network connection and ensure no firewall is blocking outbound SMTP traffic.

### File not appearing on Kindle

- Ensure the sender email is on your [Approved Personal Document E-mail List](https://www.amazon.com/hz/mycd/digital-console/contentlist/pdocs/dateDsc) in your Amazon account.
- Documents can take a few minutes to arrive. Make sure your Kindle is connected to Wi-Fi.
- Amazon's attachment limit is 200 MB. Files exceeding this are rejected silently.

## Project Structure

```
.
├── convert.py          # CLI script that orchestrates the conversion
├── config.toml         # User configuration (device target, output dir, language, Send to Kindle)
├── Dockerfile          # Multi-stage build that compiles libgourou
├── .adept/             # Adobe device credentials (created by --setup, git-ignored)
└── output/             # Converted EPUB files (git-ignored)
```
