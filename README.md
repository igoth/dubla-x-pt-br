# Dubla-X pt-BR

Extensão para o Chrome (e navegadores baseados nele) que dubla aulas em português do Brasil enquanto você assiste. Ela lê a legenda da aula, manda cada fala para um servidor que roda no seu computador e toca a voz traduzida no tempo do vídeo, com o áudio original baixinho por baixo. É grátis: a tradução usa o Google Tradutor e a voz usa as vozes neurais do Microsoft Edge (edge-tts).

Funciona em:

- **Udemy** (www.udemy.com). A extensão também roda nos endereços `*.udemy.com` da Udemy Business, mas isso não foi testado.
- **APIsec University** (university.apisec.ai), que usa o player do Wistia.
- Outros cursos com o player do Wistia, como os feitos no Kajabi, depois de acrescentar o endereço do site (veja [Usar em outro site](#usar-em-outro-site)).
- **Aulas baixadas no computador**, com a legenda `.srt` ou `.vtt` ao lado do vídeo (veja [Aulas baixadas](#aulas-baixadas)).
- **Meta Quest 3**: as aulas baixadas em qualquer navegador do Quest, e a Udemy pelo Titanium Browser (veja [No Meta Quest 3](#no-meta-quest-3)).

A aula precisa ter legenda. A extensão não baixa o vídeo nem mexe nele: ela só lê a legenda e toca o áudio da dublagem.

## Como funciona

```mermaid
flowchart LR
  A[Legenda da aula] --> B[Extensão no navegador]
  B -- texto de cada fala --> C[Servidor local 127.0.0.1:47231]
  C -- tradução --> D[Google Tradutor]
  C -- voz --> E[edge-tts]
  C -- áudio da fala --> B
  B --> F[Toca no tempo do vídeo e abaixa o som original]
```

A extensão junta as linhas da legenda em frases, pede o áudio de cada frase com até 40 segundos de antecedência e toca cada uma quando o vídeo chega nela. Se a frase dublada for mais longa que o espaço até a próxima, o servidor acelera a voz em até 1,35 vez. Se mesmo assim ela atrasar, a extensão pede uma versão mais rápida para alcançar o vídeo.

A tradução vai em lotes. Junto com cada frase, a extensão manda as 50 seguintes. Quando uma frase ainda não foi traduzida, o servidor traduz ela e as próximas num pedido só ao Google, com até 8 mil caracteres (uns 4 minutos de aula). Se um endereço do Google falhar, ele tenta outro. As traduções ficam guardadas em `~/.cache/dubla-x-pt-br/traducoes.jsonl`, então rever uma aula não pede nada ao Google.

Se o Google recusar, o servidor para de pedir por 15 segundos e dobra a espera a cada recusa seguida, até 10 minutos. Enquanto isso, as frases já traduzidas continuam tocando, e a extensão espera esse tempo antes de pedir de novo.

## Requisitos

- Linux com systemd (testado no Ubuntu 26.04)
- Python 3 e ffmpeg
- edge-tts, instalado com o pipx
- Google Chrome, Chromium, Brave ou Edge, versão 116 ou mais nova
- Opcional, para criar a legenda de aulas baixadas que não têm: Whisper, instalado com o pipx

## Instalação

1. Instale as dependências:

   ```bash
   sudo apt install python3 ffmpeg pipx
   pipx install edge-tts
   ```

2. Baixe o projeto e instale o servidor como serviço do usuário. Depois disso, ele liga sozinho quando você entra no computador.

   ```bash
   git clone https://github.com/igoth/dubla-x-pt-br.git ~/dubla-x-pt-br
   cd ~/dubla-x-pt-br
   ./instalar.sh
   ```

3. Carregue a extensão no navegador:
   1. Abra `chrome://extensions` (no Brave, `brave://extensions`).
   2. Ligue o **Modo do desenvolvedor**, no canto superior direito.
   3. Clique em **Carregar sem compactação**.
   4. Escolha a pasta `extensao` dentro do projeto, por exemplo `/home/<seu-usuário>/dubla-x-pt-br/extensao`. Na janela de arquivos, Ctrl+L deixa você colar o caminho.

## Como usar

1. Abra uma aula. O painel da dublagem aparece no canto inferior esquerdo.
2. Clique em **Dublar pt-BR**. O botão fica roxo e o painel mostra qual legenda está sendo usada.
3. Dê play. A voz em português acompanha o vídeo, e o som original cai para 20%.
4. Para desligar, clique de novo em **Dublar pt-BR**. O volume original volta ao que era.

A dublagem continua ligada nas próximas aulas até você desligar.

**Ajustes.** A engrenagem ⚙ abre a escolha da **voz** (Antonio, Francisca ou Thalita), o **volume do original** (de 0% a 100%, padrão 20%) e o texto da última frase dublada.

**Mudar o painel de lugar.** Arraste o painel pelo ⠿. Ele lembra a posição.

**Minimizar.** O botão – no fim do painel deixa só um quadradinho DX, que fica roxo com a dublagem ligada. Clique nele para abrir o painel de novo, ou arraste para mudar de lugar. Ele continua minimizado nas próximas aulas.

**Outra aba.** Com a dublagem ligada, a aula continua tocando e dublando quando você vai para outra aba ou outra janela. Alguns sites pausam o vídeo quando a aba sai da frente, então a extensão não deixa a página saber disso enquanto a dublagem estiver ligada. Com ela desligada, o site se comporta como sempre.

**Controles do player.** Você pode pausar, voltar, avançar e mudar a velocidade (por exemplo, 1,5x) normalmente, e a dublagem acompanha. Em velocidades maiores, a voz também fica mais rápida.

**Tela cheia.** O painel não aparece em tela cheia, então ligue a dublagem antes de entrar.

## Aulas baixadas

Para cursos que já estão no seu computador, com o vídeo e a legenda (`.srt` ou `.vtt`) na mesma pasta:

1. Clique no ícone do Dubla-X na barra do navegador. Se ele não aparecer, clique no ícone de extensões (a peça de quebra-cabeça) e fixe o Dubla-X.
2. Na aba que abrir, clique em **Escolher a pasta do curso** e escolha a pasta do curso inteiro. O Chrome pergunta se pode fazer upload dos arquivos para o site: pode confirmar, porque o "site" é a própria extensão e nada sai do computador.
3. A lista mostra as aulas por seção, na ordem dos números. Aulas sem legenda ficam apagadas, porque não dá para dublar.
4. Ligue **Dublar pt-BR** no painel e clique numa aula. Quando ela termina, a próxima começa sozinha.

O vídeo toca direto do disco, e a extensão não copia nem grava nada na pasta do curso.

**Esconder a lista.** O botão ☰, no canto superior esquerdo, esconde a lista de aulas para o vídeo ficar maior. Clique de novo para mostrar. O player lembra a escolha.

**Onde você parou.** O player guarda, para cada curso, a última aula e o ponto em que você parou, e marca com ✓ as aulas que você já viu, contando como vista a aula que passou de 90%. Ao abrir o player, a lista **Continue de onde parou** mostra os cursos recentes. O navegador não deixa a extensão abrir a pasta sozinha, então escolha a pasta do curso de novo: o player volta para a aula onde você parou, pausada 3 segundos antes do ponto, e é só dar play. Clicar nessa aula também retoma do ponto; clicar numa aula já vista começa do início.

**Qual legenda ela usa.** A legenda precisa ter o nome do vídeo, com ou sem o idioma no fim. Para `aula.mp4`, servem por exemplo `aula.srt`, `aula.en.srt`, `aula_en.srt`, `aula-en.srt` e `aula English.vtt`. Se houver mais de uma, ela prefere a em inglês, depois a sem idioma, depois a em português, depois as outras. O seletor **Legenda**, embaixo do vídeo, troca de legenda sem perder o ponto da aula. Legenda em português é só narrada, sem tradução. Nas outras, o Google descobre o idioma sozinho.

### Aulas sem legenda: criar com o Whisper

Se uma aula não tem legenda, o `legendar.py` cria uma com o Whisper, de graça e no seu computador. A legenda nova fica ao lado do vídeo, com o idioma falado no nome (`aula.mp4` ganha `aula.en.srt`), e a dublagem continua sendo feita ao vivo pelo player.

1. Instale o Whisper, só uma vez:

   ```bash
   pipx install openai-whisper
   ```

2. Veja quantas aulas estão sem legenda e quanto tempo de vídeo elas somam:

   ```bash
   python3 ~/dubla-x-pt-br/legendar.py --so-listar "/caminho/do/curso"
   ```

3. Crie as legendas:

   ```bash
   python3 ~/dubla-x-pt-br/legendar.py "/caminho/do/curso"
   ```

Dá para passar a pasta de um curso ou uma pasta com vários cursos. O script usa o modelo `turbo`, que acerta mais e divide a fala em frases. Na primeira vez, ele baixa o modelo (1,5 GB). Numa CPU de 16 núcleos, ele transcreve uns 4 minutos de aula por minuto, e roda com prioridade baixa, então dá para usar o computador ao mesmo tempo. Com `--modelo small` ele fica mais rápido, mas erra mais.

Aulas faladas em português ficam de fora, porque não precisam de dublagem, e as cópias já dubladas (`*.ptbr.mp4`) também. Pode parar com Ctrl+C e rodar de novo depois: as aulas que já ganharam legenda ficam de fora.

**Formatos.** MP4 e WebM tocam no Chrome. MKV e MOV tocam quando o Chrome conhece os codecs do arquivo. Arquivos `.ts` não aparecem na lista, porque o Chrome não toca esse formato. Arquivos e pastas cujo nome começa com ponto, como os `._` que o macOS deixa, ficam de fora.

## No Meta Quest 3

O navegador do Quest só instala extensões da loja da Meta, e o Chrome de Android não roda extensões. Por isso o Dubla-X usa o Quest de dois jeitos, e nos dois o PC faz a tradução e a voz:

- **Aulas baixadas:** o servidor do PC mostra o player das aulas para a rede de casa. Funciona em qualquer navegador do Quest, sem instalar nada no óculos.
- **Udemy e APIsec:** a extensão roda num navegador de Android que aceita extensões do Chrome, como o Titanium Browser, e usa o servidor do PC pela rede.

O Quest e o PC precisam estar na mesma rede, com o PC ligado, porque é ele que traduz e gera a voz. Isso vale também para os cursos guardados no próprio Quest.

### Ligar o modo Quest

No PC, diga as pastas onde ficam os cursos:

```bash
python3 ~/dubla-x-pt-br/servidor.py --quest "/media/cursos" ~/Downloads/Cursos
```

O comando reinicia o servidor e mostra o endereço do PC e um código de 6 números, por exemplo `http://192.168.1.25:47231` e `135790`. A partir daí o servidor também atende a rede de casa, mas só mostra as aulas para quem digitar o código, e só as das pastas fixadas. Pelo próprio Quest dá para fixar outras pastas da sua pasta pessoal ou dos discos do PC. Depois de 5 códigos errados, o aparelho espera 15 minutos para tentar de novo.

- `python3 servidor.py --quest` mostra de novo o endereço e o código.
- `python3 servidor.py --quest --novo-codigo` troca o código e desconecta todos os aparelhos.
- `python3 servidor.py --sem-quest` desliga o modo Quest, e o servidor volta a atender só o PC.

Se o PC tiver firewall ligado, libere a porta 47231 para a rede de casa, por exemplo com `sudo ufw allow from 192.168.0.0/16 to any port 47231 proto tcp`. O endereço do PC pode mudar quando o roteador reinicia: rode `python3 servidor.py --quest` para ver o novo, ou reserve o IP do PC no roteador para ele não mudar.

### Aulas baixadas no Quest

1. No navegador do Quest (o da Meta ou o Chrome), abra o endereço que o PC mostrou e digite o código. O navegador lembra o código depois.
2. Entre nas pastas até chegar à pasta do curso e toque em **Abrir esta pasta como curso**.
3. Ligue **Dublar pt-BR** no painel e toque numa aula.

O player funciona como o do PC: passa para a próxima aula sozinho, marca com ✓ as aulas vistas, tem o botão ☰ e a lista **Continue de onde parou**, que aqui reabre o curso direto, sem escolher a pasta de novo. O progresso fica guardado no navegador do Quest. O vídeo vem do PC pela rede, sem cópia.

**Fixar mais pastas do PC.** Na lista de pastas, toque em **Fixar outra pasta do PC**. Aparecem a sua pasta pessoal e os discos ligados no PC; entre na pasta que quiser e toque em **Fixar esta pasta**. Para tirar uma pasta da lista, abra a pasta fixada e toque em **Desafixar esta pasta**. Os arquivos continuam no PC, e pastas ocultas não aparecem.

**Cursos guardados no Quest.** Toque em **Pasta deste aparelho** e escolha a pasta do curso. O vídeo toca do próprio Quest e a dublagem vem do PC. O navegador não guarda o acesso à pasta, então escolha a pasta de novo quando voltar ao curso: o player lembra onde você parou.

### Udemy no Quest

1. Instale no Quest o [Titanium Browser](https://github.com/jqssun/android-titanium-browser/releases), um navegador de código aberto baseado no Chromium que aceita extensões do Chrome. Ele não está na loja da Meta: instale o APK pela SideQuest ou com `adb install`, com o modo de desenvolvedor do Quest ligado.
2. No Titanium, abra `http://IP-DO-PC:47231/dubla-x/parear`, digite o código e toque em **Baixar a extensão (ZIP)**. A mesma página tem um atalho no player das aulas, em **Udemy no Quest**.
3. Nas opções da Titanium Extension, a extensão que já vem com o Titanium, instale o ZIP baixado. Outro jeito é descompactar o ZIP numa pasta e usar **Carregar sem compactação** em `chrome://extensions`, com o modo de desenvolvedor ligado. Depois volte para a página de pareamento: ela se recarrega sozinha e mostra **Pronto: a extensão está conectada a este PC**.
4. Entre na Udemy pelo Titanium, abra uma aula e ligue **Dublar pt-BR**, como no PC.

O servidor monta o ZIP na hora, então ele sempre traz a versão da extensão que está no PC. O Vivaldi para Android, a partir da versão 8.2, também aceita a extensão, mas pede a pasta descompactada em **Carregar sem compactação**. Para montar os pacotes no PC, rode `python3 empacotar.py`, que cria `dist/dubla-x-pt-br-android.zip`.

**Wolvic.** O Wolvic, que está na loja da Meta, aceita extensões do Firefox, mas só as assinadas pela Mozilla. `python3 empacotar.py --assinar` monta a versão do Firefox e assina na Mozilla, de graça, com as chaves de API da sua conta em [addons.mozilla.org](https://addons.mozilla.org/developers/addon/api/key/), passadas nas variáveis `AMO_JWT_ISSUER` e `AMO_JWT_SECRET`. Depois disso, a página de pareamento também oferece o arquivo para o Wolvic.

## De onde vem a legenda

Na Udemy, a extensão escolhe nesta ordem:

1. legenda em português feita por uma pessoa, lida sem traduzir;
2. legenda em inglês, traduzida para pt-BR pelo Google;
3. legenda em português automática da Udemy, que fica por último porque é tradução de máquina em português de Portugal;
4. qualquer outra legenda, traduzida.

Se a Udemy não entregar nenhuma legenda, a extensão lê a legenda que aparece na tela. Nesse caso, ligue o CC do player.

No Wistia (APIsec e outros), ela usa a legenda em pt-BR se houver, senão a em inglês, senão qualquer outra. Se o vídeo não tiver legenda, o painel avisa e não dubla.

## Usar em outro site

Se outro curso usa o player do Wistia:

1. Abra `extensao/manifest.json`.
2. Acrescente o endereço do site nas duas listas `"matches"`, por exemplo `"https://cursos.exemplo.com/*"`.
3. Em `chrome://extensions`, clique em recarregar na extensão e recarregue a página da aula.

## Mensagens do painel

| Mensagem | O que fazer |
|---|---|
| desligada | Clique em **Dublar pt-BR**. |
| procurando a legenda… | Espere um instante enquanto ela busca a legenda da aula. |
| dublando · legenda … | Está funcionando. O nome no fim é a legenda usada. |
| ligue a legenda (CC) do player | Só na Udemy: a extensão não achou a legenda pelo site e vai ler a da tela. Ligue o CC. |
| este vídeo não tem legenda para dublar | O vídeo não tem legenda, então não dá para dublar. |
| esta página não tem vídeo | A página aberta não tem vídeo (texto, quiz etc.). Nas aulas baixadas, aparece até você escolher uma aula. |
| servidor desligado: … | O servidor local não está respondendo. Veja abaixo. |
| o Google limitou as traduções; tento de novo às … | O Google recusou por excesso de pedidos. Não precisa fazer nada: a dublagem tenta de novo sozinha nesse horário, e as frases já traduzidas continuam tocando. |
| o Google Tradutor não respondeu; tento de novo às … | O Google não respondeu, por exemplo com a internet fora do ar. A dublagem também tenta de novo sozinha. |
| erro: … | Outro erro. Veja o registro do servidor. |

## Problemas comuns

- **Servidor desligado.** Ligue com `systemctl --user start dubla-x-pt-br`. Para ver se ele está rodando: `systemctl --user status dubla-x-pt-br`.
- **Ver o que o servidor está fazendo.** Rode `journalctl --user -u dubla-x-pt-br -f`. Cada linha mostra a duração da fala, quanto ela foi acelerada e o texto. As linhas `traduzi N falas` são os pedidos ao Google.
- **Ver o tempo de cada fala no navegador.** Abra F12 → Console, escolha o nível **Detalhado** (Verbose) e filtre por `[dublagem]`. Cada linha mostra o atraso da fala em relação ao vídeo.
- **A voz não sai.** Clique uma vez na página ou no player: o navegador só libera o som depois de um clique.
- **Mudou algum arquivo da extensão.** Clique em recarregar nela em `chrome://extensions` e recarregue a aula.
- **O Quest não abre o endereço do PC.** Confira se os dois estão na mesma rede, se o modo Quest está ligado (`python3 servidor.py --quest` mostra o endereço certo) e se o firewall do PC libera a porta 47231.
- **No Quest, o painel diz que não achou o PC.** A extensão ainda não está conectada a ele, ou o endereço do PC mudou. Abra a página de pareamento no Titanium, no endereço que `python3 servidor.py --quest` mostra, e espere aparecer **Pronto**.

## Atualizar

```bash
cd ~/dubla-x-pt-br
git pull
systemctl --user restart dubla-x-pt-br
```

Depois, recarregue a extensão em `chrome://extensions`. No Quest, baixe e instale o ZIP de novo pela página de pareamento.

## Desinstalar

```bash
systemctl --user disable --now dubla-x-pt-br
rm ~/.config/systemd/user/dubla-x-pt-br.service
rm -r ~/.cache/dubla-x-pt-br ~/.config/dubla-x-pt-br
```

Depois, remova a extensão em `chrome://extensions` e apague a pasta do projeto.

## Privacidade

O servidor só escuta no próprio computador (127.0.0.1, porta 47231) e só aceita pedidos de extensões do navegador. Páginas da internet que tentam usá-lo recebem erro 403. No modo Quest, ele também escuta na rede de casa, mas só mostra as aulas e só gera voz para quem digitou o código, e só entrega vídeos e legendas das pastas fixadas, sem sair delas por atalhos nem mostrar arquivos ocultos. Quem tem o código também pode navegar pelas pastas da sua pasta pessoal e dos discos ligados para fixar outras, então guarde o código só para você. A extensão do Quest recebe uma chave secreta na página de pareamento. Não abra a porta 47231 no roteador: o modo Quest é para a rede de casa, não para a internet. O texto da legenda é enviado ao Google Tradutor e ao serviço de voz da Microsoft usado pelo edge-tts. As traduções ficam guardadas só no seu computador, em `~/.cache/dubla-x-pt-br/traducoes.jsonl`, e você pode apagar esse arquivo quando quiser. O seu login na Udemy só é usado para ler a legenda da aula aberta, do mesmo jeito que o próprio site faz. Nas aulas baixadas, o vídeo e a legenda são lidos do disco, e só o texto da legenda sai do computador, como nos sites. O progresso dos cursos fica guardado só no navegador. O Whisper roda no seu computador, então o áudio das aulas não sai dele.

## Limitações

- Depende de serviços grátis e não oficiais (o tradutor do Google e o edge-tts), que podem mudar ou limitar o uso.
- Só funciona em aulas com legenda, e a dublagem herda os erros dela: se a legenda automática errou uma palavra, a dublagem erra junto.
- A primeira fala pode sair 1 a 2 segundos atrasada, enquanto a primeira voz é gerada.
- Se a Udemy ou o Wistia mudarem o site ou o player, a extensão pode precisar de ajuste.
- O modo Quest e o pacote para o Titanium foram testados em navegadores do PC fazendo o papel do Quest. No óculos de verdade ainda não foram testados, nem a versão para o Wolvic.

## Arquivos

- `servidor.py`: servidor local que traduz e gera a voz.
- `extensao/`: a extensão (`manifest.json`, `background.js`, `content.js`, `visibility.js`, que impede o site de pausar o vídeo quando você troca de aba, e `player.html` com `player.js`, o player das aulas baixadas). `web.js` faz o mesmo player funcionar como página do servidor no modo Quest, e `parear.js` liga a extensão do Quest ao PC.
- `empacotar.py`: monta a extensão para o Titanium e para o Wolvic.
- `instalar.sh`: instala e liga o servidor como serviço do usuário.
- `legendar.py`: cria com o Whisper a legenda das aulas baixadas que não têm legenda.

## Licença

GPL-3.0. Copyright (C) 2026 Igor Pascal.

Você pode usar, modificar e distribuir o Dubla-X, inclusive vender. Quem distribuir uma versão modificada precisa publicar o código dela sob a mesma licença. O texto completo está em [LICENSE](LICENSE).
