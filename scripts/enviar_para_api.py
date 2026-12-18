"""Envia os registos públicos para a API fechada (Cloudflare Worker + D1).

Corre no GitHub Actions depois da exportação do Notion, em vez de escrever
dados-publicos.json no repositório. Variáveis de ambiente (secrets):
  NECROSTONE_API_URL   ex.: https://necrostone-arquivo.<conta>.workers.dev
  NECROSTONE_SYNC_SECRET
Lê o JSON exportado (caminho como argumento) só como ficheiro temporário do
runner; nada é publicado. O id de cada registo é o hash opaco já usado nas
fotografias, ou hash do nome+datas quando não há foto.
"""
import hashlib, http.client, json, os, sys, time, urllib.error, urllib.request

API = os.environ["NECROSTONE_API_URL"].rstrip("/")
SECRET = os.environ["NECROSTONE_SYNC_SECRET"]

def registo_id(r):
    # ID opaco da ficha vindo da exportação. Nunca derivar de fotografia
    # partilhada (brasões SIN): milhares de fichas têm a mesma imagem e
    # colidiam na chave primária, apagando-se umas às outras.
    if r.get("id"):
        return r["id"]
    foto = r.get("foto") or ""
    if foto.startswith("fotos/") and not foto.split("/")[-1].startswith("brasao-"):
        return foto.split("/")[-1].rsplit(".", 1)[0]
    base = "|".join([r.get("nome", ""), r.get("nascimento", ""), r.get("morte", "")])
    return hashlib.sha256(base.encode()).hexdigest()[:32]

def enviar(lote, inicio=False, fim=False, total=None):
    corpo = {"registos": lote, "inicio": inicio, "fim": fim, "total": total}
    req = urllib.request.Request(
        API + "/api/sincronizar",
        data=json.dumps(corpo).encode(),
        headers={"Authorization": "Bearer " + SECRET, "Content-Type": "application/json", "User-Agent": "NecrostoneSync/1.0"},
        method="POST")
    for tentativa in range(8):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                print(resp.read().decode(), flush=True)
                return
        except (urllib.error.URLError, http.client.RemoteDisconnected, ConnectionError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code not in (408, 429, 500, 502, 503, 504):
                raise
            if tentativa == 7:
                raise
            espera = min(30, 2 ** tentativa)
            print(f"  retry {tentativa+1} após {type(e).__name__}, espera {espera}s", flush=True)
            time.sleep(espera)

def main():
    rows = json.load(open(sys.argv[1], encoding="utf-8"))
    if len(rows) < 1000:
        raise SystemExit(f"Exportação implausível: {len(rows)} registos. Nada enviado.")
    for r in rows:
        r["id"] = registo_id(r)
    lotes = [rows[i:i + 100] for i in range(0, len(rows), 100)]
    for i, lote in enumerate(lotes):
        enviar(lote, inicio=(i == 0), fim=(i == len(lotes) - 1), total=len(rows))
    print(f"Enviados {len(rows)} registos em {len(lotes)} lotes.")

if __name__ == "__main__":
    main()
