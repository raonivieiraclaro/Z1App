"""Envio de artigos aprovados em JSON Lines. Execute em um computador confiável."""
import base64, getpass, json, os, sys
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

class Direct(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def main():
    user=os.getenv("Z1_ADMIN_USER") or input("Usuário Z1: ")
    password=os.getenv("Z1_ADMIN_PASSWORD") or getpass.getpass("Senha Z1: ")
    auth=base64.b64encode((user+":"+password).encode()).decode()
    with open(sys.argv[1], encoding="utf-8") as f:
        rows=[json.loads(line) for line in f if line.strip()]
    for row in rows:
        if row.get("mode","draft")!="draft" and "--publicar" not in sys.argv[2:]:
            sys.exit("Lote contém publicação. Use --publicar após revisar.")
    for row in rows:
        req=Request("https://z1-prospect-ia.onrender.com/blogs/posts",json.dumps(row).encode(),
            {"Authorization":"Basic "+auth,"Content-Type":"application/json","X-Z1-Blogs":"1"})
        try:
            with build_opener(Direct()).open(req,timeout=150) as r:
                print(row["id"],json.load(r),flush=True)
        except HTTPError as e:
            print("Interrompido",row["id"],e.code,e.read(1200) if e.code==502 else "")
            return 1
        except (ValueError,OSError):
            print("Resultado incerto",row["id"],"Confira os blogs antes de repetir.")
            return 1

if __name__=="__main__":
    sys.exit(main())
