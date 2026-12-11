import os, sys, json, glob, argparse

def validate_json_dir(directory):
    failed = False
    for root, _, files in os.walk(directory):
        if '.git' in root or '.gemini' in root or 'node_modules' in root:
            continue
        for file in files:
            if file.endswith('.json'):
                path = os.path.join(root, file)
                try:
                    # Try UTF-8 with BOM support first (handles both w/ and w/o BOM)
                    with open(path, 'r', encoding='utf-8-sig') as f:
                        json.load(f)
                except UnicodeDecodeError:
                    try:
                        # Fallback for Windows UTF-16 LE (often used by PowerShell)
                        with open(path, 'r', encoding='utf-16') as f:
                            json.load(f)
                    except Exception as e:
                        print(f"[JSON ERROR] {path}\n  -> {e}")
                        failed = True
                except Exception as e:
                    print(f"[JSON ERROR] {path}\n  -> {e}")
                    failed = True
    return failed

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dir")
    args = parser.parse_args()
    if validate_json_dir(args.dir):
        sys.exit(1)
    sys.exit(0)

