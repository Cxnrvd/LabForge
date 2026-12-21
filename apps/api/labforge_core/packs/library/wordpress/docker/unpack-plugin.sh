#!/bin/sh
# unpack-plugin.sh ZIP SLUG: install a wordpress.org plugin zip into wp-content/plugins/SLUG.
set -eu
zip="$1"; slug="$2"
dest=/var/www/html/wp-content/plugins
tmp=$(mktemp -d)
unzip -q "$zip" -d "$tmp"
# Some wordpress.org tags ship the plugin as a zip inside the zip (wp-file-manager 6.0 does).
if [ -d "$tmp/$slug" ] && ! ls "$tmp/$slug"/*.php >/dev/null 2>&1; then
    inner=$(ls "$tmp/$slug"/*.zip 2>/dev/null | head -n 1 || true)
    if [ -n "$inner" ]; then
        inner_dir=$(mktemp -d)
        unzip -q "$inner" -d "$inner_dir"
        rm -rf "$tmp"
        tmp="$inner_dir"
    fi
fi
[ -d "$tmp/$slug" ] || { echo "plugin zip has no $slug/ folder" >&2; exit 1; }
rm -rf "${dest:?}/$slug"
mv "$tmp/$slug" "$dest/$slug"
rm -rf "$tmp"
