"""Roda todos os testes (sem rede e sem o jogo) e diz quais falharam.

    .\\.venv\\Scripts\\python tests\\rodar_todos.py
"""
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
failed = []
for test in sorted(here.glob("test_*.py")):
    r = subprocess.run([sys.executable, str(test)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(("ok    " if r.returncode == 0 else "FALHOU") + f"  {test.name}")
    if r.returncode:
        failed.append(test.name)
        print("\n".join("        " + line for line in (r.stdout + r.stderr).strip().splitlines()[-15:]))
print(f"\n{len(failed)} falharam" if failed else "\nTodos os testes passaram.")
sys.exit(1 if failed else 0)
