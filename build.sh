#!/bin/sh
# Build the openmediavault-fancontrol .deb without debhelper.
set -e

cd "$(dirname "$0")"

if [ "${1:-}" != "--skip-tests" ]; then
    python3 -m unittest discover -s tests -p 'test_*.py' -v
fi

VERSION="$(sed -n 's/^Version: //p' debian/control)"
ROOT="build/pkgroot"

rm -rf build dist
mkdir -p "${ROOT}/DEBIAN" dist
cp -a files/. "${ROOT}/"
cp debian/control "${ROOT}/DEBIAN/control"
# debhelper normally strips the XB- prefix when building the binary package.
sed -i 's/^XB-Plugin-Section:/Plugin-Section:/' "${ROOT}/DEBIAN/control"
install -m 0755 debian/postinst "${ROOT}/DEBIAN/postinst"
install -m 0755 debian/prerm "${ROOT}/DEBIAN/prerm"
install -m 0755 debian/postrm "${ROOT}/DEBIAN/postrm"

# Normalize permissions (the project filesystem inherits odd modes).
find "${ROOT}" -type d -exec chmod 0755 {} + 2>/dev/null || :
find "${ROOT}" -type d -exec chmod g-s {} + 2>/dev/null || :
find "${ROOT}" -type f -exec chmod 0644 {} + 2>/dev/null || :
chmod 0755 "${ROOT}/usr/sbin/fanctl"
chmod 0755 "${ROOT}/usr/share/openmediavault/confdb/create.d/conf.service.fancontrol.sh"
chmod 0755 "${ROOT}/DEBIAN/postinst" "${ROOT}/DEBIAN/prerm" \
    "${ROOT}/DEBIAN/postrm"

dpkg-deb --build --root-owner-group "${ROOT}" \
    "dist/openmediavault-fancontrol_${VERSION}_all.deb"

echo "Built dist/openmediavault-fancontrol_${VERSION}_all.deb"
