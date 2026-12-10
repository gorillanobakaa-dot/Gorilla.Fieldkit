import os, sys, subprocess, argparse

def validate_pwsh_dir(directory):
    failed = False
    for root, _, files in os.walk(directory):
        if '.git' in root or '.gemini' in root:
            continue
        for file in files:
            if file.endswith('.ps1'):
                path = os.path.join(root, file)
                # Use native AST parsing, do not execute
                ps_cmd = "$errors = $null; [System.Management.Automation.Language.Parser]::ParseFile('{path}', [ref]$null, [ref]$errors); if ($errors) { $errors | ForEach-Object { $_.Message }; exit 1 } else { exit 0 }".replace("{path}", path)
                
                result = subprocess.run(['powershell', '-NoProfile', '-Command', ps_cmd], capture_output=True, text=True)
                if result.returncode != 0:
                    print(f"[PWSH SYNTAX ERROR] {path}\n{result.stdout.strip()}")
                    failed = True
    return failed

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dir")
    args = parser.parse_args()
    if validate_pwsh_dir(args.dir):
        sys.exit(1)
    sys.exit(0)
