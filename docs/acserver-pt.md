# Com o servidor original do jogo

[In English](acserver.md)

A Pitwall também funciona com o `acServer`, o servidor que vem com o Assetto Corsa, em Docker no Linux.

> **Só foi testado em simulação:** com uma imitação que fala o mesmo protocolo, nunca com o `acServer` a sério nem com o jogo. Se encontrares um bug, [abre um issue](https://github.com/OleksandrS23/ac-pitwall/issues) ou manda um pull request com a correção.

Se puderes escolher, usa o [AssettoServer normal](assettoserver-pt.md): faz mais, e foi mais testado.

## O que muda

| | |
|---|---|
| **Funciona igual** | Mapa em direto, tempos e voltas, sessões, chat, expulsar e bloquear, pistas, categorias, corridas guardadas, regras só para uma corrida, mods, desfazer, as corridas feitas com o seu replay, e a página dos amigos com a votação, a classificação e o painel de cada piloto. |
| **Guardado pela Pitwall** | Estatísticas dos pilotos, como no [AssettoServer normal](assettoserver-pt.md#bom-saber). |
| **Só a partir do próximo arranque** | Hora do dia, céu e aderência. Este servidor não os consegue mudar enquanto corre. |
| **Não há** | Chuva, bots de corrida, safety car, setores, paragens nas boxes, ping, e as definições que só o AssettoServer tem. |
| **Com reinício** | Mudar de pista ou de categoria reinicia sempre o servidor, por isso todos têm de voltar a entrar. |

## Pôr a funcionar

O programa é da Kunos Simulazioni, por isso a Pitwall não o pode trazer. Descarregas com a tua conta Steam (app 302550), e tem de correr num contentor Docker só dele, arrancado a partir da pasta que tem lá dentro `cfg` e `content`.

Depois corre [o instalador](../README.md#install) na máquina do servidor. Ele encontra o servidor pelo programa, `acServer`, põe-no na mesma rede do Docker que a Pitwall, e diz o que falta fazer. Se não perceber que servidor é, pergunta. Não muda nenhum ficheiro do servidor.

Abre a Pitwall e carrega em **Reiniciar**. A partir daí já mostra os carros.

### À mão

1. Dá ao servidor uma `ADMIN_PASSWORD` no `cfg/server_cfg.ini`.
2. Segue [os passos à mão](../README.md#install) a partir do passo 2. A pasta dos dados é a que tem lá dentro `cfg` e `content`, e tem de pertencer ao utilizador que puseres em `user:`.
3. Os dois contentores têm de estar **na mesma rede do Docker**, porque o servidor manda as posições dos carros diretamente à Pitwall:
   ```
   docker network create pitwall-game
   docker network connect pitwall-game acserver
   ```
   Depois junta a rede ao `docker-compose.yml` da Pitwall, diz que servidor é, e usa o nome do contentor dele como endereço:
   ```yaml
   services:
     pitwall:
       environment:
         AC_SERVER: acserver
         AC_URL: http://acserver:8081  # a HTTP_PORT do server_cfg.ini
       networks: [web, guard, game]
     pitwall-guard:
       environment:
         AC_CONTAINER: acserver

   networks:
     game:
       name: pitwall-game
       external: true
   ```
   E [mantém a rede](assettoserver-pt.md#manter-a-rede).
4. Abre a Pitwall e carrega em **Reiniciar**. A partir daí já mostra os carros.

## O que acontece aos teus ficheiros

- Da primeira vez, a Pitwall copia o teu `cfg/server_cfg.ini` para `cfg/pitwall_base.ini`. Passa a ser a base de todas as corridas. A pista que lá está fica a primeira pista, e o teu `cfg/entry_list.ini` a primeira categoria, chamada Main.
- **Em cada arranque pela Pitwall, o `cfg/server_cfg.ini` e o `cfg/entry_list.ini` são escritos de novo**, a partir da base, da pista e da categoria. Muda as coisas na Pitwall, ou no `cfg/pitwall_base.ini`.
- A mensagem de boas-vindas fica em `cfg/welcome.txt`, e as opções do Custom Shaders Patch em `cfg/csp_extra_options.ini`. Se a tua mensagem tinha essas opções no fim, passam para lá. Em cada arranque a Pitwall junta as duas em `cfg/pitwall_welcome.txt`, que é o ficheiro que o servidor lê.
- Para voltar atrás, para o servidor e copia `cfg/pitwall_base.ini` para cima de `cfg/server_cfg.ini`, e `presets/classes/main/entry_list.ini` para cima de `cfg/entry_list.ini`.

## Bom saber

- O servidor só manda os dados a um programa. Outro que use `UDP_PLUGIN_ADDRESS`, como o stracker, deixa de os receber.
- Não publiques as portas 11000 e 12000. Só os dois contentores as usam.
- Os comandos em **Avançado** são os do próprio servidor, como `ballast 0 30`. Ele não responde, por isso a Pitwall não sabe dizer se resultaram.
- Até alguém acabar uma volta, a aderência mostrada é a do arranque.
- A página dos amigos só mostra os dados de um carro (pneus, combustível, danos) de quem tem o Custom Shaders Patch.
- O mapa vem do `ai/fast_lane.ai` na pasta da pista. Sem ele, não há mapa.

## Quando algo falha

- **"O server não diz à Pitwall onde estão os carros":** o servidor foi ligado sem a Pitwall. Reinicia-o a partir de lá. Se o aviso continuar, os dois não estão na mesma rede do Docker, ou o `AC_URL` não tem o nome do contentor.
- **A Pitwall pensa que é o AssettoServer:** falta `AC_SERVER: acserver`.
- **O servidor não arranca:** a razão está em **Avançado → Ver registo do Docker**.
