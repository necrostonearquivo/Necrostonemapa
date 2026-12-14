"""Limpeza do histórico (uso único): copia o estado atual do repositório
público Necrostonemapa para o repositório novo, sem histórico e sem a base
descarregável. Corre dentro do GitHub Actions, no repositório novo.
Falha fechado: se qualquer verificação falhar, não escreve commit nenhum.

Uso: python scripts/limpeza_historico.py <pasta-do-clone-atual>
"""
import re
import shutil
import sys
from pathlib import Path

ORIGEM = Path(sys.argv[1]).resolve()
DESTINO = Path.cwd()

# Ficheiros que já podem existir no repositório novo antes da limpeza:
# só os dois ficheiros de migração colados pela interface web.
PERMITIDOS = {
    ".github/workflows/limpeza-historico.yml",
    "scripts/limpeza_historico.py",
    "README.md",
    "scripts/test_sync_arquivo.py",
}
# Nunca copiar, mesmo que existam na origem:
EXCLUIR = {
    "arquivo-prototipo/dados-publicos.json",  # a base descarregável
    "arquivo-prototipo/index.html",           # app antiga
    "dados-publicos.json",
}
# O token do Actions não pode criar/alterar workflows: o workflow de
# sincronização é colado depois, pela interface web.
EXCLUIR_PREFIXOS = (".github/workflows/",)
# Termos que nunca podem aparecer no repositório novo (campos internos).
PROIBIDO = ("app.notion.com", "notion.so", "notionUrl", "notionPageId",
            "Estado de verificação", "Informação extra")
# Padrões de segredo literal (referências secrets.* são permitidas).
SEGREDOS = (re.compile(r"ntn_[A-Za-z0-9]{20,}"),
            re.compile(r"secret_[A-Za-z0-9]{20,}"),
            re.compile(r"ghp_[A-Za-z0-9]{20,}"),
            re.compile(r"github_pat_[A-Za-z0-9_]{20,}"))


def falhar(msg):
    raise SystemExit("LIMPEZA ABORTADA: " + msg)


def main():
    existentes = {str(p.relative_to(DESTINO)) for p in DESTINO.rglob("*")
                  if p.is_file() and ".git" not in p.parts
                  and "__pycache__" not in p.parts}
    if not existentes <= PERMITIDOS:
        falhar(f"destino não está vazio: {sorted(existentes - PERMITIDOS)}")
    for obrigatorio in PERMITIDOS - {"README.md"}:
        if obrigatorio not in existentes:
            falhar(f"falta colar antes: {obrigatorio}")
    if not (ORIGEM / "index.html").is_file():
        falhar("origem sem index.html — clone errado?")
    if (ORIGEM / "arquivo-prototipo/dados-publicos.json").exists():
        falhar("a origem ainda tem dados-publicos.json; apagar lá primeiro")

    copiados = 0
    for caminho in sorted(ORIGEM.rglob("*")):
        if not caminho.is_file() or ".git" in caminho.parts:
            continue
        rel = str(caminho.relative_to(ORIGEM))
        if rel in EXCLUIR or rel.startswith(EXCLUIR_PREFIXOS):
            continue
        if caminho.name == "dados-publicos.json":
            falhar(f"JSON da base encontrado fora do sítio esperado: {rel}")
        destino = DESTINO / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(caminho, destino)
        copiados += 1
    if copiados < 1000:
        falhar(f"só {copiados} ficheiros copiados — origem incompleta?")

    # Verificação final antes de qualquer commit.
    fotos = list((DESTINO / "arquivo-prototipo/fotos").glob("*"))
    if len(fotos) < 1000:
        falhar(f"só {len(fotos)} fotografias — cópia incompleta?")
    for caminho in DESTINO.rglob("*"):
        if not caminho.is_file() or ".git" in caminho.parts:
            continue
        rel = str(caminho.relative_to(DESTINO))
        if rel in PERMITIDOS:
            continue  # contém os termos proibidos como lista de verificação
        if caminho.name == "dados-publicos.json":
            falhar(f"base descarregável no destino: {rel}")
        if caminho.suffix.lower() in (".html", ".json", ".md", ".py",
                                       ".yml", ".txt", ".xml", ".css", ".js"):
            texto = caminho.read_text(encoding="utf-8", errors="replace")
            for termo in PROIBIDO:
                if termo in texto:
                    falhar(f"{termo} ainda aparece em {rel}")
            for padrao in SEGREDOS:
                if padrao.search(texto):
                    falhar(f"possível segredo literal em {rel}")
    print(f"OK: {copiados} ficheiros copiados, {len(fotos)} fotografias, "
          "zero base descarregável, zero segredos literais.")


if __name__ == "__main__":
    main()
