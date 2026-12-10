# -*- coding: utf-8 -*-
"""Sobe esta pasta inteira para o seu repositorio do GitHub (sem precisar de git).
Uso:  python publicar.py
Pede o nome do repositorio (usuario/nome) e o token (so existe nesta janela; nao e guardado).
O token precisa de: Contents (leitura e escrita), Workflows (escrita) e Metadata (leitura) NESTE repositorio."""
import base64
import getpass
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
IGNORAR = {"publicar.py", ".gradle", "build", "__pycache__", "sessao.json", "logs", "local.properties"}


def api(token, metodo, caminho, corpo=None):
    req = urllib.request.Request("https://api.github.com" + caminho, method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "publicar-vale"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise SystemExit(f"GitHub respondeu {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}")


def main():
    repo = input("Repositório (usuario/nome, já criado no site do GitHub): ").strip()
    token = getpass.getpass("Token (não aparece enquanto você cola): ").strip()
    if "/" not in repo or not token:
        sys.exit("Informe usuario/nome e o token.")
    info = api(token, "GET", f"/repos/{repo}")
    if not info:
        sys.exit("Não achei esse repositório (ou o token não enxerga ele).")
    branch = info.get("default_branch", "main")
    arquivos = [p for p in RAIZ.rglob("*") if p.is_file() and not (set(p.relative_to(RAIZ).parts) & IGNORAR)
                and not p.name.endswith(".apk")]
    print(f"{len(arquivos)} arquivos para enviar a {repo} ({branch})")
    for p in sorted(arquivos):
        rel = p.relative_to(RAIZ).as_posix()
        url = f"/repos/{repo}/contents/{urllib.parse.quote(rel)}"
        atual = api(token, "GET", url + "?ref=" + branch)
        corpo = {"message": "enviado pelo publicar.py", "branch": branch,
                 "content": base64.b64encode(p.read_bytes()).decode()}
        if atual and isinstance(atual, dict) and atual.get("sha"):
            corpo["sha"] = atual["sha"]
        api(token, "PUT", url, corpo)
        print("  ✔", rel)
    print("Pronto. Agora crie os segredos (veja o LEIA-ME.md) e confira a aba Actions.")


if __name__ == "__main__":
    main()
