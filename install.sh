#!/bin/sh
# Installs `up`, or updates it: https://github.com/adisonh/up-cli
#
#   curl -fsSL https://raw.githubusercontent.com/adisonh/up-cli/main/install.sh | sh
#
# It downloads one program, checks it, and puts it in ~/.local/bin. It changes nothing else.
# Settings: UP_VERSION=0.1.0 picks a version, UP_INSTALL_DIR=/some/folder picks the folder.
set -eu

say() { printf '%s\n' "$*"; }
die() { printf 'up: %s\n' "$*" >&2; exit 1; }

# Everything is in a function, so a download that is cut short runs nothing.
main() {
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) system=macos-arm64 ;;
    Darwin-x86_64)
      # An Apple Silicon Mac says x86_64 to a terminal that runs under Rosetta. On real Intel Macs,
      # Blood 0.0.22 builds programs that can't tell folders from files.
      [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || true)" = 1 ] || die "up doesn't work on Intel Macs yet"
      system=macos-arm64 ;;
    Linux-x86_64) system=linux-x86_64 ;;
    Linux-aarch64 | Linux-arm64) system=linux-arm64 ;;
    *) die "there is no download for $(uname -s) $(uname -m) yet. You can build it yourself: https://github.com/adisonh/up-cli" ;;
  esac

  file=up-$system.tar.gz
  releases=https://github.com/adisonh/up-cli/releases
  if [ -n "${UP_VERSION:-}" ]; then from=$releases/download/v${UP_VERSION#v}; else from=$releases/latest/download; fi
  from=${UP_DOWNLOAD_URL:-$from} # for testing this script

  dir=${UP_INSTALL_DIR:-${HOME:?}/.local/bin}
  mkdir -p "$dir" || die "can't create $dir"
  # Beside its final place, so the last step is a rename and a running `up` isn't disturbed.
  work=$(mktemp -d "$dir/.up-install.XXXXXX") || die "can't write to $dir"
  trap 'rm -rf "$work"' EXIT
  trap 'exit 1' HUP INT TERM

  say "Downloading up for $system..."
  fetch "$from/$file" "$work/$file"
  fetch "$from/SHA256SUMS" "$work/SHA256SUMS"
  want=$(awk -v f="$file" '$2 == f { print $1 }' "$work/SHA256SUMS")
  [ -n "$want" ] || die "the release has no checksum for $file, so nothing was installed"
  if command -v sha256sum >/dev/null 2>&1; then got=$(sha256sum "$work/$file"); else got=$(shasum -a 256 "$work/$file"); fi
  [ "${got%% *}" = "$want" ] || die "the download doesn't match its checksum, so nothing was installed"

  tar -xzf "$work/$file" -C "$work" up || die "can't unpack the download"
  version=$("$work/up" --version) || die "this build doesn't run on your system, so nothing was installed"
  [ ! -d "$dir/up" ] || die "$dir/up is a folder, so nothing was installed"
  mv -f "$work/up" "$dir/up"
  say "Installed $version in $dir"

  found=$(command -v up || true)
  if [ "$found" = "$dir/up" ]; then
    say "Go to a project and type: up"
  elif [ -n "$found" ]; then
    say "Another \`up\` comes first on your PATH: $found. Put $dir before it, or run $dir/up."
  else
    # shellcheck disable=SC2088 # the ~ is for the person to read
    case ${SHELL:-} in
      */zsh) rc="~/.zshrc" ;;
      */bash) if [ "$(uname -s)" = Darwin ]; then rc="~/.bash_profile"; else rc="~/.bashrc"; fi ;;
      */fish) say "To finish, run this: fish_add_path $dir"; return ;;
      *) rc="~/.profile" ;;
    esac
    say "To finish, run this, then open a new terminal:"
    say "  echo 'export PATH=\"$dir:\$PATH\"' >> $rc"
  fi
}

fetch() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 2 --connect-timeout 15 -o "$2" "$1" || die "can't download $1"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$2" "$1" || die "can't download $1"
  else
    die "this needs curl or wget"
  fi
}

main
