#!/bin/sh
# Run from the build directory in WSL. Nothing in the upstream clone is executed.
set -eu
exec env -i PATH=/usr/bin:/bin HOME=/tmp TMPDIR=/tmp \
    unshare --user --map-root-user --mount --net --pid --fork /bin/sh -eu -c '
mount --make-rprivate /
box=$(mktemp -d /tmp/osi40.XXXXXXXX)
trap '\''rm -rf -- "$box"'\'' EXIT
mkdir -p "$box/usr/bin" "$box/usr/lib" "$box/work/home" "$box/work/tmp"
# Copy the installed interpreter/stdlib into the disposable root. No bind mounts.
runtime=$(readlink -f /usr/bin/python3)
stdlib=/usr/lib/$(basename "$runtime")
test -d "$stdlib"
cp -L "$runtime" "$box/usr/bin/python3"
cp -a "$stdlib" "$box/usr/lib/"
ldd "$runtime" "$stdlib"/lib-dynload/*.so | \
    awk '\''{if(substr($3,1,1)=="/") print $3; if(substr($1,1,1)=="/" && substr($1,length($1))!=":") print $1}'\'' | sort -u > "$box/deps"
while IFS= read -r dep; do cp -L --parents "$dep" "$box"; done < "$box/deps"
cp lineage.py test_lineage.py "$box/work/"
cd "$box/work"
exec_status=0
env -i PATH=/usr/bin:/bin HOME=/work/home LC_ALL=C.UTF-8 \
    TMPDIR=/work/tmp TEMP=/work/tmp TMP=/work/tmp \
    /usr/sbin/chroot "$box" /usr/bin/python3 -I -S -B /work/test_lineage.py || exec_status=$?
exit "$exec_status"
'
