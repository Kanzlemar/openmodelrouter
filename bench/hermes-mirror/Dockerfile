# The official Hermes image plus what a Claude subscription needs. No configuration, no login:
# bench.py passes both when the container starts.
FROM nousresearch/hermes-agent:v1.1.1@sha256:ddd4943cdf27b97202d3d045490bc4413cddfffd7d91ba7b04f06964b977ec6f

ARG CLAUDE_CODE_VERSION=2.1.358
ARG CLAUDE_PLUGIN_SHA=4ee5f2e99f354acd93753763439c268fa40af808
# Real repository of the `tornado` conversation: the parent of upstream fix 4fd1d483, without history.
ARG TORNADO_SHA=e2a0e32d1378e793fb24ae7c817f23c32ae9ae5d
ARG MORE_ITERTOOLS_SHA=4998a257373f36e91edef7324572ed8df10f39d1

RUN npm install --prefix /opt/claude --no-audit --no-fund "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && node /opt/claude/node_modules/@anthropic-ai/claude-code/install.cjs \
 && git init -q /tmp/plugins \
 && git -C /tmp/plugins fetch -q --depth 1 https://github.com/NousResearch/hermes-official-plugins "${CLAUDE_PLUGIN_SHA}" \
 && mkdir -p /opt/mirror/plugins/claude-subscription-directsdk-experimental \
 && git -C /tmp/plugins archive FETCH_HEAD:claude-subscription-directsdk | tar -x -C /opt/mirror/plugins/claude-subscription-directsdk-experimental \
 && rm -rf /tmp/plugins

RUN git init -q /opt/repos/tornado \
 && git -C /opt/repos/tornado fetch -q --depth 1 https://github.com/tornadoweb/tornado "${TORNADO_SHA}" \
 && git -C /opt/repos/tornado checkout -q FETCH_HEAD \
 && rm -rf /opt/repos/tornado/.git

RUN git init -q /opt/repos/more-itertools \
 && git -C /opt/repos/more-itertools fetch -q --depth 1 https://github.com/more-itertools/more-itertools "${MORE_ITERTOOLS_SHA}" \
 && git -C /opt/repos/more-itertools checkout -q FETCH_HEAD \
 && rm -rf /opt/repos/more-itertools/.git

ENV CLAUDE_SUBSCRIPTION_DIRECTSDK_COMMAND=/opt/claude/node_modules/.bin/claude DISABLE_AUTOUPDATER=1
