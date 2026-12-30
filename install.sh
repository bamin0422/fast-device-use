#!/bin/sh
# Installs fast-device-use for the current user (macOS, Linux x64). No sudo, no Python needed.
#   curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
#   curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall
set -eu

# Minimum versions. macOS: the bundled stream and cursor helpers are built for 15.0.
# Linux: the bundled libgcc_s and libstdc++ need glibc 2.35 (built on Ubuntu 22.04).
MIN_MACOS=15.0
MIN_GLIBC=2.35

# version_lt A B: true when version A is lower than B (numeric, dot separated).
version_lt() {
  awk -v a="$1" -v b="$2" 'BEGIN { n = split(a, x, "."); m = split(b, y, "."); if (m > n) n = m
    for (i = 1; i <= n; i++) { if (x[i] + 0 < y[i] + 0) exit 0; if (x[i] + 0 > y[i] + 0) exit 1 } exit 1 }'
}

check_version() {
  case "$(uname -s)" in
    Darwin)
      have=$(sw_vers -productVersion 2>/dev/null || echo unknown)
      if [ "$have" = unknown ] || version_lt "$have" "$MIN_MACOS"; then
        echo "fast-device-use needs macOS $MIN_MACOS or later. This Mac has macOS $have. Nothing was downloaded." >&2
        return 1
      fi ;;
    Linux)
      have=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')
      if [ -z "$have" ]; then
        echo "fast-device-use needs glibc $MIN_GLIBC or later. No glibc was found (musl-based systems such as Alpine are not supported). Nothing was downloaded." >&2
        return 1
      fi
      if version_lt "$have" "$MIN_GLIBC"; then
        echo "fast-device-use needs glibc $MIN_GLIBC or later. This system has glibc $have. Nothing was downloaded." >&2
        return 1
      fi ;;
  esac
}

main() {
  base="${FAST_DEVICE_USE_BASE_URL:-https://github.com/bamin0422/fast-device-use/releases/latest/download}"
  app="$HOME/.local/share/fast-device-use"
  bin="$HOME/.local/bin"
  marker="# added by fast-device-use installer"

  if [ "${1:-}" = "--uninstall" ]; then
    rm -rf "$app" "$app.new" "$app.old"
    rm -f "$bin/fast-device-use"
    echo "Removed $app and $bin/fast-device-use. Logs stay in ~/.fast-device-use; delete it if you do not need them."
    echo "If the installer added a PATH line to your shell profile, it ends with '$marker'."
    return 0
  fi

  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) asset=fast-device-use-macos-arm64.tar.gz ;;
    Darwin-x86_64) asset=fast-device-use-macos-x64.tar.gz ;;
    Linux-x86_64) asset=fast-device-use-linux-x64.tar.gz ;;
    *) echo "Unsupported system: $(uname -s) $(uname -m). Supported: macOS on Apple Silicon or Intel, Linux x86_64." >&2; return 1 ;;
  esac
  check_version || return 1

  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  echo "Downloading $asset"
  curl -fsSL "$base/$asset" -o "$tmp/$asset"
  curl -fsSL "$base/$asset.sha256" -o "$tmp/$asset.sha256"
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$tmp/$asset" | cut -d' ' -f1)
  else
    actual=$(shasum -a 256 "$tmp/$asset" | cut -d' ' -f1)
  fi
  expected=$(cut -d' ' -f1 < "$tmp/$asset.sha256")
  if [ "$actual" != "$expected" ]; then
    echo "Checksum mismatch for $asset. Nothing was installed." >&2
    return 1
  fi

  # Each version gets its own folder, versions/<version>; the current link picks one. A folder that a running
  # process still uses is never removed, so a server that is already running keeps working.
  mkdir -p "$app/versions" "$bin"
  stage="$app/.staging-install-$$"
  rm -rf "$stage"
  mkdir -p "$stage"
  tar -xzf "$tmp/$asset" -C "$stage"
  # Run the new copy before touching the installed one, so a broken download never replaces a working install.
  # It runs from the install folder, not from /tmp, which may be mounted noexec.
  if ! version=$("$stage/fast-device-use/fast-device-use" --version 2>&1); then
    rm -rf "$stage"
    echo "The downloaded program did not start on this system, so nothing was changed:" >&2
    echo "$version" >&2
    return 1
  fi
  case "$version" in
    *[!0-9.]* | "" ) rm -rf "$stage"; echo "Unexpected version string: $version. Nothing was changed." >&2; return 1 ;;
  esac
  dest="$app/versions/$version"
  if [ -e "$dest" ] && [ "$("$dest/fast-device-use" --version 2>/dev/null)" = "$version" ]; then
    rm -rf "$stage"  # the same version is already there and may be running; keep it
  else
    if [ -e "$dest" ]; then mv "$dest" "$app/.trash-install-$$"; fi
    mv "$stage/fast-device-use" "$dest"
    rm -rf "$stage" "$app/.trash-install-$$"
  fi
  # Point current and ~/.local/bin at it, move a 0.2.0-style install over, remove versions nothing uses.
  if ! "$dest/fast-device-use" update --activate; then
    echo "Could not switch to $version. The previous install was left as it was." >&2
    return 1
  fi

  case ":$PATH:" in
    *":$bin:"*) ;;
    *)
      case "${SHELL:-}" in
        */zsh) profile="$HOME/.zshrc" ;;
        */bash) profile="$HOME/.bashrc"; [ "$(uname -s)" = Darwin ] && profile="$HOME/.bash_profile" ;;
        *) profile="$HOME/.profile" ;;
      esac
      grep -qsF "$marker" "$profile" || printf '\nexport PATH="$HOME/.local/bin:$PATH" %s\n' "$marker" >> "$profile"
      echo "Added $bin to PATH in $profile. Open a new terminal, or run: export PATH=\"\$HOME/.local/bin:\$PATH\""
      ;;
  esac

  echo "Installed $version to $dest"
  echo "Updates install automatically once a day (turn off with FAST_DEVICE_USE_AUTO_UPDATE=0)."
  if [ "$(uname -s)" = Darwin ]; then
    echo "First run: allow Screen Recording and Accessibility for your terminal in System Settings > Privacy & Security."
  fi
  echo "Next: fast-device-use devices"
}

main "$@"
