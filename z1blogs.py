"""Rotas privadas. Montar somente atrás da autenticação do Z1 Prospect."""
import hashlib
import html
import json
import os
import re
import secrets
import sqlite3
import threading
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urlencode
from urllib.request import Request as HTTPRequest, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/blogs")
BASE = "https://z1-prospect-ia.onrender.com"
G = "https://www.googleapis.com/blogger/v3"
W = "https://public-api.wordpress.com"
TOKEN = "https://oauth2.googleapis.com/token"
HEAD = {"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
        "Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}
sites = {"pop":"259896146","perfumaria":"259515981"}

def env(key):
    v = os.environ.get("Z1_"+key, "").strip()
    if not v:
        raise HTTPException(503, "Configure Z1_"+key+" no Render")
    return v

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def api(url, form=None, token=None, data=None):
    headers = {"Accept":"application/json"}
    body = None
    if form:
        body = urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if data:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer "+token
    try:
        with build_opener(NoRedirect()).open(HTTPRequest(url, body, headers), timeout=20) as r:
            return json.load(r)
    except HTTPError as e:
        # Only expose known OAuth error identifiers, never upstream descriptions,
        # request bodies, authorization codes, credentials or tokens.
        if url == TOKEN:
            try:
                payload = json.loads(e.read(8192))
                error = payload.get("error") if isinstance(payload, dict) else None
            except (ValueError, OSError):
                error = None
            messages = {
                "invalid_client": "Google OAuth: invalid_client — confira se a chave secreta ativa pertence ao ID deste cliente.",
                "deleted_client": "Google OAuth: deleted_client — cliente OAuth excluído.",
                "invalid_grant": "Google OAuth: invalid_grant — reinicie a autorização pelo painel.",
                "redirect_uri_mismatch": "Google OAuth: redirect_uri_mismatch — confira a URI de retorno cadastrada.",
                "unauthorized_client": "Google OAuth: unauthorized_client — confira o tipo e as permissões do cliente.",
                "invalid_request": "Google OAuth: invalid_request — solicitação de token inválida.",
                "access_denied": "Google OAuth: access_denied — autorização não concedida.",
                "unsupported_grant_type": "Google OAuth: unsupported_grant_type — tipo de autorização não aceito.",
            }
            if isinstance(error, str) and error in messages:
                raise HTTPException(502, messages[error]) from None
            raise HTTPException(502, f"Google OAuth: falha na troca de token (HTTP {e.code}).") from None
        raise HTTPException(502, f"Provedor retornou HTTP {e.code}") from None
    except (ValueError, OSError):
        raise HTTPException(502, "Resposta incerta. Confira o painel do provedor.") from None

def page(body):
    return HTMLResponse('<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Z1 Blogger Automação</title><h1>Z1 Blogger Automação</h1>'+body+'</html>',headers=HEAD)

@router.get("")
def panel():
    links = [("google","Google Blogger"),("pop","WordPress Pop"),("perfumaria","WordPress Perfumaria")]
    return page(''.join(f'<p><a href="/blogs/connect/{k}">Autorizar {name}</a></p>' for k,name in links)
        +'<p><a href="/blogs/status">Verificar conexões sem publicar</a></p>'
        +'<p><a href="/blogs/discover">Listar blogs do Blogger</a></p>'
        +'<h2>Universo Pop Z1</h2><form action="/blogs/importar" method="get">'
        +'<label>ID do artigo do WordPress <input type="number" min="1" required name="post_id"></label> '
        +'<button>Conferir artigo</button></form><p>A cópia é criada como rascunho no Blogger. O original é preservado.</p>'
        +'<p>Envio autenticado por POST /blogs/posts. O padrão é rascunho.</p>'
        +'<p><a href="/blogs/pop/publicar">Publicar artigos já revisados do WordPress no Blogger Pop</a></p>')

def client(key):
    return "GOOGLE" if key=="google" else "WP"

@router.get("/connect/{key}")
def connect(key: Literal["google","pop","perfumaria"]):
    prefix = client(key)
    env(prefix+"_CLIENT_SECRET")
    nonce = secrets.token_urlsafe(32)
    args = dict(client_id=env(prefix+"_CLIENT_ID"),response_type="code",
                redirect_uri=BASE+"/blogs/callback/"+prefix.lower(),state=nonce)
    if key=="google":
        url="https://accounts.google.com/o/oauth2/v2/auth"
        args.update(scope="https://www.googleapis.com/auth/blogger",access_type="offline",prompt="consent")
    else:
        url=W+"/oauth2/authorize"
        args.update(blog=sites[key],scope="posts")
    r=RedirectResponse(url+"?"+urlencode(args),303,headers=HEAD)
    r.set_cookie("__Host-z1oauth",key+"."+nonce,secure=True,httponly=True,samesite="lax",max_age=600,path="/")
    return r

@router.get("/callback/{provider}")
def callback(provider: Literal["google","wp"], request: Request, state: str="", code: str=""):
    key,_,nonce=request.cookies.get("__Host-z1oauth","").partition(".")
    if (not code or not state or key not in (*sites,"google") or client(key).lower()!=provider
            or not secrets.compare_digest(nonce.encode(),state.encode())):
        raise HTTPException(400,"Autorização inválida ou expirada")
    prefix=client(key)
    result=api(TOKEN if key=="google" else W+"/oauth2/token",dict(
        grant_type="authorization_code",code=code,redirect_uri=BASE+"/blogs/callback/"+provider,
        client_id=env(prefix+"_CLIENT_ID"),client_secret=env(prefix+"_CLIENT_SECRET")))
    if key!="google" and str(result.get("blog_id"))!=sites[key]:
        raise HTTPException(400,"Site diferente do selecionado")
    value=result.get("refresh_token" if key=="google" else "access_token")
    if not value:
        raise HTTPException(502,"Token ausente. Refaça a autorização.")
    name="GOOGLE_REFRESH_TOKEN" if key=="google" else "WP_TOKEN_"+key.upper()
    r=page(f'<p>Copie o valor privado para Z1_{name} em Environment no Render e feche esta aba. '
           'Não compartilhe este valor.</p><textarea readonly rows="6" cols="35">'+html.escape(value)+'</textarea>')
    r.delete_cookie("__Host-z1oauth",secure=True,httponly=True,path="/")
    return r

def google():
    result=api(TOKEN,dict(grant_type="refresh_token",client_id=env("GOOGLE_CLIENT_ID"),
        client_secret=env("GOOGLE_CLIENT_SECRET"),refresh_token=env("GOOGLE_REFRESH_TOKEN")))
    if not result.get("access_token"):
        raise HTTPException(502,"Falha ao renovar autorização")
    return result["access_token"]

@router.get("/status")
def status():
    rows=[]
    for key,site in sites.items():
        try:
            info=api(f"{W}/rest/v1.1/sites/{site}/posts/?status=draft&context=edit&number=1&fields=ID",
                     token=env("WP_TOKEN_"+key.upper()))
            msg="Leitura de rascunhos confirmada" if isinstance(info.get("posts"),list) else "Resposta inesperada"
        except HTTPException as exc:
            msg=exc.detail
        rows.append(f"<li>WordPress {key.title()} · {html.escape(msg)}</li>")
    try:
        blogs={str(item["id"]) for item in discover()}
        for key in sites:
            msg="Blog encontrado" if os.getenv("Z1_BLOGGER_"+key.upper()) in blogs else "Verifique o ID do blog"
            rows.append(f"<li>Blogger {key.title()} · {msg}</li>")
    except HTTPException as exc:
        rows.append(f"<li>Blogger · {html.escape(exc.detail)}</li>")
    return page("<h2>Conexões</h2><ul>"+"".join(rows)+'</ul><p>O Universo Pop Z1 no WordPress recebe apenas rascunhos.</p><a href="/blogs">Voltar</a>')

@router.get("/discover")
def discover():
    return [{"id":x["id"],"name":x["name"],"url":x["url"]} for x in
        api(G+"/users/self/blogs",token=google()).get("items",[])]

class Post(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    id: str=Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    blog: Literal["perfumaria","pop"]
    target: Literal["blogger","wordpress","both"]="both"
    title: str=Field(min_length=1,max_length=300)
    content: str=Field(min_length=1,max_length=500000)
    labels: list[str]=Field(default_factory=list,max_length=10)
    mode: Literal["draft","publish"]="draft"

def send(p, dest):
    live=p.mode=="publish" and not (dest=="wordpress" and p.blog=="pop")
    if live and os.getenv("Z1_BLOGS_LIVE")!="yes":
        raise HTTPException(403,"Publicação desativada")
    if dest=="blogger":
        site=env("BLOGGER_"+p.blog.upper())
        if not site.isascii() or not site.isdigit():
            raise HTTPException(503,"ID Blogger inválido")
        token=google()
        url=f"{G}/blogs/{site}/posts?isDraft="+("false" if live else "true")
        args=dict(data=dict(title=p.title,content=p.content,labels=p.labels))
    else:
        site=sites[p.blog]
        token=env("WP_TOKEN_"+p.blog.upper())
        url=f"{W}/rest/v1.1/sites/{site}/posts/new"
        args=dict(form=dict(title=p.title,content=p.content,status="publish" if live else "draft"))
    key=f"{dest}:{site}:{p.id}"
    digest=hashlib.sha256(json.dumps([p.title,p.content,live]).encode()).hexdigest()
    db=sqlite3.connect(os.getenv("Z1_BLOGS_DB","/tmp/z1blogs.sqlite"))
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS posts (k TEXT PRIMARY KEY, hash TEXT, result TEXT)")
            new=db.execute("INSERT OR IGNORE INTO posts VALUES(?,?,NULL)",(key,digest)).rowcount
            if not new:
                old,result=db.execute("SELECT hash,result FROM posts WHERE k=?",(key,)).fetchone()
                if old!=digest or not result:
                    raise HTTPException(409,"ID usado ou envio incerto. Verifique o painel antes de reenviar.")
                return json.loads(result)
        try:
            obj=api(url, token=token, **args)
        except HTTPException as exc:
            # Only an explicit rate rejection can release this reservation.
            # Timeouts and unknown results must stay locked for review.
            if exc.status_code == 502 and exc.detail == "Provedor retornou HTTP 429":
                with db:
                    db.execute("DELETE FROM posts WHERE k=? AND hash=? AND result IS NULL",(key,digest))
                raise HTTPException(429,"Limite do provedor. Aguarde antes de tentar novamente.") from None
            raise
        ident=obj.get("id") or obj.get("ID")
        if not ident:
            raise HTTPException(502,"Sem confirmação. Confira o painel.")
        result=dict(id=str(ident),status=obj.get("status") or ("live" if live else "draft"))
        with db:
            db.execute("UPDATE posts SET result=? WHERE k=?",(json.dumps(result),key))
        return result
    finally:
        db.close()

@router.post("/posts")
def posts(p: Post, request: Request):
    if request.headers.get("x-z1-blogs")!="1":
        raise HTTPException(403,"Cabeçalho X-Z1-Blogs obrigatório")
    results={}
    for d in (["blogger","wordpress"] if p.target=="both" else [p.target]):
        try:
            results[d]=send(p,d)
        except HTTPException as exc:
            results[d]={"error":exc.detail,"code":exc.status_code}
    if any("error" in v for v in results.values()):
        raise HTTPException(502,results)
    return results


def pop_source(post_id, live=False):
    if post_id < 1 or post_id > 2147483647:
        raise HTTPException(400,"ID inválido")
    wp=sites["pop"]
    obj=api(f"{W}/rest/v1.1/sites/{wp}/posts/{post_id}?context=edit",token=env("WP_TOKEN_POP"))
    if str(obj.get("ID"))!=str(post_id) or obj.get("type")!="post" or obj.get("status") not in ("draft","publish") or obj.get("password"):
        raise HTTPException(400,"Confira o artigo e sua visibilidade")
    if live and obj.get("status") != "publish":
        raise HTTPException(400,"Somente artigos publicados no WordPress Pop podem ser copiados como públicos.")
    title=html.unescape(obj["title"]).strip()
    content=re.sub(r"<!--\s*/?wp:.*?-->","",obj["content"],flags=re.S).strip()
    if not title or not content or re.search(r"<(?:script|form|object|iframe)\b",content,re.I):
        raise HTTPException(400,"Revise o HTML no WordPress antes de importar")
    content=content.replace("<img ",'<img style="max-width:100%;height:auto" ')
    categories={128:"Cinema",129:"Música",130:"Games"}
    labels=[categories[post_id]] if post_id in categories else []
    return Post(id=f"wp-{wp}-{post_id}",blog="pop",target="blogger",title=title,content=content,labels=labels)

def revision(p):
    return hashlib.sha256(json.dumps([p.title,p.content]).encode()).hexdigest()

@router.get("/importar")
def preview_pop(post_id:int):
    p=pop_source(post_id)
    excerpt=html.unescape(re.sub(r"<[^>]*>"," ",p.content)).strip()[:380]
    response=page(f'<h2>{html.escape(p.title)}</h2><p>{html.escape(excerpt)}…</p>'
        f'<p>WordPress Pop #{post_id} → Blogger Universo Pop Z1 · Rascunho</p>'
        f'<form method="post" action="/blogs/importar/{post_id}/{revision(p)}">'
        '<button>Criar rascunho no Blogger</button></form><p><a href="/blogs">Voltar</a></p>')

    response.headers["Referrer-Policy"]="same-origin"
    return response

@router.post("/importar/{post_id}/{digest}")
def copy_pop(post_id:int,digest:str,request:Request):
    if request.headers.get("origin")!=BASE:
        raise HTTPException(403,"Origem inválida")
    if env("BLOGGER_POP")!="3590376722778639584":
        raise HTTPException(409,"Verifique o destino")
    p=pop_source(post_id)
    if revision(p)!=digest:
        raise HTTPException(409,"Artigo alterado. Volte e confira a versão atual.")
    token=google()
    params={"view":"ADMIN","status":["live","draft","scheduled"],"maxResults":100,"fields":"items(id,title),nextPageToken"}
    while True:
        result=api(G+"/blogs/3590376722778639584/posts?"+urlencode(params,doseq=True),token=token)
        if any(html.unescape(item["title"]).strip().casefold()==p.title.casefold() for item in result.get("items",[])):
            return page('<p>Esse título já existe no Blogger. Nenhuma cópia criada.</p><a href="/blogs">Voltar</a>')
        if not result.get("nextPageToken"):
            break
        params["pageToken"]=result["nextPageToken"]
    out=send(p,"blogger")
    return page(f'<h2>Rascunho criado</h2><p>{html.escape(p.title)}</p><p>ID {html.escape(out["id"])}</p><a href="/blogs">Voltar</a>')


# Publicação restrita ao Universo Pop Z1. Não habilita o modo global de publicação.
POP_BLOGGER_ID = "3590376722778639584"
POP_LINES = ("Séries de streaming", "Cinema", "GTA VI", "Shows e festivais",
             "Natal e Ano-Novo", "Games", "Doramas e K-pop",
             "Vingadores: Doomsday", "Biografias", "Introdução")
POP_BANNER = "https://delightful-xylophone-soul.wpcomstaging.com/wp-content/uploads/2026/12/banner-zyone-executiva.png"
POP_AD_LINK = "https://escritorio.zyone.com.br/cadastro#?id=diamante&convite=NjM%3d"
POP_LOCK = threading.Lock()

def title_key(title):
    return " ".join(html.unescape(title).split()).casefold()

def pop_inventory(token):
    if env("BLOGGER_POP") != POP_BLOGGER_ID:
        raise HTTPException(409, "Destino Blogger Pop não confere.")
    params={"view":"ADMIN","status":["live","draft","scheduled"],"maxResults":100,
            "fields":"items(id,title,status,url),nextPageToken"}
    items=[]
    seen=set()
    while True:
        data=api(G+"/blogs/"+POP_BLOGGER_ID+"/posts?"+urlencode(params,doseq=True),token=token)
        items.extend(data.get("items",[]))
        page_token=data.get("nextPageToken")
        if not page_token:
            return items
        if page_token in seen:
            raise HTTPException(502,"Paginação inesperada. Nenhum envio autorizado.")
        seen.add(page_token)
        params["pageToken"]=page_token

class PopValidation(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ads=0
        self.editorial=0
        self.sponsored=False
        self.banner_link=False
        self.text=[]
        self.anchor=None
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=="a":
            self.anchor=(a.get("href") or "", (a.get("rel") or "").split())
            if self.anchor[0]==POP_AD_LINK and "sponsored" in self.anchor[1]:
                self.sponsored=True
        if tag=="img":
            src=a.get("src") or ""
            alt=a.get("alt") or ""
            if src==POP_BANNER:
                self.ads+=1
                if self.anchor and self.anchor[0]==POP_AD_LINK and "sponsored" in self.anchor[1] and alt.strip():
                    self.banner_link=True
            elif src.startswith("https://") and alt.strip():
                self.editorial+=1
    def handle_endtag(self, tag):
        if tag=="a":
            self.anchor=None
    def handle_data(self, data):
        self.text.append(data)

def pop_live_posts(ids, label):
    if label not in POP_LINES:
        raise HTTPException(400,"Selecione uma linha editorial válida.")
    if not re.fullmatch(r"[0-9]+(?:[ ,]+[0-9]+){0,7}", ids.strip()):
        raise HTTPException(400,"Informe de um a oito IDs numéricos separados por vírgula.")
    values=[int(i) for i in re.split(r"[ ,]+",ids.strip())]
    if len(set(values))!=len(values):
        raise HTTPException(400,"ID repetido neste lote.")
    posts=[]
    for pid in values:
        p=pop_source(pid,live=True)
        v=PopValidation()
        v.feed(p.content)
        if (v.ads!=1 or v.editorial<2 or not v.sponsored or not v.banner_link
                or "publicidade" not in " ".join(v.text).casefold()):
            raise HTTPException(400,f"Artigo {pid}: confira os dois visuais e o bloco publicitário patrocinado.")
        posts.append(p.model_copy(update={"labels":[label],"mode":"publish"}))
    return posts

def pop_batch_digest(posts):
    return hashlib.sha256(json.dumps([(p.id,p.title,p.content,p.labels) for p in posts],
        ensure_ascii=False).encode()).hexdigest()

@router.get("/pop/publicar")
def pop_publish_panel(ids: str="", label: str="GTA VI"):
    options="".join(f'<option{" selected" if x==label else ""}>{html.escape(x)}</option>' for x in POP_LINES)
    base='<h2>Publicação exclusiva — Universo Pop Z1</h2><p>Origem: WordPress Pop; destino: Blogger Pop. Não altera outros blogs nem os originais.</p>'
    base+='<p><a href="/blogs/pop/inventario">Conferir postagens existentes no Blogger</a></p>'
    base+=f'<form method="get"><label>IDs do WordPress (máximo 8) <input name="ids" required value="{html.escape(ids)}"></label><label> Linha editorial <select name="label">{options}</select></label><button>Conferir lote</button></form>'
    if ids:
        posts=pop_live_posts(ids,label)
        existing={title_key(x["title"]):x for x in pop_inventory(google())}
        base+='<h3>Prévia dos artigos</h3><ul>'
        for p in posts:
            msg="Já existe; será preservado" if title_key(p.title) in existing else "Novo artigo público"
            base+=f'<li>{html.escape(p.title)} — {msg}</li>'
        base+='</ul>'
        base+=f'<form method="post" action="/blogs/pop/publicar?{html.escape(urlencode({"ids":ids,"label":label,"digest":pop_batch_digest(posts)}))}"><button>Publicar artigos novos no Blogger Pop</button></form>'
    response=page(base)
    response.headers["Referrer-Policy"]="same-origin"
    return response

@router.get("/pop/inventario")
def pop_inventory_panel():
    items=pop_inventory(google())
    return page(f'<h2>Universo Pop Z1: {len(items)} postagens</h2><ul>'+''.join(
        f'<li>{html.escape(x["title"])} — {html.escape(x.get("status","Não informado"))} — ID {html.escape(str(x["id"]))}</li>' for x in items)
        +'</ul><a href="/blogs/pop/publicar">Voltar à publicação</a>')

@router.post("/pop/publicar")
def pop_publish_batch(request:Request,ids:str,label:str,digest:str):
    if request.headers.get("origin") != BASE:
        raise HTTPException(403, "Origem inválida.")
    posts=pop_live_posts(ids,label)
    if not secrets.compare_digest(pop_batch_digest(posts),digest):
        raise HTTPException(409,"Artigos alterados. Confira a prévia novamente.")
    results=[]
    with POP_LOCK:
        token=google()
        # Não reutilizar títulos, mesmo se o artigo já estiver em rascunho.
        existing={title_key(x["title"]):x for x in pop_inventory(token)}
        for p in posts:
            k=title_key(p.title)
            if k in existing:
                results.append((p.title,"Preservado: já existe",str(existing[k]["id"])))
                continue
            try:
                obj=api(G+"/blogs/"+POP_BLOGGER_ID+"/posts?isDraft=false",token=token,
                        data={"title":p.title,"content":p.content,"labels":p.labels})
            except HTTPException as exc:
                results.append((p.title,"Falha ou envio incerto: "+str(exc.detail),""))
                break
            ident=str(obj.get("id") or "")
            if not ident:
                results.append((p.title,"Envio incerto; confira o inventário antes de repetir",""))
                break
            # A resposta de criação confirma o ID, mas a listagem ADMIN confirma o status.
            existing[k]=obj
            results.append((p.title,"Criado; conferir status",ident))
        final={str(x["id"]):x for x in pop_inventory(token)}
    rows=[]
    for title,msg,ident in results:
        current=final.get(ident,{})
        status=current.get("status","")
        if msg=="Criado; conferir status" and status.upper()=="LIVE":
            msg="Publicado e confirmado"
        elif msg=="Criado; conferir status":
            msg += " ("+(status or "não informado")+")"
        rows.append(f'<li>{html.escape(title)} — {html.escape(msg)} — ID {html.escape(ident)}</li>')
    return page('<h2>Resultado do lote</h2><ul>'+''.join(rows)+'</ul>'
        +'<p><a href="/blogs/pop/inventario">Conferir inventário</a></p><a href="/blogs/pop/publicar">Novo lote</a>')
