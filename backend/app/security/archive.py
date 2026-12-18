import io
from pathlib import PurePosixPath
from typing import List, Tuple
import zipfile

from app.analyzers.base import SUPPORTED_EXTENSIONS, validate_text_payload
from app.core.config import settings


def extract_safe_zip_sources(
    zip_bytes: bytes,
    max_zip_bytes: int = settings.MAX_ZIP_SIZE_BYTES,
    max_file_bytes: int = settings.MAX_FILE_SIZE_BYTES,
    max_files: int = settings.MAX_PROJECT_FILES,
    max_total_uncompressed: int = 10 * 1024 * 1024,
) -> Tuple[List[Tuple[str, str, str]], List[str]]:
    """
    Safely inspect and read supported source files from an uploaded ZIP archive in memory.
    Prevents Zip-Slip path traversal, oversized decompression bombs, symlinks, and execution.
    Returns: ([(rel_path, code_text, language)], [skipped_notes])
    """
    if len(zip_bytes) == 0:
        raise ValueError("Uploaded ZIP archive is empty.")
    if len(zip_bytes) > max_zip_bytes:
        raise ValueError(f"ZIP archive exceeds the {max_zip_bytes // (1024 * 1024)} MB upload limit.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid ZIP archive.") from exc

    extracted: List[Tuple[str, str, str]] = []
    skipped: List[str] = []
    total_uncompressed = 0

    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue

            raw_name = info.filename.replace("\\", "/")
            posix_path = PurePosixPath(raw_name)

            # Zip-Slip & path traversal protection
            if (
                "\x00" in info.filename
                or posix_path.is_absolute()
                or ".." in posix_path.parts
                or ":" in raw_name
                or raw_name.startswith("/")
            ):
                raise ValueError(f"Unsafe archive entry path rejected: '{info.filename}'")

            # Reject Unix symlinks (external_attr mode 0120000)
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == 0o120000:
                skipped.append(f"Skipped symlink: {raw_name}")
                continue

            # Skip common vendored / build directories
            ignored_dirs = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build"}
            if any(part in ignored_dirs for part in posix_path.parts):
                continue

            ext = posix_path.suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                skipped.append(f"Skipped unsupported file: {raw_name}")
                continue

            if len(extracted) >= max_files:
                skipped.append(f"File limit ({max_files}) reached; skipped {raw_name}")
                continue

            if info.file_size > max_file_bytes:
                skipped.append(f"Skipped oversized file ({info.file_size} bytes): {raw_name}")
                continue

            total_uncompressed += info.file_size
            if total_uncompressed > max_total_uncompressed:
                raise ValueError("Archive uncompressed size exceeds safety threshold (10 MB).")

            data = zf.read(info)
            try:
                text, lang = validate_text_payload(data, posix_path.name, max_file_bytes)
            except ValueError as exc:
                skipped.append(f"Skipped {raw_name}: {exc}")
                continue

            extracted.append((raw_name, text, lang))

    if not extracted:
        raise ValueError("No valid supported source files were found inside the ZIP archive.")

    return extracted, skipped
