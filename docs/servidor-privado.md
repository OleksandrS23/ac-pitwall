# Um servidor privado do zero

[English](private-server.md)

No fim tens um servidor privado de Assetto Corsa com bots, e a Pitwall para o gerir, num computador pequeno em casa. Não é preciso programar. Conta com cerca de uma hora, quase toda a copiar ficheiros.

Já tens o [AssettoServer-AI-Race](https://github.com/ProfessorTee/AssettoServer-AI-Race) a correr em Docker? Então segue antes o [Install](../README.md#install).

## Precisas de

- Um computador que fique ligado, com [ZimaOS](https://www.zimaspace.com/zimaos), [CasaOS](https://casaos.io) ou qualquer Linux com Docker. 4 núcleos, 8 GB de memória e 20 GB livres em disco chegam bem.
- Um PC com o Assetto Corsa instalado. O servidor precisa de alguns ficheiros dos carros e das pistas, e esses vêm do teu jogo.
- [Tailscale](https://tailscale.com) no servidor e no teu telemóvel ou PC. A Pitwall só abre por aí.

Os comandos dos passos 1 e 2 correm no servidor: por SSH ou no terminal dele. `/DATA/AppData` é onde o ZimaOS e o CasaOS guardam as apps. Noutro Linux funciona tal como está, ou usa uma pasta tua: nesse caso muda-a em todo o lado, nos comandos e no ficheiro do passo 4.

## 1. Criar as pastas

```
sudo mkdir -p /DATA/AppData/assetto-corsa/server /DATA/AppData/assetto-corsa/data/content /DATA/AppData/assetto-corsa/data/system/data /DATA/AppData/pitwall/state
sudo curl -fsSL https://raw.githubusercontent.com/OleksandrS23/ac-pitwall/main/examples/private-server/start.sh -o /DATA/AppData/assetto-corsa/server/start.sh
sudo chown -R $(id -u):$(id -g) /DATA/AppData/assetto-corsa /DATA/AppData/pitwall
```

O [`start.sh`](../examples/private-server/start.sh) vai buscar o código do servidor, compila-o e escreve a primeira configuração.

## 2. Apontar duas coisas

```
id -u && id -g     # os números do teu utilizador, por exemplo 1000 e 1000
tailscale ip -4    # o endereço Tailscale do servidor, 100.x.y.z
```

Não há comando `tailscale`, porque corre como app? O endereço também está na app do Tailscale e em login.tailscale.com.

## 3. Copiar os carros e as pistas

No PC com o jogo, abre a Linha de Comandos e corre isto. Se o jogo estiver noutra pasta, muda a primeira linha.

```
set AC=C:\Program Files (x86)\Steam\steamapps\common\assettocorsa
set OUT=%USERPROFILE%\Desktop\ac-data
robocopy "%AC%\content\cars" "%OUT%\content\cars" data.acd collider.kn5 ui_car.json ui_skin.json preview.jpg /S
robocopy "%AC%\content\tracks" "%OUT%\content\tracks" *.kn5 *.ini *.ai *.json map.png preview.png /S
robocopy "%AC%\system\data" "%OUT%\system\data" surfaces.ini
```

Fica uma pasta `ac-data` no ambiente de trabalho, sem as texturas e os sons, que o servidor não usa. O que ocupa mais são as pistas: apaga as que não quiseres.

Copia as pastas **content** e **system** que estão lá dentro para `/DATA/AppData/assetto-corsa/data` no servidor. No ZimaOS e no CasaOS é na app Files. O servidor arranca no Nordschleife com carros GT3, por isso deixa ficar o `ks_nordschleife` e os carros GT3.

## 4. Ligar

Pega no [`docker-compose.yml`](../examples/private-server/docker-compose.yml) e muda as linhas marcadas com `<--`: o utilizador, em dois sítios, o fuso horário, e o endereço Tailscale, em dois sítios.

- **ZimaOS ou CasaOS:** **+ → Install a customized app**, e cola-o como YAML / Docker Compose.
- **Noutro sítio qualquer:** `docker compose up -d` na pasta onde está o ficheiro.

O primeiro arranque compila o servidor e demora uns minutos. O registo do contentor `assetto-corsa` diz o que se passa.

## 5. Abrir a Pitwall

Abre `http://<endereço Tailscale>:8095` na primeira hora e cria a password da página. O idioma muda-se em cima, à direita. O servidor deve dizer Nordschleife · GT3. Se estiver desligado, carrega em **Ligar**.

O `start.sh` inventou duas passwords:

- A que os teus amigos precisam para entrar. Vê-a ou muda-a em **Definições**.
- A de administrador, comprida de propósito. Deixa-a estar ou põe outra comprida: também abre a página de administração do próprio servidor.

As pistas novas aparecem em **Pistas**, para juntar com um botão. Os grupos de carros fazem-se em **Categorias**.

## 6. Deixar entrar os amigos

Toda a gente precisa do [Content Manager](https://assettocorsa.club/content-manager.html), do [Custom Shaders Patch](https://acstuff.club/patch/) e dos mesmos carros e pistas. Há duas formas de chegar ao servidor:

- **Tailscale (mais seguro):** partilha o servidor com cada amigo no site do Tailscale. Nada fica aberto à internet.
- **Pela internet:** no router, encaminha estas portas para o servidor: **9600 TCP e UDP**, e **8081 TCP**. Nunca encaminhes a 8095 (Pitwall). A porta 8081 também tem a página de administração do servidor, por isso mantém a password de administrador comprida.

No Content Manager: **Drive → Online**, junta `<endereço>:8081` e entra com a password.

## Quando algo falha

| O que vês | O que fazer |
|---|---|
| "The cars and tracks are missing" no registo | As pastas não estão no sítio. Tem de haver `data/content/cars`, `data/content/tracks` e `data/system/data/surfaces.ini`. |
| "Permission denied" no registo | Os números a seguir a `user:` não são os do dono das pastas. Vê com `ls -ln /DATA/AppData/assetto-corsa` e corre outra vez o `chown` do passo 1. |
| A Pitwall não abre | O Tailscale tem de estar ligado no aparelho que estás a usar, e o endereço no ficheiro tem de ser o do servidor. |
| Uma categoria diz que faltam carros | Copia esses carros do jogo, como no passo 3. |
| Os bots não andam numa pista | Não tem linha de IA, ou é antiga. A página **Pistas** diz quais. |
| Uma corrida por tempo continua minutos depois de o vencedor acabar, e ele não fica em primeiro no resultado | É um erro do servidor do jogo, corrigido no `start.sh` mais recente. Vai buscá-lo outra vez com a linha `curl` do passo 1 e reinicia o servidor: ele volta a compilar-se uma vez. |
| Um amigo é expulso ao entrar | O carro ou a pista dele é outra versão. Todos precisam dos mesmos ficheiros. |

**Mods:** larga o ficheiro do carro ou da pista, tal como veio do site, na página **Mods**. Quem jogar instala-o também no próprio jogo. Muitos autores pedem para não voltar a publicar os ficheiros deles: manda aos amigos o link do mod.

**Uma página para os amigos**, para verem a corrida e sacarem os mods em qualquer browser: [como se liga](pagina-dos-amigos.md).

**Atualizar:** a Pitwall vai buscar a imagem mais recente sempre que a app é atualizada ou guardada outra vez. O servidor do jogo fica na versão com que a Pitwall foi testada.
