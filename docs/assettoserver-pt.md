# Com o AssettoServer normal

[In English](assettoserver.md)

A Pitwall também funciona com o [AssettoServer normal](https://github.com/compujuckel/AssettoServer), em Docker no Linux. Só foi testado em simulação: a 0.0.54 e a 0.0.55-pre50 a sério, mas com pilotos simulados em vez do jogo. Se encontrares um bug, [abre um issue](https://github.com/OleksandrS23/ac-pitwall/issues) ou manda um pull request com a correção.

## O que muda

| | |
|---|---|
| **Funciona igual** | Mapa em direto, tempos e voltas, sessão, tempo e hora, chat, expulsar e bloquear, pistas, categorias, definições, corridas guardadas, regras só para uma corrida, mods, desfazer, as corridas feitas com o seu replay, e a Pitwall pública com a votação, a classificação e o painel de cada piloto. |
| **Guardado pela Pitwall** | Estatísticas dos pilotos: corridas, vitórias, pódios, voltas, melhores voltas, distância e toques. |
| **Não há** | Bots de corrida, safety car, setores, paragens nas boxes e ping. Vêm dos plugins do [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race). |
| **Com reinício** | Mudar de pista ou de categoria reinicia sempre o servidor, por isso todos têm de voltar a entrar. |

## Pôr a funcionar

Corre [o instalador](../README.md#install) na máquina do servidor. Ele encontra o servidor, põe-no na mesma rede do Docker que a Pitwall, e diz o que falta fazer. Não muda nenhum ficheiro do servidor.

Depois abre a Pitwall e carrega em **Reiniciar**. A partir daí já mostra os carros.

### À mão

1. Dá ao servidor uma `ADMIN_PASSWORD` no `cfg/server_cfg.ini`, com 8 caracteres ou mais e sem acentos.
2. Segue [os passos à mão](../README.md#install) a partir do passo 2. A pasta dos dados é a que tem lá dentro `cfg` e `content`, e tem de pertencer ao utilizador que puseres em `user:`.
3. Os dois contentores têm de estar **na mesma rede do Docker**, porque o servidor manda as posições dos carros diretamente à Pitwall. Por exemplo, cria uma:
   ```
   docker network create pitwall-game
   docker network connect pitwall-game assetto-corsa
   ```
   e junta-a ao `docker-compose.yml` da Pitwall, com o nome do contentor do servidor como endereço:
   ```yaml
   services:
     pitwall:
       environment:
         AC_URL: http://assetto-corsa:8081  # a HTTP_PORT do server_cfg.ini
       networks: [web, guard, game]

   networks:
     game:
       name: pitwall-game
       external: true
   ```
   E [mantém a rede](#manter-a-rede).
4. Abre a Pitwall e carrega em **Reiniciar**. A partir daí já mostra os carros.

### Manter a rede

Uma rede junta com `docker network connect` perde-se quando o contentor é criado de novo, por exemplo numa atualização. Por isso põe-na também no compose do servidor:

```yaml
services:
  assetto-corsa:
    networks: [default, game]  # e as outras que já lá estiverem

networks:
  game:
    name: pitwall-game
    external: true
```

## O que acontece aos teus ficheiros

- Da primeira vez, a Pitwall copia o teu `cfg/server_cfg.ini` para `cfg/pitwall_base.ini`. Passa a ser a base de todas as corridas. A pista que lá está fica a primeira pista, e o teu `cfg/entry_list.ini` a primeira categoria, chamada Main.
- **Em cada arranque pela Pitwall, o `cfg/server_cfg.ini` e o `cfg/entry_list.ini` são escritos de novo**, a partir da base, da pista e da categoria. Muda as coisas na Pitwall, ou no `cfg/pitwall_base.ini`.
- No `cfg/extra_cfg.yml` liga `EnableLegacyPluginInterface` e dá um número a `RconPort` (9700) quando não tem nenhum. Liga também `MissingTrackParams`, em `IgnoreConfigurationErrors`: sem isso o servidor não arranca numa pista de que não sabe o fuso horário. Com um céu escolhido na Pitwall, liga `EnableWeatherFx`.
- Não publiques as portas 9700 (RCON), 11000 e 12000. Só os dois contentores as usam. Um servidor com `network_mode: host` tem-nas abertas na máquina, por isso não as abras no router.
- Para voltar atrás, para o servidor e copia o `cfg/pitwall_base.ini` por cima do `cfg/server_cfg.ini`, e o `presets/classes/main/entry_list.ini` por cima do `cfg/entry_list.ini`.

## Bom saber

- O servidor só manda os dados a um programa. Outro que use `UDP_PLUGIN_ADDRESS`, como o stracker, deixa de os receber.
- A versão 0.0.54 nunca sai de uma corrida sozinha. A Pitwall passa à sessão seguinte depois do tempo dos resultados.
- O mapa vem do `ai/fast_lane.ai` da pasta da pista. Sem ele, não há mapa.
- As estatísticas contam desde o primeiro arranque com a Pitwall, e só enquanto a Pitwall está ligada. Ficam em `stats/players.json`, na pasta de dados, e desligam-se em **Pitwall pública**. Para começar do zero, muda o nome a esse ficheiro: aqui não é preciso parar o servidor. Uma corrida conta quando alguém a acaba, para quem deu pelo menos uma volta. Com um só piloto não há vitória.
- Os lugares com trânsito (`AI=auto` ou `AI=fixed`) ficam como estão, mas a Pitwall não mostra esse trânsito.

## Opções

No ambiente do contentor `pitwall`. Normalmente não é preciso nenhuma.

| | |
|---|---|
| `AC_SERVER` | `assettoserver`, `ai-race` ou [`acserver`](acserver-pt.md). Sem ela, a Pitwall vê pelos ficheiros qual é o servidor. É precisa quando se muda de um para o outro com a mesma pasta. |
| `PLUGIN_ADDRESS` | Endereço e porta onde o servidor chega à Pitwall, como `172.20.0.5:12000`. Tem de ser um endereço IP. |
| `PLUGIN_PORT` | A porta onde a Pitwall ouve, 12000. |

## Quando algo falha

- **"O server não diz à Pitwall onde estão os carros":** o servidor foi ligado sem a Pitwall. Reinicia-o a partir de lá. Se o aviso ficar, os dois não estão na mesma rede do Docker, ou o `AC_URL` tem o endereço da máquina em vez do nome do contentor.
- **O servidor não arranca:** a razão está em **Avançado → Ver registo do Docker**.
- **"O server recusou a password de administrador":** foi mudada num ficheiro. Reinicia o servidor a partir da Pitwall.
