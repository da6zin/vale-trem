# 🚆 Trem Vale — monitor de passagens + app Android

Um app só, com dois jeitos de usar:
- **📡 Monitor:** um servidor gratuito (GitHub Actions) confere as passagens **de hora em hora**, mesmo com o seu PC desligado, e te avisa no celular (ntfy). Você escolhe origens, destinos, dias, **diurno / noturno / os dois**, quantidade, intervalo e as horas do dia em que ele pode pesquisar.
- **🎫 Comprar:** o app tem o site da Vale dentro dele e preenche a compra até a escolha de assentos. **Assento e pagamento são com você.** Atalhos de texto como **@numcart**.

Nada compra sozinho. O número do cartão fica **criptografado só no celular** e só abre depois do seu PIN, padrão ou digital. CVV e validade você digita na hora; eles nunca são guardados.

## Montar (uma vez, uns 15 minutos)

1. **Crie o repositório** no site do GitHub (botão New). Sugestão de nome: `vale-trem`.
   - **Público** = minutos de servidor ilimitados (recomendado). Os segredos continuam escondidos, mas a lista de viagens que você vigia e os resultados ficam visíveis.
   - **Privado** = só 2000 minutos grátis por mês. De hora em hora com várias pesquisas pode estourar; nesse caso aumente o intervalo no app para 2 ou 3 horas.
2. **Crie um token** (GitHub → Settings → Developer settings → Fine-grained tokens) só para esse repositório, com: *Contents: leitura e escrita*, *Workflows: escrita*, *Actions: escrita*, *Metadata: leitura*. Guarde o token só para você.
3. **Envie estes arquivos:** na pasta, rode `python publicar.py` e responda o nome do repositório e o token. Ele sobe tudo e coloca os arquivos da pasta `workflows` em `.github/workflows` (onde o GitHub procura as tarefas automáticas).
4. **Crie os segredos:** no repositório → Settings → Secrets and variables → Actions → *New repository secret*:
   - `VALE_EMAIL` — o e-mail da sua conta no site do Trem de Passageiros (não o "Sou empregado").
   - `VALE_SENHA` — a senha dessa conta.
   - `NTFY_TOPIC` — um nome comprido e único para o seu aviso (ex.: `vale-davi-7f3k9x2`). Instale o app **ntfy** no celular e assine o mesmo nome.
5. **Baixe o app:** aba *Actions* → o fluxo **Compilar o app Android** roda sozinho depois do envio (uns 5 a 10 min). Quando acabar, aba *Releases* → **ValeTrem.apk**. No celular, baixe e instale (o Android pede para permitir apps de fontes desconhecidas).
6. **Conecte o app:** abra o app → ⚙ Opções → repositório (`usuario/nome`) e token → *Salvar e testar*.
7. **Teste o servidor:** no app, *Monitor* → escolha origem, destino e um dia → *Salvar no servidor* → *Verificar agora*. Em alguns minutos toque em *Atualizar*. Em *Situação* aparece se o login na Vale funcionou.

## Se o login do servidor falhar
A Vale pode recusar o login vindo do servidor (captcha, código por e-mail ou bloqueio de IP). O app mostra o motivo em *Situação*. Nesse caso o monitor continua rodando no PC como antes, e me mande a mensagem de erro.

## O que mexe onde
- `config.json` — o que vigiar (o app edita pelo botão *Salvar no servidor*).
- `estado.json` — último resultado (o servidor escreve, o app lê).
- `servidor/verificar.py` — o verificador (Playwright). `workflows/verificar.yml` — a agenda de hora em hora.
- `android/` — o app. `workflows/apk.yml` — compila o APK no GitHub.

## Limites que você precisa saber
- O GitHub atrasa agendamentos; de hora em hora costuma variar de alguns minutos a meia hora.
- O preenchimento da compra copia os passos do app de PC, mas dentro do app de celular; se a Vale mudar o site, algum passo pode falhar. Aí o app avisa e você faz aquele passo na mão e toca em *Já fiz, continuar*.
- Os atalhos (@numcart) só funcionam dentro do site da Vale que abre no app, não em outros apps.
