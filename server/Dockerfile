# The game server with racing bots, ready to run: AssettoServer-AI-Race with two corrections that were also sent to its author.
# Its licence is the AGPL (/app/LICENSE). The source of exactly this version is in the repository and commit below.
ARG REPO=OleksandrS23/AssettoServer-AI-Race
ARG COMMIT=595c8e3f9bc7d2348ea839cd6a7ec4b9ce3e2a33

FROM --platform=$BUILDPLATFORM mcr.microsoft.com/dotnet/sdk:11.0 AS build
ARG TARGETARCH
ARG REPO
ARG COMMIT
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
WORKDIR /src
RUN curl -fsSL "https://github.com/$REPO/archive/$COMMIT.tar.gz" -o /tmp/src.tar.gz && tar -xzf /tmp/src.tar.gz --strip-components=1
RUN set -e; case "$TARGETARCH" in arm64) RID=linux-arm64 ;; *) RID=linux-x64 ;; esac; \
    for p in AssettoServer BotDriverPlugin WebPortalPlugin ServerToolsPlugin; do \
      dotnet publish "$p/$p.csproj" -c Release -r "$RID" --no-self-contained -nologo -v q -p:MinVerVersionOverride=0.0.55-bots; \
    done; \
    mv "out-$RID" /out; cp LICENSE /out/; \
    mkdir -p /out/first; cp -r examples/nordschleife-gt3/cfg /out/first/cfg; cp -r ServerToolsPlugin/presets/classes /out/first/classes

FROM mcr.microsoft.com/dotnet/aspnet:11.0
ARG REPO
ARG COMMIT
LABEL org.opencontainers.image.source="https://github.com/OleksandrS23/ac-pitwall" \
      org.opencontainers.image.description="AssettoServer-AI-Race, the Assetto Corsa server with racing bots, for Pitwall" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      pitwall.server.source="https://github.com/$REPO/tree/$COMMIT"
ENV HOME=/tmp DOTNET_CLI_TELEMETRY_OPTOUT=1
COPY --from=build /out /app
COPY start.sh /app/start.sh
WORKDIR /data
ENTRYPOINT ["/bin/bash", "/app/start.sh"]
