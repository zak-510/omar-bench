# The tools every setup's container has, on the base image the benchmark's own Dockerfiles start from. run.py then builds
# each task's Dockerfile, unchanged, on top of this one. The base images are pinned to their versions of December 27, 2026.

FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS node

# OMAR's main of December 27, 2026, with the two pull requests of ours that were still open (712 and 714). Its prompt links
# to its language reference on GitHub, which no container can reach; here the link leads to the same file in the container.
FROM rust:1-slim-trixie@sha256:ad7ede69a91f2774ba938f9beeb7971568f056854f269b7be7b27cfb4d72062e AS omar
ARG MAIN=c48f879f444192c633d33b5b4d16eb7f59e11e08
ARG PR714=66f03c054d9d8e6a99d918c15198019b0cf7eb32
ARG PR712=c55e37cd3a8664676e1d481f8395a685b10e18db
COPY --from=node /usr/local /usr/local
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ca-certificates curl g++ git libssl-dev make pkg-config >/dev/null
RUN curl -fsSL https://elan.lean-lang.org/elan-init.sh | sh -s -- -y --default-toolchain none >/dev/null
ENV PATH=/root/.elan/bin:$PATH GIT_AUTHOR_NAME=build GIT_AUTHOR_EMAIL=build@localhost GIT_COMMITTER_NAME=build GIT_COMMITTER_EMAIL=build@localhost
RUN git clone -q https://github.com/omar-os/omar /omar && cd /omar && git checkout -q $MAIN && git fetch -q origin $PR714 $PR712 \
    && git merge -q --no-edit $PR714 && git merge -q --no-edit $PR712 \
    && mkdir -p /out/share/omar && cp lang/spec.md /out/share/omar/ \
    && sed -i 's#https://raw.githubusercontent.com/omar-os/omar/main/lang/spec.md#/usr/local/share/omar/spec.md#' prompts/executive-assistant.md \
    && [ "$(git diff --numstat | cut -f1,2)" = "$(printf '1\t1')" ] \
    && make install INSTALL_DIR=/out/bin && git rev-parse HEAD^{tree} > /out/omar.tree \
    && rm -rf /omar /root/.elan /usr/local/cargo/registry

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ca-certificates curl git procps ripgrep tmux >/dev/null && rm -rf /var/lib/apt/lists/*
COPY --from=omar /out/ /usr/local/
RUN useradd -m -s /bin/bash agent
USER agent
ARG CLAUDE=2.1.355
RUN curl -fsSL https://claude.ai/install.sh | bash -s $CLAUDE >/dev/null
COPY --chown=agent claude.json /home/agent/.claude.json
USER root
# Claude Code, with its session files always on: OMAR starts its workers without them, and every call has to be counted.
# It is the only claude here: a login shell, which OMAR uses, looks into ~/.local/bin first.
RUN rm /home/agent/.local/bin/claude \
    && printf '#!/bin/sh\nunset CLAUDE_CODE_SKIP_PROMPT_HISTORY\nexec /home/agent/.local/share/claude/versions/%s "$@"\n' $CLAUDE > /usr/local/bin/claude && chmod +x /usr/local/bin/claude
COPY omar_chat.py record.py /opt/bench/
ENV DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0
