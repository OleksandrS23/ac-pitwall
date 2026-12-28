# Uma página para os amigos

[English](friends.md)

Uma página à parte onde os teus amigos veem a corrida ao vivo, no mapa e nos tempos, e sacam os mods que lhes faltam. Abre em qualquer browser, sem Tailscale. Nada ali muda o servidor.

É opcional, e está desligada até a ligares.

![A página dos amigos, com a ficha de um piloto aberta](friends.png)

*Imagem da demonstração, com pistas, carros e pilotos inventados.*

## O que podem e não podem fazer

| | |
|---|---|
| Ver o mapa, as posições, as voltas, os tempos e a meteorologia | Sim, quem tiver o endereço. Também podes pedir um código aqui |
| Ver tudo sobre um piloto | O mesmo |
| Sacar mods | Só com o teu código |
| Mudar alguma coisa, ou ver as definições, o chat ou as passwords | Não |

Corre num contentor só dela (`pitwall-friends`). Esse contentor não tem nenhuma password do jogo, nenhum ficheiro dele, nem forma de dar ordens. Só recebe da Pitwall o que a página mostra. **A Pitwall continua privada: nunca ponhas a porta 8095 na internet.**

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

  # The page for your friends. It has no password and no file of the game: only the downloads, read only.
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

Na Pitwall, abre **Amigos**:

- **Ligada**, o nome da página e uma mensagem, por exemplo quando correm.
- **Downloads**, e o código para dares aos amigos. Se o deixares vazio, a Pitwall inventa um.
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

## Tudo sobre um piloto

Carrega num nome da lista ou num carro do mapa. A ficha mostra:

- **Neste momento:** velocidade, mudança, rotações, acelerador, travão, e como vai a volta comparada com a melhor dele, naquele ponto da pista.
- **Contra os outros:** quem vai à frente e atrás, a quantos segundos e metros, e quem fez a melhor última volta. Carrega num deles para passares à ficha dele.
- **Volta a volta:** todas as voltas desde o início da sessão, com setores, posição e velocidade máxima.
- **Neste servidor até agora:** corridas, vitórias, pódios, distância, segurança e a melhor volta em cada pista.

Com **Sou eu**, a ficha abre sozinha sempre que estiveres em pista. Fica só naquele browser e não é uma conta: só se lembra do nome.

Por baixo da corrida há uma lista de quem já correu no servidor, que também funciona com ele desligado. Podes desligar estas estatísticas em **Amigos**. As contas Steam nunca aparecem.

*Bom saber:* os tempos por volta vêm do jogo e são exatos. Os setores e as diferenças são calculados pela posição dos carros, cinco vezes por segundo, por isso podem falhar por centésimos. O desgaste dos pneus só se sabe nos bots: o servidor não conhece o dos jogadores. Os dados ao vivo precisam de `LiveView: true` em `cfg/plugin_web_portal_cfg.yml`, que já vem assim.

## Como funcionam os downloads

- Quando instalas um mod na página **Mods**, escolhes o que os amigos recebem: **o ficheiro**, **só um link** para o site do autor, ou **nada**. Com o ficheiro, aparece sozinho na página deles.
- Estão num separador só deles, **Mods para sacar**, com o número dos que ainda faltam.
- Cada mod é um download próprio, por isso ninguém tem de sacar tudo outra vez por causa de um novo. A página marca o que cada amigo já tem. Isso fica no browser dele: noutro browser começa do zero.
- Os ficheiros que puseres à mão na pasta (zip, rar, 7z, txt, pdf) aparecem em **Amigos**, escondidos, até os mostrares. Dá jeito para packs que já tinhas.
- Se desfizeres um mod que era novo, o download dele fica escondido.
- Dá para parar um download e continuá-lo depois.

**Respeita os autores.** Muitos não deixam voltar a partilhar os ficheiros: para esses, usa o link. Nunca partilhes carros ou pistas do jogo ou dos packs pagos.

## Opções

| No docker-compose.yml | O que faz |
|---|---|
| `FEED_PORT` (pitwall) | Liga a entrega de dados à página dos amigos. Sem isto, a página não existe |
| `PITWALL_SHARE` (os dois) | A pasta dos downloads dentro do contentor. Por defeito `/share` |
| `FEED_URL` (pitwall-friends) | Onde a Pitwall entrega os dados |
| `MAX_DOWNLOADS` (pitwall-friends) | Downloads ao mesmo tempo. Por defeito 6 |
| `PORT` (pitwall-friends) | Porta da página dentro do contentor. Por defeito 8097 |

## Quando algo falha

| O que vês | O que fazer |
|---|---|
| **Amigos** diz que é preciso juntar primeiro | Falta `FEED_PORT` no serviço `pitwall`. |
| A página diz que não consegue chegar ao server | `pitwall` e `pitwall-friends` precisam da mesma rede (`friends`), e o `FEED_URL` da mesma porta que o `FEED_PORT`. |
| A ficha de um piloto fica vazia | O `LiveView` está desligado em `cfg/plugin_web_portal_cfg.yml`. Liga-o e reinicia o servidor. |
| A Pitwall não consegue escrever na pasta | O dono é outro. Corre outra vez o `chown` do passo 1. |
| "Demasiados códigos errados" | Depois de 8 códigos errados, esse endereço espera 15 minutos. |
| O proxy diz 502 | O endereço ou a porta do passo 2 não é o que está no proxy. |

**Limites:** 8 códigos errados por endereço e 200 no total, e depois 15 minutos de espera. Um código novo fecha a porta a quem só tem o antigo. A página pede aos motores de busca que não a mostrem.
