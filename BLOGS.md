# Z1 Blogger Automação

## Conexão

1. No [Cloud Shell](https://shell.cloud.google.com/) da conta que administra o Blogger, execute o arquivo cloud-z1.sh com Bash. Ele cria Z1 Blogger Automacao (nome técnico sem acentos) e habilita a API. Anote o ID impresso. Para retomar o mesmo projeto use `bash cloud-z1.sh ID`. Não cria conta de cobrança.
2. Na primeira URL impressa, configure Google Auth Platform com o nome Z1 Blogger Automação e seus e-mails de suporte e contato. Para Gmail selecione público externo e inclua a conta do Blogger nos usuários de teste. Em Acesso a dados adicione https://www.googleapis.com/auth/blogger. Crie cliente de aplicativo Web com redirecionamento exato `https://z1-prospect-ia.onrender.com/blogs/callback/google`. Antes do uso contínuo, confira os requisitos de produção do Google. A autorização externa em teste pode expirar em sete dias.
3. Em [WordPress.com Apps](https://developer.wordpress.com/apps/) registre um aplicativo com URL do painel e retorno `https://z1-prospect-ia.onrender.com/blogs/callback/wp`. O acesso de posts é solicitado para um site de cada vez.
4. Em [Render Environment](https://dashboard.render.com/web/srv-dbkn4hvb9u1s73ft3oj0/env) adicione Z1_GOOGLE_CLIENT_ID, Z1_GOOGLE_CLIENT_SECRET, Z1_WP_CLIENT_ID e Z1_WP_CLIENT_SECRET. Preserve as variáveis existentes. Salve e aguarde o deploy.
5. Entre no Z1 Prospect e abra [Blogs](https://z1-prospect-ia.onrender.com/blogs). Autorize cada destino separadamente. Copie cada token diretamente para a variável indicada no Render (Z1_GOOGLE_REFRESH_TOKEN, Z1_WP_TOKEN_POP, Z1_WP_TOKEN_PERFUMARIA). Feche a aba depois. Nunca envie segredos em mensagens ou commits.
6. Após o deploy, em Listar blogs identifique os IDs numéricos e salve Z1_BLOGGER_POP e Z1_BLOGGER_PERFUMARIA no Render. Confira nome e URL antes de associar cada um.

## Operação

Execute `python publicar.py artigos.jsonl` no computador autorizado. Use um objeto por linha com HTML revisado e ID exclusivo. O cliente solicita o login do Z1 ou lê Z1_ADMIN_USER e Z1_ADMIN_PASSWORD do ambiente. Para automatizar, invoque o mesmo comando no agendador de confiança com um lote novo por execução. Não existe rotina que gere textos ou publique o acervo antigo.

```json
{"id":"teste-001","blog":"pop","target":"both","title":"Revisão editorial","content":"<p>Rascunho de validação.</p>","mode":"draft"}
```

Aceita pop ou perfumaria, destinos blogger, wordpress ou both. A API POST /blogs/posts exige autenticação, Content-Type application/json e X-Z1-Blogs igual a 1. Para publicação nova, configure Z1_BLOGS_LIVE=yes e envie mode publish com a opção --publicar. Pop no WordPress permanece em rascunho. Para publicar um rascunho existente use o painel do blog.

Cada destino responde com ID e estado ou erro. Se houver falha parcial confira os dois painéis e envie apenas ao destino faltante. O histórico SQLite impede reenvios confirmados na instância atual. Em caso de resultado incerto, confira o provedor antes de usar outro ID. O disco temporário pode ser apagado em reinícios e deploys. Use um histórico externo no agendador ou Z1_BLOGS_DB em volume persistente com uma instância antes de automatizar reenvios. Para pausar publicações remova Z1_BLOGS_LIVE. Para desligar o acesso revogue as autorizações e remova os tokens.

Testes locais com dependências do app e httpx instalados em Python 3.12 ou superior, via `python -m unittest test_z1blogs`. Os testes simulam os provedores.
