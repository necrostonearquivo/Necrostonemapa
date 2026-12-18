"""Exporta os campos públicos para ficheiro temporário; nunca para o repositório.
Só executar com uma integração Notion autorizada para publicação pública.
"""
import os,json,time,urllib.request,urllib.error,re,hashlib,struct
from pathlib import Path
token=os.environ.get("NOTION_TOKEN")
database=os.environ.get("NOTION_DATABASE_ID","")
headers={}
data_source=""

# Só estes campos públicos entram no detalhe. Sem nomes aproximados.
PUBLIC_DETAILS = ("Biografia", "Localização", "N de jazigo", "Visita 360", "3D")
PUBLIC_PHOTO = "Fotografia"

def resolve_data_source():
    # Find the actual API data source ID; connector collection IDs are not API IDs.
    payload=json.dumps({"query":"Arquivo Necrostone","page_size":100}).encode()
    req=urllib.request.Request("https://api.notion.com/v1/search",data=payload,headers=headers,method="POST")
    with urllib.request.urlopen(req,timeout=45) as response:
        found=json.load(response)
    matches=[]
    for item in found.get("results",[]):
        if item.get("object")!="data_source": continue
        title="".join(t.get("plain_text","") for t in item.get("title",[]))
        if title.strip().casefold()=="arquivo necrostone":
            matches.append(item["id"])
    if len(matches)!=1:
        raise SystemExit(f"Encontradas {len(matches)} fontes com o nome Arquivo Necrostone. Verificar acesso ou duplicados.")
    return matches[0]
def query(cursor=None):
    payload={"page_size":100}
    if cursor: payload["start_cursor"]=cursor
    req=urllib.request.Request("https://api.notion.com/v1/data_sources/"+data_source+"/query",data=json.dumps(payload).encode(),headers=headers,method="POST")
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        body=exc.read().decode("utf-8",errors="replace")
        try:
            detail=json.loads(body)
            # Never log tokens or request headers.
            code=detail.get("code","unknown")
            message=detail.get("message","")
            raise SystemExit(f"Notion API HTTP {exc.code} ({code}): {message}")
        except (ValueError,TypeError):
            raise SystemExit(f"Notion API HTTP {exc.code}: resposta inválida")

def plain(prop):
    if not prop:return ""
    kind=prop.get("type","")
    if kind in ("title","rich_text"):return "".join(x.get("plain_text","") for x in prop.get(kind,[]))
    if kind=="date":return (prop.get("date") or {}).get("start") or ""
    return ""
def multi(prop):
    if not prop:return []
    kind=prop.get("type")
    if kind=="multi_select":return [x["name"] for x in prop.get("multi_select",[])]
    if kind=="select":return [prop["select"]["name"]] if prop.get("select") else []
    return []
def photo_items(properties):
    value=properties.get(PUBLIC_PHOTO) or {}
    if value.get("type")=="files":
        for item in value.get("files",[]):
            url=(item.get("file") or item.get("external") or {}).get("url","")
            if url.startswith("https://"): yield url,item.get("name","") or url.split("?")[0].rsplit("/",1)[-1]
    elif value.get("type") in ("url","rich_text"):
        url=value.get("url") if value.get("type")=="url" else plain(value)
        if url and url.startswith("https://"): yield url,""

images_dir=Path("arquivo-prototipo/fotos")
new_images=0

def strip_metadata(content,ext):
    """Remove EXIF/XMP/comentários sem recomprimir. Mantém só a orientação JPEG."""
    # Detetar pelo conteúdo: há fotos com extensão trocada face ao formato real.
    if content[:2]==b"\xff\xd8":ext=".jpg"
    elif content[:8]==b"\x89PNG\r\n\x1a\n":ext=".png"
    elif content[:4]==b"RIFF" and content[8:12]==b"WEBP":ext=".webp"
    try:
        if ext==".jpg" and content[:2]==b"\xff\xd8":
            orient=None;i=2
            while i+4<=len(content) and content[i]==0xFF and content[i+1]!=0xDA:
                marker=content[i+1];length=struct.unpack(">H",content[i+2:i+4])[0]
                seg=content[i+4:i+2+length]
                if marker==0xE1 and seg[:6]==b"Exif\x00\x00":
                    t=seg[6:];endian="<" if t[:2]==b"II" else ">"
                    ifd=struct.unpack(endian+"I",t[4:8])[0]
                    for k in range(struct.unpack(endian+"H",t[ifd:ifd+2])[0]):
                        e=t[ifd+2+k*12:ifd+14+k*12]
                        if struct.unpack(endian+"H",e[:2])[0]==0x0112:
                            orient=struct.unpack(endian+"H",e[8:10])[0]
                i+=2+length
            out=bytearray(b"\xff\xd8")
            if orient and orient!=1:
                tiff=b"II*\x00\x08\x00\x00\x00"+struct.pack("<H",1)+struct.pack("<HHIHH",0x0112,3,1,orient,0)+struct.pack("<I",0)
                payload=b"Exif\x00\x00"+tiff
                out+=b"\xff\xe1"+struct.pack(">H",len(payload)+2)+payload
            i=2
            while i+2<=len(content):
                if content[i]!=0xFF or content[i+1]==0xDA:
                    out+=content[i:];break
                marker=content[i+1]
                if marker in (0xD8,0x01) or 0xD0<=marker<=0xD7:
                    out+=content[i:i+2];i+=2;continue
                length=struct.unpack(">H",content[i+2:i+4])[0]
                if marker not in (0xE1,0xED,0xFE):out+=content[i:i+2+length]
                i+=2+length
            return bytes(out)
        if ext==".png" and content[:8]==b"\x89PNG\r\n\x1a\n":
            out=bytearray(content[:8]);i=8
            while i+8<=len(content):
                length=struct.unpack(">I",content[i:i+4])[0];typ=content[i+4:i+8]
                if typ not in (b"eXIf",b"tEXt",b"zTXt",b"iTXt",b"tIME"):
                    out+=content[i:i+12+length]
                i+=12+length
                if typ==b"IEND":break
            return bytes(out)
        if ext==".webp" and content[:4]==b"RIFF" and content[8:12]==b"WEBP":
            chunks=[];i=12
            while i+8<=len(content):
                typ=content[i:i+4];length=struct.unpack("<I",content[i+4:i+8])[0]
                chunk=bytearray(content[i:i+8+length+(length%2)])
                if typ not in (b"EXIF",b"XMP "):
                    if typ==b"VP8X" and len(chunk)>8:chunk[8]&=~0x0C
                    chunks.append(bytes(chunk))
                i+=8+length+(length%2)
            body=b"WEBP"+b"".join(chunks)
            return b"RIFF"+struct.pack("<I",len(body))+body
    except Exception:
        return content
    return content

def remove_orphan_photos(rows):
    """Apaga fotos que nenhuma ficha referencia. Só com exportação plausível."""
    if len(rows)<1000 or not images_dir.exists():return 0
    referenced={Path(ref).name for row in rows for ref in row.get("fotos",[])
                if ref.startswith("fotos/")}
    removed=0
    for path in images_dir.iterdir():
        if path.is_file() and path.suffix.lower() in (".jpg",".png",".webp",".gif") \
                and path.name not in referenced:
            path.unlink();removed+=1
    return removed
def download_image(url,dest_stem):
    """Descarrega uma imagem para dest_stem+extensão; devolve o Path ou None."""
    try:
        request=urllib.request.Request(url,headers={"User-Agent":"NecrostoneArchiveSync/1.0"})
        with urllib.request.urlopen(request,timeout=20) as response:
            typ=response.headers.get("Content-Type","").split(";")[0].lower()
            ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif"}.get(typ)
            if not ext:return None
            content=response.read(3_000_001)
            if len(content)>3_000_000:return None
        dest=dest_stem.with_suffix(ext)
        dest.write_bytes(strip_metadata(content,ext))
        return dest
    except (OSError,urllib.error.URLError,TimeoutError):
        return None

def store_photos(page,properties):
    global new_images
    images_dir.mkdir(parents=True,exist_ok=True)
    candidates=list(photo_items(properties))
    if not candidates:return []
    # Nome opaco: hash do ID interno, nunca o próprio ID.
    stem=hashlib.sha256(re.sub(r"[^a-f0-9]","",page["id"].lower()).encode()).hexdigest()[:32]
    result=[]
    for i,(url,name) in enumerate(candidates):
        # Brasões de Sintra (SIN-*.jpg): a mesma imagem serve milhares de
        # fichas. Ficheiro partilhado único, sem reutilizar o placeholder
        # antigo da ficha nem contar para o limite de fotografias novas.
        if re.fullmatch(r"SIN-\d+\.(jpg|jpeg|png)",name or "",re.I):
            shared=images_dir/("brasao-"+name.lower())
            if not shared.exists():
                got=download_image(url,shared.with_suffix(""))
                if got is None:continue
                shared=got
            result.append("fotos/"+shared.name)
            continue
        base=stem if i==0 else stem+"-"+str(i+1)
        existing=None
        for ext in (".jpg",".png",".webp",".gif"):
            path=images_dir/(base+ext)
            if path.exists():
                existing=path
                break
        if existing:
            result.append("fotos/"+existing.name)
            continue
        if new_images>=250:continue
        try:
            request=urllib.request.Request(url,headers={"User-Agent":"NecrostoneArchiveSync/1.0"})
            with urllib.request.urlopen(request,timeout=20) as response:
                typ=response.headers.get("Content-Type","").split(";")[0].lower()
                ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif"}.get(typ)
                if not ext:continue
                content=response.read(3_000_001)
                if len(content)>3_000_000:continue
            (images_dir/(base+ext)).write_bytes(strip_metadata(content,ext))
            new_images+=1
            result.append("fotos/"+base+ext)
        except (OSError,urllib.error.URLError,TimeoutError):
            continue
    return result

def public_value(prop):
    kind=prop.get("type","")
    if kind in ("title","rich_text","date"):return plain(prop)
    if kind in ("select","multi_select"):return ", ".join(multi(prop))
    if kind=="number":return str(prop.get("number")) if prop.get("number") is not None else ""
    if kind=="url":return prop.get("url") or ""
    return ""

def details(properties):
    output={}
    for label in PUBLIC_DETAILS:
        # Os campos históricos podem ter um espaço final no nome no Notion.
        prop=properties.get(label) or properties.get(label+" ") or {}
        value=public_value(prop)
        if value:output[label]=value
    return output

def project_page(page):
    if page.get("archived") or page.get("in_trash"):return None
    p=page.get("properties",{})
    name=plain(p.get("Nome"))
    if not name:return None
    photos=store_photos(page,p)
    return {"id":hashlib.sha256(re.sub(r"[^a-f0-9]","",page["id"].lower()).encode()).hexdigest()[:32],
            "nome":name,"areas":multi(p.get("Área ")),"cemiterios":multi(p.get("Cemitério ")),
            "rotas":multi(p.get("Rota temática") or p.get("Rota temática ")),"nascimento":plain(p.get("Data de nascimento ")),
            "morte":plain(p.get("Data de morte")),"foto":photos[0] if photos else "",
            "fotos":photos,"detalhes":details(p)}

def main():
    global data_source, headers, new_images
    if not token:
        raise SystemExit("Configurar o secret NOTION_TOKEN no GitHub.")
    headers={"Authorization":"Bearer "+token,"Notion-Version":"2025-09-03","Content-Type":"application/json"}
    data_source=database or resolve_data_source()
    new_images=0
    rows=[];cursor=None
    while True:
        batch=query(cursor)
        for page in batch.get("results",[]):
            row=project_page(page)
            if row is not None:rows.append(row)
        if not batch.get("has_more"):break
        cursor=batch.get("next_cursor")
        time.sleep(.35)
    path=Path(os.environ.get("ARQUIVO_EXPORT_PATH","/tmp/dados-publicos.json"))
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(rows,ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
    temp.replace(path)
    removed=remove_orphan_photos(rows)
    print("Exportados",len(rows),"registos; com referência de fotografia:",
          sum(bool(r["foto"]) for r in rows),"; novas fotografias:",new_images,
          "; fotografias órfãs apagadas:",removed)

if __name__=="__main__":
    main()
