#!/usr/bin/env python3
"""Convert ACSM files to DRM-free EPUB files using libgourou in Docker."""

import argparse
import io
import os
import re
import smtplib
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
import xml.etree.ElementTree as ET
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from pathlib import Path

IMAGE_NAME = "libgourou-converter"
ADEPT_DIR_NAME = ".adept"

KINDLE_LANGUAGES = {
    "af", "gsw", "ar", "eu", "nb", "br", "ca", "zh", "kw", "co", "da",
    "nl", "stq", "en", "fi", "fr", "fy", "gl", "de", "gu", "hi", "is",
    "ga", "it", "ja", "lb", "mr", "ml", "gv", "frr", "nn", "pl", "pt",
    "oc", "rm", "sco", "gd", "es", "sv", "ta", "cy",
    "afr", "ara", "eus", "baq", "nob", "bre", "cat", "zho", "chi",
    "cor", "cos", "dan", "nld", "dut", "eng", "fin", "fra", "fre",
    "fry", "glg", "deu", "ger", "guj", "hin", "isl", "ice", "gle",
    "ita", "jpn", "ltz", "mar", "mal", "glv", "nor", "nno", "por",
    "oci", "roh", "gla", "spa", "swe", "tam", "cym", "wel",
}

XML_ENCODING_RE = re.compile(
    r'^<\?xml\s+version=["\'][\d.]+["\']\s+encoding=["\'][a-zA-Z\d\-.]+["\'].*?\?>',
    re.IGNORECASE,
)
XML_DECLARATION = '<?xml version="1.0" encoding="utf-8"?>'

TEXT_EXTENSIONS = {"html", "xhtml", "htm", "xml", "svg", "css", "opf", "ncx"}
HTML_EXTENSIONS = {"html", "xhtml", "htm"}

CONFIG_DEFAULTS = {
    "output": {"directory": "output"},
    "device": {"target": "kindle", "language": "en"},
    "kindle": {
        "send": False,
        "email": "",
        "sender_email": "",
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
    },
}


def load_config(project_dir: Path) -> dict:
    """Load config.toml from the project directory, falling back to defaults."""
    config_path = project_dir / "config.toml"
    config = {k: dict(v) for k, v in CONFIG_DEFAULTS.items()}
    if config_path.exists():
        with open(config_path, "rb") as f:
            user = tomllib.load(f)
        for section in config:
            if section in user:
                config[section].update(user[section])
    return config


# ---------------------------------------------------------------------------
# Kindle EPUB fixes
# ---------------------------------------------------------------------------

def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _basename(filename: str) -> str:
    return filename.rsplit("/", 1)[-1]


def kindle_fix_encoding(files: dict[str, str]) -> list[str]:
    """Add UTF-8 XML declaration to HTML/XHTML files that lack one."""
    fixes = []
    for name in list(files):
        if _ext(name) not in HTML_EXTENSIONS:
            continue
        content = files[name].lstrip()
        if not XML_ENCODING_RE.match(content):
            files[name] = XML_DECLARATION + "\n" + files[name]
            fixes.append(f"Added UTF-8 encoding declaration to {name}")
    return fixes


def kindle_fix_body_id_links(files: dict[str, str]) -> list[str]:
    """Remove body-element ID fragments from links (Kindle rejects them)."""
    body_id_map: list[tuple[str, str]] = []
    for name in files:
        if _ext(name) not in HTML_EXTENSIONS:
            continue
        match = re.search(r'<body[^>]+id=["\']([^"\']+)["\']', files[name])
        if match:
            base = _basename(name)
            body_id_map.append((f"{base}#{match.group(1)}", base))

    fixes = []
    for name in list(files):
        original = files[name]
        updated = original
        for src, target in body_id_map:
            if src in updated:
                updated = updated.replace(src, target)
                fixes.append(f"Replaced link target {src} with {target} in {name}")
        if updated is not original:
            files[name] = updated
    return fixes


def kindle_fix_language(files: dict[str, str], language: str) -> list[str]:
    """Ensure the OPF metadata has a Kindle-supported dc:language."""
    container = files.get("META-INF/container.xml")
    if not container:
        return []

    root = ET.fromstring(container)
    ns = {"cnt": "urn:oasis:names:tc:opendocument:xmlns:container"}
    opf_path = None
    for rf in root.findall(".//cnt:rootfile", ns):
        if rf.get("media-type") == "application/oebps-package+xml":
            opf_path = rf.get("full-path")
            break

    if not opf_path or opf_path not in files:
        return []

    opf_content = files[opf_path]
    opf_root = ET.fromstring(opf_content)

    dc_ns = "http://purl.org/dc/elements/1.1/"
    opf_ns = "http://www.idpf.org/2007/opf"
    ET.register_namespace("", opf_ns)
    ET.register_namespace("dc", dc_ns)

    metadata = opf_root.find(f"{{{opf_ns}}}metadata")
    if metadata is None:
        metadata = opf_root.find("metadata")
    if metadata is None:
        return []

    lang_elems = metadata.findall(f"{{{dc_ns}}}language")
    fixes = []

    if not lang_elems:
        lang_elem = ET.SubElement(metadata, f"{{{dc_ns}}}language")
        lang_elem.text = language
        fixes.append(f"Added missing dc:language '{language}'")
    else:
        current = lang_elems[0].text or ""
        base_lang = current.split("-")[0].lower()
        if base_lang not in KINDLE_LANGUAGES:
            lang_elems[0].text = language
            fixes.append(
                f"Replaced unsupported language '{current}' with '{language}'"
            )

    if fixes:
        files[opf_path] = ET.tostring(opf_root, encoding="unicode", xml_declaration=True)

    return fixes


def kindle_fix_stray_images(files: dict[str, str]) -> list[str]:
    """Remove <img> tags that have no src attribute."""
    fixes = []
    stray_img_re = re.compile(r"<img\b(?![^>]*\bsrc\s*=)[^>]*/?\s*>", re.IGNORECASE)
    for name in list(files):
        if _ext(name) not in HTML_EXTENSIONS:
            continue
        original = files[name]
        updated, count = stray_img_re.subn("", original)
        if count:
            files[name] = updated
            fixes.append(f"Removed {count} stray <img> tag(s) from {name}")
    return fixes


def apply_kindle_fixes(epub_path: Path, language: str) -> list[str]:
    """Apply all Kindle fixes to an EPUB file in-place. Returns list of fixes."""
    text_files: dict[str, str] = {}
    binary_files: dict[str, bytes] = {}
    compression_map: dict[str, int] = {}

    with zipfile.ZipFile(epub_path, "r") as zf:
        for info in zf.infolist():
            compression_map[info.filename] = info.compress_type
            if _ext(info.filename) in TEXT_EXTENSIONS or info.filename == "mimetype":
                text_files[info.filename] = zf.read(info.filename).decode("utf-8")
            else:
                binary_files[info.filename] = zf.read(info.filename)

    all_fixes = []
    all_fixes.extend(kindle_fix_body_id_links(text_files))
    all_fixes.extend(kindle_fix_language(text_files, language))
    all_fixes.extend(kindle_fix_stray_images(text_files))
    all_fixes.extend(kindle_fix_encoding(text_files))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        if "mimetype" in text_files:
            zf.writestr("mimetype", text_files["mimetype"], compress_type=zipfile.ZIP_STORED)
        for name, content in text_files.items():
            if name == "mimetype":
                continue
            zf.writestr(name, content.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        for name, data in binary_files.items():
            ct = compression_map.get(name, zipfile.ZIP_DEFLATED)
            zf.writestr(name, data, compress_type=ct)

    epub_path.write_bytes(buf.getvalue())
    return all_fixes


SMTP_PASSWORD_ENV = "KINDLE_SMTP_PASSWORD"
KINDLE_MAX_ATTACHMENT_MB = 200


def load_dotenv(project_dir: Path) -> None:
    """Load KEY=VALUE pairs from .env into os.environ (shell env takes precedence)."""
    env_path = project_dir / ".env"
    if not env_path.exists():
        return
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def validate_kindle_config(config: dict) -> None:
    """Exit with a clear error if Send to Kindle settings are incomplete."""
    missing = []
    if not config["kindle"].get("email"):
        missing.append("kindle.email in config.toml")
    if not config["kindle"].get("sender_email"):
        missing.append("kindle.sender_email in config.toml")
    if not os.environ.get(SMTP_PASSWORD_ENV):
        missing.append(f"{SMTP_PASSWORD_ENV} (in .env file or shell environment)")
    if missing:
        sys.exit(
            "Error: Send to Kindle requires the following:\n"
            + "".join(f"  - {m}\n" for m in missing)
            + "See the README for setup instructions."
        )


def send_to_kindle(epub_path: Path, config: dict) -> None:
    """Email an EPUB file to a Kindle device via SMTP."""
    kindle_email = config["kindle"]["email"]
    sender = config["kindle"]["sender_email"]
    smtp_host = config["kindle"]["smtp_host"]
    smtp_port = config["kindle"]["smtp_port"]
    password = os.environ[SMTP_PASSWORD_ENV]

    size_mb = epub_path.stat().st_size / (1024 * 1024)
    if size_mb > KINDLE_MAX_ATTACHMENT_MB:
        print(
            f"Error: '{epub_path.name}' is {size_mb:.1f} MB, which exceeds "
            f"Amazon's {KINDLE_MAX_ATTACHMENT_MB} MB limit.",
            file=sys.stderr,
        )
        return

    msg = MIMEMultipart()
    msg["From"] = sender
    msg["To"] = kindle_email

    with open(epub_path, "rb") as f:
        part = MIMEBase("application", "epub+zip")
        part.set_payload(f.read())
    encoders.encode_base64(part)
    part.add_header(
        "Content-Disposition", f'attachment; filename="{epub_path.name}"'
    )
    msg.attach(part)

    print(f"Sending '{epub_path.name}' to {kindle_email}...")
    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(msg)
        print(f"Sent to Kindle successfully.")
    except smtplib.SMTPAuthenticationError:
        print(
            "Error: SMTP authentication failed. Check your sender_email and "
            f"{SMTP_PASSWORD_ENV}. Gmail users need an App Password.",
            file=sys.stderr,
        )
    except (smtplib.SMTPException, OSError) as exc:
        print(f"Error: Failed to send to Kindle: {exc}", file=sys.stderr)


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a command and return the result, printing stderr on failure."""
    result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
    return result


def docker_available() -> bool:
    result = run(["docker", "info"])
    return result.returncode == 0


def image_exists() -> bool:
    result = run(["docker", "images", "-q", IMAGE_NAME])
    return result.returncode == 0 and result.stdout.strip() != ""


def build_image(project_dir: Path) -> None:
    dockerfile = project_dir / "Dockerfile"
    if not dockerfile.exists():
        sys.exit(f"Error: Dockerfile not found at {dockerfile}")

    print("Building Docker image (this may take a few minutes on first run)...")
    result = subprocess.run(
        ["docker", "build", "-t", IMAGE_NAME, str(project_dir)],
        text=True,
    )
    if result.returncode != 0:
        sys.exit("Error: Docker image build failed.")
    print("Docker image built successfully.")


def ensure_image(project_dir: Path) -> None:
    if not image_exists():
        build_image(project_dir)


def adept_dir(project_dir: Path) -> Path:
    return project_dir / ADEPT_DIR_NAME


def is_activated(project_dir: Path) -> bool:
    d = adept_dir(project_dir)
    return (d / "device.xml").exists() and (d / "activation.xml").exists()


def activate(project_dir: Path) -> None:
    d = adept_dir(project_dir)
    if d.exists():
        shutil.rmtree(d)

    print("Activating anonymous Adobe device...")
    with tempfile.TemporaryDirectory() as tmpdir:
        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "-v", f"{tmpdir}:/work/out",
                IMAGE_NAME,
                "-c", "adept_activate --anonymous -O /work/out/.adept",
            ],
            text=True,
        )
        if result.returncode != 0:
            sys.exit("Error: Device activation failed.")

        src = Path(tmpdir) / ".adept"
        if not src.exists():
            sys.exit("Error: Activation ran but credential files were not created.")
        shutil.copytree(str(src), str(d))

    print("Device activated successfully. Credentials saved to .adept/")


def fix_only_one(
    epub_path: Path,
    output_dir: Path,
    language: str,
    send_kindle: bool = False,
    config: dict | None = None,
) -> None:
    """Apply Kindle fixes to an existing EPUB file."""
    epub_path = epub_path.resolve()
    if not epub_path.exists():
        print(f"Error: File not found: {epub_path}", file=sys.stderr)
        return
    if epub_path.suffix.lower() != ".epub":
        print(f"Error: Not an EPUB file: {epub_path}", file=sys.stderr)
        return

    book_stem = epub_path.stem
    output_dir.mkdir(parents=True, exist_ok=True)
    dest = output_dir / f"{book_stem}.epub"

    if epub_path != dest:
        shutil.copy2(epub_path, dest)

    print(f"Applying Kindle fixes to '{book_stem}'...")
    fixes = apply_kindle_fixes(dest, language)
    if fixes:
        for fix in fixes:
            print(f"  - {fix}")
    else:
        print("  No Kindle issues found (EPUB repacked anyway).")

    print(f"Saved: {dest}")

    if send_kindle and config:
        send_to_kindle(dest, config)


def convert_one(
    acsm_path: Path,
    output_dir: Path,
    project_dir: Path,
    kindle: bool = False,
    language: str = "en",
    send_kindle: bool = False,
    config: dict | None = None,
) -> None:
    acsm_path = acsm_path.resolve()
    if not acsm_path.exists():
        print(f"Error: File not found: {acsm_path}", file=sys.stderr)
        return
    if acsm_path.suffix.lower() != ".acsm":
        print(f"Error: Not an ACSM file: {acsm_path}", file=sys.stderr)
        return

    book_stem = acsm_path.stem
    d = adept_dir(project_dir)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        shutil.copy2(acsm_path, tmp / acsm_path.name)

        print(f"Downloading DRM-protected EPUB for '{book_stem}'...")
        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "-v", f"{d}:/work/.adept",
                "-v", f"{tmp}:/work/books",
                IMAGE_NAME,
                "-c",
                f"acsmdownloader -D /work/.adept"
                f" -f /work/books/{acsm_path.name}"
                f" -o /work/books/drm.epub",
            ],
            text=True,
        )
        if result.returncode != 0:
            print(f"Error: Download failed for '{book_stem}'.", file=sys.stderr)
            return

        drm_epub = tmp / "drm.epub"
        if not drm_epub.exists():
            drm_candidates = list(tmp.glob("*.epub")) + list(tmp.glob("*.pdf"))
            if drm_candidates:
                drm_epub = drm_candidates[0]
            else:
                print(f"Error: No downloaded file found for '{book_stem}'.", file=sys.stderr)
                return

        print(f"Removing DRM from '{book_stem}'...")
        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "-v", f"{d}:/work/.adept",
                "-v", f"{tmp}:/work/books",
                IMAGE_NAME,
                "-c",
                f"adept_remove -D /work/.adept"
                f" -f /work/books/{drm_epub.name}"
                f" -o /work/books/clean.epub",
            ],
            text=True,
        )
        if result.returncode != 0:
            print(f"Error: DRM removal failed for '{book_stem}'.", file=sys.stderr)
            return

        clean_epub = tmp / "clean.epub"
        if not clean_epub.exists():
            print(f"Error: DRM-free EPUB not produced for '{book_stem}'.", file=sys.stderr)
            return

        output_dir.mkdir(parents=True, exist_ok=True)
        dest = output_dir / f"{book_stem}.epub"
        shutil.move(str(clean_epub), str(dest))

        if kindle:
            print(f"Applying Kindle fixes to '{book_stem}'...")
            fixes = apply_kindle_fixes(dest, language)
            if fixes:
                for fix in fixes:
                    print(f"  - {fix}")
            else:
                print("  No Kindle issues found (EPUB repacked anyway).")

        print(f"Saved: {dest}")

        if send_kindle and config:
            send_to_kindle(dest, config)


def main() -> None:
    project_dir = Path(__file__).resolve().parent
    config = load_config(project_dir)
    load_dotenv(project_dir)

    parser = argparse.ArgumentParser(
        description="Convert ACSM files to DRM-free EPUB files.",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Build Docker image and activate an anonymous Adobe device (run once).",
    )
    parser.add_argument(
        "-o", "--output-dir",
        type=Path,
        default=None,
        help="Directory to save converted EPUB files (default: from config.toml).",
    )
    parser.add_argument(
        "--kindle",
        action="store_true",
        default=None,
        help="Apply Kindle compatibility fixes to the output EPUB.",
    )
    parser.add_argument(
        "--fix-only",
        action="store_true",
        help="Apply Kindle fixes to existing EPUB files (no ACSM conversion).",
    )
    parser.add_argument(
        "--language",
        type=str,
        default=None,
        help="Language code for Kindle metadata fix (default: from config.toml).",
    )
    parser.add_argument(
        "--send-to-kindle",
        action="store_true",
        default=None,
        help="Send the output EPUB to your Kindle via email.",
    )
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="One or more .acsm files to convert.",
    )
    args = parser.parse_args()

    output_dir = args.output_dir
    if output_dir is None:
        cfg_dir = config["output"]["directory"]
        output_dir = Path(cfg_dir) if os.path.isabs(cfg_dir) else project_dir / cfg_dir

    kindle = args.kindle
    if kindle is None:
        kindle = config["device"]["target"] == "kindle"

    language = args.language
    if language is None:
        language = config["device"]["language"]

    send_kindle = args.send_to_kindle
    if send_kindle is None:
        send_kindle = config["kindle"]["send"]

    if send_kindle:
        validate_kindle_config(config)

    if not args.setup and not args.files and not args.fix_only:
        parser.print_help()
        sys.exit(1)

    if args.fix_only:
        if not args.files:
            sys.exit("Error: --fix-only requires one or more .epub files.")
        for epub_file in args.files:
            fix_only_one(
                epub_file, output_dir, language,
                send_kindle=send_kindle, config=config,
            )
        return

    if not docker_available():
        sys.exit(
            "Error: Docker is not available. "
            "Please install Docker and ensure the daemon is running."
        )

    ensure_image(project_dir)

    if args.setup:
        if is_activated(project_dir):
            print("Device is already activated (credentials found in .adept/).")
        else:
            activate(project_dir)
        if not args.files:
            return

    if not is_activated(project_dir):
        print("Device not yet activated. Running first-time setup...")
        activate(project_dir)

    for acsm_file in args.files:
        convert_one(
            acsm_file, output_dir, project_dir,
            kindle=kindle, language=language,
            send_kindle=send_kindle, config=config,
        )


if __name__ == "__main__":
    main()
