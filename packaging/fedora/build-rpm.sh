#!/usr/bin/bash
# Builds the Fedora RPM & SRPM for Cat Cursor into ./dist/
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="1.3.0"
NAME="cat-cursor"
TOPDIR="${REPO_ROOT}/build/rpmbuild"
DISTDIR="${REPO_ROOT}/dist"

rm -rf "${TOPDIR}" "${DISTDIR}"
mkdir -p "${TOPDIR}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS,tmp} "${DISTDIR}"

# Create clean source tarball matching Source0: cat-cursor-1.3.0.tar.gz
STAGE="${TOPDIR}/SOURCES/${NAME}-${VERSION}"
mkdir -p "${STAGE}"
cp -a "${REPO_ROOT}/README.md" "${REPO_ROOT}/Sounds" "${REPO_ROOT}/linux" "${REPO_ROOT}/packaging" "${STAGE}/"
rm -rf "${STAGE}/linux/catcursor/__pycache__" "${STAGE}/linux/catcursor/_catshader.so"
tar -C "${TOPDIR}/SOURCES" -czf "${TOPDIR}/SOURCES/${NAME}-${VERSION}.tar.gz" "${NAME}-${VERSION}"
rm -rf "${STAGE}"

cp "${REPO_ROOT}/packaging/fedora/cat-cursor.spec" "${TOPDIR}/SPECS/"

rpmbuild --define "_topdir ${TOPDIR}" --define "_tmppath ${TOPDIR}/tmp" -ba "${TOPDIR}/SPECS/cat-cursor.spec"

find "${TOPDIR}/RPMS" "${TOPDIR}/SRPMS" -name '*.rpm' -exec cp -v {} "${DISTDIR}/" \;
echo "Built RPMs in ${DISTDIR}:"
ls -lh "${DISTDIR}"
