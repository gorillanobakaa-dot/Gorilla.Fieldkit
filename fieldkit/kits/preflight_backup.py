import argparse
import os
import sys
import time
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description="Preflight Backup Check")
    parser.add_argument("--target", required=True, help="Target directory or file to check")
    args = parser.parse_args()

    target_path = Path(args.target).resolve()
    if not target_path.exists():
        print(f"[!] Preflight Error: Target {target_path} does not exist.")
        sys.exit(1)

    parent_dir = target_path.parent
    target_name = target_path.name
    
    # Common backup extensions
    backup_exts = ['.bak', '.zip', '.7z', '.tar.gz', '.rar']
    
    # Search parent dir and Downloads
    search_dirs = [parent_dir, Path.home() / "Downloads"]
    
    valid_backup_found = False
    now = time.time()
    max_age_seconds = 24 * 60 * 60

    print(f"[*] Preflight Check: Searching for backups of '{target_name}' within the last 24 hours...")

    for d in search_dirs:
        if not d.exists():
            continue
        for f in d.iterdir():
            if f.is_file() and any(f.name.endswith(ext) for ext in backup_exts) and target_name in f.name:
                file_age = now - f.stat().st_mtime
                if file_age <= max_age_seconds:
                    valid_backup_found = True
                    print(f"[+] VALID BACKUP FOUND: {f.name} (Age: {file_age/3600:.1f} hours)")
                    break
        if valid_backup_found:
            break
    
    if not valid_backup_found:
        print(f"\n[!!!] FATAL SECURITY HALT [!!!]")
        print(f"No valid backup for '{target_name}' found in the last 24 hours.")
        print(f"Automated destructive actions are BLOCKED.")
        sys.exit(1)

    print("[*] Preflight cleared. Proceeding.")
    sys.exit(0)

if __name__ == "__main__":
    main()
