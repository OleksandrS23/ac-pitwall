# A Pitwall pública

[English](friends.md)

A página do teu servidor para todos os outros. Aquela onde mudas as coisas é a Pitwall admin, e fica só para ti. Na pública, as pessoas veem a corrida ao vivo, no mapa e nos tempos, e sacam os mods que lhes faltam. Abre em qualquer browser, sem Tailscale. Se deixares, também podem ligar o servidor, votar na próxima corrida e juntar pontos. Não podem mudar as tuas definições.

É opcional, e está desligada até a ligares.

![A Pitwall pública, com o painel de um piloto aberto](friends.png)

*Imagem da demonstração, com pistas, carros e pilotos inventados.*

## O que podem e não podem fazer

| | |
|---|---|
| Ver o mapa, as posições, as voltas, os tempos e a meteorologia | Sim, quem tiver o endereço. Também podes pedir um código aqui |
| Ver tudo sobre um piloto | O mesmo |
| Sacar mods | Só com o teu código |
| Ligar o servidor | Só se o permitires, e com a password do jogo |
| Votar na próxima corrida | Só se o permitires, com o teu código |
| Ver as corridas feitas | Só se o permitires |
| Mudar as definições, ou vê-las, e ver o chat ou as passwords | Não |

Corre num contentor só dela (`pitwall-friends`). Esse contentor não tem nenhuma password do jogo, nem nenhum ficheiro dele. Recebe da Pitwall o que a página mostra. Só pode passar duas coisas, um voto e um pedido para ligar o servidor, e quem decide é a Pitwall. **A Pitwall admin continua privada: nunca ponhas a porta 8095 na internet.**

## 1. A pasta dos downloads

Serve qualquer disco com espaço. O dono tem de ser o `user:` do teu `docker-compose.yml`.

```
sudo mkdir -p /DATA/mods-for-friends
sudo chown 999:1000 /DATA/mods-for-friends
```

Sem downloads, ou só com links? Salta este passo e tira as duas linhas com `/share` do seguinte.

## 2. Juntar ao docker-compose.yml

Junta estas linhas ao ficheiro que já tens, ao lado do que lá está. Muda as linhas marcadas com `<--`.

```yaml
services:
  pitwall:
    environment:
      FEED_PORT: "8098"                  # a Pitwall entrega aqui os dados ao vivo, só ao contentor de baixo
    volumes:
      - /DATA/mods-for-friends:/share    # os mods novos ficam aqui
    networks: [web, guard, friends]      # friends é novo

  # The Public Pitwall. It has no password and no file of the game: only the downloads, read only.
  pitwall-friends:
    image: ghcr.io/oleksandrs23/ac-pitwall:latest
    pull_policy: always
    container_name: pitwall-friends
    command: ["python", "-m", "pitwall.friends"]
    user: "999:1000"  # <-- the same user as pitwall
    restart: unless-stopped
    init: true
    environment:
      TZ: Europe/Lisbon
      FEED_URL: http://pitwall:8098
      MAX_DOWNLOADS: "6"  # how many files can go out at the same time
    ports:
      - "192.168.1.10:8097:8097"  # <-- the address of this machine on your home network
    volumes:
      - /DATA/mods-for-friends:/share:ro
    networks: [friends]
    depends_on: [pitwall]
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 128m

networks:
  friends: {}
```

Guarda a app outra vez (ZimaOS, CasaOS), ou corre `docker compose up -d`.

## 3. Ligar

Na Pitwall, abre **Pitwall pública**:

- **Ligada**, o nome da página e uma mensagem, por exemplo quando correm. Aparece num canto. Quem carregar em **Não mostrar mais** só a volta a ver quando mudares o texto, ou no **i** do topo.
- **Downloads**, e o código para dares a quem pode sacar. Se o deixares vazio, a Pitwall inventa um.
- **Pedir o código também para ver a corrida**, se não quiseres que a veja quem tiver o endereço.

Experimenta primeiro em casa: `http://<endereço da máquina>:8097`.

## 4. Dar-lhe um endereço

Precisas de um nome que aponte para tua casa, por exemplo um grátis do [DuckDNS](https://www.duckdns.org), e de um proxy que junte o HTTPS. No [Nginx Proxy Manager](https://nginxproxymanager.com): **Hosts → Proxy Hosts → Add Proxy Host**.

| Campo | Valor |
|---|---|
| Domain Names | `corridas.o-teu-nome.duckdns.org` |
| Scheme | `http` |
| Forward Hostname / IP | o endereço da máquina na rede de casa |
| Forward Port | `8097` |
| Block Common Exploits | ligado |
| SSL | Request a new certificate, Force SSL |

O proxy usa as portas 80 e 443. Se já funciona para outros sites, não há nada para abrir no router. **Não encaminhes a 8097**: sem o proxy não há HTTPS.

## O que há na página

A primeira página só tem a corrida. O resto está em separadores, e cada um só aparece quando há alguma coisa para lá pôr:

| Separador | O que tem |
|---|---|
| **Ao vivo** | O mapa e os tempos. Por baixo do mapa, uma linha discreta com as próximas pistas e a corrida que está a ganhar a votação |
| **Pilotos** | Toda a gente que já correu aqui, cada um com uma [página dele](#a-página-de-um-piloto) |
| **Classificação** | Os [pontos](#classificação), com os três primeiros num pódio, e o recorde de cada pista |
| **Corridas feitas** | [Todas as corridas](#corridas-feitas), com o replay |
| **Votar** | [A próxima corrida](#votar-na-próxima-corrida) |
| **Mods para sacar** | [Os downloads](#como-funcionam-os-downloads) |

Enquanto há uma corrida, o mapa fica ao lado dos pilotos e continua a mexer.

- **Sou eu**, na página de um piloto, dá a essa pessoa um separador e uma cor só dela no mapa, nos tempos, nas tabelas e nos resultados. Fica só naquele browser e não é uma conta: só se lembra do nome.
- **Cor:** ao lado da língua há sete à escolha. Nesta página, cada browser guarda a sua. Na Pitwall fica guardada no servidor, igual em todos os aparelhos.
- **As próximas pistas** só aparecem com o AssettoServer-AI-Race, e só quando ele muda de pista sozinho (`RacesPerTrack` ou `MinutesPerTrack` no `rotation.yml`). Se a ordem for à sorte, a página diz isso.

## Um botão para entrar na corrida

Em **Pitwall pública → Endereço do jogo**, escreve o nome que aponta para tua casa, por exemplo `o-teu-nome.duckdns.org`. Com o servidor ligado, a página mostra **Entrar na corrida**. Abre o Content Manager no teu servidor, e é lá que se escreve a password. A Pitwall não a dá a ninguém.

O jogo não passa pelo proxy. No router, encaminha estas portas para a máquina do servidor:

| Porta | Para quê |
|---|---|
| 9600 TCP e UDP | O jogo |
| O `HTTP_PORT` do teu servidor, por exemplo 8081 TCP | O Content Manager pergunta aqui os carros, a pista e a porta do jogo |

A segunda também dá para a página de administração do servidor, por isso mantém essa password comprida. Se a porta tiver outro número no router, ou se o teu servidor receber as duas coisas na mesma porta, escreve-a também: `o-teu-nome.duckdns.org:9600`. Se as pessoas entram por Tailscale, escreve o endereço Tailscale e não encaminhes nada.

## Ligar e desligar o servidor

As duas coisas estão desligadas até as ligares em **Pitwall pública**, e cada uma funciona sem a outra.

- **Os visitantes podem ligar o server:** com ele desligado, há um botão no topo da página. Pede a password do servidor e liga-o. É a mesma que usam para entrar, por isso não há uma segunda para partilhar. Quem a confirma é a Pitwall; a página pública nunca a conhece. Arranca com a pista e a categoria que aparecem em cima.
- **Desligar o server quando está vazio:** ao fim de 5, 10, 15, 30 ou 60 minutos só com bots, ou sem ninguém. Quem ainda está a carregar a pista conta como presente. Também conta quando foste tu a ligar o servidor. As duas páginas mostram quanto tempo falta. Quando alguém entra, o tempo volta ao início.

Para isto, o servidor precisa de uma password. Sem ela, qualquer pessoa o podia ligar.

## Votar na próxima corrida

Liga em **Pitwall pública → Votação para a próxima corrida**. A página ganha um separador, **Votar**, aberto sempre que o servidor está ligado.

![A votação, com a imagem de cada pista](vote.png)

1. A página sugere corridas, com a imagem de cada pista: até seis por cada **tipo de corrida** (F1, GT3, karts, etc.), tiradas à sorte das que servem. As últimas em que se correu ficam de fora enquanto houver outras.
2. **Escolher entre todas as pistas** mostra-as todas, com pesquisa. Depois da pista escolhe-se a categoria.
3. **O servidor só muda quando a corrida acabar, nunca antes.** Primeiro fazem-se o treino, a qualificação e a corrida até ao fim. Ganha o tipo com mais votos, e depois a pista com mais votos dentro desse tipo. Toda a gente tem de voltar a entrar, como em qualquer troca de pista.

- **De quanto em quanto:** quantas corridas se fazem numa pista até os votos contarem: 1, 2, 3, 5 ou 10.
- **Ficar na mesma** é uma escolha como as outras. Se ganhar, continuam a pista e a categoria e começa uma votação nova.
- **Se ninguém votar, fica tudo como está.** **Surpresa** e um empate ficam à sorte.
- **O voto pode mudar-se** até a corrida acabar. O chat do jogo lembra toda a gente durante a última corrida.
- **Tu tens prioridade.** Quando mudas a pista ou a categoria na Pitwall, começa uma votação nova. Também podes apagar os votos, no topo da Pitwall.
- **Tipos de corrida** e **Pistas:** tira o visto ao que nunca deve calhar. As categorias de karts só vão para pistas com *kart* ou *gpk* no nome. As que têm bots só vão para pistas com linha de IA. Quando uma categoria tem duas ou mais corridas guardadas, só são sugeridas as pistas dessas. Na lista com todas as pistas podem escolher-se todas.
- **Imagens:** a fotografia que veio com a pista, quando está no servidor (`content/tracks/<pista>/ui/preview.png`, ou na pasta do traçado). O desenho do traçado sai da linha de IA, por isso todas as pistas com bots têm um.
- **Um voto por endereço de internet.** Outro browser não dá outro voto. Duas pessoas na mesma casa partilham um, e quem usar dados móveis pode votar mais uma vez. O código deixa os estranhos de fora. A Pitwall não guarda endereços.

## Classificação

Liga em **Pitwall pública → Classificação**. A página ganha um separador com os pontos dos últimos dias, de cada **mês**, de cada **ano** e de **sempre**, e os três primeiros num pódio. Uma seta diz quantos lugares alguém ganhou ou perdeu desde [o período anterior](#a-melhorar-ou-a-piorar). Se os visitantes não puderem ver as corridas feitas, as últimas aparecem por baixo.

![A classificação](leaderboard.png)

**Cada tipo de corrida tem a sua tabela:** F1, GT3, karts, etc., conforme os grupos das tuas categorias. Os pontos de uma nunca contam na outra. Se preferires uma tabela por cada categoria, muda em **Uma tabela por cada**.

- **Quando se ganham pontos:** no fim de cada corrida com pessoas, pela classificação final do servidor. As corridas contam a partir do momento em que ligas isto.
- **Pontos:** uma lista com o vencedor primeiro. Começa com 25, 18, 15, 12, 10, 8, 6, 4, 2, 1. Se a fizeres maior, pontuam mais lugares.
- **Os lugares contam contra:** toda a gente, com os bots, ou só pessoas. Só com pessoas, uma corrida precisa de pelo menos duas para dar pontos.
- **Mais um ponto pela volta mais rápida**, se quiseres.
- Quem fizer menos de metade das voltas do vencedor não recebe nada.
- **Podes mudar de ideias.** A Pitwall guarda como cada corrida acabou e calcula os pontos quando alguém abre a página, por isso outra lista de pontos também conta para as corridas já feitas.
- **Tirar uma corrida**, por exemplo um teste, faz-se em **Últimas corridas**, na Pitwall.

**Recordes por pista:** a volta mais rápida em cada pista, com quem a fez, o carro e o dia, e por quanto. Um dos últimos 7 dias aparece marcado como novo. Saem das estatísticas dos pilotos, por isso essas também têm de estar ligadas.

Os resultados estão em `results.json`, na pasta de estado da Pitwall. A página só mostra nomes, nunca contas.

**Para começar do zero:** para o servidor, muda o nome a esse ficheiro e volta a ligar. As estatísticas dos pilotos são outro ficheiro, `stats/players.json`, na pasta de dados do servidor, e recomeçam da mesma maneira. Para os números por dia, para a Pitwall e muda o nome a `diary.json` e à pasta `diary`. O servidor tem de estar parado, porque volta a escrevê-las quando se desliga.

## Corridas feitas

A Pitwall grava todas as corridas com pessoas. Vês-las em **Corridas feitas**. Liga lá **Mostrá-las na Pitwall pública** e ela ganha o mesmo separador.

![Uma corrida acabada, com o replay no mapa](replay.png)

- **O replay:** onde estava cada carro, duas vezes por segundo, no mesmo mapa do direto. Não é o replay do jogo: esse é gravado no PC de cada jogador, e o servidor nunca o tem. Corridas com mais de 4 horas guardam todas as voltas, mas o replay acaba aí.
- **O resto:** o resultado final, a melhor volta, o ritmo habitual (a volta do meio, sem contar a primeira), os lugares ganhos, e as posições e os tempos volta a volta. Carrega num nome para seguir esse piloto. As sessões de treino e qualificação antes da corrida aparecem em separadores com todas as voltas das pessoas, marcadas como limpa, corte, box ou não confirmada.
- **Toques:** quem tocou em quem e quando, com um botão para ver o momento. Com o AssettoServer-AI-Race precisas do servidor da imagem da Pitwall, versão 1.23.0 ou mais nova: o do autor não diz à Pitwall quando acontecem.
- **Durante quanto tempo:** de 7 dias a um ano, ou para sempre. São 30 dias se não mudares. Todas juntas (com as sessões) ocupam no máximo 10 GB se não mudares (1 GB a 50 GB, ou sem limite), e depois saem primeiro as mais antigas. Meia hora com 24 carros são cerca de 0,25 MB para o replay, e cerca de 7 KB por volta traçada.
- **O que falta:** uma corrida parada antes do fim, uma só com bots, e uma que estava a decorrer quando a Pitwall reiniciou. Uma pista sem mapa não tem replay.
- Cada corrida tem um link próprio, que podes mandar a qualquer pessoa. Aparecem nomes, nunca contas.

### Noutro disco

As corridas vão para a pasta de estado da Pitwall, a não ser que lhe dês uma pasta noutro disco. O disco pode adormecer: só acorda quando uma corrida acaba, quando alguém abre uma, e uma vez quando a Pitwall arranca.

1. Cria a pasta, com o dono igual ao `user:` do teu `docker-compose.yml`:
   ```
   sudo mkdir -p /media/o-teu-disco/pitwall-corridas
   sudo chown 999:1000 /media/o-teu-disco/pitwall-corridas
   ```
2. Junta-a ao serviço `pitwall`, em `volumes`, e volta a guardar a app:
   ```yaml
      - /media/o-teu-disco/pitwall-corridas:/archive
   ```

As corridas que já tinhas passam para lá sozinhas.

## A página de um piloto

![A página de um piloto, com a corrida ao lado](driver.png)

Carrega num nome em **Pilotos**, na classificação ou numa corrida feita.

- **Totais, forma recente, melhor volta em cada pista,** todas as corridas e as sessões de treino ou qualificação que não acabaram numa corrida (aparecem só para quem fez pelo menos uma volta, nunca em **Corridas feitas**). Carrega numa corrida para a veres toda.
- **O período:** hoje, 7 dias, 30 dias, 6 meses, um ano, ou sempre. Vê abaixo.
- **Comparar com:** escreve um nome, ou escolhe-o. Põe dois pilotos lado a lado: totais, melhores voltas, e quem ficou à frente nas corridas que fizeram juntos.
- **Partilhar** copia um link. Pilotos, comparações e corridas têm todos um.

As corridas vêm da classificação e das corridas feitas, quando estão ligadas. As estatísticas podem desligar-se em **Pitwall pública**, e aí não há páginas de pilotos. As contas Steam nunca aparecem.

### Onde se perde tempo

Duas voltas da mesma pista lado a lado: a tua e a de outra pessoa, ou a tua última volta e a melhor. Abre-se com o botão **Comparar** numa corrida feita (em qualquer volta de uma pessoa), na página de um piloto, numa comparação, ou nas melhores voltas ao lado do mapa. Ao comparar uma volta de uma sessão, podes saltar logo para a mais rápida dessa sessão, a tua melhor ou o recorde da pista.

![Duas voltas da mesma pista, com os sítios onde se perde tempo](laps.png)

- **No mapa:** a vermelho e grosso é onde esta volta perde tempo, a verde e fino é onde ganha.
- **Curva a curva:** quanto, e porquê: travar mais cedo ou mais tarde, mais lento a meio, mais tarde no acelerador. Carrega numa curva para veres as duas linhas de perto.
- **Ao longo da volta:** a diferença, a velocidade e os pedais. Passa por cima das linhas e o mapa mostra o sítio.
- **Também ao vivo:** no painel de um piloto, a volta em curso pinta-se no mapa enquanto conduz, contra a sua melhor volta ou a mais rápida dos outros. O resto da pista fica com as cores da volta anterior, mais escuras. No fim de cada volta uma linha diz como correu e onde se perdeu mais. Escolhe **nada** para teres o mapa simples.
- **Que voltas:** de cada piloto com cada carro, a melhor e a última sem cortes, mais todas as voltas de pessoas em Treino, Qualificação e Corrida (marcadas como limpa, corte, box ou não confirmada). As voltas dos bots não aparecem. Guardam-se desde o primeiro arranque desta versão, enquanto a Pitwall pública e as estatísticas estão ligadas. No AssettoServer-AI-Race, as voltas com corte em treino e qualificação não chegam do server; na corrida, quando há voltas limpas e com corte misturadas, a marca fica não confirmada. As voltas de antes não se podem ver assim: delas só ficou o tempo.
- **O que o server diz:** o AssettoServer-AI-Race diz quanto se carrega no acelerador, e do travão só se está carregado. O AssettoServer normal e o server original não dizem os pedais, por isso a travagem calcula-se pela velocidade. Ninguém instala nada.
- **Que rigor tem:** o tempo da volta é o do jogo. Pelo meio, as posições chegam algumas vezes por segundo, por isso pode haver uns metros ou centésimos de erro.
- **Onde está:** as melhores e últimas voltas vão para a pasta `laps` do [outro disco](#noutro-disco) (ou a pasta de estado), escritas uma vez por dia a partir de `laps.json`. As voltas por sessão vão para a pasta `sessions` (um ficheiro pequeno por sessão, escrito quando a sessão acaba ou o server para), e partilham o limite de retenção das corridas feitas. Enquanto a sessão decorre, cada volta é escrita em `session.jsonl.gz`, na pasta de estado, mal acaba. Por isso, reiniciar ou atualizar o Pitwall a meio só perde a volta em curso e o que se conduzir enquanto está desligado.
- **Bots, para os afinar:** enquanto há pessoas na pista, as voltas dos bots também ficam gravadas, na pasta `bot-laps` ao lado das corridas feitas, até 200 MB no total. Servem para ver onde os bots guiam de uma forma que ninguém guia, e não aparecem na Pitwall pública. As pessoas não têm nome nesses ficheiros. Deixam de ser gravadas quando desligas as corridas feitas.

### A melhorar ou a piorar

Escolhe um período nas páginas dos pilotos, ao comparar dois, na classificação ou nos recordes por pista. Tudo na página passa a ser só desses dias, e o browser lembra-se da escolha. Os resultados antigos deixam de esconder o que alguém já aprendeu.

- **Comparado com o período anterior:** 7 dias com os 7 dias antes, 30 com 30, etc. Os dois têm sempre o mesmo número de dias, por isso uma semana que acabou de começar não fica a perder.
- **Na página de um piloto:** ritmo, voltas sem cortes, toques por 100 km, segurança e lugar médio, cada um melhor ou pior do que antes. O ritmo só compara melhores voltas na mesma pista com o mesmo carro.
- **Melhores voltas aqui:** enquanto uma pista está ao vivo, as voltas mais rápidas dela ficam ao lado do mapa, com um período próprio.
- **Desde quando:** as voltas e a distância contam-se por dia desde o primeiro arranque desta versão. De antes, a Pitwall aproveita as melhores voltas que têm data e as corridas da classificação. O AssettoServer-AI-Race tem a melhor volta de cada uma das últimas 8 semanas. Enquanto não houver dois períodos completos, a página diz isso e não mostra os totais de antes.
- **Onde está:** um ficheiro pequeno por mês, na pasta `diary` do [outro disco](#noutro-disco), ou então na pasta de estado. Fica para sempre. Nesse disco só se escreve uma vez por dia; o dia que está a decorrer fica em `diary.json`, na pasta de estado.

## Tudo sobre um carro em pista

Carrega num nome dos tempos ou num carro do mapa. Abre-se um painel que enche a janela. No computador cabe tudo sem scroll, por isso pode ficar aberto num segundo monitor: carrega em **Ecrã inteiro**. O ecrã não se apaga. **Esc** fecha.

- **Neste momento:** velocidade, mudança, rotações, pedais, e como vai a volta comparada com a melhor dele, naquele ponto da pista.
- **O carro:** pneus, travões, combustível, motor, caixa, danos e forças. Vê em baixo.
- **Contra os outros:** quem vai à frente e atrás, a quantos segundos e metros, e quem fez a melhor última volta. Carrega em qualquer nome para passares a esse piloto.
- **Volta a volta:** as voltas desde o início da sessão, com setores, posição e velocidade máxima.
- **Neste servidor até agora:** corridas, vitórias, pódios, distância, segurança e a melhor volta em cada pista.

Com **Sou eu**, o painel abre sozinho sempre que estiveres em pista.

### Pneus, travões, combustível e danos

O servidor não sabe isto. Só o jogo de cada piloto sabe, por isso é cada jogo que o envia. Para ligar, abre **Pitwall pública** na Pitwall:

1. **Endereço da página:** o que as pessoas abrem, por exemplo `https://corridas.o-teu-nome.duckdns.org`.
2. **Dados dos carros:** ligado. Guarda e volta a ligar o servidor.

Os pilotos não instalam nada. Quando entram, o [Custom Shaders Patch](https://acstuff.club/patch/) vai buscar um pequeno script à tua página e corre-o enquanto estiverem no servidor. Quem joga sem o patch não tem estes dados no painel. O resto funciona na mesma.

- **O que é enviado:** o estado do próprio carro, quatro vezes por segundo. Nenhuma conta, nenhum ficheiro, nada sobre o computador. Podes ler [o script todo](../web/telemetry.lua).
- **Quem vê:** as mesmas pessoas que veem a corrida. Não fica guardado: desaparece segundos depois de o carro sair.
- **Avisa os pilotos.** Aparece uma mensagem curta no jogo quando entram.
- **Cores:** azul é frio, verde está bom, laranja e vermelho é quente demais, sempre ao lado do número. Cada pneu tem três faixas: fora, meio e dentro.
- **Um traço nos travões** quer dizer que esse carro não tem temperatura de travões no jogo.
- **Os bots** só têm o desgaste dos pneus.

A Pitwall guarda isto como `[SCRIPT_90-PITWALL]` em `cfg/csp_extra_options.ini` e não mexe no resto do ficheiro. Se desligares, sai de lá.

*Bom saber:* os tempos por volta vêm do jogo e são exatos. Os setores e as diferenças são calculados pela posição dos carros, cinco vezes por segundo, por isso podem falhar por centésimos. Com o AssettoServer-AI-Race, os dados ao vivo precisam de `LiveView: true` em `cfg/plugin_web_portal_cfg.yml`, que já vem assim.

## Como funcionam os downloads

- Quando instalas um mod na página **Mods**, escolhes o que as pessoas recebem: **o ficheiro**, **só um link** para o site do autor, ou **nada**. Com o ficheiro, aparece sozinho na página.
- Alguns carros trazem os dados numa pasta aberta, e o server do jogo recusa-os. O Pitwall empacota-os (`data.acd`) e deixa aqui um zip novo, com `(Pitwall)` no nome. **Todos têm de usar esse, tu incluído:** com o ficheiro do autor ninguém consegue entrar com esse carro.
- Estão num separador só deles, **Mods para sacar**, com o número dos que ainda faltam.
- Cada mod é um download próprio, por isso ninguém tem de sacar tudo outra vez por causa de um novo. A página marca o que cada pessoa já tem. Isso fica no browser dela: noutro browser começa do zero.
- Os ficheiros que puseres à mão na pasta (zip, rar, 7z, txt, pdf) aparecem em **Pitwall pública**, escondidos, até os mostrares. Dá jeito para packs que já tinhas.
- Se desfizeres um mod que era novo, o download dele fica escondido.
- Dá para parar um download e continuá-lo depois.

**Respeita os autores.** Muitos não deixam voltar a partilhar os ficheiros: para esses, usa o link. Nunca partilhes carros ou pistas do jogo ou dos packs pagos.

## Opções

| No docker-compose.yml | O que faz |
|---|---|
| `FEED_PORT` (pitwall) | Liga a entrega de dados à Pitwall pública. Sem isto, a página não existe |
| `PITWALL_SHARE` (os dois) | A pasta dos downloads dentro do contentor. Por defeito `/share` |
| `FEED_URL` (pitwall-friends) | Onde a Pitwall entrega os dados |
| `MAX_DOWNLOADS` (pitwall-friends) | Downloads ao mesmo tempo. Por defeito 6 |
| `PORT` (pitwall-friends) | Porta da página dentro do contentor. Por defeito 8097 |

## Quando algo falha

| O que vês | O que fazer |
|---|---|
| **Pitwall pública** diz que é preciso juntar primeiro | Falta `FEED_PORT` no serviço `pitwall`. |
| A página diz que não consegue chegar ao server | `pitwall` e `pitwall-friends` precisam da mesma rede (`friends`), e o `FEED_URL` da mesma porta que o `FEED_PORT`. |
| **Entrar na corrida** abre o Content Manager, mas não encontra o servidor | As portas do jogo não estão encaminhadas para o servidor, ou o endereço precisa de outra porta. Experimenta de fora de casa: há routers que não deixam usar o próprio endereço por dentro. |
| O painel fica à espera dos dados do carro | O servidor não voltou a ligar desde que ativaste isto, o piloto não tem o Custom Shaders Patch, ou o endereço da página está errado. |
| O painel de um piloto fica vazio | Com o AssettoServer-AI-Race: o `LiveView` está desligado em `cfg/plugin_web_portal_cfg.yml`. Liga-o e reinicia o servidor. |
| A Pitwall não consegue escrever na pasta | O dono é outro. Corre outra vez o `chown` do passo 1. |
| "Demasiados códigos errados" | Depois de 8 códigos errados, esse endereço espera 15 minutos. |
| O proxy diz 502 | O endereço ou a porta do passo 2 não é o que está no proxy. |

**Limites:** 8 códigos errados por endereço e 200 no total, e depois 15 minutos de espera. Um código novo fecha a porta a quem só tem o antigo. A página pede aos motores de busca que não a mostrem.
