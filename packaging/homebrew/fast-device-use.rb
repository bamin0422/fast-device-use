class FastDeviceUse < Formula
  desc "Operate other phones, tablets and computers fast (CLI, HTTP and MCP server)"
  homepage "https://github.com/bamin0422/fast-device-use"
  version "0.1.1"
  license "MIT"

  on_macos do
    on_arm do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.1/fast-device-use-macos-arm64.tar.gz"
      sha256 "3a82c1f5dcdb114a0969e9a79ec86f7b4bae7dffda5e8e951f25f23f6303b7ec"
    end
    on_intel do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.1/fast-device-use-macos-x64.tar.gz"
      sha256 "74716957ef118d46908b8195550417342bcdf4376dcc1fb5f5e3b1ea77e7c216"
    end
  end

  on_linux do
    on_intel do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.1/fast-device-use-linux-x64.tar.gz"
      sha256 "f4a5c7971283e399a8d2e21b4571d1b14f7f6ecb426585164f48d938294baf24"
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
