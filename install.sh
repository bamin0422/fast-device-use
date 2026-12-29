#!/bin/sh
# Installs fast-device-use for the current user (macOS, Linux x64). No sudo, no Python needed.
#   curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
#   curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall
set -eu

main() {
  base="${FAST_DEVICE_USE_BASE_URL:-https://github.com/bamin0422/fast-device-use/releases/latest/download}"
  app="$HOME/.local/share/fast-device-use"
  bin="$HOME/.local/bin"
  marker="# added by fast-device-use installer"

  if [ "${1:-}" = "--uninstall" ]; then
    rm -rf "$app"
    rm -f "$bin/fast-device-use"
    echo "Removed $app and $bin/fast-device-use. Logs stay in ~/.fast-device-use; delete it if you do not need them."
    echo "If the installer added a PATH line to your shell profile, it ends with '$marker'."
    return 0
  fi

  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) asset=fast-device-use-macos-arm64.tar.gz ;;
    Darwin-x86_64) asset=fast-device-use-macos-x64.tar.gz ;;
    Linux-x86_64) asset=fast-device-use-linux-x64.tar.gz ;;
    *) echo "Unsupported system: $(uname -s) $(uname -m)" >&2; return 1 ;;
  esac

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

  tar -xzf "$tmp/$asset" -C "$tmp"
  rm -rf "$app"
  mkdir -p "$(dirname "$app")" "$bin"
  mv "$tmp/fast-device-use" "$app"
  ln -sf "$app/fast-device-use" "$bin/fast-device-use"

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

  echo "Installed $("$app/fast-device-use" --version) to $app"
  if [ "$(uname -s)" = Darwin ]; then
    echo "First run: allow Screen Recording and Accessibility for your terminal in System Settings > Privacy & Security."
  fi
  echo "Next: fast-device-use devices"
}

main "$@"
