import os
import hashlib
import argparse
import shutil
from collections import defaultdict
from pathlib import Path

def hash_file(filepath):
    hasher = hashlib.sha256()
    try:
        with open(filepath, 'rb') as f:
            while chunk := f.read(8192):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return None

def find_duplicates(root_dir, extension=None, action='report', quarantine_dir=None):
    print(f"[*] Scanning {root_dir} for duplicates (Filter: {extension if extension else 'All files'})...")
    hashes = defaultdict(list)
    
    total_files = 0
    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            if extension and not filename.endswith(extension):
                continue
                
            filepath = os.path.join(dirpath, filename)
            file_hash = hash_file(filepath)
            
            if file_hash:
                hashes[file_hash].append(filepath)
                total_files += 1
                
    duplicates = {h: paths for h, paths in hashes.items() if len(paths) > 1}
    
    print(f"[*] Scanned {total_files} files.")
    
    if not duplicates:
        print("[*] No duplicates found.")
        return

    print(f"\n[!] Found {len(duplicates)} sets of duplicate files.")
    
    if action == 'report':
        for h, paths in duplicates.items():
            print(f"\nHash: {h}")
            for p in paths:
                print(f"  - {p}")
    elif action == 'quarantine':
        if not quarantine_dir:
            print("[!] Error: Quarantine directory must be provided for quarantine action.")
            return
            
        quarantine_path = Path(quarantine_dir)
        quarantine_path.mkdir(parents=True, exist_ok=True)
        
        moved_count = 0
        for h, paths in duplicates.items():
            paths.sort(key=len)
            authoritative = paths[0]
            to_move = paths[1:]
            
            print(f"\n[+] Retaining authoritative copy: {authoritative}")
            for p in to_move:
                src = Path(p)
                try:
                    rel_path = src.relative_to(Path(root_dir))
                except ValueError:
                    rel_path = src.name
                    
                dest = quarantine_path / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                
                try:
                    shutil.move(str(src), str(dest))
                    print(f"  [-] Quarantined: {src} -> {dest}")
                    moved_count += 1
                except Exception as e:
                    print(f"  [!] Failed to move {src}: {e}")
                    
        print(f"\n[*] Quarantine complete. Moved {moved_count} duplicate files to {quarantine_dir}.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find and manage duplicate files recursively.")
    parser.add_argument("--dir", default=".", help="Directory to scan (default: the current folder)")
    parser.add_argument("--ext", default=".md", help="File extension to filter by (default: .md)")
    parser.add_argument("--action", choices=['report', 'quarantine'], default='report', help="Action to take on duplicates (default: report)")
    parser.add_argument("--quarantine-dir", default="quarantine", help="Directory to store quarantined duplicates")
    args = parser.parse_args()
    
    find_duplicates(args.dir, args.ext, args.action, args.quarantine_dir)
