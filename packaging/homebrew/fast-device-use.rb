class FastDeviceUse < Formula
  desc "Operate other phones, tablets and computers fast (CLI, HTTP and MCP server)"
  homepage "https://github.com/bamin0422/fast-device-use"
  version "0.1.0"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.0/fast-device-use-macos-arm64.tar.gz"
      sha256 "b6cbba29727d578ea860e85a6cf85825835f437b911fe00aba2dbf7f828b5dc8"
    end
    on_intel do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.0/fast-device-use-macos-x64.tar.gz"
      sha256 "d25da99d687ff348d2855bf0cf8dd8f6458bafa58ea735c7bae9a921fd6c387e"
    end
  end

  on_linux do
    on_intel do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.0/fast-device-use-linux-x64.tar.gz"
      sha256 "d33b85644230471675fd1e99180fbff3e69e91a5d41dc92e34e01410a59b41d5"
    end
  end

  def install
    libexec.install Dir["*"]
    bin.install_symlink libexec/"fast-device-use"
  end

  def caveats
    <<~EOS
      On macOS, allow Screen Recording and Accessibility for your terminal on first run.
    EOS
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/fast-device-use --version")
  end
end
