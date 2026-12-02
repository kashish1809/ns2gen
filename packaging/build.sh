#!/usr/bin/env bash
# Builds the .deb, .rpm, Arch package and source archive into dist/. Needs podman.
# Each package is built in a container of its own distro.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/ns2gen/__init__.py")"
OUT="$SRC/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT
mkdir -p "$OUT" "$WORK/root/usr/bin" "$WORK/root/usr/share/ns2gen/ns2gen" "$WORK/root/usr/share/applications" \
    "$WORK/root/usr/share/icons/hicolor/scalable/apps" "$WORK/root/usr/share/doc/ns2gen" "$WORK/root/usr/share/licenses/ns2gen"

# the files every package installs
R="$WORK/root"
cp "$SRC"/ns2gen/*.py "$R/usr/share/ns2gen/ns2gen/"
cp -r "$SRC/packaging/ns2" "$SRC/examples" "$R/usr/share/ns2gen/"
cp "$SRC/packaging/ns2gen.desktop" "$R/usr/share/applications/"
cp "$SRC/packaging/ns2gen.svg" "$R/usr/share/icons/hicolor/scalable/apps/"
cp "$SRC/README.md" "$R/usr/share/doc/ns2gen/"
cp "$SRC/LICENSE" "$R/usr/share/doc/ns2gen/copyright"
cp "$SRC/LICENSE" "$R/usr/share/licenses/ns2gen/"
cat > "$R/usr/bin/ns2gen" <<'EOF'
#!/bin/sh
# ~/.local/bin holds the ns and nam commands; the app menu does not always have it in PATH
export PATH="$HOME/.local/bin:$PATH" PYTHONPATH="/usr/share/ns2gen${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -m ns2gen "$@"
EOF
ln -s ../share/ns2gen/ns2/setup "$R/usr/bin/ns2gen-setup-ns2"
chmod -R u=rwX,go=rX "$R"
chmod 755 "$R/usr/bin/ns2gen"

mkdir "$WORK/deb"
cat > "$WORK/deb/control" <<EOF
Package: ns2gen
Version: $VERSION
Architecture: all
Maintainer: kashish1809 <kashish1809@users.noreply.github.com>
Depends: python3 (>= 3.8), python3-tk
Recommends: podman | docker.io
Section: net
Priority: optional
Homepage: https://github.com/kashish1809/ns2gen
Description: Desktop scenario generator for the ns2 network simulator
 Draw a network topology and get a ready-to-run ns2 TCL script.
 Run ns2gen-setup-ns2 once to set up ns2 and nam.
EOF
# xz: Debian 11 and Ubuntu 20.04 cannot read the newer zstd packages
podman run --rm -v "$WORK:/w" -v "$OUT:/out" docker.io/library/ubuntu:22.04 bash -ec "
    cp -a /w/root /pkg; rm -r /pkg/usr/share/licenses; mkdir /pkg/DEBIAN; cp /w/deb/control /pkg/DEBIAN/
    dpkg-deb --root-owner-group -Zxz --build /pkg /out/ns2gen_${VERSION}_all.deb"

cat > "$WORK/ns2gen.spec" <<EOF
Name: ns2gen
Version: $VERSION
Release: 1
Summary: Desktop scenario generator for the ns2 network simulator
License: MIT
URL: https://github.com/kashish1809/ns2gen
BuildArch: noarch
Requires: python3 >= 3.8, python3-tkinter
Recommends: podman
AutoReqProv: no
%global __brp_python_bytecompile %{nil}
%global __brp_mangle_shebangs %{nil}
%description
Draw a network topology and get a ready-to-run ns2 TCL script.
Run ns2gen-setup-ns2 once to set up ns2 and nam.
%install
cp -a /w/root/. %{buildroot}/
rm -f %{buildroot}/usr/share/doc/ns2gen/copyright
%files
/usr/bin/ns2gen
/usr/bin/ns2gen-setup-ns2
/usr/share/ns2gen
/usr/share/applications/ns2gen.desktop
/usr/share/icons/hicolor/scalable/apps/ns2gen.svg
/usr/share/doc/ns2gen
/usr/share/licenses/ns2gen
EOF
podman run --rm -v "$WORK:/w" -v "$OUT:/out" docker.io/library/fedora:latest bash -ec "
    dnf install -y -q rpm-build >/dev/null 2>&1
    rpmbuild -bb --quiet --define '_topdir /tmp/rpm' /w/ns2gen.spec
    cp /tmp/rpm/RPMS/noarch/ns2gen-$VERSION-1.noarch.rpm /out/"

cat > "$WORK/PKGBUILD" <<EOF
pkgname=ns2gen
pkgver=$VERSION
pkgrel=1
pkgdesc="Desktop scenario generator for the ns2 network simulator"
arch=(any)
url="https://github.com/kashish1809/ns2gen"
license=(MIT)
depends=(python tk bash ttf-font)
optdepends=('podman: run ns2 and nam (ns2gen-setup-ns2)')
package() { cp -a --no-preserve=ownership /w/root/. "\$pkgdir/"; rm "\$pkgdir/usr/share/doc/ns2gen/copyright"; }
EOF
podman run --rm -v "$WORK:/w" -v "$OUT:/out" docker.io/library/archlinux:latest bash -ec "
    pacman -Syu --noconfirm --needed fakeroot debugedit >/dev/null 2>&1
    useradd -m b; cp /w/PKGBUILD /home/b/; cd /home/b; chmod -R a+rX /w; chown -R b .
    su b -c 'makepkg -d --nocheck' >/tmp/log 2>&1 || { tail -20 /tmp/log; exit 1; }
    cp ns2gen-$VERSION-1-any.pkg.tar.zst /out/"

git -C "$SRC" archive --prefix="ns2gen-$VERSION/" -o "$OUT/ns2gen-$VERSION.tar.gz" HEAD
cd "$OUT"
sha256sum "ns2gen_${VERSION}_all.deb" "ns2gen-$VERSION-1.noarch.rpm" "ns2gen-$VERSION-1-any.pkg.tar.zst" \
    "ns2gen-$VERSION.tar.gz" > SHA256SUMS
ls -l
