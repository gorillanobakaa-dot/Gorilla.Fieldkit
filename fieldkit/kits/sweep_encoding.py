import os
import glob
import sys
import argparse

def sweep(directory, fix=False):
    replacements = {
        'â€”': '-', '—': '-', 'â€“': '-', '–': '-',
        'â€™': "'", '’': "'", 'â€˜': "'", '‘': "'",
        'â€œ': '"', '“': '"', 'â€': '"', '”': '"',
        'â€¦': '...', '…': '...'
    }
    
    count = 0
    found_issues = False
    
    for ext in ['*.md', '*.txt', '*.json', '*.ps1']:
        for filepath in glob.glob(os.path.join(directory, '**', ext), recursive=True):
            if '.git' in filepath or '.gemini' in filepath:
                continue
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    content = f.read()
            except:
                continue
                
            new_content = content
            for bad, good in replacements.items():
                if bad in new_content:
                    found_issues = True
                    new_content = new_content.replace(bad, good)
                
            if fix and new_content != content:
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(new_content)
                count += 1
                print(f"Fixed: {filepath}")
            elif not fix and new_content != content:
                print(f"Mojibake detected in: {filepath}")
                
    if fix:
        print(f"\nFixed encoding in {count} files.")
    return found_issues

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Sweep directory for Mojibake encoding artifacts.")
    parser.add_argument('directory', help="Target directory to scan")
    parser.add_argument('--fix', action='store_true', help="Apply fixes and enforce UTF-8")
    args = parser.parse_args()
    
    issues = sweep(args.directory, args.fix)
    if issues and not args.fix:
        sys.exit(1)
    sys.exit(0)
