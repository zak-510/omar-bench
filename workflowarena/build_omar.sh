#!/bin/sh
# Builds the OMAR in /omar, to be installed in /usr/local. Its prompt links to its language reference on GitHub, which no
# container can reach; here the link leads to the same file in the container.
set -e
cd /omar && mkdir -p /out/share/omar && cp lang/spec.md /out/share/omar/
sed -i "s#https://raw.githubusercontent.com/omar-os/omar/main/lang/spec.md#/usr/local/share/omar/spec.md#" prompts/executive-assistant.md
[ "$(git diff --numstat | cut -f1,2)" = "$(printf '1\t1')" ]
# What OMAR's "make install" does, but its compiler first and cleaned up after, so that both fit on a small disk.
make omarc
install -d /out/bin /out/lib/lean/Omar
install lang/.lake/build/bin/omarc /out/bin/
install -m 644 lang/.lake/build/lib/lean/Omar/*.olean lang/.lake/build/lib/lean/Omar/*.ilean /out/lib/lean/Omar/
rm -rf /root/.elan lang/.lake
make build
install target/release/omar /out/bin/
git rev-parse 'HEAD^{tree}' > /out/omar.tree
rm -rf /omar /usr/local/cargo/registry
