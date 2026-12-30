# Um servidor privado do zero

[English](private-server.md)

No fim tens um servidor privado de Assetto Corsa com bots, e a Pitwall para o gerir, num computador pequeno em casa. Não é preciso programar. Conta com cerca de uma hora, quase toda a copiar ficheiros.

Já tens o [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race), o [AssettoServer normal](assettoserver-pt.md) ou o [servidor original do jogo](acserver-pt.md) a correr em Docker? Então segue antes o [Install](../README.md#install).

## Precisas de

- Um computador que fique ligado, com [ZimaOS](https://www.zimaspace.com/zimaos), [CasaOS](https://casaos.io) ou qualquer Linux com Docker. 4 núcleos, 8 GB de memória e 20 GB livres em disco chegam bem.
- Um PC com o Assetto Corsa instalado. O servidor precisa de alguns ficheiros dos carros e das pistas, e esses vêm do teu jogo.
- [Tailscale](https://tailscale.com) no servidor e no teu telemóvel ou PC. A Pitwall só abre por aí.

## 1. Correr o instalador

No servidor, por SSH ou no terminal dele:

```
bash -c "$(curl -fsSL https://raw.githubusercontent.com/OleksandrS23/ac-pitwall/main/install.sh)"
```

Pergunta onde pôr as coisas, em que endereço abre a Pitwall, se queres uma [Pitwall pública](pagina-dos-amigos.md) e onde ficam os mods para sacar, e o fuso horário. Descobre sozinho a maior parte das respostas: carrega em Enter para as aceitar. No fim mostra o que vai fazer, e **não muda nada antes de dizeres que sim**.

- **ZimaOS ou CasaOS:** cria as pastas e escreve o ficheiro. Depois carrega em **+ → Install a customized app** e cola-o, para aparecer ao lado das outras apps.
- **Noutro Linux qualquer:** liga tudo.

Queres ver primeiro? Junta ` _ --dry-run` ao fim da linha, para só mostrar o ficheiro. Também podes [ler o instalador](../install.sh) ou [fazer à mão](#à-mão).

## 2. Copiar os carros e as pistas

No PC com o jogo, abre a Linha de Comandos e corre isto. Se o jogo estiver noutra pasta, muda a primeira linha.

```
set AC=C:\Program Files (x86)\Steam\steamapps\common\assettocorsa
set OUT=%USERPROFILE%\Desktop\ac-data
robocopy "%AC%\content\cars" "%OUT%\content\cars" data.acd collider.kn5 ui_car.json ui_skin.json preview.jpg /S
robocopy "%AC%\content\tracks" "%OUT%\content\tracks" *.kn5 *.ini *.ai *.json map.png preview.png /S
robocopy "%AC%\system\data" "%OUT%\system\data" surfaces.ini
```

Fica uma pasta `ac-data` no ambiente de trabalho, sem as texturas e os sons, que o servidor não usa. O que ocupa mais são as pistas: apaga as que não quiseres.

Copia as pastas **content** e **system** que estão lá dentro para a pasta `assetto-corsa/data` que o instalador mostrou, por exemplo `/DATA/AppData/assetto-corsa/data`. No ZimaOS e no CasaOS é na app Files. O servidor arranca no Nordschleife com carros GT3, por isso deixa ficar o `ks_nordschleife` e os carros GT3.

## 3. Abrir a Pitwall

Abre `http://<endereço Tailscale>:8095` na primeira hora e cria a password da página. O idioma muda-se em cima, à direita. Deve dizer Nordschleife · GT3. Carrega em **Ligar**.

O servidor inventou duas passwords:

- A que os teus amigos precisam para entrar. Vê-a ou muda-a em **Definições**.
- A de administrador, comprida de propósito. Deixa-a estar ou põe outra comprida: também abre a página de administração do próprio servidor.

As pistas novas aparecem em **Pistas**, para juntar com um botão. Os grupos de carros fazem-se em **Categorias**.

## 4. Deixar entrar os amigos

Toda a gente precisa do [Content Manager](https://assettocorsa.club/content-manager.html), do [Custom Shaders Patch](https://acstuff.club/patch/) e dos mesmos carros e pistas. Há duas formas de chegar ao servidor:

- **Tailscale (mais seguro):** partilha o servidor com cada amigo no site do Tailscale. Nada fica aberto à internet.
- **Pela internet:** no router, encaminha estas portas para o servidor: **9600 TCP e UDP**, e **8081 TCP**. Nunca encaminhes a 8095 (Pitwall). A porta 8081 também tem a página de administração do servidor, por isso mantém a password de administrador comprida.

No Content Manager: **Drive → Online**, junta `<endereço>:8081` e entra com a password.

## Quando algo falha

| O que vês | O que fazer |
|---|---|
| "The cars and tracks are missing" no registo | As pastas não estão no sítio. Tem de haver `data/content/cars`, `data/content/tracks` e `data/system/data/surfaces.ini`. |
| "Permission denied" no registo | Os números a seguir a `user:` não são os do dono das pastas. Vê com `ls -ln` na pasta `assetto-corsa`, e dá-lha com `sudo chown -R <números> <pasta>`. |
| A Pitwall não abre | O Tailscale tem de estar ligado no aparelho que estás a usar, e o endereço no ficheiro tem de ser o do servidor. |
| Uma categoria diz que faltam carros | Copia esses carros do jogo, como no passo 2. |
| Os bots não andam numa pista | Não tem linha de IA, ou é antiga. A página **Pistas** diz quais. |
| Um amigo é expulso ao entrar | O carro ou a pista dele é outra versão. Todos precisam dos mesmos ficheiros. |

**Mods:** larga o ficheiro do carro ou da pista, tal como veio do site, na página **Mods**. Quem jogar instala-o também no próprio jogo. Muitos autores pedem para não voltar a publicar os ficheiros deles: manda aos amigos o link do mod.

**Uma Pitwall pública**, uma página para ver a corrida e sacar os mods em qualquer browser: [como se liga](pagina-dos-amigos.md).

**Atualizar:** a Pitwall e o servidor do jogo vão buscar a imagem mais recente sempre que a app é atualizada ou guardada outra vez, ou com `docker compose up -d` na pasta do ficheiro.

## À mão

Sem o instalador, no ZimaOS, no CasaOS ou em qualquer Linux:

1. Cria as pastas. `/DATA/AppData` é onde o ZimaOS e o CasaOS guardam as apps: com outra pasta, muda-a aqui e no ficheiro.
   ```
   sudo mkdir -p /DATA/AppData/assetto-corsa/data/content /DATA/AppData/assetto-corsa/data/system/data /DATA/AppData/pitwall/state
   sudo chown -R $(id -u):$(id -g) /DATA/AppData/assetto-corsa /DATA/AppData/pitwall
   ```
2. Pega no [`docker-compose.yml`](../examples/private-server/docker-compose.yml) e muda as linhas marcadas com `<--`: o utilizador, em dois sítios (`id -u && id -g` mostra os números), o fuso horário, e o endereço Tailscale, em dois sítios (`tailscale ip -4`, ou na app do Tailscale).
3. Liga: **+ → Install a customized app** no ZimaOS e no CasaOS, `docker compose up -d` nos outros. Continua no passo 2 lá de cima.

**O que está na imagem do servidor:** o [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race), com a licença AGPL e algumas mudanças. Duas correções também foram enviadas ao autor: o fim das corridas por tempo, e o servidor ir abaixo em estradas muito estreitas. Desde a 1.23.0 os bots também chocam menos uns com os outros, e o servidor diz à Pitwall quem tocou em quem. Desde a 1.24.0 os carros deles também inclinam na suspensão, e escorregam conforme o peso e os pneus. Desde a 1.24.1 também respeitam os drivers nas boxes e à saída delas, em Practice e Qualifying, e um bot que sai largo segue pela relva em vez de parar como se houvesse uma parede. Desde a 1.25.0, passar ao lado da saída das boxes já não conta como volta de boxes. Desde a 1.26.1, um bot ao lado de um jogador pensa pelos dois: deixa-lhe o espaço de que vai precisar, desiste a tempo quando não cabem dois e trava para quem está a voltar à pista. O código está [aqui](https://github.com/OleksandrS23/AssettoServer-AI-Race/tree/pitwall), e a imagem faz-se [assim](../server). **Instalaste antes da 1.17.0?** O teu servidor continua a compilar-se com o `start.sh` e funciona como até agora. Para mudar para a imagem, faz o passo 2 desta lista com as mesmas pastas: as definições, os carros e as pistas ficam.
