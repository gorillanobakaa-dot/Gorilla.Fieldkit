from fieldkit import asking
import argparse
import os
import sys
import shutil
import difflib

CRITICAL_KEYWORDS = ["FTS5", "sqlite3", "fallback"]

def check_critical_logic(original_lines, proposed_lines):
    missing_keywords = []
    orig_text = "".join(original_lines).lower()
    prop_text = "".join(proposed_lines).lower()
    
    for kw in CRITICAL_KEYWORDS:
        if kw.lower() in orig_text and kw.lower() not in prop_text:
            missing_keywords.append(kw)
    return missing_keywords

def main():
    parser = argparse.ArgumentParser(description="Blast Radius Validator")
    parser.add_argument("--original", required=True, help="Original file path")
    parser.add_argument("--proposed", required=True, help="Proposed modified file path")
    args = parser.parse_args()

    if not os.path.exists(args.original):
        print(f"[!] Error: Original file {args.original} not found.")
        sys.exit(1)
    if not os.path.exists(args.proposed):
        print(f"[!] Error: Proposed file {args.proposed} not found.")
        sys.exit(1)

    with open(args.original, 'r', encoding='utf-8', errors='ignore') as f:
        orig_lines = f.readlines()
    with open(args.proposed, 'r', encoding='utf-8', errors='ignore') as f:
        prop_lines = f.readlines()

    total_orig_lines = len(orig_lines)
    if total_orig_lines == 0:
        total_orig_lines = 1 

    diff = list(difflib.ndiff(orig_lines, prop_lines))
    deletions = sum(1 for line in diff if line.startswith('- ') and not line.isspace())
    
    deletion_ratio = deletions / total_orig_lines
    
    missing_critical = check_critical_logic(orig_lines, prop_lines)

    violation = False
    print("========================================")
    print("         BLAST RADIUS REPORT            ")
    print("========================================")
    print(f"Original Lines: {len(orig_lines)}")
    print(f"Proposed Lines: {len(prop_lines)}")
    print(f"Lines Deleted:  {deletions} ({deletion_ratio*100:.1f}%)")

    if deletion_ratio > 0.02:
        print(f"[!] RULE 1 VIOLATION: Deletion exceeds 2% threshold.")
        violation = True
    
    if missing_critical:
        print(f"[!] RULE 2 VIOLATION: Critical logic keywords removed: {missing_critical}")
        violation = True

    print("========================================\n")

    if violation:
        print(">>> SAFETY TRIPWIRE CROSSED <<<")
        print("Automated execution blocked. Human override required.")
        sys.stdout.flush()
        try:
            resp = asking.question(f"Do you want to overwrite {args.original}? Type YES to force: ")
            if not resp:
                raise EOFError
        except EOFError:
            print("\n[!] Non-interactive mode detected. Denying overwrite.")
            sys.exit(1)

        if resp.strip() != "YES":
            print("[*] Overwrite aborted.")
            sys.exit(1)
        print("[!] Human override accepted.")
    else:
        print("[+] No safety tripwires crossed. Modification is safe.")

    print(f"[*] Overwriting {args.original} with proposed changes...")
    try:                                               # the kit also runs as one file: the journal is optional there
        from fieldkit.method import undo
        rec = undo.record("setting", [args.original], what="of the replaced file")
    except ImportError:
        import contextlib
        rec = contextlib.nullcontext()
    with rec:
        shutil.copy2(args.proposed, args.original)
    print("[+] Success.")

if __name__ == "__main__":
    main()
