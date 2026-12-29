# Working on Pitwall

Found a bug? [Open an issue](https://github.com/OleksandrS23/ac-pitwall/issues). Pull requests are welcome too. What was only tested in simulation is where help from people with the real game counts most.

## The two repositories

| Repository | What is in it | Branch |
|---|---|---|
| [ac-pitwall](https://github.com/OleksandrS23/ac-pitwall) | Pitwall itself, the installer, and the recipe for the image of the game server (`server/`) | `main` |
| [AssettoServer-AI-Race](https://github.com/OleksandrS23/AssettoServer-AI-Race/tree/pitwall), a fork of [ProfessorTee's project](https://github.com/ProfessorTee/AssettoServer-AI-Race) | The game server and its bots | `pitwall` |

In the fork, `main` is ProfessorTee's project as it is, without our changes. Start from `pitwall`, and open the pull request against `pitwall` of the fork: GitHub may suggest the original project instead.

## How a change gets to the servers

**In Pitwall:** a pull request to `main`. It can only be merged with the check `test` green. Nobody pushes to `main` directly.

**In the game server or the bots:** merging it in the fork is not enough, because `server/Dockerfile` names one exact commit. In this order:

1. Merge the pull request in the fork, into `pitwall`, with a merge commit. A squash would give the change another commit than the one that was tested.
2. In a pull request here, put the full number of the new commit in `ARG COMMIT` of `server/Dockerfile`, and in the guides whatever people will notice.
3. Merge it, and publish a release.

**A new setting of the bots** also goes in `BOTS` and `BOT_DEFAULTS` of `pitwall/schema.py`, and its Portuguese text in `web/pt.js`. A game server from before the setting refuses to start with it in its file, so add it to `BOT_NEWER` as well: Pitwall then only offers it when the server has it.

## Releases

Publish a release with a tag such as `v1.2.3` on `main`. The [workflow](.github/workflows/build.yml) runs the tests and makes both images, always with the same number:

- `ghcr.io/oleksandrs23/ac-pitwall`
- `ghcr.io/oleksandrs23/ac-pitwall-server`

`latest` is the newest release. `edge` is `main` as it is now, to try something before a release. A server gets the new version when its owner updates the images.

`install.sh` is read straight from `main`, but installs `latest`. When a change to it needs something new in the images, publish the release right after the merge.

## Tests

**Pitwall** needs Python and `bsdtar` (`libarchive-tools` in Debian and Ubuntu):

```
python3 tests/demo.py                    # both pages with a pretend server
python3 -m unittest discover -s tests    # the tests
```

**The game server** needs the .NET 11 SDK, or Docker. In the folder of the fork:

```
docker run --rm -it -v "$PWD":/src -w /src mcr.microsoft.com/dotnet/sdk:11.0 bash
dotnet run --project BotDriverPlugin/Tool -c Release -- selftest    # the bots, about half a minute
dotnet test AssettoServer.Tests -c Release                          # the server
```

`selftest` drives whole races on a made-up track and ends with `SELFTEST OK`. With the files of a real track, `sim` drives a race and counts what happened: run the tool without arguments to see its options.

**The image of the game server**, from this repository: `docker build -t pitwall-server server`

## What must not be in here

Both repositories are public. No addresses, passwords or names of players, and no cars, tracks or other files of the game or of mods. Code must be our own or have a licence that allows it: nothing taken from the program of the game.
